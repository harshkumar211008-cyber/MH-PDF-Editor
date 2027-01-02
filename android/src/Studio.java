package com.mh.pdfeditor;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.io.*;

final class Studio {
    static final String[] MODES={"Documents","Single side","ID card","Passport","Collage"};
    static final String[] FILTERS={"B&W","Magic color","Original","Lighten","Grayscale","No shadow"};
    final Main m;
    final Dialog dialog;
    final ArrayList<Sheet> pages=new ArrayList<>();
    LinearLayout box;
    Lens lens;
    int mode,index,replace=-1,quality=2;
    boolean fit;
    static final String[] QUALITY={"Compact · 100 dpi","Balanced · 150 dpi","Print · 200 dpi"};
    TextView progress;
    boolean all,layout,auto=true,grid;
    String name=new java.text.SimpleDateFormat("'Scan' yyyy-MM-dd HH.mm",Locale.ROOT).format(new Date());
    Studio(Main main){
        m=main;dialog=new Dialog(m,android.R.style.Theme_Material_NoActionBar);
        dialog.setCanceledOnTouchOutside(false);dialog.setCancelable(false);
        dialog.setOnKeyListener((d,key,e)->{
            if(key!=KeyEvent.KEYCODE_BACK)return false;
            if(e.getAction()==KeyEvent.ACTION_UP&&!m.busy)back();return true;
        });
        dialog.setOnDismissListener(d->{stop();history.close(pages);if(m.studio==this)m.studio=null;});
    }
    static void shortcuts(Main m){
        LinearLayout content=m.col();ScrollView scroll=new ScrollView(m);scroll.addView(content);
        content.setPadding(m.dp(14),0,m.dp(14),m.dp(12));
        AlertDialog menu=new AlertDialog.Builder(m).setTitle("Scan & process").setView(scroll)
            .setNegativeButton("Close",null).create();
        String[] names={"Scan documents","Single side","ID card","Passport","Collage","Import photos",
            "Open PDF","Merge PDFs","PDF compression","Book","PDF watermark"};
        int[] icons={R.drawable.mh_scanline,R.drawable.mh_fileimage,R.drawable.mh_files,R.drawable.mh_files,
            R.drawable.mh_images,R.drawable.mh_images,R.drawable.mh_folderopen,R.drawable.mh_filestack,
            R.drawable.mh_shrink,R.drawable.mh_files,R.drawable.mh_filedown};
        for(int[] group:new int[][]{{0,9,1,2,3,5},{6,4,10,7,8}}){
            m.design.title(content,group[0]==0?"Scan":"Process files");
            LinearLayout row=null;
            for(int k=0;k<group.length;k++){
                if(k%2==0){row=m.row();content.addView(row);m.design.vertical(content,7);}
                else m.design.space(row,7);
                int i=group[k];
                m.fill(row,m.design.card(names[i],icons[i],group[0]==0?Design.BLUE:Design.VIOLET,()->{
                    menu.dismiss();
                    if(i==5)m.pick(Main.PHOTO);
                    else if(i==6)m.pick(Main.OPEN);
                    else if(i==7)m.pick(Main.MERGE);
                    else if(i==8)m.converters.pick(Converters.PDF,false);
                    else if(i==9){m.info("Capture both pages, then tap Split book in review.");m.launch(0);}
                    else if(i==10)m.pick(Main.MARK);
                    else m.launch(i);
                }));
            }
        }
        menu.show();
    }
    void templates(){
        LinearLayout tabs=m.row();
        for(int i=1;i<=3;i++){
            int type=i;
            m.fill(tabs,button(MODES[i],mode==i,()->begin(type)));
        }
        box.addView(tabs);
    }
    void stop(){if(lens!=null)lens.stop();}
    void back(){
        if(pages.isEmpty()){dialog.dismiss();return;}
        if(lens!=null){replace=-1;review();return;}
        new AlertDialog.Builder(m).setTitle("Discard this scan?").setMessage("Your PDF will stay unchanged.")
            .setNegativeButton("Keep editing",null).setPositiveButton("Discard",(d,i)->dialog.dismiss()).show();
    }
    void reset(){
        stop();lens=null;
        box=m.col();box.setBackgroundColor(0xff101722);
        box.setPadding(m.dp(8),m.dp(4),m.dp(8),m.dp(8));
        box.setOnApplyWindowInsetsListener((v,in)->{
            if(android.os.Build.VERSION.SDK_INT>=30){
                Insets a=in.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(a.left+m.dp(8),a.top,a.right+m.dp(8),a.bottom+m.dp(6));
            }return in;
        });
        dialog.setContentView(box);dialog.show();
        dialog.getWindow().setLayout(-1,-1);
    }
    TextView label(String title){
        TextView t=m.label(title,14,true);t.setTextColor(Color.WHITE);t.setPadding(6,8,6,8);return t;
    }
    Button button(String title,boolean selected,Runnable job){
        Button b=m.button(title,selected,job);b.setTextSize(13);b.setTextColor(Color.WHITE);
        b.setMinHeight(m.dp(48));b.setPadding(m.dp(5),0,m.dp(5),0);
        b.setSelected(selected);b.setStateListAnimator(null);
        m.design.background(b,selected?Main.RED:Color.TRANSPARENT,14,false);
        if(title.equals("Delete"))b.setTextColor(0xffff909c);
        return b;
    }
    void action(LinearLayout row,String title,Runnable job){m.fill(row,button(title,false,job));}
    void center(View v){box.addView(v,new LinearLayout.LayoutParams(-1,0,1));}
    int max(){return new int[]{30,1,2,1,4}[mode];}
    void begin(int type){
        mode=type;
        if(mode==0){capture(false);return;}
        reset();box.addView(label(MODES[mode]+"   /   A4"));
        center(new View(m){
            protected void onDraw(Canvas c){
                float w=Math.min(getWidth()*.86f,getHeight()*.64f),h=w*297/210;
                c.translate((getWidth()-w)/2,(getHeight()-h)/2);
                Paint p=new Paint(3);p.setColor(Color.WHITE);c.drawRect(0,0,w,h,p);
                for(int i=0;i<max();i++){
                    float x=mode==4?w*(i%2==0?.26f:.74f):w*.5f;
                    float y=mode==4?h*(i<2?.26f:.74f):mode==2?h*(i==0?.34f:.66f):h*.5f;
                    float dx=w*(mode==3?.298f:mode==4?.22f:.204f),dy=h*(mode==3?.296f:mode==4?.22f:.091f);
                    p.setColor(0xffffeaed);c.drawRoundRect(x-dx,y-dy,x+dx,y+dy,12,12,p);
                    p.setColor(Main.RED);p.setTextSize(w*.052f);p.setTextAlign(Paint.Align.CENTER);
                    c.drawText(mode==2?(i==0?"Front":"Back"):mode==4?""+(i+1):MODES[mode],x,y,p);
                }
            }
        });
        box.addView(label(mode==2?"Capture the front, then the back.":"Fit up to "+max()+" image"+(max()==1?"":"s")+" on one sheet."));
        if(mode!=4)templates();
        LinearLayout row=m.row();action(row,"Back",this::back);m.fill(row,button("Start scan",true,()->capture(false)));box.addView(row);
    }
    void permission(){
        if(m.checkSelfPermission(android.Manifest.permission.CAMERA)!=0)
            m.requestPermissions(new String[]{android.Manifest.permission.CAMERA},77);
        else if(lens!=null)lens.start();
    }
    void capture(boolean locked){
        reset();
        LinearLayout bar=m.row();box.addView(bar);
        action(bar,"Flash",()->lens.flash());
        action(bar,grid?"Grid on":"Grid",()->{grid=!grid;lens.grid=grid;lens.guide.invalidate();((Button)bar.getChildAt(1)).setText(grid?"Grid on":"Grid");});
        action(bar,auto?"Auto":"Manual",()->{auto=!auto;lens.automatic=auto;((Button)bar.getChildAt(2)).setText(auto?"Auto":"Manual");});
        action(bar,"Import",()->m.pick(Main.PHOTO));
        TextView hint=label("Allow camera access or import a photo");hint.setBackground(m.bg(0xb0000000,20));
        progress=hint;
        lens=new Lens(this,hint);lens.grid=grid;lens.automatic=auto;lens.gate.locked=locked;
        FrameLayout stage=new FrameLayout(m);center(stage);
        stage.addView(lens);stage.addView(lens.guide);
        stage.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{
            if(lens==null||lens.getParent()!=stage)return;
            float ratio=r-l>b-t?4f/3:3f/4;
            int w=Math.min(r-l,Math.round((b-t)*ratio)),h=Math.round(w/ratio);
            for(int i=0;i<2;i++)stage.getChildAt(i).setLayoutParams(new FrameLayout.LayoutParams(w,h,Gravity.CENTER));
        });
        stage.addView(hint,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER));
        box.addView(label(replace>=0?"Retake page "+(replace+1):mode==2?(pages.isEmpty()?"ID card · Front":"ID card · Back"):MODES[mode]));
        if(pages.isEmpty()&&mode==0&&m.getResources().getConfiguration().screenHeightDp>480)templates();
        LinearLayout controls=m.row();box.addView(controls);
        action(controls,pages.isEmpty()?"Close":"Back",this::back);
        Button shutter=button("●",true,()->lens.shoot());shutter.setTextSize(36);shutter.setContentDescription("Capture page");
        android.graphics.drawable.GradientDrawable ring=m.bg(Main.RED,36);
        ring.setStroke(m.dp(3),Color.WHITE);
        shutter.setBackground(new android.graphics.drawable.RippleDrawable(
            android.content.res.ColorStateList.valueOf(0x44ffffff),ring,null));
        shutter.setText("");controls.setPadding(0,m.dp(8),0,m.dp(4));
        controls.addView(shutter,m.dp(66),m.dp(66));
        if(pages.isEmpty())action(controls,"Photos",()->m.pick(Main.PHOTO));
        else{
            Button next=button("Review "+pages.size()+" ›",false,this::back);
            BitmapFactory.Options opts=new BitmapFactory.Options();opts.inSampleSize=16;
            Bitmap thumb=BitmapFactory.decodeFile(pages.get(index).file.getPath(),opts);
            if(thumb!=null){
                android.graphics.drawable.BitmapDrawable d=new android.graphics.drawable.BitmapDrawable(m.getResources(),thumb);
                d.setBounds(0,0,m.dp(30),m.dp(40));next.setCompoundDrawables(d,null,null,null);
            }
            m.fill(controls,next);
        }
        permission();
    }
    final ScanHistory history=new ScanHistory();
    int available(){return replace>=0?1:max()-pages.size();}
    void importPhotos(Intent data){
        ArrayList<android.net.Uri> selected=new ArrayList<>();
        ClipData clip=data==null?null:data.getClipData();
        if(clip!=null){
            for(int i=0;i<clip.getItemCount();i++)selected.add(clip.getItemAt(i).getUri());
        }else if(data!=null&&data.getData()!=null)selected.add(data.getData());
        if(selected.isEmpty()||selected.contains(null)||selected.size()>available()){
            m.info("Choose 1 to "+available()+" photos.");
            if(!dialog.isShowing())m.studio=null;
            return;
        }
        stop();
        if(!dialog.isShowing()){reset();progress=label("Importing photos…");center(progress);}
        m.work("Importing photos…",()->{
            ArrayList<Sheet> batch=new ArrayList<>();
            try{
                for(android.net.Uri uri:selected){
                    int n=batch.size()+1;
                    m.runOnUiThread(()->progress.setText("Reading photo "+n+" of "+selected.size()));
                    Bitmap bitmap=Scan.read(m,uri);
                    try{batch.add(new Sheet(m,bitmap,Scan.detect(bitmap)));}finally{bitmap.recycle();}
                }
                return batch;
            }catch(Exception|OutOfMemoryError failure){
                for(Sheet item:batch)item.dispose();
                if(failure instanceof java.io.IOException||failure instanceof SecurityException)
                    throw new java.io.IOException("Could not read photo "+(batch.size()+1)+" of "+selected.size()+
                        ". No photos added. Check access or select another image.",failure);
                throw failure;
            }
        },batch->{
            if(replace>=0)accept(batch.get(0));
            else{
                if(!pages.isEmpty())history.save(this);
                index=pages.size();
                if(all&&index>0)for(Sheet item:batch)item.filter=pages.get(0).filter;
                pages.addAll(batch);
            }
            layout=false;review();
        });
    }
    void accept(Sheet sheet){
        if(!pages.isEmpty())history.save(this);
        if(replace>=0){index=replace;sheet.filter=pages.get(index).filter;pages.set(index,sheet);replace=-1;}
        else{if(all&&!pages.isEmpty())sheet.filter=pages.get(0).filter;index=pages.size();pages.add(sheet);}
    }
    void shift(int delta){
        int dest=index+delta;
        if(dest<0||dest>=pages.size())return;
        history.save(this);Collections.swap(pages,index,dest);index=dest;layout=false;review();
    }
    void removeCurrent(){
        history.save(this);pages.remove(index);
        index=Math.max(0,index-1);layout=false;
        review();
    }
    void process(Main.Task<Bitmap> input,boolean camera){
        stop();
        if(progress!=null)progress.setText("Processing scan…");
        m.work("Reading page…",()->{
            Bitmap b=input.run();
            try{return new Sheet(m,b,Scan.detect(b));}finally{b.recycle();}
        },sheet->{
            boolean retake=replace>=0;
            accept(sheet);
            layout=false;
            if(camera&&!retake&&pages.size()<max())capture(true);else review();
        });
    }
    void move(int by){
        if(!m.busy&&index+by>=0&&index+by<pages.size()){index+=by;layout=false;review();}
    }
    void control(LinearLayout row,String name,boolean enabled,Runnable action){
        Button b=button(name,false,action);b.setEnabled(enabled);b.setAlpha(enabled?1:.38f);
        int icon=name.equals("Undo")?R.drawable.mh_undo2:name.equals("Redo")?R.drawable.mh_redo2:
            name.equals("Earlier")?R.drawable.mh_chevronleft:name.equals("Later")?R.drawable.mh_chevronright:R.drawable.mh_images;
        b.setCompoundDrawables(null,m.design.glyph(icon,Color.WHITE,18),null,null);
        b.setCompoundDrawablePadding(m.dp(2));b.setTextSize(12);
        row.addView(b,m.dp(69),m.dp(52));
    }
    void review(){
        reset();
        if(pages.isEmpty()){
            progress=label("No pages left. Restore the last scan or close this session.");center(progress);
            LinearLayout row=m.row();box.addView(row);
            action(row,"Close",this::back);
            m.fill(row,button("Undo",true,()->history.travel(this,false)));
            return;
        }
        Sheet s=pages.get(index);
        LinearLayout bar=m.row();box.addView(bar);
        Button close=button("×",false,this::back);
        close.setTextSize(23);close.setContentDescription("Leave review");bar.addView(close);
        Button title=button(name,false,this::rename);title.setSingleLine(true);title.setEllipsize(android.text.TextUtils.TruncateAt.END);
        title.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
        title.setTooltipText("Rename scan");title.setTextSize(15);
        m.fill(bar,title);bar.addView(button("Done",true,this::finish),m.dp(76),m.dp(48));
        HorizontalScrollView strip=new HorizontalScrollView(m);
        LinearLayout edits=m.row();strip.addView(edits);box.addView(strip);
        strip.setFillViewport(true);edits.setGravity(Gravity.CENTER);
        control(edits,"Undo",!history.past.isEmpty(),()->history.travel(this,false));
        control(edits,"Redo",!history.future.isEmpty(),()->history.travel(this,true));
        if(pages.size()>1){
            control(edits,"Earlier",index>0,()->shift(-1));
            control(edits,"Later",index+1<pages.size(),()->shift(1));
        }
        if(available()>0)control(edits,"Import",true,()->m.pick(Main.PHOTO));
        ImageView preview=new ImageView(m);preview.setScaleType(ImageView.ScaleType.FIT_CENTER);center(preview);
        preview.setPadding(m.dp(4),m.dp(6),m.dp(4),m.dp(6));
        preview.setContentDescription("Tap to inspect scan. Swipe to change page.");
        preview.setOnClickListener(v->{if(!m.busy)inspect(s);});
        preview.setOnTouchListener(new View.OnTouchListener(){
            float x;
            public boolean onTouch(View v,MotionEvent e){
                if(e.getAction()==0)x=e.getX();
                if(e.getAction()==1){
                    if(Math.abs(x-e.getX())>m.dp(52))move(x>e.getX()?1:-1);
                    else v.performClick();
                }
                return true;
            }
        });
        progress=label("Preparing preview…");progress.setTextSize(12);progress.setTextColor(0xffbdcbe0);box.addView(progress);
        LinearLayout nav=m.row();box.addView(nav);
        Button prev=button("‹",false,()->move(-1)),next=button("›",false,()->move(1));
        prev.setContentDescription("Previous scan");next.setContentDescription("Next scan");
        prev.setTextSize(23);next.setTextSize(23);nav.setBackground(m.bg(0xff202c3f,16));
        prev.setEnabled(index>0);prev.setAlpha(index>0?1:.35f);
        next.setEnabled(index+1<pages.size());next.setAlpha(next.isEnabled()?1:.35f);
        nav.addView(prev);m.fill(nav,label((index+1)+" / "+pages.size()));nav.addView(next);
        action(nav,"Output",this::output);
        action(nav,mode==0?(m.letter?"Letter":"A4"):(layout?"Page":"A4 preview"),()->{
            if(mode==0)m.letter=!m.letter;else layout=!layout;review();
        });
        CheckBox check=new CheckBox(dialog.getContext());check.setText("Apply filter to all");check.setChecked(all);
        check.setTextSize(13);check.setTextColor(Color.WHITE);
        check.setOnCheckedChangeListener((v,on)->{
            if(m.busy){v.setChecked(all);return;}
            history.save(this);all=on;if(on){for(Sheet q:pages)q.filter=s.filter;review();}
        });
        LinearLayout lower=m.col();
        ScrollView lowerScroll=new ScrollView(m);lowerScroll.addView(lower);
        box.addView(lowerScroll,-1,-2);
        box.addOnLayoutChangeListener((v,l,top,r,b,ol,ot,or,ob)->{
            int target=b-top<m.dp(490)?m.dp(94):m.wrap;
            ViewGroup.LayoutParams params=lowerScroll.getLayoutParams();
            if(params.height!=target){params.height=target;lowerScroll.setLayoutParams(params);}
        });
        LinearLayout extras=m.row();
        if(pages.size()>1)m.fill(extras,check);
        if(mode==0&&pages.size()<max()&&s.turns%4==0)action(extras,"Split book",()->{
            new AlertDialog.Builder(m).setTitle("Split at the centre?")
                .setMessage("Two pages will replace this scan. Adjust the corners of each half with Crop.")
                .setNegativeButton("Cancel",null).setPositiveButton("Split",(d,i)->m.work("Splitting…",()->s.split(m),pair->{
                    history.save(this);pages.set(index,pair[0]);pages.add(index+1,pair[1]);review();
                })).show();
        });
        lower.addView(extras);
        HorizontalScrollView scroller=new HorizontalScrollView(m);LinearLayout filters=m.row();
        scroller.addView(filters);lower.addView(scroller);
        for(int k:new int[]{5,2,3,1,4,0}){
            Button f=button(FILTERS[k],s.filter==k,()->{
                history.save(this);for(Sheet q:pages)if(all||q==s)q.filter=k;
                review();
            });
            f.setTextSize(12);f.setTag(k);
            LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(m.dp(84),m.dp(78));
            params.rightMargin=m.dp(6);
            if(s.filter!=k)m.design.background(f,0xff202c3f,14,false);
            filters.addView(f,params);
            if(s.filter==k)f.post(()->scroller.scrollTo(f.getLeft()-m.dp(115),0));
        }
        LinearLayout tools=m.row();lower.addView(tools);
        action(tools,"Retake",()->{replace=index;capture(false);});
        if(pages.size()<max())action(tools,"Add",()->capture(false));
        action(tools,"Rotate",()->{history.save(this);s.turns++;layout=false;review();});
        action(tools,"Crop",()->crop(s));
        action(tools,"Delete",()->new AlertDialog.Builder(m).setTitle("Delete this scan?")
            .setNegativeButton("Cancel",null).setPositiveButton("Delete",(d,i)->{
                removeCurrent();
            }).show());
        tools.setPadding(0,m.dp(5),0,0);
        for(int i=0;i<tools.getChildCount();i++){
            Button b=(Button)tools.getChildAt(i);
            String action=b.getText().toString();
            int icon=action.equals("Retake")?R.drawable.mh_scanline:action.equals("Add")?R.drawable.mh_plus:
                action.equals("Crop")?R.drawable.mh_maximize:action.equals("Delete")?R.drawable.mh_trash2:R.drawable.mh_rotateleft;
            if(action.equals("Rotate"))b.setContentDescription("Rotate left 90 degrees");
            b.setCompoundDrawables(null,m.design.glyph(icon,b.getCurrentTextColor(),19),null,null);
            b.setCompoundDrawablePadding(m.dp(3));b.setTextSize(12);
        }
        m.work("Preview…",()->new android.util.Pair<>(preview(s,650),s.samples()),pair->{
            Bitmap b=pair.first;
            for(int i=0;i<filters.getChildCount();i++){
                Button f=(Button)filters.getChildAt(i);
                android.graphics.drawable.BitmapDrawable d=new android.graphics.drawable.BitmapDrawable(m.getResources(),pair.second[(Integer)f.getTag()]);
                d.setBounds(0,0,m.dp(58),m.dp(43));f.setCompoundDrawables(null,d,null,null);
                f.setPadding(0,m.dp(4),0,0);
            }
            preview.setImageBitmap(b);progress.setText(layout?"A4 · Print preview":FILTERS[s.filter]+"   ·   "+QUALITY[quality]);
        });
    }
    void output(){
        LinearLayout controls=m.col();
        controls.setPadding(m.dp(18),m.dp(6),m.dp(18),m.dp(12));
        Spinner preset=new Workspace(m).choices(controls,QUALITY);preset.setSelection(quality);
        CheckBox margins=new CheckBox(m);margins.setText("Preserve proportions · 5 mm margins");margins.setChecked(fit);
        if(mode==0)controls.addView(margins);
        controls.addView(m.label("Compact is best for sharing. Print keeps more detail. Resolution depends on the original photo.",13,false));
        new AlertDialog.Builder(m).setTitle("PDF output").setView(controls).setNegativeButton("Cancel",null)
            .setPositiveButton("Apply",(d,i)->{
                quality=preset.getSelectedItemPosition();fit=margins.isChecked();review();
            }).show();
    }
    Bitmap preview(Sheet s,int width)throws IOException{
        if(layout)return Sheet.layout(pages,mode,width);
        return mode==0?Sheet.paper(s,width,m.letter,fit):s.render(width,false,true);
    }
    void inspect(Sheet s){
        progress.setText("Loading detail…");
        m.work("Loading detail…",()->preview(s,1250),bitmap->{
            progress.setText(QUALITY[quality]+"   ·   "+FILTERS[s.filter]);
            Main.Paper paper=m.new Paper();paper.bitmap=bitmap;
            AlertDialog d=new AlertDialog.Builder(m).setTitle("Pinch to zoom · Drag to move")
                .setView(paper).setPositiveButton("Close",null).create();
            d.setOnDismissListener(v->{paper.bitmap=null;bitmap.recycle();});
            d.show();d.getWindow().setLayout(-1,(int)(m.getResources().getDisplayMetrics().heightPixels*.90));
        });
    }
    void crop(Sheet s){
        m.work("Loading photo…",s::load,b->{
            Scan scan=new Scan(m,b);scan.corners=s.corners.clone();
            AlertDialog d=new AlertDialog.Builder(m).setTitle("Drag the four corners").setView(scan)
                .setNegativeButton("Cancel",null).setNeutralButton("Full photo",(a,i)->{
                    history.save(this);float w=b.getWidth(),h=b.getHeight();s.corners=new float[]{0,0,w,0,w,h,0,h};review();
                }).setPositiveButton("Apply",(a,i)->{history.save(this);s.corners=scan.corners;review();}).create();
            d.show();d.getWindow().setLayout(-1,(int)(m.getResources().getDisplayMetrics().heightPixels*.85));
        });
    }
    void rename(){
        EditText field=new EditText(m);field.setSingleLine(true);field.setText(name);field.selectAll();
        new AlertDialog.Builder(m).setTitle("PDF name").setView(field).setNegativeButton("Cancel",null)
            .setPositiveButton("Rename",(d,i)->{String n=field.getText().toString().trim().replaceAll("[^\\p{L}\\p{N} ._-]","_");
                if(!n.isEmpty())name=n;review();}).show();
    }
    void failed(){
        if(lens==null&&pages.isEmpty()){dialog.dismiss();return;}
        if(progress!=null)progress.setText("Scan failed · Retry or import another photo");
        if(lens!=null){lens.gate.locked=true;lens.start();}
    }
    void finish(){
        if(mode==2&&pages.size()<2){m.info("Add the back of your ID first.");return;}
        progress.setText("Creating PDF…");
        m.work("Creating scan…",()->Sheet.export(m.data,pages,mode,m.letter,quality,fit,
            page->m.runOnUiThread(()->progress.setText("Creating PDF · "+page+" / "+(mode==0?pages.size():1)))),bytes->{
            if(m.data==null){m.open(bytes,true);m.copyName=name.toLowerCase(Locale.ROOT).endsWith(".pdf")?name:name+".pdf";}
            else m.apply(bytes,m.pageCount(bytes)-1);
            dialog.dismiss();m.info("Scan ready · "+Converters.size(bytes.length)+" · Save a copy to keep it");
        });
    }
}
