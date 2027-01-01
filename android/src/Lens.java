package com.mh.pdfeditor;

import android.graphics.*;
import android.hardware.Camera;
import android.os.SystemClock;
import android.view.*;
import android.widget.*;
import java.util.*;

final class Steady {
    float[] last;
    long since,missing=-1;
    boolean locked;
    boolean ready(float[] q,long now){
        if(q==null){
            last=null;
            if(missing<0)missing=now;
            if(now-missing>=650)locked=false;
            return false;
        }
        missing=-1;
        if(locked)return false;
        float delta=0;
        if(last!=null)for(int i=0;i<8;i++)delta=Math.max(delta,Math.abs(q[i]-last[i]));
        if(last==null||delta>5){last=q.clone();since=now;return false;}
        if(now-since<1250)return false;
        locked=true;return true;
    }
}

@SuppressWarnings("deprecation")
final class Lens extends TextureView implements TextureView.SurfaceTextureListener {
    final Studio studio;
    final Main m;
    final TextView hint;
    final Steady gate=new Steady();
    Camera camera;
    int angle;
    boolean grid,automatic=true,taking;
    long started;
    final Guide guide;
    Lens(Studio s,TextView label){
        super(s.m);m=s.m;studio=s;hint=label;guide=new Guide();setSurfaceTextureListener(this);
    }
    final class Guide extends View {
        float[] pts;
        final Paint p=new Paint(3);
        Guide(){super(Lens.this.m);}
        protected void onDraw(Canvas c){
            int w=getWidth(),h=getHeight();
            p.setStrokeWidth(m.dp(1));p.setColor(0x80ffffff);
            if(grid)for(int i=1;i<3;i++){
                c.drawLine(i*w/3f,0,i*w/3f,h,p);c.drawLine(0,i*h/3f,w,i*h/3f,p);
            }
            if(pts==null)return;
            Path path=new Path();
            for(int i=0;i<8;i+=2){
                float x=pts[i]*w/192f,y=pts[i+1]*h/256f;
                if(i==0)path.moveTo(x,y);else path.lineTo(x,y);
            }
            path.close();p.setStyle(Paint.Style.FILL);p.setColor(0x3321dca0);c.drawPath(path,p);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(m.dp(2));p.setColor(0xff32dfa4);c.drawPath(path,p);
        }
    }
    Camera.Size size(List<Camera.Size> choices,int max){
        Camera.Size best=null;double score=Double.MAX_VALUE;
        for(Camera.Size s:choices){
            double cost=Math.abs(s.width/(double)s.height-4./3)*5000+Math.abs(s.width-max)+(s.width>max?2000:0);
            if(cost<score){best=s;score=cost;}
        }
        return best;
    }
    void start(){
        if(camera!=null||!isAvailable()
            ||m.checkSelfPermission(android.Manifest.permission.CAMERA)!=0)return;
        try{
            Camera.CameraInfo info=new Camera.CameraInfo();int id=0;
            for(;id<Camera.getNumberOfCameras();id++){
                Camera.getCameraInfo(id,info);if(info.facing==Camera.CameraInfo.CAMERA_FACING_BACK)break;
            }
            camera=Camera.open(id);
            Camera.Parameters p=camera.getParameters();
            Camera.Size a=size(p.getSupportedPreviewSizes(),1280),b=size(p.getSupportedPictureSizes(),3200);
            p.setPreviewSize(a.width,a.height);p.setPictureSize(b.width,b.height);
            angle=(info.orientation-90*m.getWindowManager().getDefaultDisplay().getRotation()+360)%360;
            camera.setDisplayOrientation(angle);
            if(p.getSupportedFocusModes().contains("continuous-picture"))p.setFocusMode("continuous-picture");
            camera.setParameters(p);camera.setPreviewTexture(getSurfaceTexture());camera.startPreview();
            started=SystemClock.uptimeMillis();postDelayed(tick,400);
        }catch(Exception e){stop();hint.setText("Camera unavailable · Import a photo");android.util.Log.w("MHPDF","Camera unavailable",e);}
    }
    final Runnable tick=new Runnable(){
        public void run(){
            if(camera==null||taking)return;
            Bitmap frame=getBitmap(192,256);
            if(frame!=null){
                float[] q=Scan.live(frame);frame.recycle();guide.pts=q;guide.invalidate();
                long now=SystemClock.uptimeMillis();
                boolean fire=automatic&&gate.ready(q,now);
                hint.setText(!automatic?"Tap shutter to scan":fire?"Capturing…":gate.locked?"Move away before next page":
                    q!=null?"Hold still…":now-started>8000?"No edges · Tap shutter to scan":"Finding page…");
                if(fire){shoot();return;}
            }
            postDelayed(this,220);
        }
    };
    void flash(){
        if(camera==null)return;
        try{
            Camera.Parameters p=camera.getParameters();
            if(p.getSupportedFlashModes()==null||!p.getSupportedFlashModes().contains("torch")){m.info("No torch available");return;}
            p.setFlashMode("torch".equals(p.getFlashMode())?"off":"torch");camera.setParameters(p);
        }catch(RuntimeException e){m.info("Flash unavailable");android.util.Log.w("MHPDF","Torch unavailable",e);}
    }
    void shoot(){
        if(taking||m.busy)return;
        if(camera==null){studio.permission();return;}
        taking=true;hint.setText("Capturing…");
        try{
            camera.takePicture(null,null,(jpeg,source)->{
                if(camera!=source)return;
                int rotation=angle;stop();
                studio.process(()->{
                    BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;
                    BitmapFactory.decodeByteArray(jpeg,0,jpeg.length,o);
                    o.inSampleSize=1;while(Math.max(o.outWidth,o.outHeight)/o.inSampleSize>3200)o.inSampleSize*=2;
                    o.inJustDecodeBounds=false;
                    Bitmap b=BitmapFactory.decodeByteArray(jpeg,0,jpeg.length,o);
                    if(b==null)throw new java.io.IOException("Retake this photo.");
                    Matrix t=new Matrix();t.postRotate(rotation);
                    Bitmap rotated=Bitmap.createBitmap(b,0,0,b.getWidth(),b.getHeight(),t,true);
                    if(b!=rotated)b.recycle();return rotated;
                },true);
            });
        }catch(RuntimeException e){stop();hint.setText("Try again or import");m.failed(e);}
    }
    void stop(){
        removeCallbacks(tick);taking=false;
        if(camera!=null){camera.release();camera=null;}
    }
    public void onSurfaceTextureAvailable(SurfaceTexture t,int w,int h){start();}
    public boolean onSurfaceTextureDestroyed(SurfaceTexture t){stop();return true;}
    public void onSurfaceTextureUpdated(SurfaceTexture t){}
    public void onSurfaceTextureSizeChanged(SurfaceTexture t,int w,int h){stop();start();}
}
