package com.mh.pdfeditor;

import java.util.*;
import java.io.*;
import java.util.zip.*;
import java.nio.charset.StandardCharsets;

// All extracted values are literal text, including cells that look like formulas.
final class OfficeOut {
    static final String NS="http://schemas.openxmlformats.org/";
    static final String REL=NS+"officeDocument/2006/relationships";
    static final String START="<Relationships xmlns=\""+NS+"package/2006/relationships\">";
    static final String END="</Relationships>";
    static final String TYPES="<Types xmlns=\""+NS+"package/2006/content-types\"><Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/>";
    static String escape(String s){
        return s.replaceAll("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ufffe\\uffff]","").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;");
    }
    static String rel(int id,String kind,String path){
        return "<Relationship Id=\"rId"+id+"\" Type=\""+REL+"/"+kind+"\" Target=\""+path+"\"/>";
    }
    static String type(String path,String mime){
        return "<Override PartName=\"/"+path+"\" ContentType=\"application/vnd.openxmlformats-officedocument."+mime+"+xml\"/>";
    }
    static void add(ZipOutputStream z,String name,String body)throws IOException{add(z,name,body.getBytes(StandardCharsets.UTF_8));}
    static void add(ZipOutputStream z,String name,byte[] body)throws IOException{
        z.putNextEntry(new ZipEntry(name));z.write(body);z.closeEntry();
    }
    static String col(int i){
        String s="";
        while(i>0){i--;s=(char)('A'+i%26)+s;i/=26;}
        return s;
    }
    static String csv(String cell){
        if(cell.trim().matches("^[=+@\\-].*"))cell="'"+cell;
        return "\""+cell.replace("\"","\"\"")+"\"";
    }
    static byte[] text(List<String> pages,String ext)throws IOException{
        String full=String.join("\n\n",pages);
        if(ext.equals("html"))return ("<!doctype html><meta charset=\"utf-8\"><title>PDF export</title><pre style=\"white-space:pre-wrap\">"+escape(full)+"</pre>").getBytes("UTF-8");
        if(ext.equals("txt")||ext.equals("md"))return full.getBytes("UTF-8");
        boolean sheet=ext.equals("xlsx"),csv=ext.equals("csv");
        StringBuilder body=new StringBuilder();
        int row=0;
        for(int p=0;p<pages.size();p++){
            if(!sheet&&!csv&&p>0)body.append("<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>");
            for(String line:pages.get(p).split("\\r?\\n")){
                if(++row>80000||body.length()>12000000)throw new IOException("Export fewer pages at a time.");
                if(!sheet&&!csv){
                    body.append("<w:p><w:r><w:t xml:space=\"preserve\">").append(escape(line)).append("</w:t></w:r></w:p>");
                    continue;
                }
                if(sheet)body.append("<row r=\"").append(row).append("\">");
                int col=0;
                for(String cell:line.split("\\t| {2,}",-1)){
                    if(++col>16384||cell.length()>32767)throw new IOException("Use TXT for very long rows.");
                    if(csv){if(col>1)body.append(',');body.append(csv(cell));}
                    else body.append("<c r=\"").append(col(col)).append(row).append("\" t=\"inlineStr\"><is><t xml:space=\"preserve\">").append(escape(cell)).append("</t></is></c>");
                }
                body.append(csv?"\r\n":"</row>");
            }
        }
        if(csv)return body.toString().getBytes("UTF-8");
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        try(ZipOutputStream z=new ZipOutputStream(out)){
            String root=sheet?"xl/workbook.xml":"word/document.xml";
            add(z,"_rels/.rels",START+rel(1,"officeDocument",root)+END);
            if(sheet){
                String ns=NS+"spreadsheetml/2006/main";
                add(z,"[Content_Types].xml",TYPES+type(root,"spreadsheetml.sheet.main")+type("xl/worksheets/sheet1.xml","spreadsheetml.worksheet")+"</Types>");
                add(z,root,"<workbook xmlns=\""+ns+"\" xmlns:r=\""+REL+"\"><sheets><sheet name=\"PDF\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>");
                add(z,"xl/_rels/workbook.xml.rels",START+rel(1,"worksheet","worksheets/sheet1.xml")+END);
                add(z,"xl/worksheets/sheet1.xml","<worksheet xmlns=\""+ns+"\"><cols><col min=\"1\" max=\"20\" width=\"32\" customWidth=\"1\"/></cols><sheetData>"+body+"</sheetData></worksheet>");
            }else{
                add(z,"[Content_Types].xml",TYPES+type(root,"wordprocessingml.document.main")+"</Types>");
                add(z,root,"<w:document xmlns:w=\""+NS+"wordprocessingml/2006/main\"><w:body>"+body+"<w:sectPr/></w:body></w:document>");
            }
        }
        return out.toByteArray();
    }
    interface Render {byte[] render(int page)throws Exception;}
    static byte[] slides(InputStream shell,int n,Render render)throws Exception{
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        try(ZipOutputStream z=new ZipOutputStream(out);ZipInputStream zip=new ZipInputStream(shell)){
            StringBuilder ids=new StringBuilder(),rels=new StringBuilder(),types=new StringBuilder();
            for(int i=1;i<=n;i++){
                if(out.size()>40000000)throw new IOException("Export fewer slides.");
                String path="ppt/slides/slide"+i+".xml";
                types.append(type(path,"presentationml.slide"));
                ids.append("<p:sldId id=\""+(255+i)+"\" r:id=\"rId"+(100+i)+"\"/>");
                rels.append(rel(100+i,"slide","slides/slide"+i+".xml"));
                add(z,"ppt/media/page"+i+".jpg",render.render(i-1));
                add(z,"ppt/slides/_rels/slide"+i+".xml.rels",START+rel(1,"slideLayout","../slideLayouts/slideLayout7.xml")+rel(2,"image","../media/page"+i+".jpg")+END);
                add(z,path,"<p:sld xmlns:p=\""+NS+"presentationml/2006/main\" xmlns:a=\""+NS+"drawingml/2006/main\" xmlns:r=\""+REL+"\"><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/><p:pic><p:nvPicPr><p:cNvPr id=\"2\" name=\"Page "+i+"\"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed=\"rId2\"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"6858000\"/></a:xfrm><a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr></p:pic></p:spTree></p:cSld></p:sld>");
            }
            ZipEntry e;byte[] buf=new byte[8192];
            while((e=zip.getNextEntry())!=null){
                ByteArrayOutputStream content=new ByteArrayOutputStream();int k;
                while((k=zip.read(buf))!=-1)content.write(buf,0,k);
                String name=e.getName(),xml=content.toString("UTF-8");
                if(name.equals("[Content_Types].xml"))xml=xml.replace("</Types>",types+"</Types>");
                if(name.equals("ppt/presentation.xml"))xml=xml.replace("<p:sldIdLst/>","<p:sldIdLst>"+ids+"</p:sldIdLst>");
                if(name.equals("ppt/_rels/presentation.xml.rels"))xml=xml.replace(END,rels+END);
                add(z,name,xml);
            }
        }
        return out.toByteArray();
    }
}
