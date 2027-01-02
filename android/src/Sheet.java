package com.mh.pdfeditor;

import android.graphics.*;
import java.io.*;
import java.util.List;
import com.tom_roush.pdfbox.pdmodel.PDDocument;

final class Sheet {
    final File file;
    float[] corners;
    int filter=1, turns;
    Sheet(Main m,Bitmap image,float[] points)throws IOException{
        corners=points.clone();
        file=File.createTempFile("mh-scan-", ".jpg",m.getCacheDir());
        try(FileOutputStream out=new FileOutputStream(file)){
            if(!image.compress(Bitmap.CompressFormat.JPEG,97,out))throw new IOException("Cannot store photo");
        }catch(IOException e){dispose();throw e;}
    }
    Sheet[] split(Main m)throws IOException{
        float[] q=corners;
        float x=(q[0]+q[2])/2,y=(q[1]+q[3])/2,u=(q[4]+q[6])/2,v=(q[5]+q[7])/2;
        Bitmap b=load();
        try{
            Sheet left=new Sheet(m,b,new float[]{q[0],q[1],x,y,u,v,q[6],q[7]});
            try{
                Sheet right=new Sheet(m,b,new float[]{x,y,q[2],q[3],q[4],q[5],u,v});
                left.filter=right.filter=filter;
                return new Sheet[]{left,right};
            }catch(IOException e){left.dispose();throw e;}
        }finally{b.recycle();}
    }
    Bitmap[] samples()throws IOException{
        BitmapFactory.Options opts=new BitmapFactory.Options();opts.inSampleSize=4;
        Bitmap b=BitmapFactory.decodeFile(file.getPath(),opts);
        if(b==null)throw new IOException("Preview unavailable");
        float[] p=corners.clone();
        for(int i=0;i<p.length;i++)p[i]/=4;
        Bitmap[] images=new Bitmap[6];
        try{
            for(int i=0;i<images.length;i++)images[i]=Scan.correct(b,p,i,false,96,78);
            return images;
        }finally{b.recycle();}
    }
    void dispose(){
        if(file.exists()&&!file.delete())android.util.Log.w("MHPDF","Could not clear scan cache");
    }
    Bitmap load()throws IOException{
        Bitmap b=BitmapFactory.decodeFile(file.getPath());
        if(b==null)throw new IOException("Scan unavailable. Retake this page.");
        return b;
    }
    Bitmap render(int width,boolean letter,boolean natural)throws IOException{
        Bitmap b=load();
        float[] p=corners;
        double ratio=Math.hypot(p[2]-p[0],p[3]-p[1])/Math.max(1,Math.hypot(p[6]-p[0],p[7]-p[1]));
        double paper=letter?2200./1700:2339./1654;
        if(!natural)ratio=ratio>1?paper:1/paper;
        int h=(int)Math.round(width/Math.max(.33,Math.min(3,ratio)));
        if(h>width*paper){h=(int)Math.round(width*paper);width=(int)Math.round(h*ratio);}
        Bitmap page;
        try{page=Scan.correct(b,p,filter,letter,width,h);}finally{b.recycle();}
        if(turns%4==0)return page;
        Matrix t=new Matrix();t.postRotate(-90*turns);
        Bitmap rotated=Bitmap.createBitmap(page,0,0,page.getWidth(),page.getHeight(),t,true);
        page.recycle();return rotated;
    }
    // 1 single card, 2 ID front/back, 3 open passport, 4 collage.
    static Bitmap layout(List<Sheet> pages,int mode,int w)throws IOException{
        int h=Math.round(w*297f/210);
        Bitmap out=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(out);c.drawColor(Color.WHITE);
        Paint paint=new Paint(3);
        for(int i=0;i<pages.size();i++){
            Bitmap b=pages.get(i).render(w,false,true);
            float cx=w*.5f,cy=h*.5f,bw=w*85.6f/210,bh=w*54f/210;
            if(mode==2)cy=h*(i==0?.34f:.66f);
            if(mode==3){bw=w*125f/210;bh=w*176f/210;}
            if(mode==4){cx=w*(i%2==0?.26f:.74f);cy=h*(i<2?.26f:.74f);bw=w*.45f;bh=h*.45f;}
            float scale=Math.min(bw/b.getWidth(),bh/b.getHeight());
            float x=b.getWidth()*scale/2,y=b.getHeight()*scale/2;
            c.drawBitmap(b,null,new RectF(cx-x,cy-y,cx+x,cy+y),paint);b.recycle();
        }
        return out;
    }
    static byte[] export(byte[] base,List<Sheet> pages,int mode,boolean letter)throws IOException{
        return export(base,pages,mode,letter,2,false,n->{});
    }
    static Bitmap paper(Sheet s,int width,boolean letter,boolean fit)throws IOException{
        if(!fit)return s.render(width,letter,false);
        Bitmap b=s.render(width,letter,true);
        int height=Math.round(width*(letter?11f/8.5f:297f/210));
        if(b.getWidth()>b.getHeight()){int swap=height;height=width;width=swap;}
        Bitmap result=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        Canvas canvas=new Canvas(result);canvas.drawColor(Color.WHITE);
        float margin=Math.min(width,height)*(letter?5f/215.9f:5f/210);
        RectF area=new RectF(margin,margin,width-margin,height-margin);
        Matrix matrix=new Matrix();matrix.setRectToRect(new RectF(0,0,b.getWidth(),b.getHeight()),area,Matrix.ScaleToFit.CENTER);
        canvas.drawBitmap(b,matrix,new Paint(3));b.recycle();return result;
    }
    static byte[] export(byte[] base,List<Sheet> pages,int mode,boolean letter,int quality,boolean fit,
                         java.util.function.IntConsumer progress)throws IOException{
        if(quality<0||quality>2)throw new IOException("Choose an export quality.");
        int width=Math.round((letter?1700:1654)*new float[]{.5f,.75f,1f}[quality]);
        float jpeg=new float[]{.72f,.84f,.94f}[quality];
        if(pages.isEmpty()||(mode==2&&pages.size()!=2))throw new IOException("Complete both sides of the ID.");
        try(PDDocument doc=base==null?new PDDocument():PDDocument.load(base)){
            for(int i=0;i<pages.size();i++){
                progress.accept(i+1);
                Bitmap b=mode==0?paper(pages.get(i),width,letter,fit):layout(pages,mode,width);
                try{Pdf.appendPhoto(doc,b,mode==0&&letter,jpeg);}finally{b.recycle();}
                if(mode!=0)break;
            }
            return Pdf.save(doc);
        }
    }
}
