package com.mh.pdfeditor;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;

final class Converters {
    static final int IMAGE=30,PDF=31,DOCUMENT=32,EXPORT=33,SAVE=34;
    static final String[] IMAGES={"jpg","png","webp"};
    static final String[] FORMATS={"docx","xlsx","pptx","jpg","png","webp","txt","csv","html","md"};
    final Main m;
    final Workspace ui;
    byte[] pending;
    String output;
    final List<Uri> inputs=new ArrayList<>();
    Converters(Main m){this.m=m;ui=new Workspace(m);}
    static long limit(String value,boolean mb){
        try{
            double n=Double.parseDouble(value.trim().replace(',','.'))*(mb?1000000:1000);
            if(n>=100&&n<=50000000)return (long)Math.floor(n);
        }catch(NumberFormatException e){throw new IllegalArgumentException("Enter a numeric size.",e);}
        throw new IllegalArgumentException("Choose a size from 0.1 KB to 50 MB.");
    }
    static String size(long n){return String.format(Locale.ROOT,n>=1000000?"%.2f MB":"%.2f KB",n/(n>=1000000?1000000d:1000d));}
    void home(LinearLayout box){
        Design d=m.design;
        d.title(box,"Convert & resize");
        if(d.night)((TextView)box.getChildAt(box.getChildCount()-1)).setTextColor(Main.WHITE);
        LinearLayout sizes=m.row();
        m.fill(sizes,d.card("Image KB / MB",R.drawable.mh_fileimage,Design.BLUE,()->pick(IMAGE,false)));
        d.space(sizes,9);
        m.fill(sizes,d.card("PDF KB / MB",R.drawable.mh_shrink,Main.RED,()->pick(PDF,false)));
        box.addView(sizes);d.vertical(box,9);
        LinearLayout formats=m.row();
        m.fill(formats,d.card("Documents to PDF",R.drawable.mh_filedown,Design.GREEN,this::documents));
        d.space(formats,9);
        m.fill(formats,d.card("PDF to files",R.drawable.mh_fileoutput,Design.VIOLET,()->pick(EXPORT,false)));
        for(LinearLayout row:new LinearLayout[]{sizes,formats}){
            for(int i=0;i<row.getChildCount();i++)if(row.getChildAt(i) instanceof Button){
                Button b=(Button)row.getChildAt(i);d.homeButton(b);
                if(d.dense)b.setMinHeight(m.dp(48));
            }
        }
        box.addView(formats);
    }
    void documents(){
        new AlertDialog.Builder(m).setTitle("Documents to PDF")
        .setItems(new String[]{"Word, Excel or PowerPoint · DOCX, XLSX, PPTX","OpenDocument · ODT, ODS, ODP","Text, CSV, TSV, Markdown or HTML","Images · one page per photo"},(d,i)->{
            if(i==3)pick(DOCUMENT,true);
            else new AlertDialog.Builder(m).setTitle("Text conversion").setMessage("Text and cell values flow onto A4 pages. Original formatting, pictures, charts and complex tables may be lost. Review the PDF before saving.")
                .setPositiveButton("Choose file",(a,k)->pick(DOCUMENT,false)).setNegativeButton("Cancel",null).show();
        }).setNegativeButton("Cancel",null).show();
    }
    void pick(int id,boolean photos){
        inputs.clear();pending=null;
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType(id==IMAGE||photos?"image/*":id==DOCUMENT?"*/*":"application/pdf");
        if(photos)i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
        try{m.startActivityForResult(i,id);}catch(ActivityNotFoundException e){m.info("Android file picker unavailable.");}
    }
    void result(int id,int code,Intent result){
        if(code!=Activity.RESULT_OK||result==null){pending=null;inputs.clear();return;}
        Uri uri=result.getData();
        if(id==SAVE){save(uri);return;}
        inputs.clear();
        ClipData clip=result.getClipData();
        if(clip!=null&&id==DOCUMENT){
            for(int j=0;j<clip.getItemCount();j++)inputs.add(clip.getItemAt(j).getUri());
        }else if(uri!=null)inputs.add(uri);
        if(inputs.isEmpty()||inputs.contains(null)||inputs.size()>30){m.info("Choose 1–30 files.");return;}
        Uri first=inputs.get(0);
        if(id==DOCUMENT){
            List<Uri> selected=new ArrayList<>(inputs);
            m.work("Creating PDF…",()->{
                String name=new Recent(m).name(first);
                String ext=name.substring(name.lastIndexOf('.')+1).toLowerCase(Locale.ROOT);
                String type=m.getContentResolver().getType(first);
                if(selected.size()>1||(type!=null&&type.startsWith("image/"))||Arrays.asList("jpg","jpeg","png","webp","bmp","heic").contains(ext))
                    return Conversion.photos(m,selected);
                return Conversion.document(m,m.read(first),ext);
            },bytes->m.open(bytes,true));
        }else if(id==EXPORT)export(first);
        else target(first,id==IMAGE);
    }
    void target(Uri uri,boolean image){
        LinearLayout box=m.col();box.setPadding(m.dp(20),0,m.dp(20),0);
        EditText amount=ui.number(box,"Maximum size","200");
        Spinner units=ui.choices(box,"KB","MB");
        Spinner format=image?ui.choices(box,"JPEG · white background","PNG · transparency","WebP"):null;
        AlertDialog dialog=new AlertDialog.Builder(m).setTitle(image?"Resize image":"Compress PDF")
          .setMessage(image?"Dimensions may decrease to meet the limit.":"Keeps PDF pages and text. Some files cannot reach very small limits.")
          .setView(box).setNegativeButton("Cancel",null).setPositiveButton("Convert",null).show();
        dialog.getButton(-1).setOnClickListener(v->{
            long max;
            try{max=limit(amount.getText().toString(),units.getSelectedItemPosition()==1);}
            catch(IllegalArgumentException e){amount.setError(e.getMessage());return;}
            String ext=image?IMAGES[format.getSelectedItemPosition()]:"pdf";dialog.dismiss();
            m.work("Optimizing…",()->{
                byte[] source=m.read(uri);
                if(!image)return new Result(source.length,Conversion.shrink(source,max),ext);
                Bitmap bitmap=Scan.read(m,uri);
                try{return new Result(source.length,Conversion.image(bitmap,ext,max),ext);}
                finally{bitmap.recycle();}
            },r->preview(r,max));
        });
    }
    static final class Result {
        final int before;final byte[] bytes;final String ext;
        Result(int before,byte[] bytes,String ext){this.before=before;this.bytes=bytes;this.ext=ext;}
    }
    void export(Uri uri){
        new AlertDialog.Builder(m).setTitle("PDF to files")
          .setItems(new String[]{"Word · editable text (.docx)","Excel · extracted rows (.xlsx)","PowerPoint · page images (.pptx)","JPEG","PNG","WebP","Plain text","CSV · extracted rows","HTML · text","Markdown · plain text"},(d,i)->{
              String ext=FORMATS[i];
              m.work("Exporting "+ext.toUpperCase(Locale.ROOT)+"…",()->{
                  byte[] data=m.read(uri);
                  byte[] converted=Conversion.export(m,data,ext);
                  boolean zip=Arrays.asList(IMAGES).contains(ext)&&m.pageCount(data)>1;
                  return new Result(data.length,converted,zip?"zip":ext);
              },r->preview(r,0));
          }).setNegativeButton("Cancel",null).show();
    }
    void preview(Result r,long max){
        String message=size(r.before)+"  →  "+size(r.bytes.length)+" ("+r.bytes.length+" bytes)";
        if(max>0)message+=r.bytes.length>max?"\nAbove the limit. This is the smallest result found.":"\nWithin your size limit.";
        if(r.ext.equals("zip"))message+="\nOne image per page in a ZIP archive.";
        pending=r.bytes;output=r.ext;
        new AlertDialog.Builder(m).setTitle(r.ext.toUpperCase(Locale.ROOT)+" copy").setMessage(message)
          .setOnCancelListener(d->pending=null).setNegativeButton("Cancel",(d,i)->pending=null)
          .setPositiveButton("Save copy",(d,i)->{
              String mime=android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(output);
              Intent save=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(mime==null?"application/octet-stream":mime)
                .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"MH-converted."+output);
              try{m.startActivityForResult(save,SAVE);}catch(ActivityNotFoundException e){pending=null;m.info("No save location available.");}
          }).show();
    }
    void save(Uri target){
        byte[] result=pending;pending=null;
        if(target==null||inputs.contains(target)){m.info("Choose a different file. Original unchanged.");return;}
        if(result==null){m.info("Conversion expired. Please convert again.");return;}
        m.work("Saving copy…",()->{
            try(OutputStream out=m.getContentResolver().openOutputStream(target,"wt")){
                if(out==null)throw new IOException("Choose another save location.");
                out.write(result);
            }
            return new Recent(m).name(target);
        },name->{m.info("Saved "+name);if("pdf".equals(output)){new Recent(m).remember(target,name);m.home(false);}});
    }
}
