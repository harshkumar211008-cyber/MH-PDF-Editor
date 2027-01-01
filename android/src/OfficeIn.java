package com.mh.pdfeditor;

import java.io.*;
import java.util.*;
import java.util.zip.*;
import android.util.Xml;
import org.xmlpull.v1.XmlPullParser;

// Read document text only. Do not load relationships, remote resources or macros.
final class OfficeIn {
    static Map<String,byte[]> parts(byte[] bytes)throws IOException{
        Map<String,byte[]> items=new HashMap<>();
        int count=0,total=0;
        try(ZipInputStream z=new ZipInputStream(new ByteArrayInputStream(bytes))){
            ZipEntry e;byte[] buf=new byte[16384];
            while((e=z.getNextEntry())!=null){
                if(++count>3000)throw new IOException("Too many document parts.");
                String name=e.getName();
                boolean keep=name.matches("word/document\\.xml|xl/(sharedStrings|worksheets/sheet[0-9]{1,6})\\.xml|ppt/slides/slide[0-9]{1,6}\\.xml|content\\.xml");
                ByteArrayOutputStream out=new ByteArrayOutputStream();
                int n;
                while((n=z.read(buf))!=-1){
                    if((total+=n)>64000000||out.size()>8000000)throw new IOException("Document is too large after expansion.");
                    if(keep)out.write(buf,0,n);
                }
                if(keep)items.put(name,out.toByteArray());
            }
        }
        if(items.isEmpty())throw new IOException("No supported document content was found.");
        return items;
    }
    static int number(String path){return Integer.parseInt(path.replaceAll("[^0-9]",""));}
    static String text(byte[] bytes,String ext)throws Exception{
        Map<String,byte[]> data=parts(bytes);
        List<String> strings=new ArrayList<>();
        boolean excel=ext.equals("xlsx"),slides=ext.equals("pptx");
        if(excel&&data.containsKey("xl/sharedStrings.xml"))parse(data.get("xl/sharedStrings.xml"),strings,true,false);
        List<String> keys=new ArrayList<>();
        for(String key:data.keySet()){
            if(excel?key.startsWith("xl/worksheets/"):slides?key.startsWith("ppt/"):ext.equals("docx")?key.equals("word/document.xml"):key.equals("content.xml"))
                keys.add(key);
        }
        if(keys.isEmpty())throw new IOException("Incorrect document type.");
        if(excel||slides)keys.sort(Comparator.comparingInt(OfficeIn::number));
        StringBuilder full=new StringBuilder();
        for(String key:keys){
            String text=parse(data.get(key),strings,false,excel);
            if(!text.trim().isEmpty()){
                if(full.length()>0)full.append('\f');
                full.append(text);
                if(full.length()>800000)throw new IOException("Too much document text.");
            }
        }
        return full.toString();
    }
    static String parse(byte[] xml,List<String> strings,boolean shared,boolean excel)throws Exception{
        XmlPullParser x=Xml.newPullParser();
        x.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL,false);
        x.setInput(new ByteArrayInputStream(xml),null);
        StringBuilder b=new StringBuilder(),cell=new StringBuilder();
        boolean capture=false;String kind="";
        int column=0,paragraph=0;
        for(int event=x.nextToken();event!=XmlPullParser.END_DOCUMENT;event=x.nextToken()){
            if(x.getDepth()>128||event==XmlPullParser.DOCDECL||b.length()>800000)throw new IOException("Unsupported document structure.");
            String name=x.getName();
            if(event==XmlPullParser.START_TAG){
                if("si".equals(name))cell.setLength(0);
                if("p".equals(name)||"h".equals(name))paragraph++;
                if("c".equals(name)&&excel){
                    cell.setLength(0);kind=x.getAttributeValue(null,"t");
                    String ref=x.getAttributeValue(null,"r");int col=0;
                    if(ref!=null&&ref.matches("[A-Z]{1,3}[0-9]+"))for(char ch:ref.toCharArray()){
                        if(ch<'A')break;
                        col=col*26+ch-'A'+1;
                    }
                    if(col>16384)throw new IOException("Column outside spreadsheet.");
                    while(column+1<col){b.append('\t');column++;}
                }
                if("t".equals(name)||"v".equals(name))capture=true;
                if("tab".equals(name))b.append('\t');
                if("br".equals(name)||"line-break".equals(name))b.append('\n');
            }else if(event==XmlPullParser.TEXT||event==XmlPullParser.CDSECT||event==XmlPullParser.ENTITY_REF){
                if(shared||excel){if(capture)cell.append(x.getText());}
                else if(paragraph>0||capture)b.append(x.getText());
            }else if(event==XmlPullParser.END_TAG){
                if("t".equals(name)||"v".equals(name))capture=false;
                if("p".equals(name)||"h".equals(name)){paragraph--;b.append('\n');}
                if("si".equals(name)&&shared)strings.add(cell.toString());
                if("c".equals(name)&&excel){
                    String v=cell.toString();
                    if("s".equals(kind))v=strings.get(Integer.parseInt(v.trim()));
                    b.append(v).append('\t');column++;
                }
                if("row".equals(name)){column=0;b.append('\n');}
            }
        }
        return b.toString();
    }
}
