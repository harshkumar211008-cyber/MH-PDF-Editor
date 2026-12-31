package com.mh.pdfeditor;
import android.app.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import org.json.*;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdmodel.*;

final class Tables {
    static final COSName KEY=COSName.getPDFName("MHTable");
    static List<PDStreamEntry> entries(PDPage p) throws Exception{
        List<PDStreamEntry> result=new ArrayList<>();
        Iterator<com.tom_roush.pdfbox.pdmodel.common.PDStream> it=p.getContentStreams();
        while(it.hasNext()){
            COSStream stream=it.next().getCOSObject();
            if(stream.containsKey(KEY))result.add(new PDStreamEntry(stream,new JSONArray(stream.getString(KEY))));
        }
        return result;
    }
    static class PDStreamEntry{
        COSStream stream;JSONArray cells;
        PDStreamEntry(COSStream s,JSONArray c){stream=s;cells=c;}
    }
    static void choose(Main m){
        m.work("Opening tables…",()->{
            try(PDDocument d=PDDocument.load(m.data)){return entries(d.getPage(m.page));}
        },items->{
            if(items.isEmpty()){editor(m,null,-1);return;}
            String[] titles=new String[items.size()+1];titles[0]="Add table";
            for(int i=0;i<items.size();i++)titles[i+1]="Edit table "+(i+1);
            new AlertDialog.Builder(m).setItems(titles,(d,i)->editor(m,i==0?null:items.get(i-1).cells,i-1)).show();
        });
    }
    static void editor(Main m,JSONArray data,int index){
        LinearLayout body=m.col(),controls=m.row();body.addView(controls);
        TableLayout table=new TableLayout(m);HorizontalScrollView horizontal=new HorizontalScrollView(m);
        ScrollView scroll=new ScrollView(m);scroll.addView(table);horizontal.addView(scroll);body.addView(horizontal,-1,m.dp(230));
        int rows=data==null?3:data.length(),cols=data==null?3:data.optJSONArray(0).length();
        if(rows<1||rows>20||cols<1||cols>10){m.info("Unsupported table dimensions");return;}
        for(int r=0;r<rows;r++){
            TableRow row=new TableRow(m);table.addView(row);
            for(int c=0;c<cols;c++)cell(m,row,data==null?"":data.optJSONArray(r).optString(c));
        }
        m.fill(controls,m.button("+ Row",false,()->{
            if(table.getChildCount()>=20)return;
            TableRow row=new TableRow(m);table.addView(row);
            for(int i=0;i<((TableRow)table.getChildAt(0)).getChildCount();i++)cell(m,row,"");
        }));
        m.fill(controls,m.button("− Row",false,()->{int n=table.getChildCount();if(n>1)table.removeViewAt(n-1);}));
        for(boolean add:new boolean[]{true,false})m.fill(controls,m.button(add?"+ Col":"− Col",false,()->{
            for(int r=0;r<table.getChildCount();r++){
                TableRow row=(TableRow)table.getChildAt(r);int n=row.getChildCount();
                if(add&&n<10)cell(m,row,"");if(!add&&n>1)row.removeViewAt(n-1);
            }
        }));
        new AlertDialog.Builder(m).setTitle("Table").setView(body).setNegativeButton("Cancel",null)
        .setPositiveButton("Apply",(d,k)->{
            JSONArray grid=new JSONArray();
            for(int r=0;r<table.getChildCount();r++){
                TableRow row=(TableRow)table.getChildAt(r);JSONArray values=new JSONArray();
                for(int c=0;c<row.getChildCount();c++)values.put(((EditText)row.getChildAt(c)).getText().toString());
                grid.put(values);
            }
            m.modify(()->write(m.data,m.page,index,grid));
        }).show();
    }
    static void cell(Main m,TableRow row,String text){
        EditText cell=new EditText(m);cell.setSingleLine();cell.setHint("Cell");cell.setWidth(m.dp(115));cell.setText(text);row.addView(cell);
    }
    static byte[] write(byte[] bytes,int page,int index,JSONArray grid)throws Exception{
        try(PDDocument doc=PDDocument.load(bytes)){
            PDPage p=doc.getPage(page);List<PDStreamEntry> existing=entries(p);
            int slot=index<0?existing.size():index;
            if(index>=0){
                COSStream old=existing.get(index).stream;
                try(OutputStream out=old.createOutputStream()){out.write(32);}
                old.removeItem(KEY);
            }
            try(PDPageContentStream s=new PDPageContentStream(doc,p,PDPageContentStream.AppendMode.APPEND,true,true)){
                s.saveGraphicsState();
                float[] dim=Pdf.orient(s,p);int cols=grid.getJSONArray(0).length();
                float width=dim[0]*.86f/cols,height=Math.min(30,dim[1]*.4f/grid.length());
                float top=dim[1]*(.93f-slot*.44f);
                if(top<height*grid.length())throw new IOException("Use another page for this table.");
                for(int i=0;i<grid.length();i++)for(int j=0;j<cols;j++){
                    float x=dim[0]*.07f+j*width,y=top-(i+1)*height;
                    s.setNonStrokingColor(255,i==0?224:255,i==0?227:255);
                    s.addRect(x,y,width,height);s.fillAndStroke();
                    String t=grid.getJSONArray(i).getString(j);if(t.isEmpty())continue;
                    s.setNonStrokingColor(20,27,42);
                    float size=Math.min(Math.min(13,height*.7f),(width-6)*1000/Pdf.font(0,i==0?1:0).getStringWidth(t));
                    if(size<4)throw new IOException("Shorten long cells.");
                    Pdf.line(s,Pdf.font(0,i==0?1:0),size,x+3,y+height*.33f,t);
                }
                s.restoreGraphicsState();
            }
            Iterator<com.tom_roush.pdfbox.pdmodel.common.PDStream> it=p.getContentStreams();
            COSStream last=null;while(it.hasNext())last=it.next().getCOSObject();
            last.setString(KEY,grid.toString());
            return Pdf.save(doc);
        }
    }
}