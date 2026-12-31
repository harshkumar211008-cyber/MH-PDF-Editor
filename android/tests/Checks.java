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