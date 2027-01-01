package com.mh.pdfeditor;
import android.app.*;
import android.os.*;
import android.content.*;
import android.graphics.*;
import java.util.*;
import org.json.*;
import com.tom_roush.pdfbox.pdmodel.*;

public final class Checks extends Instrumentation {
    public void onCreate(Bundle bundle){super.onCreate(bundle);start();}
    static void require(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    void idle(Main activity)throws Exception{
        for(int i=0;i<200;i++){
            waitForIdleSync();
            if(!activity.busy)return;
            Thread.sleep(100);
        }
        throw new AssertionError("operation timed out");
    }
    public void onStart(){
        Bundle result=new Bundle();
        try{
            Main m=(Main)startActivitySync(new Intent(getTargetContext(),Main.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            waitForIdleSync();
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
            byte[] first=sample;
            runOnMainSync(()->{try{m.open(first,false);}catch(Exception e){throw new RuntimeException(e);}});idle(m);
            require(m.paper.bitmap!=null,"page render");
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
            Bitmap photo=Bitmap.createBitmap(740,900,Bitmap.Config.ARGB_8888);
            Canvas c=new Canvas(photo);c.drawColor(Color.DKGRAY);Paint p=new Paint();p.setColor(Color.WHITE);c.drawRect(65,55,680,845,p);
            p.setColor(Color.BLACK);p.setTextSize(46);c.drawText("Printed page",120,200,p);
            float[] corners=Scan.detect(photo);
            require(corners[0]>55&&corners[0]<75,"corner detection");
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