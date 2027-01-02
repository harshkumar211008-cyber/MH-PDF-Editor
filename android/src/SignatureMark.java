package com.mh.pdfeditor;

import android.graphics.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDStream;
import com.tom_roush.pdfbox.pdmodel.graphics.image.*;
import com.tom_roush.pdfbox.contentstream.operator.Operator;
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser;
import com.tom_roush.pdfbox.pdfwriter.ContentStreamWriter;

// Coordinates are fractions of the displayed (rotated and cropped) page.
final class SignatureMark {
    static final COSName KEY=COSName.getPDFName("MHSignaturePlacement");
    final RectF bounds=new RectF();
    final Bitmap ink;
    int slot=-1;
    Bitmap preview;
    float offsetX,offsetY;
    boolean resize;
    final Paint paint=new Paint(3);

    SignatureMark(Bitmap image){ink=image;}
    static Bitmap clean(Bitmap photo)throws IOException{
        int w=photo.getWidth(),h=photo.getHeight();
        int[] row=new int[w];
        Rect area=new Rect();
        Bitmap clear=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        int count=0;
        for(int y=0;y<h;y++){
            photo.getPixels(row,0,w,0,y,w,1);
            for(int x=0;x<w;x++){
                int p=row[x],dark=255-Math.min(Color.red(p),Math.min(Color.green(p),Color.blue(p)));
                int a=Color.alpha(p)*Math.min(100,Math.max(0,dark-36))/100;
                row[x]=a<15?0:(p&0xffffff)|(a<<24);
                if(a>48){area.union(x,y,x+1,y+1);count++;}
            }
            clear.setPixels(row,0,w,0,y,w,1);
        }
        if(area.width()<4||area.height()<2||count<12){
            clear.recycle();throw new IOException("No clear ink found. Use a dark signature on white paper.");
        }
        area.inset(-4,-4);area.intersect(0,0,w,h);
        Bitmap result=Bitmap.createBitmap(clear,area.left,area.top,area.width(),area.height());
        if(result!=clear)clear.recycle();
        return result;
    }
    void place(RectF page,float x,float y,float width){
        float ratio=ink.getHeight()*page.width()/(ink.getWidth()*page.height());
        float max=Math.min(1f,1f/ratio);
        width=Math.min(max,Math.max(.06f,width));
        float height=width*ratio;
        float left=Math.max(0,Math.min(x-width/2,1-width));
        float top=Math.max(0,Math.min(y-height/2,1-height));
        bounds.set(left,top,left+width,top+height);
    }
    RectF display(RectF r){
        return new RectF(r.left+bounds.left*r.width(),r.top+bounds.top*r.height(),
                         r.left+bounds.right*r.width(),r.top+bounds.bottom*r.height());
    }
    void draw(Canvas c,Main m,RectF page){
        RectF b=display(page);
        paint.setStyle(Paint.Style.FILL);paint.setColor(Color.WHITE);
        c.drawBitmap(ink,null,b,paint);
        paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(m.dp(1.5f));paint.setColor(Design.BLUE);
        c.drawRoundRect(b,m.dp(4),m.dp(4),paint);
        paint.setStyle(Paint.Style.FILL);
        c.drawCircle(b.right,b.bottom,m.dp(8),paint);
        paint.setColor(Color.WHITE);c.drawCircle(b.right,b.bottom,m.dp(4),paint);
    }
    void touch(Main m,int action,float x,float y){
        RectF page=m.paper.rect,b=display(page);
        float u=(x-page.left)/page.width(),v=(y-page.top)/page.height();
        if(action==MotionEvent.ACTION_DOWN){
            resize=Math.hypot(x-b.right,y-b.bottom)<Math.min(m.dp(22),b.width()*.38f);
            offsetX=resize?u-bounds.right:b.contains(x,y)?u-bounds.centerX():0;
            offsetY=b.contains(x,y)?v-bounds.centerY():0;
        }
        if(resize){
            float ratio=bounds.height()/bounds.width();
            float limit=Math.min(1-bounds.left,(1-bounds.top)/ratio);
            float width=Math.min(limit,Math.max(.06f,u-offsetX-bounds.left));
            bounds.right=bounds.left+width;
            bounds.bottom=bounds.top+width*ratio;
        }else place(page,u-offsetX,v-offsetY,bounds.width());
        m.paper.invalidate();
    }
    void show(Main m){
        m.mark=this;
        if(preview!=null){m.unedited=m.paper.bitmap;m.paper.bitmap=preview;}
        m.status.setText("Drag to move   ·   Pull the blue corner to resize");
        m.options.removeAllViews();
        for(String name:new String[]{"Cancel","−","+","Apply"}){
            Button b=m.button(name,name.equals("Apply"),()->{
                if(name.equals("Cancel"))m.discard();
                else if(name.equals("Apply"))m.finishTyping(null);
                else{
                    place(m.paper.rect,bounds.centerX(),bounds.centerY(),bounds.width()*(name.equals("+")?1.15f:1/1.15f));
                    m.paper.invalidate();
                }
            });
            if(name.length()==1)b.setContentDescription(name.equals("+")?"Larger signature":"Smaller signature");
            m.fill(m.options,b);
        }
        m.paper.invalidate();m.design.state();
    }
    static void tag(PDStream stream,PDPage p,RectF b){
        COSArray values=new COSArray();
        values.setFloatArray(new float[]{b.left,b.top,b.right,b.bottom,p.getRotation()});
        stream.getCOSObject().setItem(KEY,values);
    }
    static SignatureMark hit(PDDocument doc,int index,float x,float y)throws IOException{
        PDPage p=doc.getPage(index);
        Iterator<PDStream> it=p.getContentStreams();int n=-1;
        SignatureMark result=null;
        while(it.hasNext()){
            PDStream stream=it.next();n++;
            COSBase raw=stream.getCOSObject().getDictionaryObject(KEY);
            if(!(raw instanceof COSArray)||((COSArray)raw).size()!=5)continue;
            float[] f=((COSArray)raw).toFloatArray();
            RectF b=new RectF(f[0],f[1],f[2],f[3]);
            if(f[4]!=p.getRotation()||b.left<0||b.top<0||b.right>1.001f||b.bottom>1.001f||!b.contains(x,y))continue;
            List<Object> tokens=parse(stream);int i=drawIndex(tokens);
            if(i<0)continue;
            Object obj=p.getResources().getXObject((COSName)tokens.get(i-1));
            if(!(obj instanceof PDImageXObject))continue;
            PDImageXObject image=(PDImageXObject)obj;
            if(image.getWidth()>4096||image.getHeight()>4096)throw new IOException("Signature is too large.");
            result=new SignatureMark(image.getImage());result.slot=n;result.bounds.set(b);
        }
        return result;
    }
    static List<Object> parse(PDStream s)throws IOException{
        PDFStreamParser parser=new PDFStreamParser(s);parser.parse();return parser.getTokens();
    }
    static int drawIndex(List<Object> t){
        for(int i=8;i<t.size();i++){
            if(t.get(i) instanceof Operator&&"Do".equals(((Operator)t.get(i)).getName())&&
               t.get(i-1) instanceof COSName&&t.get(i-2) instanceof Operator&&"cm".equals(((Operator)t.get(i-2)).getName()))return i;
        }
        return -1;
    }
    byte[] write(PDDocument doc,int index,boolean hide)throws IOException{
        PDPage p=doc.getPage(index);
        float w=p.getCropBox().getWidth(),h=p.getCropBox().getHeight();
        if(p.getRotation()%180!=0){float tmp=w;w=h;h=tmp;}
        float[] matrix={bounds.width()*w,0,0,bounds.height()*h,bounds.left*w,(1-bounds.bottom)*h};
        if(slot<0){
            try(PDPageContentStream s=new PDPageContentStream(doc,p,PDPageContentStream.AppendMode.APPEND,true,true)){
                Pdf.orient(s,p);
                s.drawImage(LosslessFactory.createFromImage(doc,ink),matrix[4],matrix[5],matrix[0],matrix[3]);
            }
            Iterator<PDStream> it=p.getContentStreams();
            PDStream last=it.next();while(it.hasNext())last=it.next();
            tag(last,p,bounds);
        }else{
            List<PDStream> streams=new ArrayList<>();
            p.getContentStreams().forEachRemaining(streams::add);
            List<Object> tokens=parse(streams.get(slot));int i=drawIndex(tokens);
            if(i<0)throw new IOException("Signature changed. Select it again.");
            if(hide)tokens.subList(i-1,i+1).clear();
            else for(int k=0;k<6;k++)tokens.set(i-8+k,new COSFloat(matrix[k]));
            PDStream replacement=new PDStream(doc);
            try(OutputStream out=replacement.createOutputStream(COSName.FLATE_DECODE)){
                new ContentStreamWriter(out).writeTokens(tokens);
            }
            if(!hide)tag(replacement,p,bounds);
            streams.set(slot,replacement);p.setContents(streams);
        }
        return Pdf.save(doc);
    }
}
