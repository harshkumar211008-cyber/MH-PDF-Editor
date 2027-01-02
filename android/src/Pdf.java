package com.mh.pdfeditor;

import android.graphics.Bitmap;
import java.util.*;
import java.io.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.*;
import com.tom_roush.pdfbox.pdmodel.graphics.image.*;
import com.tom_roush.pdfbox.pdmodel.graphics.state.PDExtendedGraphicsState;
import com.tom_roush.pdfbox.pdmodel.font.*;
import com.tom_roush.pdfbox.contentstream.operator.Operator;
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser;
import com.tom_roush.pdfbox.pdfwriter.ContentStreamWriter;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.util.Matrix;

final class Pdf {
    static byte[] save(PDDocument doc)throws IOException{
        ByteArrayOutputStream b=new ByteArrayOutputStream();doc.save(b);return b.toByteArray();
    }
    static PDType1Font font(int face,int flags){
        PDType1Font[][] list={
          {PDType1Font.HELVETICA,PDType1Font.HELVETICA_BOLD,PDType1Font.HELVETICA_OBLIQUE,PDType1Font.HELVETICA_BOLD_OBLIQUE},
          {PDType1Font.TIMES_ROMAN,PDType1Font.TIMES_BOLD,PDType1Font.TIMES_ITALIC,PDType1Font.TIMES_BOLD_ITALIC},
          {PDType1Font.COURIER,PDType1Font.COURIER_BOLD,PDType1Font.COURIER_OBLIQUE,PDType1Font.COURIER_BOLD_OBLIQUE}};
        return list[face][flags&3];
    }
    static byte[] create(boolean sample)throws IOException{
        try(PDDocument d=new PDDocument()){
            PDPage p=new PDPage(PDRectangle.A4);d.addPage(p);
            if(sample)try(PDPageContentStream s=new PDPageContentStream(d,p)){
                s.setNonStrokingColor(200,24,44);line(s,PDType1Font.HELVETICA_BOLD,18,40,765,"MH PDF Editor");
                s.setNonStrokingColor(24,32,49);line(s,PDType1Font.HELVETICA_BOLD,32,40,680,"Make your first edit");
                line(s,PDType1Font.HELVETICA,16,40,620,"Tap Add text and touch the page to type.");
            }
            return save(d);
        }
    }
    static void line(PDPageContentStream s,PDFont f,float size,float x,float y,String text)throws IOException{
        f.encode(text);s.beginText();s.setFont(f,size);s.newLineAtOffset(x,y);s.showText(text);s.endText();
    }
    static float[] orient(PDPageContentStream s,PDPage p)throws IOException{
        PDRectangle rect=p.getCropBox();float w=rect.getWidth(),h=rect.getHeight();
        s.transform(Matrix.getTranslateInstance(rect.getLowerLeftX(),rect.getLowerLeftY()));
        switch(p.getRotation()){
            case 90:s.transform(new Matrix(0,1,-1,0,w,0));return new float[]{h,w};
            case 180:s.transform(new Matrix(-1,0,0,-1,w,h));break;
            case 270:s.transform(new Matrix(0,-1,1,0,0,h));return new float[]{h,w};
        }
        return new float[]{w,h};
    }
    static byte[] mark(byte[] data,int index,List<float[]> path,String text,int face,int flags,float size,boolean highlight,Bitmap fallback)throws IOException{
        try(PDDocument d=PDDocument.load(data)){
            PDPage p=d.getPage(index);
            boolean restore=p.hasContents();
            float[] bounds=new float[4];
            try(PDPageContentStream s=new PDPageContentStream(d,p,PDPageContentStream.AppendMode.APPEND,true,true)){
                float[] dims=orient(s,p);
                float x=path.get(0)[0]*dims[0],y=(1-path.get(0)[1])*dims[1];
                if(text!=null){
                    float width=0,height=0;
                    if(fallback!=null){
                        float w=fallback.getWidth()/3f,h=fallback.getHeight()/3f;
                        width=w;height=h;
                        if(w>dims[0]||h>y)throw new IOException("Use smaller text or move up the page.");
                        s.drawImage(LosslessFactory.createFromImage(d,fallback),Math.min(x,dims[0]-w),Math.max(0,y-h),w,h);
                    }else{
                        PDFont f=font(face,flags);
                        for(String row:text.split("\n")){
                            y-=size;
                            float w=f.getStringWidth(row)*size/1000;
                            if(y<0||w>dims[0])throw new IOException("Use smaller text or move up the page.");
                            width=Math.max(width,w);height+=size*1.3f;
                            float left=Math.min(x,dims[0]-w);line(s,f,size,left,y,row);
                            for(int flag:new int[]{4,8})if((flags&flag)!=0){
                                float l=y+size*(flag==4?-.1f:.32f);
                                s.setLineWidth(size/16);s.moveTo(left,l);s.lineTo(left+w,l);s.stroke();
                            }
                            y-=size*.3f;
                        }
                    }
                    bounds=new float[]{Math.min(x,dims[0]-width)/dims[0],path.get(0)[1],width/dims[0],height/dims[1]};
                }else{
                    if(highlight){
                        PDExtendedGraphicsState alpha=new PDExtendedGraphicsState();alpha.setStrokingAlphaConstant(.38f);
                        s.setGraphicsStateParameters(alpha);s.setStrokingColor(255,205,0);
                    }else s.setStrokingColor(29,55,145);
                    s.setLineWidth(highlight?15:2);s.setLineCapStyle(1);s.setLineJoinStyle(1);s.moveTo(x,y);
                    for(float[] pos:path)s.lineTo(pos[0]*dims[0],(1-pos[1])*dims[1]);s.stroke();
                }
            }
            if(text!=null)Label.tag(p,text,bounds[0],bounds[1],bounds[2],bounds[3],face,flags,(int)size,restore);
            return save(d);
        }
    }
    static List<String> strings(PDPage p,int target,String replacement,PDDocument doc)throws IOException{
        PDFStreamParser parser=new PDFStreamParser(p);parser.parse();List<Object> items=parser.getTokens();
        List<String> labels=new ArrayList<>();PDFont f=null;
        for(int i=1;i<items.size();i++){
            if(!(items.get(i) instanceof Operator))continue;
            String op=((Operator)items.get(i)).getName();
            if(op.equals("Tf")&&i>=2&&items.get(i-2) instanceof COSName)f=p.getResources().getFont((COSName)items.get(i-2));
            if(!op.equals("Tj")||!(items.get(i-1) instanceof COSString)||!(f instanceof PDType1Font)||!f.isStandard14())continue;
            byte[] raw=((COSString)items.get(i-1)).getBytes();
            String label=new String(raw,"ISO-8859-1");
            if(label.trim().isEmpty()||!label.matches("[ -~]+")||!Arrays.equals(raw,f.encode(label)))continue;
            if(labels.size()==target)items.set(i-1,new COSString(f.encode(replacement)));
            labels.add(label);
        }
        if(target>=0){
            if(target>=labels.size())throw new IOException("Text has changed.");
            PDStream stream=new PDStream(doc);
            try(OutputStream out=stream.createOutputStream(COSName.FLATE_DECODE)){new ContentStreamWriter(out).writeTokens(items);}
            p.setContents(stream);
        }
        return labels;
    }
    static byte[] watermark(byte[] data,String input)throws IOException{
        String text=input.trim();
        if(text.isEmpty()||text.length()>80)throw new IOException("Enter 1 to 80 characters.");
        PDType1Font font=PDType1Font.HELVETICA_BOLD;
        float width;
        try{width=font.getStringWidth(text)/1000f;}
        catch(IllegalArgumentException e){throw new IOException("Use Latin letters and numbers for this watermark.",e);}
        try(PDDocument doc=PDDocument.load(data)){
            for(PDPage page:doc.getPages()){
                PDRectangle r=page.getCropBox();
                float size=Math.min(72,r.getWidth()*.78f/width);
                try(PDPageContentStream s=new PDPageContentStream(doc,page,PDPageContentStream.AppendMode.APPEND,true,true)){
                    PDExtendedGraphicsState alpha=new PDExtendedGraphicsState();
                    alpha.setNonStrokingAlphaConstant(.22f);s.setGraphicsStateParameters(alpha);
                    s.setNonStrokingColor(130,45,55);
                    s.transform(Matrix.getRotateInstance(Math.toRadians(32+page.getRotation()),
                        r.getLowerLeftX()+r.getWidth()/2,r.getLowerLeftY()+r.getHeight()/2));
                    line(s,font,size,-width*size/2,-size*.35f,text);
                }
            }
            return save(doc);
        }
    }
    static byte[] photo(byte[] data,Bitmap bmp,boolean letter)throws IOException{
        try(PDDocument doc=data==null?new PDDocument():PDDocument.load(data)){
            appendPhoto(doc,bmp,letter);
            return save(doc);
        }
    }
    static void appendPhoto(PDDocument doc,Bitmap bmp,boolean letter)throws IOException{
            appendPhoto(doc,bmp,letter,.94f);
    }
    static void appendPhoto(PDDocument doc,Bitmap bmp,boolean letter,float quality)throws IOException{
            PDRectangle r=letter?PDRectangle.LETTER:PDRectangle.A4;
            if(bmp.getWidth()>bmp.getHeight())r=new PDRectangle(r.getHeight(),r.getWidth());
            PDPage page=new PDPage(r);doc.addPage(page);
            try(PDPageContentStream s=new PDPageContentStream(doc,page)){
                s.drawImage(JPEGFactory.createFromImage(doc,bmp,quality),0,0,r.getWidth(),r.getHeight());
            }
    }
    static byte[] compress(byte[] data,long limit)throws IOException{
        byte[] best=data;
        if(limit<=0)throw new IOException("Choose a positive size.");
        for(int i=0;i<5&&best.length>limit;i++){
            try(PDDocument d=PDDocument.load(data)){
                Set<COSBase> done=new HashSet<>();
                for(PDPage page:d.getPages()){
                    PDResources resources=page.getResources();if(resources==null)continue;
                    List<COSName> keys=new ArrayList<>();for(COSName k:resources.getXObjectNames())keys.add(k);
                    for(COSName k:keys){
                        if(!resources.isImageXObject(k))continue;
                        PDImageXObject im=(PDImageXObject)resources.getXObject(k);
                        COSStream stream=im.getCOSObject();
                        if(im.isStencil()||stream.containsKey(COSName.MASK)||
                            im.getWidth()*(long)im.getHeight()>12000000||!done.add(stream))continue;
                        // Decode just the color plane. Keep the original soft mask as a
                        // separate PDF resource so transparent pixels stay transparent.
                        Bitmap b=im.getOpaqueImage();if(b==null)continue;
                        float scale=(float)Math.pow(.75,i);
                        Bitmap small=Bitmap.createScaledBitmap(b,Math.max(1,(int)(b.getWidth()*scale)),Math.max(1,(int)(b.getHeight()*scale)),true);
                        try{
                            byte[] jpeg=Conversion.encode(small,"jpg",85-i*13);
                            if(jpeg.length<stream.getLength()){
                                PDImageXObject photo=JPEGFactory.createFromByteArray(d,jpeg);
                                if(stream.containsKey(COSName.SMASK))
                                    photo.getCOSObject().setItem(COSName.SMASK,stream.getItem(COSName.SMASK));
                                resources.put(k,photo);
                            }
                        }finally{if(small!=b)small.recycle();b.recycle();}
                    }
                }
                byte[] out=save(d);if(out.length<best.length)best=out;
            }
        }
        return best;
    }
}