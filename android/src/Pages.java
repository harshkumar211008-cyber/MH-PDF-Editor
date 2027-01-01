package com.mh.pdfeditor;

import java.io.*;
import java.util.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import com.tom_roush.pdfbox.text.PDFTextStripper;

final class Pages {
    static byte[] blank(float w,float h,int count,int pattern,int color)throws IOException{
        if(!(w>=72&&h>=72&&w<=2880&&h<=2880&&count>=1&&count<=200))
            throw new IOException("Use 1–200 pages and dimensions between 1 and 40 inches.");
        try(PDDocument doc=new PDDocument()){
            for(int i=0;i<count;i++){
                PDPage p=new PDPage(new PDRectangle(w,h));doc.addPage(p);
                if(color==0&&pattern==0)continue;
                try(PDPageContentStream s=new PDPageContentStream(doc,p)){
                    if(color!=0){
                        if(color==1)s.setNonStrokingColor(255,249,231);
                        else s.setNonStrokingColor(235,246,255);
                        s.addRect(0,0,w,h);s.fill();
                    }
                    if(pattern!=0){
                        s.setStrokingColor(176,196,217);s.setLineWidth(.4f);
                        for(int y=24;y<h-12;y+=pattern==1?18:24){s.moveTo(12,h-y);s.lineTo(w-12,h-y);}
                        if(pattern==1)for(int x=24;x<w-12;x+=18){s.moveTo(x,12);s.lineTo(x,h-12);}
                        s.stroke();
                    }
                }
            }
            return Pdf.save(doc);
        }
    }
    static List<Integer> find(byte[] data,String query,boolean exact)throws IOException{
        List<Integer> pages=new ArrayList<>();
        String term=exact?query:query.toLowerCase(Locale.ROOT);
        try(PDDocument doc=PDDocument.load(data)){
            PDFTextStripper stripper=new PDFTextStripper(){
                protected void endPage(PDPage page)throws IOException{
                    super.endPage(page);
                    StringBuffer text=((StringWriter)getOutput()).getBuffer();
                    if((exact?text.toString():text.toString().toLowerCase(Locale.ROOT)).contains(term))
                        pages.add(getCurrentPageNo()-1);
                    text.setLength(0);
                }
            };
            stripper.setSortByPosition(true);
            stripper.writeText(doc,new StringWriter());
        }
        return pages;
    }
    static byte[] change(byte[] data,int index,String action,int target)throws IOException{
        try(PDDocument doc=PDDocument.load(data)){
            PDPageTree tree=doc.getPages();PDPage p=tree.get(index);
            switch(action){
                case "Rotate":p.setRotation((p.getRotation()+90)%360);break;
                case "Delete":
                    if(tree.getCount()==1)throw new IOException("Keep at least one page.");
                    doc.removePage(index);break;
                case "Move":
                    if(index!=target){
                        PDPage anchor=tree.get(target);
                        PDRectangle media=p.getMediaBox(),crop=p.getCropBox();
                        PDResources res=p.getResources();int rotation=p.getRotation();
                        doc.removePage(index);
                        p.setMediaBox(media);p.setCropBox(crop);p.setResources(res);p.setRotation(rotation);
                        if(index<target)tree.insertAfter(p,anchor);else tree.insertBefore(p,anchor);
                    }
                    break;
                case "Duplicate":
                    if(!p.getAnnotations().isEmpty())throw new IOException("Duplicating pages with interactive annotations is unavailable.");
                    PDPage copy=doc.importPage(p);copy.setResources(p.getResources());
                    doc.removePage(tree.getCount()-1);tree.insertAfter(copy,p);break;
                default:throw new IOException("Unknown page operation.");
            }
            return Pdf.save(doc);
        }
    }
}
