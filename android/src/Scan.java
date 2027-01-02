package com.mh.pdfeditor;
import android.app.AlertDialog;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.view.*;
import android.widget.*;
import android.media.ExifInterface;
import java.io.*;

final class Scan extends View {
    Bitmap photo;float[] corners;int active;Paint pen=new Paint(3);
    RectF rect=new RectF();
    static Bitmap read(Context c,Uri uri)throws IOException{
        BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;
        try(InputStream in=c.getContentResolver().openInputStream(uri)){BitmapFactory.decodeStream(in,null,o);}
        if(o.outWidth<=0||o.outHeight<=0)throw new IOException("Invalid image. Choose a JPEG or PNG.");
        o.inSampleSize=1;while(Math.max(o.outWidth,o.outHeight)/o.inSampleSize>2900)o.inSampleSize*=2;
        o.inJustDecodeBounds=false;
        Bitmap b;
        try(InputStream in=c.getContentResolver().openInputStream(uri)){b=BitmapFactory.decodeStream(in,null,o);}
        if(b==null)throw new IOException("Try a JPEG or PNG photo.");
        try(InputStream in=c.getContentResolver().openInputStream(uri)){
            int orientation=new ExifInterface(in).getAttributeInt(ExifInterface.TAG_ORIENTATION,1);
            int rotation=orientation==6?90:orientation==8?270:orientation==3?180:0;
            if(rotation==0)return b;
            Matrix t=new Matrix();t.postRotate(rotation);return Bitmap.createBitmap(b,0,0,b.getWidth(),b.getHeight(),t,true);
        }
    }
    static int gray(int c){return (Color.red(c)+2*Color.green(c)+Color.blue(c))/4;}
    static float[] detect(Bitmap photo){
        int w=photo.getWidth(),h=photo.getHeight();
        float[] full={0,0,w,0,w,h,0,h};
        if(Math.min(w,h)<12)return full;
        float factor=Math.min(1f,480f/Math.max(w,h));
        int cols=Math.max(1,Math.round(w*factor)),rows=Math.max(1,Math.round(h*factor));
        if(Math.min(cols,rows)<10)return full;
        Bitmap small=Bitmap.createScaledBitmap(photo,cols,rows,true);
        int[] pixels=new int[cols*rows];
        small.getPixels(pixels,0,cols,0,0,cols,rows);
        if(small!=photo)small.recycle();
        int[] rim=new int[2*(rows+cols)];int k=0;
        for(int i=0;i<pixels.length;i++){
            int x=i%cols,y=i/cols;
            pixels[i]=gray(pixels[i]);
            if(x==0||x==cols-1||y==0||y==rows-1)rim[k++]=pixels[i];
        }
        java.util.Arrays.sort(rim,0,k);
        int background=rim[k/2],threshold=Math.max(94,background+Math.max(12,Math.min(28,(255-background)/2)));
        // Fit corners to one contiguous sheet, ignoring isolated glare and other objects.
        int largest=pixels.length/12;
        int[] queue=new int[pixels.length];
        float[] best=full;
        for(int start=0;start<pixels.length;start++){
            if(pixels[start]<threshold)continue;
            int head=0,tail=1;queue[0]=start;pixels[start]=0;
            int[] dist={Integer.MAX_VALUE,Integer.MAX_VALUE,Integer.MAX_VALUE,Integer.MAX_VALUE};
            float[] q=new float[8];
            while(head<tail){
                int pos=queue[head++],x=pos%cols,y=pos/cols;
                for(int corner=0;corner<4;corner++){
                    int d=(corner==0||corner==3?x:cols-x)+(corner<2?y:rows-y);
                    if(d<dist[corner]){
                        dist[corner]=d;
                        q[2*corner]=(x+(corner==1||corner==2?1:0))*(float)w/cols;
                        q[2*corner+1]=(y+(corner>=2?1:0))*(float)h/rows;
                    }
                }
                for(int side=0;side<4;side++){
                    if((side==0&&x==0)||(side==1&&x==cols-1))continue;
                    int next=pos+(side==0?-1:side==1?1:side==2?-cols:cols);
                    if(next>=0&&next<pixels.length&&pixels[next]>=threshold){
                        pixels[next]=0;queue[tail++]=next;
                    }
                }
            }
            if(tail>largest&&valid(q,w,h)){best=q;largest=tail;}
        }
        return best;
    }
    static float[] live(Bitmap b){
        float[] q=detect(b);
        int w=b.getWidth(),h=b.getHeight();
        float area=0;
        for(int i=0;i<8;i+=2){
            int j=(i+2)%8;
            if(q[i]<=1||q[i+1]<=1||q[i]>=w-2||q[i+1]>=h-2)return null;
            area+=q[i]*q[j+1]-q[j]*q[i+1];
        }
        return area>w*h*.30f?q:null;
    }
    static boolean valid(float[] p,int w,int h){
        for(int k=0;k<8;k+=2){
            int b=(k+2)%8,c=(k+4)%8;
            if((p[b]-p[k])*(p[c+1]-p[k+1])-(p[b+1]-p[k+1])*(p[c]-p[k])<w*h*.025)return false;
        }
        return true;
    }
    Scan(Context c,Bitmap b){super(c);photo=b;corners=detect(b);}
    protected void onDraw(Canvas c){
        int w=photo.getWidth(),h=photo.getHeight();float ratio=Math.min((getWidth()-40f)/w,(getHeight()-40f)/h);
        rect.set(0,0,w*ratio,h*ratio);rect.offset((getWidth()-rect.width())/2,(getHeight()-rect.height())/2);
        c.drawBitmap(photo,null,rect,null);pen.setColor(Main.RED);pen.setStrokeWidth(5);
        for(int i=0;i<8;i+=2){
            int j=(i+2)%8;float x=rect.left+corners[i]*ratio,y=rect.top+corners[i+1]*ratio;
            c.drawLine(x,y,rect.left+corners[j]*ratio,rect.top+corners[j+1]*ratio,pen);c.drawCircle(x,y,16,pen);
        }
    }
    public boolean onTouchEvent(MotionEvent e){
        getParent().requestDisallowInterceptTouchEvent(true);
        float x=Math.max(0,Math.min(1,(e.getX()-rect.left)/rect.width()))*photo.getWidth();
        float y=Math.max(0,Math.min(1,(e.getY()-rect.top)/rect.height()))*photo.getHeight();
        if(e.getAction()==0){
            double best=Double.MAX_VALUE;
            for(int i=0;i<8;i+=2){double d=Math.hypot(x-corners[i],y-corners[i+1]);if(d<best){active=i;best=d;}}
        }
        float[] q=corners.clone();q[active]=x;q[active+1]=y;
        if(valid(q,photo.getWidth(),photo.getHeight())){corners=q;invalidate();}return true;
    }
    static Bitmap correct(Bitmap photo,float[] p,int mode,boolean letter)throws IOException{
        int w=letter?1700:1654,h=letter?2200:2339;
        if(Math.hypot(p[2]-p[0],p[3]-p[1])>Math.hypot(p[6]-p[0],p[7]-p[1])){int t=w;w=h;h=t;}
        return correct(photo,p,mode,letter,w,h);
    }
    static Bitmap correct(Bitmap photo,float[] p,int mode,boolean letter,int w,int h)throws IOException{
        Matrix matrix=new Matrix();
        if(!matrix.setPolyToPoly(p,0,new float[]{0,0,w,0,w,h,0,h},0,4))throw new IOException("Adjust the four corners.");
        Bitmap b=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        b.eraseColor(Color.WHITE);new Canvas(b).drawBitmap(photo,matrix,new Paint(3));
        if(mode==2)return b;
        int[] pixels=new int[w*h],sum=new int[(w+1)*(h+1)];b.getPixels(pixels,0,w,0,0,w,h);
        for(int y=0;y<h;y++){
            int row=0;
            for(int x=0;x<w;x++){
                row+=gray(pixels[y*w+x]);sum[(y+1)*(w+1)+x+1]=sum[y*(w+1)+x+1]+row;
            }
        }
        for(int y=0,k=0;y<h;y++)for(int x=0;x<w;x++,k++){
            int l=Math.max(0,x-34),r=Math.min(w,x+35),t=Math.max(0,y-34),d=Math.min(h,y+35);
            int mean=(sum[d*(w+1)+r]-sum[d*(w+1)+l]-sum[t*(w+1)+r]+sum[t*(w+1)+l])/((r-l)*(d-t));
            int c=pixels[k];float f=265f/Math.max(140,mean);
            if(mode==3){pixels[k]=Color.rgb(45+Color.red(c)*210/255,45+Color.green(c)*210/255,45+Color.blue(c)*210/255);continue;}
            if(mode==4){int g=gray(c);pixels[k]=Color.rgb(g,g,g);continue;}
            if(mode==5)f=245f/Math.max(105,mean);
            pixels[k]=mode==0?(gray(c)<Math.max(60,mean*.87)?Color.BLACK:Color.WHITE):
                Color.rgb(Math.min(255,(int)(Color.red(c)*f)),Math.min(255,(int)(Color.green(c)*f)),Math.min(255,(int)(Color.blue(c)*f)));
        }
        b.setPixels(pixels,0,w,0,0,w,h);return b;
    }
    static void review(Main m,Bitmap b){
        Scan v=new Scan(m,b);LinearLayout box=m.col();box.addView(v,-1,m.dp(320));
        Spinner mode=new Spinner(m);mode.setAdapter(new ArrayAdapter<String>(m,android.R.layout.simple_spinner_dropdown_item,new String[]{"Black and white","Clean color","Original"}));
        box.addView(mode);CheckBox letter=new CheckBox(m);letter.setText("Letter paper (default A4)");letter.setChecked(m.letter);box.addView(letter);
        new AlertDialog.Builder(m).setTitle("Drag corners to fit paper").setView(box).setNegativeButton("Cancel",null)
        .setPositiveButton("Keep page",(d,i)->{
            int which=mode.getSelectedItemPosition();m.letter=letter.isChecked();
            m.work("Straightening page…",()->correct(b,v.corners,which,m.letter),img->{b.recycle();m.scan(img,m.letter);});
        }).show();
    }
}