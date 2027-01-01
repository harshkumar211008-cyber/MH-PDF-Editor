package com.mh.pdfeditor;

import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.*;
import android.widget.*;
import static com.mh.pdfeditor.Main.*;

// Shared, density-independent controls for the workspace and the editor.
final class Design {
    static final int PAGE=0xfff5f6fa,GRAY=0xff56637a,LINE=0xffe4e8f0,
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
        b.setPadding(m.dp(10),m.dp(9),m.dp(5),m.dp(9));
        b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
        b.setCompoundDrawablePadding(m.dp(9));
        b.setCompoundDrawables(glyph(id,color,21),null,null,null);
        b.setMinHeight(m.dp(58));background(b,WHITE,14,true);return b;
    }
    android.app.AlertDialog settings;
    LinearLayout updatesCard;
    void showSettings(){
        if(settings!=null&&settings.isShowing())return;
        LinearLayout home=(LinearLayout)updatesCard.getParent();
        int position=home.indexOfChild(updatesCard);
        LinearLayout content=m.col();
        content.setPadding(m.dp(16),0,m.dp(16),m.dp(8));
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
        TextView version=m.label("MH PDF Editor 1.4.0",13,false);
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
    }
    void header(LinearLayout box,boolean intro){
        LinearLayout row=m.row();
        row.addView(new Brand(m,intro),m.dp(162),m.dp(54));row.addView(new View(m),new LinearLayout.LayoutParams(0,1,1));
        Button setup=icon(R.drawable.mh_settings2,"Settings",this::showSettings);setup.setTag("settings");
        background(setup,WHITE,16,true);row.addView(setup,m.dp(48),m.dp(48));
        box.addView(row);vertical(box,14);
        Button open=m.button("Open PDF",true,()->m.pick(OPEN));compact(open,19);
        open.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        open.setPadding(m.dp(22),m.dp(15),m.dp(20),m.dp(15));open.setMinHeight(m.dp(74));
        open.setCompoundDrawables(glyph(R.drawable.mh_folderopen,WHITE,30),null,glyph(R.drawable.mh_arrowupright,WHITE,24),null);
        open.setCompoundDrawablePadding(m.dp(14));
        GradientDrawable hero=new GradientDrawable(GradientDrawable.Orientation.BL_TR,new int[]{0xffbd1230,0xffe5243a});
        hero.setCornerRadius(m.dp(21));open.setBackground(new RippleDrawable(ColorStateList.valueOf(0x44ffffff),hero,null));
        box.addView(open,m.match,m.wrap);vertical(box,12);
        LinearLayout actions=m.row();
        m.fill(actions,tile("New PDF",R.drawable.mh_fileplus,RED,()->new Workspace(m).create()));space(actions,7);
        m.fill(actions,tile("Scan to PDF",R.drawable.mh_scanline,BLUE,m::camera));space(actions,7);
        m.fill(actions,tile("Photo to PDF",R.drawable.mh_images,GREEN,()->m.pick(PHOTO)));space(actions,7);
        m.fill(actions,tile("Merge PDFs",R.drawable.mh_filestack,VIOLET,()->m.pick(MERGE)));
        box.addView(actions);
        vertical(box,8);
        box.addView(card("Scan shortcuts  ·  ID, passport & collage",R.drawable.mh_scanline,BLUE,()->Studio.shortcuts(m)),m.match,m.wrap);
    }
    void updateArea(LinearLayout box){
        vertical(box,18);
        LinearLayout card=m.col();card.setPadding(m.dp(12),m.dp(4),m.dp(12),m.dp(12));
        card.setBackground(m.bg(WHITE,18));m.updates.controls(card);updatesCard=card;box.addView(card);
        TextView version=m.label("MH PDF Editor 1.4.0  ·  On-device editing",12,false);
        version.setTextColor(GRAY);version.setPadding(0,m.dp(14),0,m.dp(8));box.addView(version);
    }
    Button undo,redo,previous,next;
    void top(){
        LinearLayout bar=m.row();bar.setPadding(m.dp(4),m.dp(6),m.dp(10),m.dp(6));bar.setBackgroundColor(WHITE);
        bar.addView(icon(R.drawable.mh_arrowleft,"Close PDF",m::leave));
        undo=icon(R.drawable.mh_undo2,"Undo",()->m.travel(m.past,m.future));
        redo=icon(R.drawable.mh_redo2,"Redo",()->m.travel(m.future,m.past));
        bar.addView(undo);bar.addView(redo);bar.addView(new View(m),new LinearLayout.LayoutParams(0,1,1));
        bar.addView(icon(R.drawable.mh_search,"Find text",()->m.finishTyping(()->new Workspace(m).find())));
        space(bar,4);Button save=m.button("Save copy",true,()->m.finishTyping(m::save));
        compact(save,14);save.setPadding(m.dp(14),m.dp(7),m.dp(14),m.dp(7));bar.addView(save);
        m.root.addView(bar,m.match,m.wrap);
    }
    void pager(){
        LinearLayout bar=m.row();bar.setBackgroundColor(WHITE);
        bar.setPadding(m.dp(4),m.dp(2),m.dp(8),m.dp(2));
        previous=icon(R.drawable.mh_chevronleft,"Previous page",()->m.go(-1));
        next=icon(R.drawable.mh_chevronright,"Next page",()->m.go(1));
        bar.addView(previous);
        Button counter=m.button("",false,()->m.finishTyping(()->new Workspace(m).jump(false)));
        compact(counter,14);counter.setTooltipText("Go to page");m.counter=counter;
        m.fill(bar,counter);bar.addView(next);
        bar.addView(icon(R.drawable.mh_maximize,"Fit page",()->m.paper.fit()));
        bar.addView(icon(R.drawable.mh_printer,"Print",()->m.finishTyping(()->Printing.choose(m))));
        Button all=m.button("All tools",false,m::more);compact(all,13);
        all.setTextColor(RED);all.setPadding(m.dp(9),m.dp(6),m.dp(9),m.dp(6));
        all.setCompoundDrawables(glyph(R.drawable.mh_grid2x2,RED,16),null,null,null);
        background(all,0xffffedf0,13,false);bar.addView(all);m.root.addView(bar,m.match,m.wrap);
        View divider=new View(m);divider.setBackgroundColor(LINE);m.root.addView(divider,m.match,m.dp(1));
    }
    void state(){
        previous.setEnabled(m.page>0);next.setEnabled(m.page+1<m.count);
        previous.setAlpha(previous.isEnabled()?1f:.28f);next.setAlpha(next.isEnabled()?1f:.28f);
        undo.setAlpha(m.past.isEmpty()&&m.entry==null?.35f:1f);
        redo.setAlpha(m.future.isEmpty()?.35f:1f);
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
        b.setSelected(active);b.setTextColor(active?RED:GRAY);
        b.setCompoundDrawables(null,glyph(symbol(name),active?RED:GRAY,22),null,null);
        b.setPadding(m.dp(9),m.dp(9),m.dp(9),m.dp(9));b.setMinWidth(m.dp(68));
        background(b,active?0xffffedf0:WHITE,14,false);
        return b;
    }
}
