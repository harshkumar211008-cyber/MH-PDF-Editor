package com.mh.pdfeditor;

import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.*;
import android.widget.*;
import static com.mh.pdfeditor.Main.*;

// Shared, density-independent controls for the workspace and the editor.
final class Design {
    static final int PAGE=0xfff6f7fa,GRAY=0xff536078,LINE=0xffe4e8f0,
        BLUE=0xff2857c6,GREEN=0xff087969,VIOLET=0xff6f45c2,AMBER=0xffab5200;
    final Main m;
    Design(Main m){this.m=m;}
    Drawable glyph(int id,int color,int dp){
        Drawable icon=m.getDrawable(id).mutate();icon.setTint(color);
        icon.setBounds(0,0,m.dp(dp),m.dp(dp));return icon;
    }
    void background(View view,int color,int radius,boolean edge){
        GradientDrawable shape=m.bg(color,radius);
        if(edge)shape.setStroke(m.dp(1),LINE);
        view.setBackground(new RippleDrawable(ColorStateList.valueOf(0x22162542),shape,null));
    }
    void space(LinearLayout box,int width){box.addView(new View(m),m.dp(width),1);}
    void vertical(LinearLayout box,int height){box.addView(new View(m),1,m.dp(height));}
    void compact(Button b,int size){
        b.setTextSize(size);b.setMinimumWidth(0);b.setMinWidth(0);b.setMinHeight(m.dp(48));
        b.setPadding(m.dp(3),m.dp(7),m.dp(3),m.dp(7));b.setStateListAnimator(null);
        b.setCompoundDrawablePadding(m.dp(6));b.setMaxLines(2);
    }
    Button icon(int id,String name,Runnable action){
        Button b=m.button("",false,action);compact(b,12);b.setTextSize(0);b.setMinWidth(m.dp(46));
        b.setContentDescription(name);b.setTooltipText(name);b.setPadding(0,0,0,0);
        b.setCompoundDrawables(null,glyph(id,INK,21),null,null);
        b.setPadding(0,m.dp(13),0,m.dp(12));b.setCompoundDrawablePadding(0);
        background(b,Color.TRANSPARENT,12,false);return b;
    }
    void title(LinearLayout box,String name){
        TextView h=m.label(name,17,true);h.setGravity(Gravity.START);
        h.setPadding(0,m.dp(20),0,m.dp(10));box.addView(h,m.match,m.wrap);
    }
    Button tile(String name,int id,int color,Runnable action){
        Button b=m.button(name,false,action);compact(b,12);
        b.setCompoundDrawables(null,glyph(id,color,23),null,null);
        b.setMinHeight(m.dp(78));background(b,WHITE,16,true);return b;
    }
    Button card(String name,int id,int color,Runnable action){
        Button b=m.button(name,false,action);compact(b,13);
        b.setMaxLines(3);b.setPadding(m.dp(10),m.dp(9),m.dp(5),m.dp(9));
        b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
        b.setCompoundDrawablePadding(m.dp(9));
        b.setCompoundDrawables(glyph(id,color,21),null,null,null);
        b.setMinHeight(m.dp(58));background(b,WHITE,14,true);return b;
    }
    static final String[] STYLES={"Studio","Midnight","Compact"};
    static final int NIGHT=0xff101725,PANEL=0xff1d293c,MUTED=0xffbdcbe0,ROSE=0xffff8a98;
    boolean night,dense;
    String style(){return m.getSharedPreferences("appearance",0).getString("home","Studio");}
    void surface(boolean home){
        String name=style();
        night=home&&name.equals("Midnight");dense=home&&name.equals("Compact");
        int color=night?NIGHT:PAGE;
        m.root.setBackgroundColor(color);m.status.setTextColor(night?WHITE:INK);
        Window w=m.getWindow();w.setStatusBarColor(color);w.setNavigationBarColor(night?NIGHT:WHITE);
        int lights=View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        int flags=w.getDecorView().getSystemUiVisibility();
        w.getDecorView().setSystemUiVisibility(night?flags&~lights:flags|lights);
    }
    void homeButton(Button b){
        if(!night)return;
        background(b,PANEL,14,false);b.setTextColor(WHITE);
        for(Drawable icon:b.getCompoundDrawables())if(icon!=null)icon.setTint(0xffaccaff);
    }
    android.app.AlertDialog settings;
    LinearLayout updatesCard;
    void showSettings(){
        if(settings!=null&&settings.isShowing())return;
        LinearLayout home=(LinearLayout)updatesCard.getParent();
        int position=home.indexOfChild(updatesCard);
        LinearLayout content=m.col();
        content.setPadding(m.dp(16),0,m.dp(16),m.dp(8));
        title(content,"Home design");
        RadioGroup choices=new RadioGroup(m);content.addView(choices,m.match,m.wrap);
        for(String name:STYLES){
            RadioButton radio=new RadioButton(m);radio.setId(View.generateViewId());radio.setTag("style-"+name);
            radio.setText(name);radio.setMinHeight(m.dp(48));radio.setTextColor(INK);
            radio.setButtonTintList(ColorStateList.valueOf(RED));
            choices.addView(radio,m.match,m.wrap);radio.setChecked(style().equals(name));
        }
        title(content,"Scanning");
        Switch paper=new Switch(m);paper.setTag("letter");
        paper.setText("Use Letter paper instead of A4");
        paper.setTextColor(INK);paper.setMinHeight(m.dp(52));paper.setChecked(m.letter);
        paper.setOnCheckedChangeListener((v,on)->{
            m.letter=on;
            m.getSharedPreferences("scanner",0).edit().putBoolean("letter",on).apply();
        });
        content.addView(paper,m.match,m.wrap);
        title(content,"Updates");
        // Keep one set of controls so pending checks update the visible status.
        LinearLayout controls=updatesCard;
        home.removeView(controls);content.addView(controls,m.match,m.wrap);
        TextView version=m.label("MH PDF Editor 1.5.2-preview",13,false);
        version.setTextColor(GRAY);content.addView(version,m.match,m.wrap);
        ScrollView scroll=new ScrollView(m);scroll.addView(content);
        settings=new android.app.AlertDialog.Builder(m).setTitle("Settings").setView(scroll)
            .setPositiveButton("Done",null).create();
        settings.setOnDismissListener(d->{
            content.removeView(controls);
            home.addView(controls,position);
            settings=null;
        });
        settings.show();
        settings.getButton(-1).setOnClickListener(v->{
            RadioButton chosen=choices.findViewById(choices.getCheckedRadioButtonId());
            String next=chosen==null?style():chosen.getText().toString();
            boolean changed=!next.equals(style());
            settings.dismiss();
            if(changed){
                m.getSharedPreferences("appearance",0).edit().putString("home",next).apply();
                m.home(false);
            }
        });
    }
    void header(LinearLayout box,boolean intro){
        LinearLayout row=m.row();
        Brand brand=new Brand(m,intro);
        brand.lightText=night;
        row.addView(brand,m.dp(dense?145:162),m.dp(dense?48:54));row.addView(new View(m),new LinearLayout.LayoutParams(0,1,1));
        Button setup=icon(R.drawable.mh_settings2,"Settings",this::showSettings);setup.setTag("settings");
        background(setup,WHITE,16,true);homeButton(setup);row.addView(setup,m.dp(48),m.dp(48));
        box.addView(row);vertical(box,dense?6:14);
        LinearLayout primary=m.row();
        m.fill(primary,hero("Open PDF",false,()->m.pick(OPEN)));space(primary,12);
        m.fill(primary,hero("Scan to PDF",true,m::camera));box.addView(primary,m.match,m.wrap);
        vertical(box,12);
        LinearLayout actions=m.row();actions.setBackground(m.bg(night?PANEL:WHITE,20));
        actions.setPadding(m.dp(2),m.dp(3),m.dp(2),m.dp(3));
        m.fill(actions,shortcut("New PDF",R.drawable.mh_fileplus,BLUE,()->new Workspace(m).create()));
        m.fill(actions,shortcut("Photo to PDF",R.drawable.mh_images,GREEN,()->m.pick(PHOTO)));
        m.fill(actions,shortcut("Merge PDFs",R.drawable.mh_filestack,VIOLET,()->m.pick(MERGE)));
        m.fill(actions,shortcut("Scan modes",R.drawable.mh_grid2x2,AMBER,()->Studio.shortcuts(m)));
        box.addView(actions,m.match,m.wrap);
    }
    Button shortcut(String title,int icon,int color,Runnable action){
        Button b=tile(title,icon,color,action);background(b,WHITE,16,false);
        homeButton(b);b.setMinHeight(m.dp(dense?64:82));b.setGravity(Gravity.TOP|Gravity.CENTER_HORIZONTAL);
        b.setPadding(m.dp(2),m.dp(10),m.dp(2),m.dp(4));b.setMaxLines(3);
        if(title.equals("Scan modes"))b.setTooltipText("ID card, passport, book and collage");
        return b;
    }
    Button hero(String name,boolean scan,Runnable action){
        if(dense){
            Button quick=m.button(name,true,action);compact(quick,14);quick.setMinHeight(m.dp(56));
            quick.setCompoundDrawables(glyph(scan?R.drawable.mh_scanline:R.drawable.mh_folderopen,WHITE,20),null,null,null);
            quick.setPadding(m.dp(12),m.dp(6),m.dp(10),m.dp(6));background(quick,scan?INK:RED,14,false);
            return quick;
        }
        Button b=new Button(m){
            protected void onSizeChanged(int w,int h,int oldW,int oldH){
                super.onSizeChanged(w,h,oldW,oldH);
                if(w==oldW)return;
                Drawable icon=glyph(scan?R.drawable.mh_scanline:R.drawable.mh_folderopen,WHITE,24);
                LayerDrawable mark=new LayerDrawable(new Drawable[]{icon});
                mark.setLayerGravity(0,Gravity.START|Gravity.TOP);
                mark.setLayerSize(0,m.dp(24),m.dp(24));
                mark.setBounds(0,0,Math.max(m.dp(24),w-getPaddingLeft()-getPaddingRight()),m.dp(24));
                setCompoundDrawables(null,mark,null,null);
            }
            final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
            protected void onDraw(Canvas c){
                c.save();c.translate(getWidth()-m.dp(46),m.dp(33));
                c.scale(m.dp(100)/100f,m.dp(100)/100f);
                p.setStyle(Paint.Style.FILL);p.setColor(0x16ffffff);
                c.drawCircle(8,-12,51,p);c.drawCircle(8,-12,38,p);
                c.rotate(scan?9:14);
                p.setColor(0x55ffffff);c.drawRoundRect(-15,-19,14,18,4,4,p);
                c.rotate(scan?-9:-25);
                p.setColor(0xfaffffff);c.drawRoundRect(-11,-16,13,16,3,3,p);
                p.setColor(scan?0xff6483af:0xffdb3b4a);
                for(int i=0;i<4;i++)c.drawRoundRect(-6,-10+i*5,i==3?3:8,-8+i*5,1,1,p);
                if(scan){
                    p.setColor(0xff55e2cd);c.drawRoundRect(-22,-1,22,2,1,1,p);
                }
                c.restore();super.onDraw(c);
            }
        };
        b.setText(name);b.setAllCaps(false);b.setTextColor(WHITE);b.setTextSize(17);
        b.setTypeface(Typeface.DEFAULT_BOLD);b.setStateListAnimator(null);
        b.setGravity(Gravity.BOTTOM|Gravity.START);b.setMinHeight(m.dp(112));
        b.setPadding(m.dp(15),m.dp(16),m.dp(8),m.dp(14));b.setCompoundDrawablePadding(m.dp(20));
        b.setOnClickListener(v->{if(!m.busy)action.run();});
        GradientDrawable base=new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            scan?new int[]{night?0xff315989:0xff263951,night?0xff21416a:0xff101c32}:new int[]{0xffed3548,0xffc41026});
        base.setCornerRadius(m.dp(20));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33ffffff),base,null));
        b.setClipToOutline(true);
        return b;
    }
    void updateArea(LinearLayout box){
        vertical(box,18);
        LinearLayout card=m.col();card.setPadding(m.dp(12),m.dp(4),m.dp(12),m.dp(12));
        card.setBackground(m.bg(night?PANEL:WHITE,18));m.updates.controls(card);updatesCard=card;box.addView(card);
        TextView version=m.label("MH PDF Editor 1.5.2-preview  ·  On-device editing",12,false);
        version.setTextColor(night?MUTED:GRAY);version.setPadding(0,m.dp(14),0,m.dp(8));box.addView(version);
    }
    Button undo,redo,previous,next,save;
    TextView filename,activity;
    LinearLayout navigation;
    Button topIcon(int id,String name,Runnable action){
        Button b=icon(id,name,action);
        b.setCompoundDrawables(null,glyph(id,WHITE,21),null,null);
        return b;
    }
    void top(){
        Window window=m.getWindow();
        window.getDecorView().setSystemUiVisibility(window.getDecorView().getSystemUiVisibility()&~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        window.setStatusBarColor(INK);
        LinearLayout bar=m.row();bar.setPadding(0,m.dp(6),m.dp(10),m.dp(6));bar.setBackgroundColor(INK);
        bar.addView(topIcon(R.drawable.mh_arrowleft,"Close PDF",m::leave));
        LinearLayout title=m.col();m.fill(bar,title);
        filename=m.label("New PDF",15,true);filename.setTextColor(WHITE);filename.setGravity(Gravity.START);
        filename.setSingleLine();filename.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE);
        title.addView(filename,m.match,m.wrap);
        activity=m.label("",11,false);activity.setGravity(Gravity.START);activity.setTextColor(0xffc5d0e3);
        activity.setSingleLine();activity.setEllipsize(android.text.TextUtils.TruncateAt.END);
        title.addView(activity,m.match,m.wrap);
        undo=topIcon(R.drawable.mh_undo2,"Undo",()->m.travel(m.past,m.future));
        redo=topIcon(R.drawable.mh_redo2,"Redo",()->m.travel(m.future,m.past));
        bar.addView(undo);bar.addView(redo);space(bar,4);
        save=m.button("Save copy",true,()->m.finishTyping(m::save));
        compact(save,13);save.setPadding(m.dp(12),m.dp(6),m.dp(12),m.dp(6));
        bar.addView(save);m.root.addView(bar,m.match,m.wrap);
    }
    void pager(){
        LinearLayout bar=m.row();navigation=bar;bar.setBackgroundColor(WHITE);
        bar.setPadding(0,m.dp(3),m.dp(6),m.dp(3));
        previous=icon(R.drawable.mh_chevronleft,"Previous page",()->m.go(-1));
        next=icon(R.drawable.mh_chevronright,"Next page",()->m.go(1));
        bar.addView(previous);
        Button counter=m.button("",false,()->m.finishTyping(()->new Workspace(m).jump(false)));
        compact(counter,13);counter.setTooltipText("Go to page");m.counter=counter;
        m.fill(bar,counter);bar.addView(next);
        for(Button b:new Button[]{icon(R.drawable.mh_search,"Find text",()->m.finishTyping(()->new Workspace(m).find())),
            icon(R.drawable.mh_maximize,"Fit page",()->m.paper.fit()),
            icon(R.drawable.mh_printer,"Print",()->m.finishTyping(()->Printing.choose(m)))})
            bar.addView(b,m.dp(m.getResources().getConfiguration().screenWidthDp<365?37:46),m.dp(48));
        Button all=m.button("All tools",false,m::more);compact(all,13);
        all.setTextColor(RED);all.setPadding(m.dp(8),m.dp(6),m.dp(8),m.dp(6));
        if(m.getResources().getConfiguration().screenWidthDp>=365)
            all.setCompoundDrawables(glyph(R.drawable.mh_grid2x2,RED,16),null,null,null);
        background(all,LIGHT,13,false);bar.addView(all);m.root.addView(bar,m.match,m.wrap);
        View divider=new View(m);divider.setBackgroundColor(LINE);m.root.addView(divider,m.match,m.dp(1));
    }
    void state(){
        boolean placing=m.mark!=null;
        boolean typing=m.entry!=null;
        navigation.setVisibility(placing||typing?View.GONE:View.VISIBLE);
        m.toolbar.setVisibility(placing?View.GONE:View.VISIBLE);
        save.setEnabled(!placing);save.setAlpha(placing?.4f:1f);
        activity.setText(placing?"Place signature":typing?"Typing":m.dirty?"Unsaved edits":"PDF document");
        activity.setTextColor(m.dirty||typing||placing?0xffffc6c9:0xffc5d0e3);
        previous.setEnabled(m.page>0);next.setEnabled(m.page+1<m.count);
        previous.setAlpha(previous.isEnabled()?1f:.28f);next.setAlpha(next.isEnabled()?1f:.28f);
        undo.setEnabled(!placing&&(!m.past.isEmpty()||typing));
        redo.setEnabled(!placing&&!typing&&!m.future.isEmpty());
        undo.setAlpha(undo.isEnabled()?1f:.35f);redo.setAlpha(redo.isEnabled()?1f:.35f);
    }
    int symbol(String name){
        switch(name){
            case "View":return R.drawable.mh_hand;
            case "Add text":return R.drawable.mh_type;
            case "Edit text":return R.drawable.mh_textcursorinput;
            case "Draw":return R.drawable.mh_penline;
            case "Highlight":return R.drawable.mh_highlighter;
            case "Table":return R.drawable.mh_grid2x2;
            case "Sign":return R.drawable.mh_signature;
            case "Comments":return R.drawable.mh_messagesquaretext;
            case "Comment":return R.drawable.mh_stickynote;
            case "Scan":return R.drawable.mh_scanline;
            case "Compress":return R.drawable.mh_shrink;
            case "Move":return R.drawable.mh_move;
            case "Duplicate":return R.drawable.mh_copy;
            case "Add photo page":return R.drawable.mh_fileimage;
            case "Delete":return R.drawable.mh_trash2;
            case "Rotate":return R.drawable.mh_rotatecw;
            case "Page ranges":return R.drawable.mh_filestack;
            case "Watermark":return R.drawable.mh_filetext;
            case "Go to page":return R.drawable.mh_arrowupright;
            case "Find text":return R.drawable.mh_search;
            case "Fit":return R.drawable.mh_maximize;
            case "Print":case "Direct USB print":return R.drawable.mh_printer;
            case "Save copy":return R.drawable.mh_save;
            default:return R.drawable.mh_files;
        }
    }
    Button tool(String name){
        boolean active=m.tool.equals(name);
        Button b=m.button(name,false,()->m.finishTyping(()->m.select(name)));compact(b,12);
        b.setSelected(active);b.setTextColor(active?WHITE:GRAY);
        b.setCompoundDrawables(null,glyph(symbol(name),active?WHITE:GRAY,22),null,null);
        b.setPadding(m.dp(2),m.dp(8),m.dp(2),m.dp(8));b.setMinHeight(m.dp(64));
        background(b,active?RED:WHITE,14,false);
        return b;
    }
}
