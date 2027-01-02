package com.mh.pdfeditor;
import android.app.*;
import android.os.*;
import android.content.*;
import android.graphics.*;
import java.util.*;
import org.json.*;
import com.tom_roush.pdfbox.pdmodel.*;

public final class Checks extends Instrumentation {
    boolean virtualCamera;
    public void onCreate(Bundle bundle){
        super.onCreate(bundle);
        virtualCamera=bundle!=null&&"yes".equals(bundle.getString("emulatorScan"))&&(Build.FINGERPRINT.contains("generic")||Build.MODEL.contains("sdk"));
        start();
    }
    void captureUI(Main m,String name)throws Exception{
        waitForIdleSync();Thread.sleep(600);
        Bitmap b=getUiAutomation().takeScreenshot();
        try(java.io.FileOutputStream out=new java.io.FileOutputStream(new java.io.File(m.getFilesDir(),name+".png"))){
            require(b.compress(Bitmap.CompressFormat.PNG,100,out),"Preview capture");b.recycle();
        }
    }
    void virtualScan(Main m)throws Exception{
        runOnMainSync(()->{m.launch(0);m.studio.auto=false;m.studio.lens.automatic=false;});
        for(int i=0;i<60&&m.studio.lens.camera==null;i++){Thread.sleep(150);waitForIdleSync();}
        require(m.studio.lens.camera!=null,"Virtual camera failed to start");
        captureUI(m,"android-camera");
        runOnMainSync(()->m.studio.lens.shoot());
        for(int i=0;i<100&&m.studio.pages.isEmpty();i++){Thread.sleep(150);waitForIdleSync();}
        require(m.studio.pages.size()==1,"Virtual camera failed to capture");
        runOnMainSync(()->m.studio.back());idle(m);
        require(find(m.studio.box,"Retake")!=null,"Review captured photo");
        runOnMainSync(()->m.studio.dialog.dismiss());idle(m);
    }
    static void require(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    android.view.View find(android.view.View root,String name){
        if(root instanceof android.widget.Button&&name.contentEquals(((android.widget.Button)root).getText()))return root;
        if(root instanceof android.view.ViewGroup){
            android.view.ViewGroup views=(android.view.ViewGroup)root;
            for(int i=0;i<views.getChildCount();i++){
                android.view.View result=find(views.getChildAt(i),name);
                if(result!=null)return result;
            }
        }
        return null;
    }
    void idle(Main activity)throws Exception{
        for(int i=0;i<200;i++){
            waitForIdleSync();
            // A capture completion clears busy and queues its preview in the same UI callback.
            // Sample only between callbacks, never halfway through that transition.
            boolean[] ready={false};
            runOnMainSync(()->ready[0]=!activity.busy);
            if(ready[0]){waitForIdleSync();return;}
            Thread.sleep(100);
        }
        throw new AssertionError("operation timed out");
    }
    void touch(Main m,int action,float... xy){
        int n=xy.length/2;
        android.view.MotionEvent.PointerProperties[] props=new android.view.MotionEvent.PointerProperties[n];
        android.view.MotionEvent.PointerCoords[] points=new android.view.MotionEvent.PointerCoords[n];
        for(int i=0;i<n;i++){
            props[i]=new android.view.MotionEvent.PointerProperties();props[i].id=i;
            props[i].toolType=android.view.MotionEvent.TOOL_TYPE_FINGER;
            points[i]=new android.view.MotionEvent.PointerCoords();
            points[i].x=xy[i*2];points[i].y=xy[i*2+1];points[i].pressure=1;points[i].size=1;
        }
        android.view.MotionEvent e=android.view.MotionEvent.obtain(0,android.os.SystemClock.uptimeMillis(),action,n,props,points,0,0,1,1,0,0,android.view.InputDevice.SOURCE_TOUCHSCREEN,0);
        try{m.paper.dispatchTouchEvent(e);}finally{e.recycle();}
    }
    void panChecks(Main m)throws Exception{
        runOnMainSync(()->{
            m.select("Add text");m.paper.zoom=3;m.paper.invalidate();
        });
        waitForIdleSync();Thread.sleep(200);
        runOnMainSync(()->{
            float x=m.paper.getWidth()/2f,y=m.paper.getHeight()/2f;
            touch(m,0,x,y);touch(m,2,x+90,y-60);touch(m,1,x+90,y-60);
            require(m.entry==null&&m.paper.dx==90&&m.paper.dy==-60,"One finger drag must pan without placing text");
            m.select("Draw");
            touch(m,0,x-150,y);touch(m,261,x-150,y,x+150,y);
            touch(m,2,x-210,y+40,x+90,y+40);
            touch(m,262,x-210,y+40,x+90,y+40);touch(m,1,x-210,y+40);
            require(m.paper.dx==30&&m.paper.dy==-20&&m.paper.zoom==3,"Two fingers must translate at constant zoom");
            require(m.past.isEmpty()&&m.paper.path.isEmpty(),"Pan added ink");
            touch(m,0,x-150,y);touch(m,261,x-150,y,x+150,y);
            touch(m,2,x-190,y,x+190,y);touch(m,2,x-240,y,x+240,y);
            touch(m,2,x-290,y,x+290,y);touch(m,262,x-290,y,x+290,y);touch(m,1,x-290,y);
            require(m.paper.zoom>3&&m.paper.zoom<=5,"Pinch must still zoom");
            m.select("View");m.paper.fit();
        });
        idle(m);
    }
    void directEdit(Main m)throws Exception{
        runOnMainSync(()->find(m.root,"Edit text").performClick());idle(m);
        require(m.tool.equals("Edit text")&&m.entry==null,"Edit mode must wait for page tap");
        for(int pass=0;pass<2;pass++){
            Thread.sleep(350);
            runOnMainSync(()->{
                RectF r=m.paper.rect;
                float x=r.left+r.width()*60/595,y=r.top+r.height()*151/842;
                touch(m,0,x,y);touch(m,1,x,y);
            });idle(m);
            require(m.entry!=null&&m.entry.getText().toString().equals(pass==0?"Revised heading":"Inline heading"),"Hit correct text run");
            if(pass==0){
                runOnMainSync(()->m.entry.setText("Inline heading"));
                if(virtualCamera)captureUI(m,"android-edit");
                runOnMainSync(()->find(m.root,"Done").performClick());idle(m);
            }else{
                runOnMainSync(()->{m.entry.setText("Discard this");find(m.root,"Cancel").performClick();});idle(m);
            }
            require(m.tool.equals("Edit text")&&m.entry==null,"Keep Edit text active");
        }
        try(PDDocument d=PDDocument.load(m.data)){
            List<String> labels=Pdf.strings(d.getPage(0),-1,null,d);
            require(labels.get(1).equals("Inline heading")&&labels.get(0).equals("MH PDF Editor"),"Edit only the tapped run");
        }
        runOnMainSync(()->m.travel(m.past,m.future));idle(m);
    }
    void tapLabel(Main m)throws Exception{
        runOnMainSync(()->{
            RectF r=m.paper.rect;
            for(int act:new int[]{0,1}){
                android.view.MotionEvent e=android.view.MotionEvent.obtain(0,10,act,r.left+r.width()*.36f,r.top+r.height()*.56f,0);
                m.paper.dispatchTouchEvent(e);e.recycle();
            }
        });idle(m);
    }
    void inlineTyping(Main m)throws Exception{
        runOnMainSync(()->{
            m.select("Add text");
            m.paper.zoom=1.5f;m.paper.invalidate();
        });
        waitForIdleSync();Thread.sleep(300);
        runOnMainSync(()->{
            RectF page=m.paper.rect;
            float x=page.left+page.width()*.35f,y=page.top+page.height()*.55f;
            for(int action:new int[]{0,1}){
                android.view.MotionEvent event=android.view.MotionEvent.obtain(0,10,action,x,y,0);
                m.paper.dispatchTouchEvent(event);event.recycle();
            }
            require(m.entry!=null&&m.entry.hasFocus(),"Tap must focus inline caret");
            require(m.entry.getBackground()==null&&m.entry.getHint()==null,"No white box or placeholder");
            m.entry.setText("Direct sample");
        });
        waitForIdleSync();Thread.sleep(700);
        runOnMainSync(()->{
            RectF page=m.paper.rect;
            require(Math.abs(m.entry.getX()-(page.left+page.width()*.35f))<2,"Text detached horizontally");
            require(Math.abs(m.entry.getY()+m.entry.getBaseline()-(page.top+page.height()*.55f+m.entry.getTextSize()))<3,"Baseline detached");
            require(m.entry.getWidth()<page.width()*.6f,"Field must not cover the page");
        });
        if(virtualCamera)captureUI(m,"android-inline");
        runOnMainSync(()->find(m.root,"Done").performClick());idle(m);
        require(m.paper.zoom==1.5f&&m.tool.equals("Add text"),"Keep tool and zoom after typing");
        try(PDDocument d=PDDocument.load(m.data)){
            require(Pdf.strings(d.getPage(0),-1,null,d).contains("Direct sample"),"Inline text missing");
        }
        runOnMainSync(()->{
            m.type(0,0,new float[]{.5f,.66f});m.entry.setText("Second label");m.finishTyping(null);
        });idle(m);
        tapLabel(m);
        require(m.entry!=null&&m.entry.getText().toString().equals("Direct sample"),"Add text must reopen the earlier label");
        runOnMainSync(()->{m.entry.getText().delete(6,13);m.finishTyping(null);});idle(m);
        try(PDDocument d=PDDocument.load(m.data)){
            List<String> labels=Pdf.strings(d.getPage(0),-1,null,d);
            require(labels.contains("Direct")&&labels.contains("Second label")&&!labels.contains("Direct sample"),"Partial label update");
        }
        tapLabel(m);
        runOnMainSync(()->{m.entry.setText("");m.finishTyping(null);});idle(m);
        try(PDDocument d=PDDocument.load(m.data)){
            List<String> labels=Pdf.strings(d.getPage(0),-1,null,d);
            require(!labels.contains("Direct")&&labels.contains("Second label"),"Delete one label");
        }
        for(int i=0;i<3;i++){runOnMainSync(()->m.travel(m.past,m.future));idle(m);}
        runOnMainSync(()->m.travel(m.past,m.future));idle(m);
        runOnMainSync(()->{m.type(50,60,new float[]{.3f,.4f});m.entry.setText("Cancel sample");m.discard();});
        require(m.past.isEmpty()&&m.entry==null,"Cancel must discard without history");
    }
    void batchScan(Main m)throws Exception{
        java.io.File[] images=new java.io.File[3];
        try{
            Intent input=new Intent();
            ClipData clip=null;
            for(int n=0;n<3;n++){
                Bitmap image=Bitmap.createBitmap(480,640,Bitmap.Config.ARGB_8888);
                image.eraseColor(Color.DKGRAY);
                Canvas c=new Canvas(image);Paint ink=new Paint(3);ink.setColor(Color.WHITE);
                c.drawRect(30,30,450,610,ink);ink.setColor(Color.rgb(24,42,66));ink.setTextSize(36);
                c.drawText("Field notes   "+(n+1),65,109,ink);ink.setTextSize(18);
                c.drawText("MH PDF Editor   /   Scan sample",65,155,ink);
                ink.setColor(new int[]{Color.RED,Color.BLUE,Color.GREEN}[n]);c.drawRect(65,195,410,365,ink);
                for(int y=415;y<560;y+=25){ink.setColor(Color.LTGRAY);c.drawRect(65,y,400,y+5,ink);}
                images[n]=java.io.File.createTempFile("batch",".jpg",m.getCacheDir());
                try(java.io.FileOutputStream out=new java.io.FileOutputStream(images[n])){
                    require(image.compress(Bitmap.CompressFormat.JPEG,95,out),"Fixture encoding");
                }
                image.recycle();
                android.net.Uri uri=android.net.Uri.fromFile(images[n]);
                if(n==0)clip=ClipData.newRawUri("Synthetic",uri);else clip.addItem(new ClipData.Item(uri));
            }
            input.setClipData(clip);
            runOnMainSync(()->m.onActivityResult(Main.PHOTO,Activity.RESULT_OK,input));idle(m);
            Studio scan=m.studio;
            require(scan.pages.size()==3&&scan.index==0,"Batch import order");
            Sheet first=scan.pages.get(0);
            Intent broken=new Intent();
            ClipData mixed=ClipData.newRawUri("Fixture",android.net.Uri.fromFile(images[0]));
            mixed.addItem(new ClipData.Item(android.net.Uri.fromFile(new java.io.File(m.getCacheDir(),"missing-test-photo.jpg"))));
            broken.setClipData(mixed);
            runOnMainSync(()->scan.importPhotos(broken));idle(m);
            require(scan.pages.size()==3&&scan.pages.get(0)==first&&!m.busy,"Partial import changed the session");
            runOnMainSync(()->find(scan.box,"Later").performClick());idle(m);
            require(scan.pages.get(1)==first&&scan.index==1,"Reorder scan");
            runOnMainSync(()->find(scan.box,"Grayscale").performClick());idle(m);
            require(first.filter==4,"Filter");
            require(find(scan.box,"Add")!=null&&"Rotate left 90 degrees".contentEquals(find(scan.box,"Rotate").getContentDescription()),"Scan actions");
            require(find(scan.box,"Grayscale").isSelected()&&!find(scan.box,"Original").isSelected(),"Filter selection");
            require(find(scan.box,"Delete").getHeight()>=m.dp(48),"Delete target");
            runOnMainSync(()->find(scan.box,"Undo").performClick());idle(m);
            require(first.filter==1&&scan.index==1,"Undo filter");
            runOnMainSync(()->find(scan.box,"Undo").performClick());idle(m);
            require(scan.pages.get(0)==first,"Undo move");
            runOnMainSync(()->find(scan.box,"Redo").performClick());idle(m);
            require(scan.pages.get(1)==first,"Redo move");
            runOnMainSync(scan::removeCurrent);idle(m);
            require(scan.pages.size()==2&&first.file.exists(),"Retain undoable page");
            runOnMainSync(()->find(scan.box,"Undo").performClick());idle(m);
            require(scan.pages.size()==3&&scan.pages.get(1)==first,"Restore deleted scan");
            runOnMainSync(()->find(scan.box,"Original").performClick());idle(m);
            runOnMainSync(()->{scan.removeCurrent();});idle(m);
            runOnMainSync(scan::removeCurrent);idle(m);
            runOnMainSync(scan::removeCurrent);idle(m);
            require(scan.pages.isEmpty()&&find(scan.box,"Undo")!=null,"Last page deletion must be reversible");
            for(int n=0;n<3;n++){runOnMainSync(()->find(scan.box,"Undo").performClick());idle(m);}
            require(scan.pages.size()==3&&scan.pages.get(1)==first,"Recover entire scan batch");
            if(virtualCamera){
                Thread.sleep(3800); // Allow the intentional missing-photo toast to expire.
                captureUI(m,"android-batch");
            }
            runOnMainSync(()->{scan.quality=0;scan.fit=true;scan.finish();});idle(m);
            require(m.count==3&&!first.file.exists(),"Export and cache cleanup");
            try(PDDocument d=PDDocument.load(m.data)){
                for(PDPage page:d.getPages()){
                    com.tom_roush.pdfbox.pdmodel.PDResources resources=page.getResources();
                    com.tom_roush.pdfbox.pdmodel.graphics.image.PDImageXObject obj=
                        (com.tom_roush.pdfbox.pdmodel.graphics.image.PDImageXObject)resources.getXObject(resources.getXObjectNames().iterator().next());
                    require(obj.getWidth()==827,"Compact PDF dimensions");
                }
            }
            Bitmap rendered=Main.renderPage(m,m.data,0,640);
            int center=rendered.getPixel(rendered.getWidth()/2,rendered.getHeight()/2);
            require(Color.blue(center)>Color.red(center)+80,"Reordered blue scan must be first");
            require(Color.red(rendered.getPixel(3,3))>240,"Print margins");
            rendered.recycle();
            runOnMainSync(()->m.home(false));idle(m);
        }finally{
            for(java.io.File f:images)if(f!=null&&!f.delete())throw new java.io.IOException("Fixture cleanup failed");
        }
    }
    void toolSearch(Main m)throws Exception{
        Workspace w=new Workspace(m);
        runOnMainSync(w::tools);idle(m);
        android.view.View panel=w.palette.getWindow().getDecorView();
        android.widget.EditText query=panel.findViewWithTag("tool-query");
        require(query!=null&&find(panel,"Page ranges")!=null,"Browse tools");
        if(virtualCamera)captureUI(m,"android-tools");
        runOnMainSync(()->query.setText(" extract "));idle(m);
        require(find(panel,"Page ranges")!=null&&find(panel,"Print")==null,"Filter page tools");
        runOnMainSync(()->query.setText("RESIZE"));idle(m);
        require(find(panel,"Compress")!=null,"Find compression by intent");
        runOnMainSync(()->query.setText("missing-tool"));idle(m);
        require(panel.findViewWithTag("no-results")!=null,"Empty search feedback");
        runOnMainSync(()->{query.setText("highlight");find(panel,"Highlight").performClick();});idle(m);
        require(!w.palette.isShowing()&&m.tool.equals("Highlight")&&find(m.root,"Highlight").isSelected(),"Search to tool");
        runOnMainSync(()->m.select("View"));idle(m);
    }
    void homeStyles(Main m)throws Exception{
        int first=find(m.root,"Open PDF").getHeight();
        for(String name:new String[]{"Midnight","Compact","Studio"}){
            runOnMainSync(()->m.root.findViewWithTag("settings").performClick());idle(m);
            AlertDialog sheet=m.design.settings;
            android.view.View choice=sheet.getWindow().getDecorView().findViewWithTag("style-"+name);
            require(choice!=null,"Style "+name);
            runOnMainSync(()->{choice.performClick();sheet.getButton(-1).performClick();});idle(m);
            require(m.design.style().equals(name),"Save Home design");
            for(String item:new String[]{"Open PDF","Scan to PDF","Documents to PDF","PDF KB / MB","Try a sample","Check for updates"}){
                android.view.View target=find(m.root,item);
                require(target!=null&&target.getHeight()>=m.dp(48),name+" action "+item);
            }
            if(name.equals("Compact"))require(find(m.root,"Open PDF").getHeight()<first,"Compact header");
            if(virtualCamera&&!name.equals("Studio"))captureUI(m,"android-"+name.toLowerCase(java.util.Locale.ROOT));
        }
    }
    void verifyInk(Main m,RectF expected)throws Exception{
        Bitmap page=Main.renderPage(m,m.data,0,1000);
        int inside=0,outside=0;
        for(int y=0;y<page.getHeight();y++)for(int x=0;x<page.getWidth();x++){
            int c=page.getPixel(x,y);
            if(Color.blue(c)-Color.red(c)<60)continue;
            if(expected.contains((x+.5f)/page.getWidth(),(y+.5f)/page.getHeight()))inside++;
            else outside++;
        }
        page.recycle();
        require(inside>60&&outside==0,"Rendered blue ink inside "+inside+" outside "+outside);
    }
    void signatureJourney(Main m)throws Exception{
        byte[] original=Pages.blank(595,842,1,1,0);
        Bitmap art=Bitmap.createBitmap(600,220,Bitmap.Config.ARGB_8888);
        art.eraseColor(Color.WHITE);
        try{SignatureMark.clean(art);throw new AssertionError("Blank signature accepted");}
        catch(java.io.IOException expected){require(expected.getMessage()!=null,"Signature hint");}
        Paint pen=new Paint(3);pen.setColor(0xff174292);pen.setStrokeWidth(9);pen.setStyle(Paint.Style.STROKE);
        Path curve=new Path();curve.moveTo(84,138);curve.cubicTo(170,10,45,212,240,110);
        curve.cubicTo(246,50,255,180,300,112);curve.lineTo(488,88);
        new Canvas(art).drawPath(curve,pen);
        java.io.File input=java.io.File.createTempFile("generated-mark",".png",m.getCacheDir());
        try(java.io.FileOutputStream out=new java.io.FileOutputStream(input)){art.compress(Bitmap.CompressFormat.PNG,100,out);}
        runOnMainSync(()->{try{m.open(original,false);}catch(Exception e){throw new RuntimeException(e);}});idle(m);
        runOnMainSync(()->find(m.root,"Sign").performClick());idle(m);
        runOnMainSync(()->m.onActivityResult(Main.SIGN_IMAGE,Activity.RESULT_OK,new Intent().setData(android.net.Uri.fromFile(input))));idle(m);
        require(m.mark!=null&&m.mark.ink.getWidth()<500&&Color.alpha(m.mark.ink.getPixel(0,0))==0,"Trim white and preserve transparency");
        runOnMainSync(()->{
            RectF r=m.paper.rect,b=m.mark.display(r);
            float x=b.centerX(),y=b.centerY();
            touch(m,0,x,y);touch(m,2,x+r.width()*.12f,y+r.height()*.18f);touch(m,1,x+r.width()*.12f,y+r.height()*.18f);
            find(m.root,"+").performClick();
            b=m.mark.display(r);
            float handle=b.right-m.dp(5);
            touch(m,0,handle,b.bottom);
            require(Math.abs(m.mark.display(r).right-b.right)<1,"Resize handle jumped on touch");
            touch(m,2,handle+m.dp(12),b.bottom);touch(m,1,handle+m.dp(12),b.bottom);
            RectF resized=m.mark.display(r);
            require(Math.abs(resized.left-b.left)<1&&Math.abs(resized.right-b.right-m.dp(12))<1,"Keep left edge while resizing");
        });idle(m);
        require(m.toolbar.getVisibility()==android.view.View.GONE,"Keep space for signing");
        RectF destination=new RectF(m.mark.bounds);
        require(destination.centerY()>.6f&&destination.centerX()>.57f&&destination.width()>.30f,"Move and enlarge preview");
        require(Arrays.equals(m.data,original)&&m.past.isEmpty(),"No change before applying");
        if(virtualCamera)captureUI(m,"android-signature");
        runOnMainSync(()->find(m.root,"Apply").performClick());idle(m);
        byte[] signed=m.data;
        verifyInk(m,destination);
        require(m.mark==null&&m.past.size()==1,"Signature undo step");
        runOnMainSync(()->m.travel(m.past,m.future));idle(m);
        require(Arrays.equals(original,m.data),"Undo signature");
        runOnMainSync(()->m.travel(m.future,m.past));idle(m);
        require(Arrays.equals(signed,m.data),"Redo signature");
        runOnMainSync(()->{try{m.open(signed,false);}catch(Exception e){throw new RuntimeException(e);}});idle(m);
        runOnMainSync(()->{find(m.root,"Sign").performClick();});idle(m);
        tapSign(m,destination);
        require(m.mark!=null&&m.mark.bounds.equals(destination),"Reopen signature at saved coordinates");
        runOnMainSync(()->find(m.root,"Cancel").performClick());idle(m);
        require(m.mark==null&&Arrays.equals(m.data,signed),"Cancel keeps previous placement");
        tapSign(m,destination);
        runOnMainSync(()->{
            RectF r=m.paper.rect;
            touch(m,0,r.left+2,r.top+2);touch(m,1,r.left+2,r.top+2);
            require(m.mark.bounds.left==0&&m.mark.bounds.top==0,"Clamp to paper");
            find(m.root,"Apply").performClick();
        });idle(m);
        try(PDDocument doc=PDDocument.load(m.data)){
            require(SignatureMark.hit(doc,0,destination.centerX(),destination.centerY())==null,"No duplicate signature");
            require(SignatureMark.hit(doc,0,.01f,.01f)!=null,"New signature location");
        }
        verifyInk(m,new RectF(0,0,destination.width(),destination.height()));
        require(input.delete(),"Clean signature fixture");
        runOnMainSync(()->m.home(false));idle(m);
    }
    void tapSign(Main m,RectF b)throws Exception{
        runOnMainSync(()->{
            RectF r=m.paper.rect;float x=r.left+r.width()*b.centerX(),y=r.top+r.height()*b.centerY();
            touch(m,0,x,y);touch(m,1,x,y);
        });idle(m);
    }
    // Instrument only the file chooser. Android delivers all taps to the live activity.
    void finger(Main m,android.view.View view,float u,float v)throws Exception{
        idle(m);Thread.sleep(350);
        int[] xy=new int[2];
        runOnMainSync(()->{
            Rect r=new Rect();require(view!=null&&view.getGlobalVisibleRect(r),"Missing tap target");
            if(view==m.paper){
                view.getLocationOnScreen(xy);
                xy[0]+=Math.round(m.paper.rect.left+u*m.paper.rect.width());
                xy[1]+=Math.round(m.paper.rect.top+v*m.paper.rect.height());
            }else{xy[0]=r.centerX();xy[1]=r.centerY();}
            require(r.contains(xy[0],xy[1]),"Target outside visible bounds");
        });
        long start=SystemClock.uptimeMillis();
        for(int action:new int[]{0,1}){
            android.view.MotionEvent e=android.view.MotionEvent.obtain(start,SystemClock.uptimeMillis(),action,xy[0],xy[1],0);
            e.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);
            sendPointerSync(e);e.recycle();Thread.sleep(65);
        }
        idle(m);
    }
    void press(Main m,String name)throws Exception{
        finger(m,find(m.root,name),0,0);
    }
    void checkPair(byte[] bytes,String first,String second)throws Exception{
        try(PDDocument doc=PDDocument.load(bytes)){
            require(doc.getNumberOfPages()==1,"One packing page");
            List<Label> labels=Label.read(doc.getPage(0));labels.sort(Comparator.comparingDouble(l->l.y));
            require(labels.size()==2,"Expected two labels, got "+labels.size());
            for(int n=0;n<2;n++){
                Label item=labels.get(n);
                require(item.text.equals(n==0?first:second),"Wrong row "+n+" value "+item.text);
                require(Math.abs(item.x-.19f)<.005&&Math.abs(item.y-(n==0?.26f:.49f))<.005,"Label moved");
                require(item.size==16&&item.flags==0&&item.face==0,"Label formatting");
            }
            List<String> text=Pdf.strings(doc.getPage(0),-1,null,doc);
            require(text.size()==3&&text.contains("Packing list")&&text.contains(first)&&text.contains(second),"PDF text round trip");
        }
    }
    void packing(Main m)throws Exception{
        java.io.File source=java.io.File.createTempFile("packing-",".pdf",m.getCacheDir());
        java.io.File copy=java.io.File.createTempFile("corrected-",".pdf",m.getCacheDir());
        try{
            byte[] original;
            try(PDDocument doc=new PDDocument()){
                PDPage page=new PDPage(com.tom_roush.pdfbox.pdmodel.common.PDRectangle.A4);doc.addPage(page);
                try(PDPageContentStream out=new PDPageContentStream(doc,page)){
                    Pdf.line(out,com.tom_roush.pdfbox.pdmodel.font.PDType1Font.HELVETICA_BOLD,23,65,762,"Packing list");
                }
                original=Pdf.save(doc);
            }
            java.nio.file.Files.write(source.toPath(),original);
            new Recent(m).record(android.net.Uri.fromFile(source),"Packing list.pdf");
            runOnMainSync(()->m.home(false));idle(m);
            press(m,"Packing list.pdf");press(m,"Add text");
            for(float y:new float[]{.26f,.49f}){
                finger(m,m.paper,.19f,y);
                require(m.entry!=null&&m.entry.hasFocus()&&m.entry.length()==0,"New label focus");
                sendStringSync("Box 101");idle(m);
                require(m.entry.getText().toString().equals("Box 101"),"Keyboard input");
            }
            press(m,"View");checkPair(m.data,"Box 101","Box 101");
            byte[] before=m.data;
            if(virtualCamera)captureUI(m,"android-packing-before");
            press(m,"Edit text");finger(m,m.paper,.205f,.27f);
            require(m.entry!=null&&m.entry.getText().toString().equals("Box 101"),"Return to first");
            sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_MOVE_END);
            sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_DEL);sendStringSync("2");idle(m);
            press(m,"View");checkPair(m.data,"Box 102","Box 101");
            byte[] changed=m.data;
            finger(m,m.design.undo,0,0);require(Arrays.equals(before,m.data),"Exact undo");
            finger(m,m.design.redo,0,0);require(Arrays.equals(changed,m.data),"Exact redo");
            IntentFilter filter=new IntentFilter(Intent.ACTION_CREATE_DOCUMENT);
            filter.addCategory(Intent.CATEGORY_OPENABLE);filter.addDataType("application/pdf");
            ActivityMonitor picker=addMonitor(filter,new ActivityResult(Activity.RESULT_OK,
                new Intent().setData(android.net.Uri.fromFile(copy))),true);
            try{
                press(m,"Save copy");idle(m);
                require(picker.getHits()==1,"Save copy chooser");
            }finally{removeMonitor(picker);}
            byte[] saved=java.nio.file.Files.readAllBytes(copy.toPath());
            require(!m.dirty&&Arrays.equals(changed,saved),"Save copy bytes");
            checkPair(saved,"Box 102","Box 101");
            new Recent(m).record(android.net.Uri.fromFile(copy),"Corrected.pdf");
            sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK);idle(m);
            press(m,"Corrected.pdf");checkPair(m.data,"Box 102","Box 101");
            if(virtualCamera)captureUI(m,"android-packing-after");
            press(m,"Add text");finger(m,m.paper,.205f,.5f);
            require(m.entry!=null&&m.entry.getText().toString().equals("Box 101"),"Return to second");
            sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_MOVE_END);sendStringSync(" B");
            press(m,"Done");checkPair(m.data,"Box 102","Box 101 B");
            if(virtualCamera)captureUI(m,"android-packing-final");
            require(Arrays.equals(original,java.nio.file.Files.readAllBytes(source.toPath())),"Source modified");
            require(Arrays.equals(saved,java.nio.file.Files.readAllBytes(copy.toPath())),"Unsaved edits changed copy");
            runOnMainSync(()->m.home(false));idle(m);
        }finally{
            new Recent(m).clear();
            require(source.delete()&&copy.delete(),"Generated PDF cleanup");
        }
    }
    void settings(Main m)throws Exception{
        android.view.View gear=m.root.findViewWithTag("settings");
        require(gear!=null&&gear.getContentDescription().toString().equals("Settings"),"Settings gear missing");
        for(int i=0;i<2;i++){
            runOnMainSync(gear::performClick);idle(m);
            AlertDialog dialog=m.design.settings;
            require(dialog!=null&&dialog.isShowing(),"Gear must open Settings");
            android.view.View panel=dialog.getWindow().getDecorView();
            require(find(panel,"Check for updates")!=null,"Updater missing in Settings");
            android.widget.Switch paper=panel.findViewWithTag("letter");
            require(paper!=null&&paper.isChecked()==m.letter,"Scan preference differs");
            runOnMainSync(paper::performClick);idle(m);
            require(m.letter==paper.isChecked()&&m.letter==m.getSharedPreferences("scanner",0).getBoolean("letter",!m.letter),"Save paper choice");
            if(i==0)runOnMainSync(()->dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick());
            else runOnMainSync(dialog::cancel);
            idle(m);
            require(!dialog.isShowing()&&find(m.root,"Check for updates")!=null,"Home controls lost on dismissal");
        }
    }
    void checkUpdates(Main m)throws Exception{
        byte[] bytes="synthetic apk".getBytes("UTF-8");
        String sha=AppUpdate.digest(bytes);
        JSONObject meta=new JSONObject().put("versionCode",5).put("size",bytes.length).put("sha256",sha).put("tag","v6.36.5");
        AppUpdate.Release r=new AppUpdate.Release(meta);
        require(r.newer(4)&&!r.newer(5)&&!r.newer(6),"No downgrade or reinstall");
        java.io.ByteArrayOutputStream copied=new java.io.ByteArrayOutputStream();
        r.copy(new java.io.ByteArrayInputStream(bytes),copied);
        require(Arrays.equals(bytes,copied.toByteArray()),"Download changed");
        for(byte[] bad:new byte[][]{new byte[0],new byte[bytes.length],new byte[bytes.length+1]}){
            try{r.copy(new java.io.ByteArrayInputStream(bad),new java.io.ByteArrayOutputStream());throw new AssertionError("Bad download accepted");}
            catch(java.io.IOException expected){require(expected.getMessage()!=null,"Missing verification error");}
        }
        try{new AppUpdate.Release(meta.put("tag","../bad"));throw new AssertionError("Invalid tag");}
        catch(java.io.IOException expected){require(expected.getMessage()!=null,"Missing tag error");}
        java.io.File own=new java.io.File(m.getApplicationInfo().sourceDir);
        int code=(int)AppUpdate.version(m.getPackageManager().getPackageInfo(m.getPackageName(),0));
        AppUpdate.Release stable=new AppUpdate.Release(new JSONObject().put("tag","v1.5.1")
            .put("versionCode",10).put("size",bytes.length).put("sha256",sha));
        require(code>=10&&stable.newer(9)&&!stable.newer(code),"Upgrade 1.5.0 and preview once");
        AppUpdate.verify(m,own,code,code-1);
        try{AppUpdate.verify(m,own,code+1,code);throw new AssertionError("Wrong version accepted");}
        catch(java.io.IOException expected){require(expected.getMessage()!=null,"Missing version error");}
        android.content.pm.PackageInstaller pi=m.getPackageManager().getPackageInstaller();
        byte[] ownBytes=java.nio.file.Files.readAllBytes(own.toPath());
        AppUpdate.Release installed=new AppUpdate.Release(new JSONObject().put("tag","v6.36.4")
            .put("versionCode",code).put("size",ownBytes.length).put("sha256",AppUpdate.digest(ownBytes)));
        int sessionId=pi.createSession(AppUpdate.params(m,installed.size));
        try(android.content.pm.PackageInstaller.Session session=pi.openSession(sessionId)){
            AppUpdate.stage(session,own,installed);
            require(Arrays.asList(session.getNames()).contains("base.apk"),"Installer staging");
        }finally{pi.abandonSession(sessionId);}
        require(m.updates.canStart(),"Idle screen should allow updates");
        java.util.concurrent.atomic.AtomicInteger calls=new java.util.concurrent.atomic.AtomicInteger();
        m.updates.feed=()->{calls.incrementAndGet();return installed;};
        runOnMainSync(()->m.updates.check(false));
        require(calls.get()==0,"Disabled automatic check contacted network");
        runOnMainSync(()->find(m.root,"Check for updates").performClick());
        m.updates.worker.submit(()->{}).get(15,java.util.concurrent.TimeUnit.SECONDS);waitForIdleSync();
        require(calls.get()==1&&m.updates.hint.getText().toString().contains("up to date"),"In-app update result");
        runOnMainSync(()->{
            m.updates.prefs.edit().putBoolean("auto",true).remove("last").apply();
            m.updates.check(false);
        });
        m.updates.worker.submit(()->{}).get(15,java.util.concurrent.TimeUnit.SECONDS);waitForIdleSync();
        runOnMainSync(()->m.updates.check(false));
        require(calls.get()==2,"Automatic check or six-hour limit failed");
        runOnMainSync(()->m.updates.prefs.edit().putBoolean("auto",false).apply());
        runOnMainSync(()->{m.busy=true;require(!m.updates.canStart(),"Update interrupted work");m.busy=false;});
    }
    byte[] archive(String... parts)throws Exception{
        java.io.ByteArrayOutputStream stream=new java.io.ByteArrayOutputStream();
        try(java.util.zip.ZipOutputStream z=new java.util.zip.ZipOutputStream(stream)){
            for(int i=0;i<parts.length;i+=2)OfficeOut.add(z,parts[i],parts[i+1]);
        }
        return stream.toByteArray();
    }
    void importChecks(Main m)throws Exception{
        String slide="<p:sld xmlns:p='urn:p' xmlns:a='urn:a'><a:p><a:r><a:t>Example slide ";
        String tail="</a:t></a:r></a:p></p:sld>";
        byte[] deck=archive("ppt/slides/slide10.xml",slide+"10"+tail,"ppt/slides/slide2.xml",slide+"2"+tail);
        byte[] output=Conversion.document(m,deck,"pptx");
        require(m.pageCount(output)==2&&Pages.find(output,"Example slide 2",true).equals(Arrays.asList(0)),"Slide order");
        byte[] sheet=archive("xl/sharedStrings.xml","<sst><si><t>Invoice</t></si></sst>",
            "xl/worksheets/sheet1.xml","<worksheet><row><c r='A1' t='s'><v>0</v></c><c r='C1'><v>900</v></c></row></worksheet>");
        require(OfficeIn.text(sheet,"xlsx").contains("Invoice\t\t900"),"Spreadsheet shared strings and gaps");
        for(String ext:new String[]{"odt","ods","odp"}){
            byte[] data=archive("content.xml","<doc xmlns:text='urn:t'><text:p>Invoice &amp; items</text:p></doc>");
            require(OfficeIn.text(data,ext).contains("Invoice & items"),"OpenDocument "+ext);
        }
        java.io.File file=java.io.File.createTempFile("photo",".jpg",m.getCacheDir());
        try{
            Bitmap image=Bitmap.createBitmap(320,230,Bitmap.Config.ARGB_8888);image.eraseColor(Color.YELLOW);
            try(java.io.FileOutputStream out=new java.io.FileOutputStream(file)){out.write(Conversion.encode(image,"jpg",92));}
            image.recycle();
            android.net.Uri uri=android.net.Uri.fromFile(file);
            require(m.pageCount(Conversion.photos(m,Arrays.asList(uri,uri)))==2,"Two photos to PDF");
            long before=file.length();
            runOnMainSync(()->{
                m.converters.inputs.add(uri);m.converters.pending=new byte[]{5};
                require(!m.updates.canStart(),"Update while saving conversion");
                m.converters.save(uri);
            });
            require(file.length()==before,"Original image overwritten");
            runOnMainSync(()->{
                m.converters.pending=new byte[]{5};
                m.converters.result(Converters.SAVE,Activity.RESULT_CANCELED,null);
                require(m.converters.pending==null&&m.converters.inputs.isEmpty(),"Save cancellation");
            });
        }finally{if(!file.delete())throw new java.io.IOException("Synthetic photo cleanup");}
    }
    void converters(Main m,byte[] pdf)throws Exception{
        for(String name:new String[]{"Image KB / MB","PDF KB / MB","Documents to PDF","PDF to files"})
            require(find(m.root,name)!=null,"Missing home action "+name);
        for(String title:new String[]{"Open PDF","New PDF","Scan to PDF","Photo to PDF","Merge PDFs","Image KB / MB","PDF KB / MB","Documents to PDF","PDF to files"}){
            android.widget.Button b=(android.widget.Button)find(m.root,title);
            require(b!=null&&b.getHeight()>=m.dp(48),title+" touch target");
            require(b.getCompoundDrawables()[0]!=null||b.getCompoundDrawables()[1]!=null,title+" icon");
        }
        require(Converters.limit("0.25",true)==250000&&Converters.limit("200",false)==200000,"Decimal limits");
        for(String invalid:new String[]{"0","-2","","NaN","Infinity"}){
            try{Converters.limit(invalid,true);throw new AssertionError("Invalid limit");}
            catch(IllegalArgumentException expected){require(expected.getMessage()!=null,"Target error");}
        }
        Bitmap image=Bitmap.createBitmap(640,480,Bitmap.Config.ARGB_8888);
        Random random=new Random(27);
        int[] row=new int[640];
        for(int y=0;y<480;y++){
            for(int x=0;x<640;x++)row[x]=random.nextInt()|0xff000000;
            image.setPixels(row,0,640,0,y,640,1);
        }
        for(String ext:new String[]{"jpg","png","webp"}){
            byte[] photo=Conversion.image(image,ext,45000);
            Bitmap decoded=BitmapFactory.decodeByteArray(photo,0,photo.length);
            require(photo.length<=45000&&decoded!=null&&decoded.getWidth()>decoded.getHeight(),ext+" limits");
            decoded.recycle();
        }
        byte[] noisy=Pdf.photo(pdf,image,false);
        image.recycle();
        byte[] compact=Conversion.shrink(noisy,120000);
        require(compact.length<=120000,"PDF size "+noisy.length+" to "+compact.length);
        try(PDDocument d=PDDocument.load(compact)){
            PDResources resources=d.getPage(1).getResources();
            com.tom_roush.pdfbox.pdmodel.graphics.image.PDImageXObject picture=(com.tom_roush.pdfbox.pdmodel.graphics.image.PDImageXObject)resources.getXObject(resources.getXObjectNames().iterator().next());
            require(picture.getSoftMask()!=null,"Soft mask lost");
            require(d.getNumberOfPages()==2&&Pages.find(compact,"Revised",false).size()==1,"PDF compression preserved text and pages");
        }
        for(String ext:new String[]{"docx","xlsx","txt","html","md","csv"}){
            byte[] converted=Conversion.export(m,pdf,ext);
            byte[] imported=Conversion.document(m,converted,ext);
            require(!Pages.find(imported,"Revised",false).isEmpty(),"Roundtrip "+ext);
        }
        for(String ext:new String[]{"jpg","png","webp"}){
            byte[] exported=Conversion.export(m,pdf,ext);
            require(BitmapFactory.decodeByteArray(exported,0,exported.length)!=null,"Export "+ext);
        }
        byte[] slides=Conversion.export(m,compact,"pptx");
        require(OfficeIn.parts(slides).containsKey("ppt/slides/slide2.xml"),"Missing slide");
        byte[] pictures=Conversion.export(m,compact,"png");
        try(java.util.zip.ZipInputStream z=new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(pictures))){
            require(z.getNextEntry()!=null&&z.getNextEntry()!=null&&z.getNextEntry()==null,"All page images");
        }
        String longText="Sample text\n";
        StringBuilder story=new StringBuilder();
        for(int i=0;i<180;i++)story.append(longText);
        require(m.pageCount(Conversion.document(m,story.toString().getBytes("UTF-8"),"txt"))>=3,"Text pagination");
        try{Conversion.document(m,new byte[]{1,2,3},"docx");throw new AssertionError("Corrupt DOCX");}
        catch(java.io.IOException expected){require(expected.getMessage()!=null,"Invalid document error");}
        try{Conversion.export(m,Pages.blank(600,800,1,0,0),"docx");throw new AssertionError("Empty export");}
        catch(java.io.IOException expected){require(expected.getMessage()!=null,"Image-only warning");}
    }
    public void onStart(){
        Bundle result=new Bundle();
        try{
            getTargetContext().getSharedPreferences("updater",Context.MODE_PRIVATE).edit().putBoolean("auto",false).commit();
            Main m=(Main)startActivitySync(new Intent(getTargetContext(),Main.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            waitForIdleSync();
            require(find(m.root,"Check for updates")!=null,"Missing update action");
            settings(m);homeStyles(m);
            checkUpdates(m);
            byte[] sample=Pdf.create(true);
            try(PDDocument doc=PDDocument.load(sample)){
                List<String> text=Pdf.strings(doc.getPage(0),1,"Revised heading",doc);
                require(text.get(1).equals("Make your first edit"),"Original text");
                sample=Pdf.save(doc);
            }
            try(PDDocument doc=PDDocument.load(sample)){
                require(Pdf.strings(doc.getPage(0),-1,null,doc).contains("Revised heading"),"Replacement missing");
            }
            require(Pages.find(sample,"revised",false).equals(Arrays.asList(0)),"Find text");
            require(Pages.find(sample,"revised",true).isEmpty(),"Match case");
            byte[] sheets=Pages.blank(612,792,3,1,1);
            try(PDDocument d=PDDocument.load(sheets)){
                require(d.getNumberOfPages()==3&&d.getPage(0).getMediaBox().getWidth()==612,"New document");
                require(d.getPage(1).hasContents(),"Grid missing");
            }
            byte[] marked=Pdf.watermark(sample,"SAMPLE");
            require(Pages.find(marked,"SAMPLE",true).size()==1&&Pages.find(marked,"Revised heading",true).size()==1,"Watermark preserves text");
            require(Pages.find(sample,"SAMPLE",true).isEmpty(),"Input unchanged");
            require(Pages.find(Pdf.watermark(sheets,"COPY"),"COPY",true).size()==3,"Every page marked");
            require(Pages.range("1, 2-3, 3",3).cardinality()==3,"Overlapping ranges");
            for(String bad:new String[]{"","0","1,","3-2","1-4","2-x","-3","1,,3"}){
                try{Pages.range(bad,3);throw new AssertionError("Accepted "+bad);}
                catch(IllegalArgumentException expected){require(expected.getMessage()!=null,"Range error");}
            }
            byte[] rotatedSet=Pages.batch(sheets,Pages.range("1,3",3),2);
            try(PDDocument d=PDDocument.load(rotatedSet)){
                require(d.getPage(0).getRotation()==90&&d.getPage(1).getRotation()==0&&d.getPage(2).getRotation()==90,"Batch rotation");
            }
            byte[] selected=Pages.batch(rotatedSet,Pages.range("2-3",3),0);
            try(PDDocument d=PDDocument.load(selected)){
                require(d.getNumberOfPages()==2&&d.getPage(0).getRotation()==0&&d.getPage(1).getRotation()==90,"Keep range order");
            }
            require(m.pageCount(Pages.batch(rotatedSet,Pages.range("1,3",3),1))==1,"Delete range");
            try{Pages.batch(sheets,Pages.range("1-3",3),1);throw new AssertionError("Removed every page");}
            catch(java.io.IOException expected){require(m.pageCount(sheets)==3,"Batch changed source");}
            byte[] copy=Pages.change(sample,0,"Duplicate",1);
            byte[] rotated=Pages.change(copy,1,"Rotate",1);
            byte[] moved=Pages.change(rotated,1,"Move",0);
            try(PDDocument d=PDDocument.load(moved)){
                require(d.getNumberOfPages()==2&&d.getPage(0).getRotation()==90&&d.getPage(1).getRotation()==0,"Independent pages");
            }
            require(m.pageCount(Pages.change(moved,0,"Delete",0))==1,"Delete");
            try{Pages.change(sample,0,"Delete",0);throw new AssertionError("Deleted final page");}
            catch(java.io.IOException expected){require(expected.getMessage().contains("one page"),"Last page warning");}
            Recent recent=new Recent(m);
            recent.clear();
            for(int i=0;i<14;i++)recent.record(android.net.Uri.parse("content://synthetic/"+i),"Sample "+i);
            recent.record(android.net.Uri.parse("content://synthetic/8"),"Reopened");
            Recent restored=new Recent(m);
            require(restored.items.size()==12&&restored.items.get(0).name.equals("Reopened"),"Recent order and cap");
            restored.clear();
            require(new Recent(m).items.isEmpty(),"Clear recent");
            byte[] note=Notes.write(rotated,1,.5f,.3f,"Review this",-1);
            require(Notes.read(note,1).contains("Review this"),"Comment missing");
            require(Notes.read(Notes.write(note,1,0,0,null,0),1).isEmpty(),"Comment delete");
            Bitmap signature=Bitmap.createBitmap(400,120,Bitmap.Config.ARGB_8888);
            new Canvas(signature).drawLine(20,20,380,90,new Paint());
            byte[] signed=Notes.sign(sample,0,.6f,.3f,signature);
            try(PDDocument doc=PDDocument.load(signed)){
                require(doc.getPage(0).getResources().getXObjectNames().iterator().hasNext(),"Drawn signature");
            }
            java.io.File temp=java.io.File.createTempFile("fixture",".pdf",m.getCacheDir());
            try{
                try(java.io.FileOutputStream out=new java.io.FileOutputStream(temp)){out.write(sample);}
                restored.record(android.net.Uri.fromFile(temp),"Fixture.pdf");
                runOnMainSync(()->m.home(false));idle(m);
                require(find(m.root,"Open PDF")!=null&&find(m.root,"New PDF")!=null,"Home actions");
                for(String action:new String[]{"Open PDF","Scan to PDF","Image KB / MB","PDF KB / MB","Documents to PDF","PDF to files","Merge PDFs","Photo to PDF"}){
                    android.view.View v=find(m.root,action);
                    require(v!=null&&v.getHeight()>=m.dp(48),"Home touch target "+action);
                }
                require(m.root.findViewWithTag("resume-page")!=null,"Recent file needs a page number");
                runOnMainSync(()->find(m.root,"Fixture.pdf").performClick());idle(m);
                require(Arrays.equals(m.data,sample)&&m.paper.bitmap!=null,"Reopen from Recent");
                require(m.stage.getHeight()>m.root.getHeight()/3,"Toolbar covered the page");
                require(find(m.root,"All tools")!=null,"All tools unavailable");
                require(m.design.filename.getText().toString().equals("Fixture.pdf"),"Document name in editor");
                for(String name:new String[]{"View","Add text","Edit text","Draw","Sign"}){
                    Rect screen=new Rect();android.view.View b=find(m.root,name);
                    require(b!=null&&b.getGlobalVisibleRect(screen)&&screen.width()==b.getWidth(),"Dock clipped "+name);
                }
                toolSearch(m);
                require(find(m.root,"Edit text")!=null&&find(m.root,"Save copy")!=null,"Editor shortcuts");
                runOnMainSync(()->find(m.root,"Add text").performClick());idle(m);
                require(m.tool.equals("Add text")&&find(m.root,"Add text").isSelected(),"Active tool");
                runOnMainSync(()->find(m.root,"View").performClick());idle(m);
                require(m.tool.equals("View"),"View restored");
                runOnMainSync(()->new Workspace(m).run("Duplicate"));idle(m);
                require(m.count==2&&m.page==1,"Duplicate via tools");
                runOnMainSync(()->m.travel(m.past,m.future));idle(m);
                require(m.count==1&&Arrays.equals(m.data,sample),"Page undo");
                require(!m.dirty,"Undo to original should be clean");
                runOnMainSync(()->m.travel(m.future,m.past));idle(m);
                require(m.count==2&&m.page==1&&m.dirty,"Redo must restore duplicate page and changes");
                runOnMainSync(()->m.home(false));idle(m);
                try(java.io.FileOutputStream out=new java.io.FileOutputStream(temp)){out.write(sheets);}
                runOnMainSync(()->find(m.root,"Fixture.pdf").performClick());idle(m);
                runOnMainSync(()->m.go(2));idle(m);
                runOnMainSync(m::leave);idle(m);
                runOnMainSync(()->find(m.root,"Fixture.pdf").performClick());idle(m);
                require(m.page==2,"Recent should resume on last viewed page");
                runOnMainSync(m::leave);idle(m);
                try(java.io.FileOutputStream out=new java.io.FileOutputStream(temp)){out.write(sample);}
                runOnMainSync(()->find(m.root,"Fixture.pdf").performClick());idle(m);
                require(m.page==0&&m.count==1,"Recent must clamp after file shrinks");
                runOnMainSync(m::leave);idle(m);
                runOnMainSync(()->find(m.root,"Clear list").performClick());idle(m);
                require(temp.isFile()&&new Recent(m).items.isEmpty(),"Clear list keeps files");
            }finally{if(!temp.delete())throw new java.io.IOException("Temporary fixture cleanup");}
            packing(m);
            converters(m,sample);
            signatureJourney(m);
            batchScan(m);
            if(virtualCamera)virtualScan(m);
            runOnMainSync(()->m.launch(2));idle(m);
            for(int slot:new int[]{3,1,2}){
                runOnMainSync(()->find(m.studio.box,Studio.MODES[slot]).performClick());idle(m);
                require(m.studio.mode==slot,"Switch A4 template without closing");
            }
            if(virtualCamera)captureUI(m,"android-id");
            require(find(m.studio.box,"Start scan")!=null,"ID layout preview");
            for(int side=0;side<2;side++){
                runOnMainSync(()->m.studio.process(()->{
                    Bitmap b=Bitmap.createBitmap(450,320,Bitmap.Config.ARGB_8888);
                    b.eraseColor(Color.DKGRAY);Paint pen=new Paint();pen.setColor(Color.WHITE);
                    new Canvas(b).drawRect(40,40,410,280,pen);return b;
                },false));idle(m);
                require(m.studio.pages.size()==side+1,"ID capture count after side "+(side+1));
            }
            runOnMainSync(()->find(m.studio.box,"Grayscale").performClick());idle(m);
            require(m.studio.pages.get(1).filter==4&&m.studio.pages.get(0).filter==1,"Per-page filters");
            runOnMainSync(()->find(m.studio.box,"A4 preview").performClick());idle(m);
            if(virtualCamera)captureUI(m,"android-review");
            require(m.studio.layout,"A4 preview");
            runOnMainSync(()->find(m.studio.box,"Done").performClick());idle(m);
            require(m.studio==null&&m.count==1&&m.dirty,"Scan to editable PDF");
            runOnMainSync(()->m.home(false));idle(m);
            importChecks(m);
            byte[] first=sample;
            runOnMainSync(()->{try{m.open(first,false);}catch(Exception e){throw new RuntimeException(e);}});idle(m);
            require(m.paper.bitmap!=null,"page render");
            require(!m.updates.canStart(),"Update interrupted document");
            directEdit(m);
            require(Arrays.equals(first,m.data),"Direct edit undo");
            runOnMainSync(()->m.editAt(new float[]{.1f,.18f}));idle(m);
            require(m.editing!=null&&m.unedited!=null,"Edit preview must be active");
            runOnMainSync(()->m.home(false));idle(m);
            require(m.entry==null&&m.editing==null&&m.unedited==null,"Old line leaked into next document");
            runOnMainSync(()->{try{m.open(first,false);}catch(Exception e){throw new RuntimeException(e);}});idle(m);
            panChecks(m);
            inlineTyping(m);
            require(Arrays.equals(first,m.data),"Inline undo changed document");
            runOnMainSync(()->{m.select("Add text");m.type(64,200,new float[]{.1f,.52f});m.entry.setText("Added label");m.flags=15;m.finishTyping(null);});idle(m);
            require(m.past.size()==1&&m.tool.equals("Add text"),"repeat text");
            runOnMainSync(()->m.travel(m.past,m.future));idle(m);
            require(Arrays.equals(first,m.data),"undo");runOnMainSync(()->m.travel(m.future,m.past));idle(m);
            try(PDDocument doc=PDDocument.load(m.data)){
                require(Pdf.strings(doc.getPage(0),-1,null,doc).contains("Added label"),"redo");
            }
            JSONArray rows=new JSONArray("[[\"Item\",\"Amount\"],[\"Paper\",\"20\"]]");
            byte[] table=Tables.write(m.data,0,-1,rows);rows.getJSONArray(1).put(1,"70");
            table=Tables.write(table,0,0,rows);
            try(PDDocument doc=PDDocument.load(table)){
                require(Tables.entries(doc.getPage(0)).get(0).cells.toString().equals(rows.toString()),"Table roundtrip");
            }
            try(PDDocument doc=PDDocument.load(table)){
                TextHit.Run line=TextHit.at(doc,0,new float[]{.1f,.18f},.01f);
                line.replace(doc,0,"Original line changed");
                try(PDDocument reopened=PDDocument.load(Pdf.save(doc))){
                    PDPage page=reopened.getPage(0);
                    require(Tables.entries(page).size()==1,"Native edit lost table");
                    Label added=Label.read(page).get(0);
                    require(added.text.equals("Added label")&&added.flags==15,"Native edit lost label style");
                    try(PDDocument removed=PDDocument.load(added.without(reopened,0))){
                        require(Tables.entries(removed.getPage(0)).size()==1&&Label.read(removed.getPage(0)).isEmpty(),"Remove label only");
                    }
                }
            }
            Bitmap photo=Bitmap.createBitmap(740,900,Bitmap.Config.ARGB_8888);
            Canvas c=new Canvas(photo);c.drawColor(Color.DKGRAY);Paint p=new Paint();p.setColor(Color.WHITE);c.drawRect(65,55,680,845,p);
            p.setColor(Color.BLACK);p.setTextSize(46);c.drawText("Printed page",120,200,p);
            float[] corners=Scan.detect(photo);
            require(corners[0]>55&&corners[0]<75,"corner detection");
            Steady gate=new Steady();
            require(!gate.ready(null,0)&&!gate.ready(corners,10),"No immediate capture");
            require(gate.ready(corners,1600)&&!gate.ready(corners,4000),"One capture per stable page");
            gate.ready(null,4100);gate.ready(null,4900);
            require(!gate.ready(corners,5100)&&gate.ready(corners,6700),"Rearm for next sheet");
            require(Scan.live(photo)!=null,"Live paper outline");
            Bitmap blank=Bitmap.createBitmap(100,120,Bitmap.Config.ARGB_8888);
            blank.eraseColor(Color.WHITE);require(Scan.live(blank)==null,"Blank frame cannot trigger auto scan");
            for(int filter=0;filter<6;filter++){
                Bitmap preview=Scan.correct(photo,corners,filter,false,300,400);
                require(preview.getWidth()==300&&preview.getHeight()==400,"Preview dimensions");
                if(filter==4)require(Color.red(preview.getPixel(5,5))==Color.blue(preview.getPixel(5,5)),"Grayscale");
                preview.recycle();
            }
            Sheet a=new Sheet(m,photo,corners);
            android.graphics.Bitmap pair=Sheet.layout(java.util.Arrays.asList(a,a),2,600);
            require(pair.getHeight()==849&&pair.getPixel(4,4)==Color.WHITE,"A4 card margins");
            pair.recycle();
            byte[] cards=Sheet.export(null,java.util.Arrays.asList(a,a),2,false);
            try(PDDocument doc=PDDocument.load(cards)){
                require(doc.getNumberOfPages()==1,"Two ID sides share one A4");
            }
            byte[] pages=Sheet.export(cards,java.util.Arrays.asList(a,a),0,false);
            try(PDDocument doc=PDDocument.load(pages)){
                require(doc.getNumberOfPages()==3,"Batch appended in one edit");
            }
            Sheet[] split=a.split(m);
            require(split[0].corners[2]==split[1].corners[0]&&split[1].corners[2]==corners[2],"Book seam");
            for(Sheet half:split)half.dispose();
            a.dispose();
            Bitmap clutter=photo.copy(Bitmap.Config.ARGB_8888,true);
            Paint bright=new Paint();bright.setColor(Color.WHITE);
            new Canvas(clutter).drawRect(2,2,38,38,bright);
            float[] stable=Scan.detect(clutter);
            require(Math.abs(stable[0]-65)<6&&Math.abs(stable[1]-55)<6,"Ignore disconnected bright objects");
            clutter.eraseColor(Color.rgb(222,222,222));
            new Canvas(clutter).drawRect(100,130,650,820,bright);
            float[] pale=Scan.detect(clutter);
            require(Math.abs(pale[0]-100)<6&&Math.abs(pale[1]-130)<6,"Low contrast paper edge");
            clutter.recycle();
            Bitmap clean=Scan.correct(photo,corners,0,false);
            require(clean.getPixel(10,10)==Color.WHITE,"paper background");
            byte[] scans=Pdf.photo(table,clean,false);
            byte[] smaller=Pdf.compress(scans,20000);
            try(PDDocument d=PDDocument.load(smaller)){
                require(d.getNumberOfPages()==2,"scan count");
                require(Pdf.strings(d.getPage(0),-1,null,d).contains("Added label"),"Compression lost text");
            }
            for(boolean ps:new boolean[]{true,false}){
                byte[] job=Printing.encode(clean,false,ps);
                require(job.length>500000&&job[0]==(ps?'%':27),"USB job");
            }
            result.putString("result","MH_NATIVE_PASS");
            finish(Activity.RESULT_OK,result);
        }catch(Throwable t){
            android.util.Log.e("MH_TEST","Failure",t);
            result.putString("failure",android.util.Log.getStackTraceString(t));
            finish(Activity.RESULT_CANCELED,result);
        }
    }
}