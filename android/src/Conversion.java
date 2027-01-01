package com.mh.pdfeditor;

import android.content.Context;
import android.graphics.*;
import android.graphics.pdf.PdfDocument;
import android.text.*;
import java.io.*;
import java.nio.*;
import java.nio.charset.*;
import java.util.*;
import java.util.zip.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import com.tom_roush.pdfbox.pdmodel.graphics.image.JPEGFactory;
import com.tom_roush.pdfbox.text.PDFTextStripper;

final class Conversion {
    static byte[] encode(Bitmap b,String ext,int quality)throws IOException{
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        Bitmap.CompressFormat format=ext.equals("jpg")?Bitmap.CompressFormat.JPEG:ext.equals("png")?Bitmap.CompressFormat.PNG:Bitmap.CompressFormat.WEBP;
        if(!b.compress(format,quality,out))throw new IOException("Image conversion failed.");
        return out.toByteArray();
    }
    static byte[] image(Bitmap original,String ext,long target)throws IOException{
        Bitmap b=original;
        try{
            if(ext.equals("jpg")&&original.hasAlpha()){
                b=Bitmap.createBitmap(original.getWidth(),original.getHeight(),Bitmap.Config.ARGB_8888);
                Canvas c=new Canvas(b);c.drawColor(Color.WHITE);c.drawBitmap(original,0,0,null);
            }
            for(int step=0;step<22;step++){
                byte[] best=null;
                int low=35,high=96;
                while(low<=high){
                    int quality=(low+high)/2;
                    byte[] encoded=encode(b,ext,quality);
                    if(encoded.length<=target){best=encoded;low=quality+1;}
                    else high=quality-1;
                    if(ext.equals("png"))break;
                }
                if(best!=null)return best;
                if(Math.max(b.getWidth(),b.getHeight())<=24)break;
                Bitmap next=Bitmap.createScaledBitmap(b,Math.max(1,b.getWidth()*3/4),Math.max(1,b.getHeight()*3/4),true);
                if(b!=original)b.recycle();
                b=next;
            }
            throw new IOException("Size too small for this format. Increase the target or use JPEG.");
        }finally{if(b!=original)b.recycle();}
    }
    static byte[] shrink(byte[] source,long max)throws IOException{
        try(PDDocument doc=PDDocument.load(source)){
            if(doc.isEncrypted()||doc.getNumberOfPages()==0)throw new IOException("Choose an unlocked PDF with pages.");
            if(!doc.getSignatureDictionaries().isEmpty())throw new IOException("Compression can invalidate digital signatures. Use an unsigned copy.");
        }
        return Pdf.compress(source,max);
    }
    static byte[] photos(Main m,List<android.net.Uri> items)throws IOException{
        try(PDDocument pdf=new PDDocument()){
            for(android.net.Uri uri:items){
                Bitmap b=Scan.read(m,uri);
                try{
                    PDRectangle box=b.getWidth()>b.getHeight()?new PDRectangle(842,595):PDRectangle.A4;
                    PDPage page=new PDPage(box);pdf.addPage(page);
                    float f=Math.min(box.getWidth()/b.getWidth(),box.getHeight()/b.getHeight());
                    float w=f*b.getWidth(),h=f*b.getHeight();
                    try(PDPageContentStream stream=new PDPageContentStream(pdf,page)){
                        stream.drawImage(JPEGFactory.createFromByteArray(pdf,image(b,"jpg",4000000)),(box.getWidth()-w)/2,(box.getHeight()-h)/2,w,h);
                    }
                }finally{b.recycle();}
            }
            return Pdf.save(pdf);
        }
    }
    static byte[] document(Context ctx,byte[] raw,String ext)throws Exception{
        String text;
        if(Arrays.asList("docx","pptx","xlsx","odt","ods","odp").contains(ext))text=OfficeIn.text(raw,ext);
        else if(Arrays.asList("txt","csv","tsv","html","htm","md","log").contains(ext)){
            if(raw.length>3000000)throw new IOException("Choose a smaller text file.");
            boolean utf16=raw.length>=2&&((raw[0]==-1&&raw[1]==-2)||(raw[0]==-2&&raw[1]==-1));
            text=(utf16?StandardCharsets.UTF_16:StandardCharsets.UTF_8).newDecoder().decode(ByteBuffer.wrap(raw)).toString().replace("\ufeff","");
            if(ext.startsWith("htm"))text=Html.fromHtml(text.replaceAll("(?is)<(script|style)\\b[^>]*>.*?</\\1>",""),Html.FROM_HTML_MODE_COMPACT).toString();
        }else throw new IOException("Choose DOCX, XLSX, PPTX, OpenDocument, TXT, CSV, Markdown, HTML or pictures. Save older Office files in a modern format first.");
        if(text.trim().isEmpty())throw new IOException("No readable text. For image-only slides use the original photos.");
        text=text.replace("\r\n","\n").replace('\r','\n').replace("\t","    ");
        if(text.length()>800000)throw new IOException("Choose a smaller document.");
        PdfDocument result=new PdfDocument();
        try{
            TextPaint paint=new TextPaint(Paint.ANTI_ALIAS_FLAG);paint.setTextSize(12);paint.setColor(Color.BLACK);
            int count=0;
            for(String section:text.split("\f")){
                StaticLayout layout=StaticLayout.Builder.obtain(section,0,section.length(),paint,511)
                  .setLineSpacing(3,1).setIncludePad(false).build();
                int line=0;
                while(line<layout.getLineCount()){
                    if(++count>300)throw new IOException("Split into documents of 300 pages or fewer.");
                    int top=layout.getLineTop(line),end=line+1;
                    while(end<layout.getLineCount()&&layout.getLineBottom(end)-top<=754)end++;
                    PdfDocument.Page page=result.startPage(new PdfDocument.PageInfo.Builder(595,842,count).create());
                    try{
                        Canvas c=page.getCanvas();c.translate(42,44-top);
                        c.clipRect(0,top,511,layout.getLineBottom(end-1));layout.draw(c);
                    }finally{result.finishPage(page);}
                    line=end;
                }
            }
            ByteArrayOutputStream out=new ByteArrayOutputStream();result.writeTo(out);return out.toByteArray();
        }finally{result.close();}
    }
    static byte[] picture(Context m,byte[] data,int i,String ext,boolean slide)throws IOException{
        Bitmap b=Main.renderPage(m,data,i,slide?1440:1900);
        try{
            if(!slide)return encode(b,ext,92);
            Bitmap frame=Bitmap.createBitmap(1600,1200,Bitmap.Config.ARGB_8888);
            try{
                Canvas c=new Canvas(frame);c.drawColor(Color.WHITE);
                float f=Math.min(1600f/b.getWidth(),1200f/b.getHeight());
                float w=f*b.getWidth()/2,h=f*b.getHeight()/2;
                c.drawBitmap(b,null,new RectF(800-w,600-h,800+w,600+h),new Paint(Paint.FILTER_BITMAP_FLAG));
                return encode(frame,"jpg",92);
            }finally{frame.recycle();}
        }finally{b.recycle();}
    }
    static byte[] export(Context m,byte[] pdf,String ext)throws Exception{
        int count;
        try(PDDocument doc=PDDocument.load(pdf)){
            count=doc.getNumberOfPages();
            if(count==0||!doc.getCurrentAccessPermission().canExtractContent())throw new IOException("Cannot extract from this PDF.");
            if(!Arrays.asList("pptx","png","jpg","webp").contains(ext)){
                List<String> pages=new ArrayList<>();
                PDFTextStripper stripper=new PDFTextStripper(){
                    protected void endPage(PDPage p)throws IOException{
                        super.endPage(p);
                        StringBuffer buffer=((StringWriter)getOutput()).getBuffer();
                        pages.add(buffer.toString());buffer.setLength(0);
                    }
                };
                stripper.setSortByPosition(true);stripper.writeText(doc,new StringWriter());
                String text=String.join("",pages);
                if(text.trim().isEmpty())throw new IOException("No text layer. Use an image format or PowerPoint for scans.");
                if(text.length()>1500000)throw new IOException("Export fewer pages at once.");
                return OfficeOut.text(pages,ext);
            }
        }
        if(count>100)throw new IOException("Choose 100 pages or fewer for picture exports.");
        if(ext.equals("pptx"))return OfficeOut.slides(m.getAssets().open("slides.zip"),count,i->picture(m,pdf,i,"jpg",true));
        if(count==1)return picture(m,pdf,0,ext,false);
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        try(ZipOutputStream zip=new ZipOutputStream(out)){
            for(int i=0;i<count;i++){
                OfficeOut.add(zip,String.format(Locale.ROOT,"Page-%03d.%s",i+1,ext),picture(m,pdf,i,ext,false));
                if(out.size()>40000000)throw new IOException("Image archive exceeds 40 MB. Export fewer pages.");
            }
        }
        return out.toByteArray();
    }
}
