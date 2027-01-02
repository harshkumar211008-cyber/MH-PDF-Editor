package com.mh.pdfeditor;
import android.view.View;

import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.view.Gravity;
import android.widget.*;
import java.util.*;

final class Recent {
    static final int LIMIT=12;
    static final class Item {
        final Uri uri;
        final String name;
        int page;
        Item(Uri uri,String name,int page){this.uri=uri;this.name=name;this.page=page;}
    }
    final List<Item> items=new ArrayList<>();
    final SharedPreferences prefs;
    final Main m;
    Recent(Main m){
        this.m=m;
        prefs=m.getSharedPreferences("recent",Context.MODE_PRIVATE);
        for(int i=0;i<LIMIT;i++){
            String uri=prefs.getString("uri"+i,null);
            if(uri!=null)items.add(new Item(Uri.parse(uri),prefs.getString("name"+i,"PDF"),prefs.getInt("page"+i,0)));
        }
    }
    void store(){
        SharedPreferences.Editor edit=prefs.edit().clear();
        for(int i=0;i<items.size();i++){
            Item item=items.get(i);
            edit.putString("uri"+i,item.uri.toString()).putString("name"+i,item.name).putInt("page"+i,item.page);
        }
        edit.apply();
    }
    void release(Item item){
        try{
            for(UriPermission p:m.getContentResolver().getPersistedUriPermissions())
                if(p.getUri().equals(item.uri)&&p.isReadPermission())
                    m.getContentResolver().releasePersistableUriPermission(item.uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
        }catch(SecurityException e){m.info("Android could not release the file permission.");}
    }
    void clear(){for(Item item:items)release(item);items.clear();store();}
    int pageOf(Uri uri){
        for(Item item:items)if(item.uri.equals(uri))return item.page;
        return 0;
    }
    void position(Uri uri,int page){
        for(int i=0;i<items.size();i++)if(items.get(i).uri.equals(uri)){
            if(items.get(i).page!=page)prefs.edit().putInt("page"+i,page).apply();
            return;
        }
    }
    void record(Uri uri,String name){
        items.removeIf(item->item.uri.equals(uri));
        items.add(0,new Item(uri,name,m.page));
        if(items.size()>LIMIT)release(items.remove(LIMIT));
        store();
    }
    String name(Uri uri){
        try(Cursor c=m.getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst()&&c.getString(0)!=null)return c.getString(0);
        }catch(RuntimeException e){android.util.Log.w("MHPDF","Provider omitted display name");}
        return "PDF document";
    }
    void remember(Uri uri,String title){
        try{
            m.getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
            m.currentFile=uri;record(uri,title);
        }catch(SecurityException e){m.info("This provider does not allow reopening from Recent.");}
    }
    void show(LinearLayout box){
        LinearLayout header=m.row();
        TextView title=m.label("Recent",17,true);title.setGravity(Gravity.START);
        if(m.design.night)title.setTextColor(Main.WHITE);
        m.fill(header,title);
        Button sample=m.button("Try a sample",false,()->m.create(true));
        m.design.compact(sample,13);sample.setTextColor(Main.RED);
        sample.setCompoundDrawables(m.design.glyph(R.drawable.mh_play,Main.RED,15),null,null,null);
        m.design.background(sample,0,12,false);if(m.design.night)sample.setTextColor(Design.ROSE);header.addView(sample);
        if(!items.isEmpty())header.addView(m.button("Clear list",false,()->{
            clear();m.home(false);m.info("List cleared. Your files are unchanged.");
        }));
        if(!items.isEmpty())m.design.homeButton((Button)header.getChildAt(2));
        header.setPadding(0,m.dp(8),0,0);box.addView(header);
        if(items.isEmpty()){
            TextView empty=m.label("Your opened and saved PDFs will appear here.",13,false);
            empty.setTextColor(m.design.night?Design.MUTED:Design.GRAY);empty.setGravity(Gravity.START);
            box.addView(empty,m.match,m.wrap);
        }
        LinearLayout rest=m.col();rest.setVisibility(View.GONE);
        int index=0;
        for(Item item:items){
            LinearLayout row=m.row();row.setBackground(m.bg(m.design.night?Design.PANEL:Main.WHITE,14));
            Button file=m.button(item.name,false,()->m.work("Opening…",()->m.read(item.uri),b->{
                m.open(b,false,item.page);m.design.filename.setText(item.name);m.currentFile=item.uri;record(item.uri,item.name);
            }));
            file.setCompoundDrawables(m.design.glyph(R.drawable.mh_filetext,Main.RED,20),null,null,null);
            file.setCompoundDrawablePadding(m.dp(10));
            file.setSingleLine();file.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE);
            file.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);m.fill(row,file);
            TextView page=m.label("p. "+(item.page+1),12,true);
            page.setTag("resume-page");page.setTextColor(m.design.night?Design.MUTED:Design.GRAY);
            page.setContentDescription("Resume on page "+(item.page+1));
            page.setOnClickListener(v->file.performClick());row.addView(page);
            Button forget=m.button("×",false,()->{release(item);items.remove(item);store();m.home(false);});
            forget.setContentDescription("Remove "+item.name+" from Recent");row.addView(forget);
            m.design.homeButton(file);m.design.homeButton(forget);
            LinearLayout target=index++<(m.design.dense?4:2)?box:rest;
            row.setPadding(0,m.dp(4),0,m.dp(4));target.addView(row,m.match,m.wrap);
            m.design.vertical(target,6);
        }
        if(rest.getChildCount()>0){
            box.addView(rest,m.match,m.wrap);
            String more="Show all "+items.size()+" files";
            Button toggle=m.button(more,false,()->{});toggle.setTextColor(Design.BLUE);
            toggle.setOnClickListener(v->{
                boolean expand=rest.getVisibility()==View.GONE;
                rest.setVisibility(expand?View.VISIBLE:View.GONE);
                toggle.setText(expand?"Show fewer":more);
            });
            m.design.homeButton(toggle);box.addView(toggle,m.match,m.wrap);
        }
    }
}
