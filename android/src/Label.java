package com.mh.pdfeditor;

import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDStream;
import java.io.*;
import java.util.*;
import org.json.*;

// Keep each addition on its own content stream, including decorations and bitmap glyphs.
final class Label {
    static final COSName KEY=COSName.getPDFName("MHLabel");
    final String raw,text;
    final float x,y,width,height;
    final int face,flags,size,slot;
    final boolean restore;
    Label(String value,int index)throws JSONException{
        JSONArray a=new JSONArray(value);
        raw=value;slot=index;text=a.getString(0);
        x=(float)a.getDouble(1);y=(float)a.getDouble(2);
        width=(float)a.getDouble(3);height=(float)a.getDouble(4);
        face=a.getInt(5);flags=a.getInt(6);size=a.getInt(7);restore=a.getBoolean(8);
    }
    static void tag(PDPage p,String text,float x,float y,float w,float h,int face,int flags,int size,boolean restore)throws IOException{
        Iterator<PDStream> streams=p.getContentStreams();
        PDStream last=streams.next();while(streams.hasNext())last=streams.next();
        try{
            JSONArray a=new JSONArray().put(text).put(x).put(y).put(w).put(h).put(face).put(flags).put(size).put(restore).put(p.getRotation());
            last.getCOSObject().setString(KEY,a.toString());
        }catch(JSONException e){throw new IOException("Invalid label position",e);}
    }
    static List<Label> read(PDPage page){
        Iterator<PDStream> it=page.getContentStreams();
        List<Label> labels=new ArrayList<>();int i=-1;
        while(it.hasNext()){
            String value=it.next().getCOSObject().getString(KEY);i++;
            if(value==null||value.length()>5000)continue;
            try{
                Label l=new Label(value,i);
                if(new JSONArray(value).getInt(9)!=page.getRotation()||l.text.length()>600||
                   l.face<0||l.face>2||l.size<6||l.size>72||l.flags<0||l.flags>15)continue;
                if(l.x>=0&&l.y>=0&&l.width<=1.001f&&l.height<=1.001f)labels.add(l);
            }catch(JSONException invalid){android.util.Log.w("MHPDF","Invalid label metadata");}
        }
        return labels;
    }
    boolean contains(float[] pt){
        return pt[0]>=x-.004f&&pt[0]<=x+width+.004f&&pt[1]>=y-.004f&&pt[1]<=y+height+.004f;
    }
    byte[] without(PDDocument d,int page)throws IOException{
        PDPage p=d.getPage(page);
        List<PDStream> streams=new ArrayList<>();
        p.getContentStreams().forEachRemaining(streams::add);
        if(!raw.equals(streams.get(slot).getCOSObject().getString(KEY)))throw new IOException("Tap the text again.");
        // PDFBox prepends q to previous streams and writes Q before the appended content.
        if(restore){
            PDStream end=new PDStream(d);
            try(OutputStream out=end.createOutputStream()){out.write(new byte[]{'Q',10});}
            streams.set(slot,end);
        }else streams.remove(slot);
        p.setContents(streams);
        return Pdf.save(d);
    }
}
