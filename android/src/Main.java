package com.mh.pdfeditor;

import android.app.*;
import android.os.*;
import android.content.*;
import android.view.*;
import android.widget.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.graphics.pdf.PdfRenderer;
import android.net.Uri;
import android.provider.MediaStore;
import android.text.*;
import java.util.*;
import java.io.*;
import java.util.concurrent.*;
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.multipdf.PDFMergerUtility;

public final class Main extends Activity {
    static final int RED=0xffd51e2c,INK=0xff152035,WHITE=0xffffffff,LIGHT=0xfffff1f2;
    static final int OPEN=1,SAVE=2,CAMERA=3,PHOTO=4,MERGE=5,MARK=6,SIGN_IMAGE=7;
    final ExecutorService executor=Executors.newSingleThreadExecutor();
    LinearLayout root,toolbar,options;TextView status,counter;FrameLayout stage;Paper paper;
    byte[] data;int page,count;String tool="View";boolean busy,dirty,letter;
    static final class Snapshot {
        final byte[] bytes;
        final int page;
        final long revision;
        Snapshot(Main m){bytes=m.data;page=m.page;revision=m.revision;}
    }
    ArrayDeque<Snapshot> past=new ArrayDeque<>(),future=new ArrayDeque<>();
    long revision,savedRevision,nextRevision;
    Uri currentFile;
    EditText entry;float[] origin;int face,flags;int size=16;
    int dp(float d){return Math.round(d*getResources().getDisplayMetrics().density);}
    int match=-1,wrap=-2;
    LinearLayout row(){
        LinearLayout v=new LinearLayout(this);v.setGravity(Gravity.CENTER_VERTICAL);return v;
    }
    LinearLayout col(){LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);return v;}
    void fill(LinearLayout v,View child){v.addView(child,new LinearLayout.LayoutParams(0,wrap,1));}
    GradientDrawable bg(int color,int r){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(r));return d;
    }
    TextView label(String t,int points,boolean bold){
        TextView v=new TextView(this);v.setText(t);v.setTextColor(INK);v.setTextSize(points);
        if(bold)v.setTypeface(Typeface.DEFAULT_BOLD);v.setGravity(Gravity.CENTER);return v;
    }
    Button button(String title,boolean red,Runnable job){
        Button b=new Button(this);b.setText(title);b.setTextSize(14);b.setAllCaps(false);
        b.setMinWidth(dp(44));b.setMinimumWidth(dp(44));b.setMinHeight(dp(46));b.setMinimumHeight(dp(46));
        b.setPadding(dp(10),dp(4),dp(10),dp(4));b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(red?WHITE:INK);
        b.setBackground(new RippleDrawable(android.content.res.ColorStateList.valueOf(0x22000000),bg(red?RED:WHITE,14),null));
        b.setOnClickListener(v->{if(!busy)job.run();});return b;
    }
    void tile(LinearLayout layout,String t,boolean red,Runnable action){
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(match,dp(54));p.topMargin=dp(10);
        Button b=button(t,red,action);b.setElevation(dp(1));layout.addView(b,p);
    }
    void info(String msg){Toast.makeText(this,msg,Toast.LENGTH_LONG).show();}
    interface Task<T>{T run()throws Exception;}
    interface Accept<T>{void use(T value)throws Exception;}
    <T> void work(String msg,Task<T> task,Accept<T> then){
        if(busy)return;
        busy=true;status.setText(msg);
        executor.execute(()->{
            try{
                T result=task.run();
                runOnUiThread(()->{if(isDestroyed())return;busy=false;status.setText("");
                    try{then.use(result);}catch(Exception e){failed(e);}});
            }catch(Exception|OutOfMemoryError e){runOnUiThread(()->failed(e));}
        });
    }
    void failed(Throwable t){
        if(studio!=null)studio.failed();
        busy=false;status.setText("Could not finish. Original unchanged.");
        android.util.Log.w("MHPDF","Operation failed: "+t.getClass().getSimpleName());
        info(t instanceof OutOfMemoryError?"Try a smaller document.":t.getMessage()==null?"Cannot process this file.":t.getMessage());
    }
    AppUpdate updates;
    Converters converters;
    final Design design=new Design(this);
    protected void onResume(){super.onResume();updates.resume();if(studio!=null&&studio.lens!=null)studio.lens.start();}
    protected void onPause(){if(studio!=null)studio.stop();updates.pause();super.onPause();}
    public void onCreate(Bundle b){
        super.onCreate(b);PDFBoxResourceLoader.init(getApplicationContext());
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        root=col();root.setBackgroundColor(Design.PAGE);getWindow().setStatusBarColor(Design.PAGE);getWindow().setNavigationBarColor(WHITE);setContentView(root);
        root.setOnApplyWindowInsetsListener((v,i)->{
            if(Build.VERSION.SDK_INT>=30){
                Insets a=i.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(a.left,a.top,a.right,a.bottom);
            }return i;
        });
        letter=getSharedPreferences("scanner",0).getBoolean("letter",false);
        converters=new Converters(this);updates=new AppUpdate(this);status=label("",13,false);status.setVisibility(View.GONE);status.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int a,int b,int c){}
            public void onTextChanged(CharSequence s,int a,int b,int c){status.setVisibility(s.length()==0?View.GONE:View.VISIBLE);}
            public void afterTextChanged(Editable e){}
        });home(b==null);
    }
    void reset(){
        root.removeAllViews();if(status.getParent()!=null)((ViewGroup)status.getParent()).removeView(status);
        status.setPadding(0,0,0,0);status.setText("");mark=null;entry=null;editing=null;unedited=null;label=null;labels.clear();
    }
    void home(boolean intro){
        copyName="MH-copy.pdf";reset();currentFile=null;data=null;dirty=false;page=count=0;past.clear();future.clear();paper=null;stage=null;
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);
        LinearLayout box=col();box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setPadding(dp(16),dp(10),dp(16),dp(18));
        design.surface(true);design.header(box,intro);
        box.addView(status,match,wrap);
        if(design.dense)converters.home(box);
        new Recent(this).show(box);
        if(!design.dense)converters.home(box);
        design.updateArea(box);
        scroll.addView(box);root.addView(scroll,match,match);
        if(intro&&android.animation.ValueAnimator.areAnimatorsEnabled()){
            for(int i=1;i<box.getChildCount();i++){
                View v=box.getChildAt(i);v.setAlpha(0);v.setTranslationY(dp(12));
                v.animate().alpha(1).translationY(0).setStartDelay(180+i*28L).setDuration(280).start();
            }
        }
    }
    void create(boolean sample){work("Creating…",()->Pdf.create(sample),b->{open(b,true);design.filename.setText(sample?"Sample PDF":"New PDF");});}
    void pick(int request){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE);
        i.setType(request==PHOTO?"image/*":"application/pdf");i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,request==MERGE||(request==PHOTO&&(studio==null||studio.available()>1)));
        startActivityForResult(i,request);
    }
    Studio studio;
    String copyName="MH-copy.pdf";
    void camera(){launch(0);}
    void launch(int mode){studio=new Studio(this);studio.begin(mode);}
    public void onRequestPermissionsResult(int id,String[] permissions,int[] results){
        super.onRequestPermissionsResult(id,permissions,results);
        if(id==77&&studio!=null&&studio.lens!=null){
            if(results.length>0&&results[0]==0)studio.lens.start();
            else info("Camera disabled. You can still import photos.");
        }
    }
    void externalCamera(){
        try{
            File f=Capture.file(this);
            if(f.exists()&&!f.delete())throw new IOException("Camera storage is busy.");
            Intent i=new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT,Capture.URI);
            i.setClipData(ClipData.newRawUri("Capture",Capture.URI));i.addFlags(3);startActivityForResult(i,CAMERA);
        }catch(Exception e){failed(e);}
    }
    byte[] read(Uri uri)throws IOException{
        try(InputStream in=getContentResolver().openInputStream(uri);ByteArrayOutputStream b=new ByteArrayOutputStream()){
            if(in==null)throw new IOException("File unavailable. Use Open PDF to select it again.");
            byte[] buf=new byte[32768];int n;
            while((n=in.read(buf))!=-1){if(b.size()+n>50000000)throw new IOException("Choose a file under 50 MB.");b.write(buf,0,n);}
            return b.toByteArray();
        }
    }
    protected void onActivityResult(int id,int code,Intent result){
        super.onActivityResult(id,code,result);
        if(id>=Converters.IMAGE&&id<=Converters.SAVE){converters.result(id,code,result);return;}
        if(id==CAMERA)revokeUriPermission(Capture.URI,3);
        if(code!=RESULT_OK)return;
        Uri uri=result==null?null:result.getData();
        if(id==SIGN_IMAGE&&uri!=null&&data!=null){
            work("Preparing signature…",()->{
                Bitmap raw=Scan.read(this,uri);
                try{return SignatureMark.clean(raw);}finally{raw.recycle();}
            },ink->startMark(ink,new float[]{.5f,.5f}));
            return;
        }
        if(id==SAVE&&uri!=null){
            work("Saving copy…",()->{try(OutputStream out=getContentResolver().openOutputStream(uri,"wt")){if(out==null)throw new IOException("Choose a different save location.");out.write(data);}return new Recent(this).name(uri);},
                name->{currentFile=null;savedRevision=revision;dirty=false;design.filename.setText(name);design.state();info("Copy saved");new Recent(this).remember(uri,name);});
        }else if((id==OPEN||id==MARK)&&uri!=null){
            Recent recent=new Recent(this);
            work("Opening…",()->new AbstractMap.SimpleEntry<>(read(uri),recent.name(uri)),pair->{
                open(pair.getKey(),false,recent.pageOf(uri));design.filename.setText(pair.getValue());recent.remember(uri,pair.getValue());
                if(id==MARK)new Workspace(this).watermark();
            });
        }
        else if(id==CAMERA||id==PHOTO){
            if(studio==null)studio=new Studio(this);
            if(id==CAMERA)studio.process(()->Scan.read(this,Capture.URI),false);
            else studio.importPhotos(result);
        }else if(id==MERGE&&result!=null){
            ClipData chosen=result.getClipData();
            if(chosen==null||chosen.getItemCount()<2){info("Select at least two PDFs together.");return;}
            work("Combining…",()->{
                try(PDDocument d=new PDDocument()){
                    PDFMergerUtility merger=new PDFMergerUtility();
                    for(int i=0;i<chosen.getItemCount();i++)try(PDDocument part=PDDocument.load(read(chosen.getItemAt(i).getUri()))){
                        merger.appendDocument(d,part);
                    }
                    return Pdf.save(d);
                }
            },this::choosePages);
        }
    }
    void choosePages(byte[] bytes)throws Exception{
        int n;try(PDDocument d=PDDocument.load(bytes)){n=d.getNumberOfPages();}
        String[] names=new String[n];boolean[] keep=new boolean[n];
        for(int i=0;i<n;i++){names[i]="Page "+(i+1);keep[i]=true;}
        new AlertDialog.Builder(this).setTitle("Choose pages to keep").setMultiChoiceItems(names,keep,(d,i,on)->keep[i]=on)
          .setNegativeButton("Cancel",null).setPositiveButton("Merge",(dialog,which)->work("Merging…",()->{
              try(PDDocument doc=PDDocument.load(bytes)){
                  for(int i=n-1;i>=0;i--)if(!keep[i])doc.removePage(i);
                  if(doc.getNumberOfPages()==0)throw new IOException("Choose at least one page.");
                  return Pdf.save(doc);
              }
          },b->open(b,true))).show();
    }
    void scan(Bitmap img,boolean letter){
        work("Preparing scan…",()->Pdf.photo(data,img,letter),b->{img.recycle();if(data==null)open(b,true);else apply(b,pageCount(b)-1);});
    }
    int pageCount(byte[] bytes)throws IOException{try(PDDocument d=PDDocument.load(bytes)){return d.getNumberOfPages();}}
    void open(byte[] bytes,boolean changed)throws Exception{open(bytes,changed,0);}
    void open(byte[] bytes,boolean changed,int start)throws Exception{
        int n=pageCount(bytes);if(n==0)throw new IOException("No pages.");
        reset();currentFile=null;count=n;data=bytes;dirty=changed;page=Math.max(0,Math.min(start,n-1));tool="View";
        past.clear();future.clear();revision=nextRevision=0;savedRevision=changed?-1:0;
        design.surface(false);design.top();
        stage=new FrameLayout(this);stage.setBackgroundColor(0xffe5e8ef);
        paper=new Paper();stage.addView(paper,match,match);root.addView(stage,new LinearLayout.LayoutParams(match,0,1));
        root.addView(status,match,wrap);
        options=row();root.addView(options);
        design.pager();
        toolbar=row();toolbar.setBackgroundColor(WHITE);
        toolbar.setPadding(dp(5),dp(5),dp(5),dp(6));root.addView(toolbar,match,wrap);
        status.setTextColor(Design.GRAY);status.setPadding(dp(6),dp(4),dp(6),dp(4));
        options.setBackgroundColor(WHITE);
        tools();render();
    }
    void tools(){
        toolbar.removeAllViews();
        String markup=tool.equals("Highlight")||tool.equals("Comment")?tool:"Draw";
        for(String mode:new String[]{"View","Add text","Edit text",markup,"Sign"})
            fill(toolbar,design.tool(mode));
    }
    SignatureMark mark;
    void signatureOptions(){
        options.removeAllViews();
        if(!tool.equals("Sign"))return;
        status.setText("Choose a signature or tap one to move it");
        Button draw=button("Draw signature",false,()->Notes.pad(this,new float[]{.5f,.5f}));
        draw.setCompoundDrawables(design.glyph(R.drawable.mh_signature,RED,20),null,null,null);
        fill(options,draw);
        fill(options,button("From image",true,()->startActivityForResult(
            new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*").addCategory(Intent.CATEGORY_OPENABLE),SIGN_IMAGE)));
    }
    void startMark(Bitmap ink,float[] pos){
        SignatureMark next=new SignatureMark(ink);
        next.place(paper.rect,pos[0],pos[1],.30f);next.show(this);
    }
    void signAt(float[] pt){
        work("Selecting…",()->{
            try(PDDocument doc=PDDocument.load(data)){
                SignatureMark old=SignatureMark.hit(doc,page,pt[0],pt[1]);
                if(old!=null)old.preview=renderPage(this,old.write(doc,page,true),page,2100);
                return old;
            }
        },old->{if(old!=null)old.show(this);else Notes.pad(this,pt);});
    }
    void select(String m){
        switch(m){
            case "Scan":camera();return;
            case "Compress":compress();return;
            case "Rotate":modify(()->{try(PDDocument d=PDDocument.load(data)){
                PDPage p=d.getPage(page);p.setRotation((p.getRotation()+90)%360);return Pdf.save(d);}});return;

            case "Table":Tables.choose(this);return;
            default:tool=m;tools();signatureOptions();if(m.equals("Sign"))return;status.setText(m.equals("Edit text")?"Tap a text line to edit":m.equals("Add text")?"Tap a blank spot to type or a label to revise it":m.equals("Comment")?"Tap the page to add a comment":"");
        }
    }
    void more(){finishTyping(()->new Workspace(this).tools());}
    static Bitmap renderPage(Context c,byte[] bytes,int n,int edge)throws IOException{
        return renderPage(c,bytes,n,edge,null);
    }
    static Bitmap renderPage(Context c,byte[] bytes,int n,int edge,int[] dimensions)throws IOException{
        File f=File.createTempFile("render",".pdf",c.getCacheDir());
        try{
            try(FileOutputStream out=new FileOutputStream(f)){out.write(bytes);}
            try(ParcelFileDescriptor fd=ParcelFileDescriptor.open(f,ParcelFileDescriptor.MODE_READ_ONLY);
                PdfRenderer renderer=new PdfRenderer(fd);PdfRenderer.Page p=renderer.openPage(n)){
                if(dimensions!=null)dimensions[0]=p.getWidth();
                float scale=(float)edge/Math.max(p.getWidth(),p.getHeight());
                Bitmap b=Bitmap.createBitmap(Math.max(1,Math.round(p.getWidth()*scale)),Math.max(1,Math.round(p.getHeight()*scale)),Bitmap.Config.ARGB_8888);
                b.eraseColor(Color.WHITE);p.render(b,null,null,PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);return b;
            }
        }finally{if(!f.delete())f.deleteOnExit();}
    }
    void render(){render(null);}
    void render(Runnable after){
        design.state();counter.setText((page+1)+" / "+count);
        int[] width=new int[1];
        work("Loading…",()->{
            if(mayHaveLabels(data)){
                try(PDDocument doc=PDDocument.load(data)){labels=Label.read(doc.getPage(page));}
            }else labels=new ArrayList<>();
            return renderPage(this,data,page,2100,width);
        },image->{
            paper.points=width[0];
            paper.bitmap=image;paper.fit();
            if(currentFile!=null&&!dirty)new Recent(this).position(currentFile,page);
            if(after!=null)after.run();
        });
    }
    void go(int delta){finishTyping(()->{if(page+delta>=0&&page+delta<count){page+=delta;render();}});}
    void save(){
        startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/pdf")
          .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,copyName),SAVE);
    }
    void modify(Task<byte[]> change){work("Applying…",change,b->apply(b,page));}
    void apply(byte[] b,int index)throws Exception{apply(b,index,null);}
    void apply(byte[] b,int index,Runnable after)throws Exception{
        int n=pageCount(b);
        past.push(new Snapshot(this));long total=0;for(Snapshot x:past)total+=x.bytes.length;
        while(past.size()>1&&(past.size()>20||total>50000000))total-=past.removeLast().bytes.length;
        future.clear();revision=++nextRevision;dirty=true;data=b;page=index;count=n;render(after);
    }
    void travel(ArrayDeque<Snapshot> from,ArrayDeque<Snapshot> to){
        if(entry!=null||mark!=null){discard();return;}
        if(from.isEmpty())return;
        try{
            Snapshot target=from.peek();
            int n=pageCount(target.bytes);
            to.push(new Snapshot(this));from.pop();
            data=target.bytes;count=n;page=Math.min(target.page,count-1);
            revision=target.revision;dirty=revision!=savedRevision;render();
        }
        catch(Exception e){failed(e);}
    }
    void leave(){
        if(mark!=null){discard();return;}
        if(dirty||entry!=null)new AlertDialog.Builder(this).setTitle("Discard unsaved changes?").setNegativeButton("Keep editing",null)
          .setPositiveButton("Discard",(d,i)->home(false)).show();else home(false);
    }
    public void onBackPressed(){if(busy)return;if(entry!=null||mark!=null)discard();else if(data!=null)leave();else super.onBackPressed();}
    protected void onDestroy(){if(studio!=null)studio.dialog.dismiss();updates.stop();executor.shutdownNow();super.onDestroy();}
    TextHit.Run editing;
    Label label;
    List<Label> labels=new ArrayList<>();
    static boolean mayHaveLabels(byte[] pdf){
        // Stream dictionaries are uncompressed. Avoid a second PDF parse on ordinary files.
        byte[] key="/MHLabel".getBytes(java.nio.charset.StandardCharsets.US_ASCII);
        outer:for(int i=pdf.length-key.length;i>=0;i--){
            if(pdf[i]!=key[0])continue;
            for(int j=1;j<key.length;j++)if(pdf[i+j]!=key[j])continue outer;
            return true;
        }
        return false;
    }
    void textTap(float[] pt){
        for(int i=labels.size()-1;i>=0;i--){
            Label target=labels.get(i);
            if(!target.contains(pt))continue;
            work("Opening text…",()->{
                try(PDDocument d=PDDocument.load(data)){return renderPage(this,target.without(d,page),page,2100);}
            },preview->{
                label=target;unedited=paper.bitmap;paper.bitmap=preview;paper.invalidate();
                face=target.face;flags=target.flags;size=target.size;
                type(0,0,new float[]{target.x,target.y});
                entry.setText(target.text);
                entry.post(()->{
                    if(label!=target||entry==null||entry.getLayout()==null)return;
                    entry.setSelection(entry.getOffsetForPosition((pt[0]-target.x)*paper.rect.width(),(pt[1]-target.y)*paper.rect.height()));
                });
            });
            return;
        }
        if(tool.equals("Edit text"))editAt(pt);else type(0,0,pt);
    }
    Bitmap unedited;
    void discard(){
        if(mark!=null){
            if(unedited!=null)paper.bitmap=unedited;
            unedited=null;mark=null;paper.invalidate();signatureOptions();design.state();return;
        }
        if(editing!=null||label!=null){label=null;paper.bitmap=unedited;unedited=null;editing=null;}
        if(entry!=null)stage.removeView(entry);entry=null;paper.invalidate();signatureOptions();design.state();
    }
    void type(float x,float y,float[] pos){
        origin=pos;
        entry=new EditText(this);
        entry.setBackground(null);entry.setPadding(0,0,0,0);
        entry.setTextColor(INK);entry.setIncludeFontPadding(false);
        entry.setMinWidth(dp(4));entry.setMinimumWidth(dp(4));entry.setMinimumHeight(0);
        entry.setGravity(Gravity.TOP|Gravity.LEFT);entry.setMaxLines(5);
        entry.setHorizontallyScrolling(true);
        entry.setFilters(new InputFilter[]{new InputFilter.LengthFilter(600)});
        stage.addView(entry,new FrameLayout.LayoutParams(wrap,wrap));
        entry.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{if(v==entry)placeCaret();});
        entry.requestFocus();style();design.state();
        if(editing==null)fill(options,button("Font",false,this::styles));fill(options,button("Cancel",false,this::discard));
        fill(options,button("Done",true,()->finishTyping(null)));
        entry.post(()->{if(entry!=null)getSystemService(android.view.inputmethod.InputMethodManager.class).showSoftInput(entry,0);});
    }
    void placeCaret(){
        if(entry==null||paper.points<=0||paper.rect.isEmpty())return;
        RectF r=paper.rect;
        float pixels=(editing==null?size:editing.size)*r.width()/paper.points;
        if(Math.abs(entry.getTextSize()-pixels)>.01f){
            entry.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,pixels);
            entry.setLineSpacing(pixels*1.3f-entry.getPaint().getFontMetricsInt(null),1f);
        }
        float x=r.left+r.width()*origin[0],y=r.top+r.height()*origin[1];
        entry.setX(editing==null?Math.min(x,r.right-entry.getWidth()):x);
        entry.setY(y+pixels-entry.getBaseline());
    }
    void style(){
        entry.setTypeface(Typeface.create(new String[]{"sans-serif","serif","monospace"}[face],flags&3));
        placeCaret();
        entry.setPaintFlags((entry.getPaintFlags()&~(Paint.UNDERLINE_TEXT_FLAG|Paint.STRIKE_THRU_TEXT_FLAG))|
          ((flags&4)>0?Paint.UNDERLINE_TEXT_FLAG:0)|((flags&8)>0?Paint.STRIKE_THRU_TEXT_FLAG:0));
    }
    void styles(){
        LinearLayout box=col();
        Spinner family=new Spinner(this);family.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"Helvetica","Times","Courier"}));
        family.setSelection(face);box.addView(family);
        NumberPicker pt=new NumberPicker(this);pt.setMinValue(6);pt.setMaxValue(72);pt.setValue(size);box.addView(pt);
        CheckBox[] checks=new CheckBox[4];
        for(int i=0;i<4;i++){checks[i]=new CheckBox(this);checks[i].setText(new String[]{"Bold","Italic","Underline","Strikethrough"}[i]);checks[i].setChecked((flags&(1<<i))!=0);box.addView(checks[i]);}
        new AlertDialog.Builder(this).setTitle("Text style").setView(box).setPositiveButton("Apply",(d,i)->{
            size=pt.getValue();face=family.getSelectedItemPosition();flags=0;
            for(int j=0;j<4;j++)if(checks[j].isChecked())flags|=1<<j;style();
        }).setNegativeButton("Cancel",null).show();
    }
    void finishTyping(Runnable after){
        if(mark!=null){
            if(after!=null){info("Apply or cancel your signature first.");return;}
            SignatureMark chosen=mark;
            work("Applying signature…",()->{
                try(PDDocument doc=PDDocument.load(data)){return chosen.write(doc,page,false);}
            },b->commitText(b,()->info("Signature applied. Tap it with Sign to move it.")));
            return;
        }
        if(editing!=null){
            TextHit.Run run=editing;
            String next=entry.getText().toString();
            if(next.equals(run.text)){discard();if(after!=null)after.run();return;}
            work("Updating text…",()->{
                try(PDDocument d=PDDocument.load(data)){run.replace(d,page,next);return Pdf.save(d);}
            },bytes->commitText(bytes,after));
            return;
        }
        Label target=label;
        if(target!=null&&entry.length()==0){
            work("Removing text…",()->{
                try(PDDocument d=PDDocument.load(data)){return target.without(d,page);}
            },b->commitText(b,after));return;
        }
        if(target!=null&&target.text.contentEquals(entry.getText())&&face==target.face&&flags==target.flags&&size==target.size){
            discard();if(after!=null)after.run();return;
        }
        if(entry==null||entry.getText().length()==0){discard();if(after!=null)after.run();return;}
        String text=entry.getText().toString();
        Paint paint=new Paint(entry.getPaint());paint.setTextSize(size*3);paint.setColor(INK);
        work("Adding text…",()->{
            Bitmap fallback=null;
            if(!text.matches("[ -~\n]+")){
                String[] rows=text.split("\n",-1);float width=1;
                for(String row:rows)width=Math.max(width,paint.measureText(row));
                if(width>3000||rows.length*size>900)throw new IOException("Split this text into shorter lines.");
                fallback=Bitmap.createBitmap((int)width+12,(int)(rows.length*size*4.5)+8,Bitmap.Config.ARGB_8888);
                Canvas c=new Canvas(fallback);
                for(int i=0;i<rows.length;i++)c.drawText(rows[i],4,3.3f*size+i*4.5f*size,paint);
            }
            byte[] base=data;
            if(target!=null)try(PDDocument d=PDDocument.load(data)){base=target.without(d,page);}
            return Pdf.mark(base,page,Collections.singletonList(origin),text,face,flags,size,false,fallback);
        },b->commitText(b,after));
    }
    void commitText(byte[] bytes,Runnable after)throws Exception{
        float zoom=paper.zoom,dx=paper.dx,dy=paper.dy;
        discard();
        apply(bytes,page,()->{
            paper.zoom=zoom;paper.dx=dx;paper.dy=dy;paper.invalidate();
            if(after!=null)after.run();
        });
    }
    void editAt(float[] pt){
        float tolerance=dp(9)/paper.rect.width();
        work("Reading text…",()->{
            try(PDDocument d=PDDocument.load(data)){
                TextHit.Run run=TextHit.at(d,page,pt,tolerance);
                if(run!=null){
                    run.replace(d,page,"");
                    run.preview=renderPage(this,Pdf.save(d),page,2100);
                }
                return run;
            }
        },run->{
            if(run==null){status.setText("Tap selectable text. Scans need OCR.");return;}
            editing=run;unedited=paper.bitmap;paper.bitmap=run.preview;paper.invalidate();
            type(0,0,new float[]{run.box.left,run.box.top});
            entry.setSingleLine(true);
            entry.setFilters(new InputFilter[]{new InputFilter.LengthFilter(Math.max(600,run.text.length()))});
            entry.setTextColor(run.color);
            entry.setTypeface(Typeface.create(run.font.startsWith("Times")?"serif":run.font.startsWith("Courier")?"monospace":"sans-serif",
                (run.font.contains("Bold")?1:0)|(run.font.contains("Italic")||run.font.contains("Oblique")?2:0)));
            entry.setPaintFlags(entry.getPaintFlags()&~(Paint.UNDERLINE_TEXT_FLAG|Paint.STRIKE_THRU_TEXT_FLAG));
            entry.setText(run.text);entry.setSelectAllOnFocus(false);
            float dx=(pt[0]-run.box.left)*paper.rect.width();
            int offset=entry.getPaint().breakText(run.text,true,Math.max(0,dx),null);
            entry.setSelection(Math.min(offset,run.text.length()));placeCaret();
        });
    }
    void compress(){
        LinearLayout box=col();EditText amount=new EditText(this);amount.setHint("Maximum size");amount.setText("200");
        amount.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL);box.addView(amount);
        Spinner units=new Spinner(this);units.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"KB","MB"}));box.addView(units);
        new AlertDialog.Builder(this).setTitle("Compress PDF").setMessage("Current size: "+data.length+" bytes. Keeps text and layout. Pictures may lose detail.").setView(box)
        .setNegativeButton("Cancel",null).setPositiveButton("Compress",(dlg,i)->{
            try{
                long max=(long)(Double.parseDouble(amount.getText().toString())*(units.getSelectedItemPosition()==0?1000:1000000));
                work("Compressing…",()->Pdf.compress(data,max),b->{
                    info((b.length<=max?"Within target: ":"Above target: ")+b.length+" bytes");
                    if(b.length<data.length)apply(b,page);
                });
            }catch(NumberFormatException e){info("Enter a valid number.");}
        }).show();
    }
    final class Paper extends View {
        int points;
        Bitmap bitmap;float zoom=1,dx,dy,lastX,lastY;
        boolean multi,dragging;
        final int slop=ViewConfiguration.get(Main.this).getScaledTouchSlop();
        RectF rect=new RectF();Paint paint=new Paint(3);ArrayList<float[]> path=new ArrayList<>();
        ScaleGestureDetector scale=new ScaleGestureDetector(Main.this,new ScaleGestureDetector.SimpleOnScaleGestureListener(){
            public boolean onScale(ScaleGestureDetector d){
                float next=Math.max(1,Math.min(5,zoom*d.getScaleFactor())),f=next/zoom;
                dx=dx*f+(1-f)*(d.getFocusX()-getWidth()/2f);dy=dy*f+(1-f)*(d.getFocusY()-getHeight()/2f);zoom=next;invalidate();return true;
            }
        });
        Paper(){super(Main.this);}
        void fit(){zoom=1;dx=dy=0;path.clear();invalidate();}
        float clamp(float v,float limit){return Math.min(limit,Math.max(-limit,v));}
        protected void onDraw(Canvas c){
            if(bitmap==null)return;
            float ratio=zoom*Math.min((getWidth()-dp(24f))/(float)bitmap.getWidth(),(getHeight()-dp(24f))/(float)bitmap.getHeight());
            float w=bitmap.getWidth()*ratio,h=bitmap.getHeight()*ratio;
            dx=clamp(dx,Math.max(0,(w-getWidth())/2));dy=clamp(dy,Math.max(0,(h-getHeight())/2));
            rect.set(0,0,w,h);rect.offset((getWidth()-w)/2+dx,(getHeight()-h)/2+dy);
            if(entry!=null){
                float x=rect.left+w*origin[0],y=rect.top+h*origin[1];
                float bottom=Math.max(0,getHeight()-Math.max(entry.getHeight(),size*w/points)-dp(4));
                rect.offset(Math.max(0,Math.min(x,getWidth()-entry.getWidth()))-x,
                    Math.max(0,Math.min(y,bottom))-y);
                placeCaret();
            }
            for(int edge=5;edge>0;edge--){
                paint.setColor(0x05091e41);float e=dp(edge);
                c.drawRoundRect(rect.left-e,rect.top-e+dp(3),rect.right+e,rect.bottom+e+dp(3),e,e,paint);
            }
            paint.setColor(Color.WHITE);c.drawBitmap(bitmap,null,rect,paint);
            if(this==paper&&mark!=null)mark.draw(c,Main.this,rect);
            if(path.size()>1){
                boolean mark=tool.equals("Highlight");paint.setColor(mark?0x66ffca00:0xff1e3788);
                paint.setStrokeWidth(dp(mark?10:2));
                for(int i=1;i<path.size();i++){
                    float[] a=path.get(i-1),b=path.get(i);
                    c.drawLine(rect.left+a[0]*w,rect.top+a[1]*h,rect.left+b[0]*w,rect.top+b[1]*h,paint);
                }
            }
        }
        public boolean onTouchEvent(MotionEvent e){
            if(bitmap==null||busy)return true;
            int act=e.getActionMasked();float x=e.getX(),y=e.getY();
            if(act==MotionEvent.ACTION_DOWN){
                lastX=x;lastY=y;multi=false;dragging=false;path.clear();
            }
            int fingers=e.getPointerCount();
            if(fingers>1){
                // Translate the old focal point before scaling around the new one.
                float cx=0,cy=0;
                int skip=act==MotionEvent.ACTION_POINTER_UP?e.getActionIndex():-1;
                for(int i=0;i<fingers;i++)if(i!=skip){cx+=e.getX(i);cy+=e.getY(i);}
                int count=skip<0?fingers:fingers-1;
                cx/=count;cy/=count;
                if(multi&&act==MotionEvent.ACTION_MOVE){dx+=cx-lastX;dy+=cy-lastY;}
                lastX=cx;lastY=cy;multi=true;path.clear();invalidate();
            }
            scale.onTouchEvent(e);
            if(act==MotionEvent.ACTION_CANCEL){path.clear();invalidate();return true;}
            if(fingers>1)return true;
            if(this==paper&&mark!=null&&!multi){
                mark.touch(Main.this,act,x,y);return true;
            }
            boolean ink=this==paper&&(tool.equals("Draw")||tool.equals("Highlight"));
            if(multi||!ink){
                if(act==MotionEvent.ACTION_MOVE||act==MotionEvent.ACTION_UP){
                    if(!multi&&!dragging&&Math.hypot(x-lastX,y-lastY)<=slop){
                        if(act==MotionEvent.ACTION_MOVE)return true;
                    }else{
                        dragging=true;
                        dx+=x-lastX;dy+=y-lastY;lastX=x;lastY=y;invalidate();return true;
                    }
                }
                if(multi||dragging)return true;
            }
            if(this!=paper)return true;
            float[] pt={(x-rect.left)/rect.width(),(y-rect.top)/rect.height()};
            if(rect.contains(x,y)){
                if(tool.equals("Comment")&&act==1)Notes.add(Main.this,pt);
                if(tool.equals("Sign")&&act==1)signAt(pt);
                if((tool.equals("Edit text")||tool.equals("Add text"))&&act==1)finishTyping(()->textTap(pt));
                if((tool.equals("Draw")||tool.equals("Highlight"))&&(act==0||act==2)){path.add(pt);invalidate();}
            }
            if(act==1&&path.size()>1){
                List<float[]> stroke=new ArrayList<>(path);path.clear();
                modify(()->Pdf.mark(data,page,stroke,null,0,0,0,tool.equals("Highlight"),null));
            }
            lastX=x;lastY=y;return true;
        }
    }
}