package com.mh.pdfeditor;

import android.animation.*;
import android.content.Context;
import android.graphics.*;
import android.view.View;

// One reveal from the document symbol to the name, then a short pen stroke.
final class Brand extends View {
    final Bitmap wordmark;
    final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    float progress=1;
    boolean lightText;
    final boolean animate;
    ValueAnimator animation;
    Brand(Context ctx,boolean intro){
        super(ctx);setContentDescription("MH PDF Editor");
        wordmark=BitmapFactory.decodeResource(getResources(),R.drawable.logo);
        animate=intro&&ValueAnimator.areAnimatorsEnabled();
        if(animate)progress=0;
    }
    protected void onAttachedToWindow(){
        super.onAttachedToWindow();
        if(!animate||progress>=1)return;
        animation=ValueAnimator.ofFloat(0,1);animation.setDuration(780);
        animation.setInterpolator(new android.view.animation.LinearInterpolator());
        animation.addUpdateListener(a->{progress=(float)a.getAnimatedValue();invalidate();});
        animation.start();
    }
    protected void onDetachedFromWindow(){
        if(animation!=null)animation.cancel();super.onDetachedFromWindow();
    }
    static float ease(float f){
        f=Math.max(0,Math.min(1,f));return f*f*(3-2*f);
    }
    protected void onDraw(Canvas c){
        float w=getWidth(),h=w*wordmark.getHeight()/wordmark.getWidth();
        float enter=ease(progress*3.6f),slide=ease((progress-.14f)/.5f),stroke=ease((progress-.47f)/.53f);
        float size=h*(.78f+.22f*enter),left=(w-h)*.5f*(1-slide),top=(getHeight()-h)*.36f;
        paint.setAlpha((int)(255*enter));
        c.save();c.rotate(-12*(1-enter),left+h/2,top+h/2);
        c.drawBitmap(wordmark,new Rect(0,0,wordmark.getHeight(),wordmark.getHeight()),
          new RectF(left,top+h-size,left+size,top+h),paint);
        c.restore();
        c.save();c.clipRect(h,top,h+(w-h)*slide,top+h);
        if(lightText)paint.setColorFilter(new PorterDuffColorFilter(Color.WHITE,PorterDuff.Mode.SRC_IN));
        c.drawBitmap(wordmark,null,new RectF(0,top,w,top+h),paint);c.restore();
        paint.setColorFilter(null);
        if(stroke>0&&stroke<1){
            Path path=new Path();path.moveTo(.30f*w,top+h*.87f);
            path.quadTo(.6f*w,top+h*.74f,.97f*w,top+h*.8f);
            PathMeasure measure=new PathMeasure(path,false);
            Path ink=new Path();measure.getSegment(0,stroke*measure.getLength(),ink,true);
            paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(h*.044f);paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setColor(Main.RED);paint.setAlpha((int)(255*ease((1-stroke)*3)));c.drawPath(ink,paint);
            paint.setStyle(Paint.Style.FILL);
        }
    }
}