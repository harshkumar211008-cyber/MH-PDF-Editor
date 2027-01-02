package com.mh.pdfeditor;

import android.graphics.Bitmap;
import android.graphics.RectF;
import com.tom_roush.pdfbox.contentstream.operator.Operator;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser;
import com.tom_roush.pdfbox.pdfwriter.ContentStreamWriter;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDStream;
import com.tom_roush.pdfbox.pdmodel.font.*;
import com.tom_roush.pdfbox.text.*;
import java.io.*;
import java.util.*;

// Index top-level Tj operators, including unsupported ones, so repeated words stay distinct.
final class TextHit extends PDFTextStripper {
    static final class Run {
        int number,color=Main.INK;
        float size,baseline;
        String text,font;
        byte[] raw;
        final RectF box=new RectF();
        Bitmap preview;
        void replace(PDDocument doc,int page,String next)throws IOException{
            PDPage p=doc.getPage(page);
            List<PDStream> streams=new ArrayList<>();
            p.getContentStreams().forEachRemaining(streams::add);
            int n=0;
            for(int slot=0;slot<streams.size();slot++){
                PDFStreamParser parser=new PDFStreamParser(streams.get(slot));parser.parse();
                List<Object> tokens=parser.getTokens();
                for(int i=0;i<tokens.size();i++){
                    Object op=tokens.get(i);
                    if(!(op instanceof Operator)||!"Tj".equals(((Operator)op).getName())||n++!=number)continue;
                    if(i==0||!(tokens.get(i-1) instanceof COSString)||
                        !Arrays.equals(raw,((COSString)tokens.get(i-1)).getBytes()))break;
                    if(!next.matches("[ -~]*"))throw new IOException("This font supports basic Latin text here. Use Add text for other scripts.");
                    tokens.set(i-1,new COSString(next.getBytes("US-ASCII")));
                    PDStream stream=new PDStream(doc);
                    try(OutputStream out=stream.createOutputStream(COSName.FLATE_DECODE)){
                        new ContentStreamWriter(out).writeTokens(tokens);
                    }
                    streams.set(slot,stream);p.setContents(streams);return;
                }
            }
            throw new IOException("Text changed. Tap the line again.");
        }
    }
    final ArrayList<Run> runs=new ArrayList<>();
    Run current;
    int index;
    TextHit()throws IOException{super();}
    protected void processOperator(Operator op,List<COSBase> args)throws IOException{
        if("Do".equals(op.getName()))return;
        if(!"Tj".equals(op.getName())){super.processOperator(op,args);return;}
        int n=index++;
        PDFont font=getGraphicsState().getTextState().getFont();
        if(args.size()!=1||!(args.get(0) instanceof COSString)||!(font instanceof PDType1Font)||!font.isStandard14()||!font.getName().matches("(Helvetica|Times|Courier).*")){
            super.processOperator(op,args);return;
        }
        Run run=new Run();run.number=n;run.font=font.getName();
        run.raw=((COSString)args.get(0)).getBytes();run.text=new String(run.raw,"ISO-8859-1");
        if(!run.text.trim().isEmpty()&&run.text.matches("[ -~]+")&&Arrays.equals(font.encode(run.text),run.raw)){
            current=run;
            run.color=0xff000000|getGraphicsState().getNonStrokingColor().toRGB();
        }
        try{super.processOperator(op,args);}finally{current=null;}
        if(!run.box.isEmpty())runs.add(run);
    }
    protected void processTextPosition(TextPosition t){
        if(current==null)return;
        float x=t.getX(),y=t.getY(),size=t.getYScale();
        if(size<=0||t.getWidth()<=0)return;
        if(current.box.isEmpty()){current.size=size;current.baseline=y;}
        current.box.union(x,y-size,x+t.getWidth(),y+.22f*size);
    }
    static Run at(PDDocument d,int page,float[] point,float tolerance)throws IOException{
        TextHit scan=new TextHit();scan.setStartPage(page+1);scan.setEndPage(page+1);scan.getText(d);
        PDPage p=d.getPage(page);
        boolean swap=p.getRotation()%180!=0;
        float w=swap?p.getCropBox().getHeight():p.getCropBox().getWidth();
        float h=swap?p.getCropBox().getWidth():p.getCropBox().getHeight();
        float x=point[0]*w,y=point[1]*h;
        Run best=null;double distance=tolerance*w;
        for(Run r:scan.runs){
            RectF b=r.box;
            double gap=Math.hypot(Math.max(0,Math.max(b.left-x,x-b.right)),Math.max(0,Math.max(b.top-y,y-b.bottom)));
            if(gap<=distance){distance=gap;best=r;}
        }
        if(best!=null)best.box.set(best.box.left/w,(best.baseline-best.size)/h,best.box.right/w,best.box.bottom/h);
        return best;
    }
}