package com.mh.pdfeditor;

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
        m.fill(header,title);
        if(!items.isEmpty())header.addView(m.button("Clear list",false,()->{
            clear();m.home(false);m.info("List cleared. Your files are unchanged.");
        }));
        header.setPadding(0,m.dp(18),0,m.dp(6));box.addView(header);
        if(items.isEmpty()){
            TextView empty=m.label("Your opened and saved PDFs will appear here.",13,false);
            empty.setTextColor(Design.GRAY);empty.setGravity(Gravity.START);
            box.addView(empty,m.match,m.wrap);
        }
        for(Item item:items){
            LinearLayout row=m.row();
            Button file=m.button(item.name,false,()->m.work("Opening…",()->m.read(item.uri),b->{
                m.open(b,false,item.page);m.currentFile=item.uri;record(item.uri,item.name);
            }));
            file.setCompoundDrawables(m.design.glyph(R.drawable.mh_filetext,Main.RED,20),null,null,null);
            file.setCompoundDrawablePadding(m.dp(10));
            file.setSingleLine();file.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE);
            file.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);m.fill(row,file);
            Button forget=m.button("×",false,()->{release(item);items.remove(item);store();m.home(false);});
            forget.setContentDescription("Remove "+item.name+" from Recent");row.addView(forget);
            row.setPadding(0,m.dp(3),0,m.dp(3));box.addView(row);
        }
    }
}
