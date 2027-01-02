package com.mh.pdfeditor;

import android.app.AlertDialog;
import android.graphics.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.io.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.*;
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.*;
import com.tom_roush.pdfbox.pdmodel.graphics.image.LosslessFactory;

final class Notes {
    static byte[] sign(byte[] data,int index,float x,float y,Bitmap bitmap)throws IOException{
        try(PDDocument doc=PDDocument.load(data)){
            PDPage p=doc.getPage(index);
            try(PDPageContentStream s=new PDPageContentStream(doc,p,PDPageContentStream.AppendMode.APPEND,true,true)){
                float[] size=Pdf.orient(s,p);
                float ratio=bitmap.getHeight()/(float)bitmap.getWidth();
                float w=Math.min(Math.min(180,size[0]*.4f),size[1]/ratio),h=w*ratio;
                s.drawImage(LosslessFactory.createFromImage(doc,bitmap),Math.min(x*size[0],size[0]-w),
                    Math.max(0,(1-y)*size[1]-h),w,h);
            }
            return Pdf.save(doc);
        }
    }
    static void pad(Main m,float[] point){
        Path path=new Path();Paint pen=new Paint(Paint.ANTI_ALIAS_FLAG);
        pen.setColor(0xff163585);pen.setStrokeWidth(m.dp(2));pen.setStyle(Paint.Style.STROKE);
        pen.setStrokeCap(Paint.Cap.ROUND);pen.setStrokeJoin(Paint.Join.ROUND);
        LinearLayout box=m.col();
        View canvas=new View(m){
            protected void onDraw(Canvas c){c.drawPath(path,pen);}
            public boolean onTouchEvent(MotionEvent e){
                if(e.getActionMasked()==MotionEvent.ACTION_DOWN)path.moveTo(e.getX(),e.getY());
                else if(e.getActionMasked()==MotionEvent.ACTION_MOVE)path.lineTo(e.getX(),e.getY());
                invalidate();return true;
            }
        };
        canvas.setBackgroundColor(0xfff1f5fb);box.addView(canvas,m.match,m.dp(148));
        LinearLayout colors=m.row();box.addView(colors);
        for(String color:new String[]{"Black","Blue","Red"})m.fill(colors,m.button(color,false,()->{
            pen.setColor(Color.parseColor(color));canvas.invalidate();
        }));
        AlertDialog dialog=new AlertDialog.Builder(m).setTitle("Draw signature").setView(box)
          .setNeutralButton("Clear",null).setNegativeButton("Cancel",null).setPositiveButton("Place",null).show();
        dialog.getButton(-3).setOnClickListener(v->{path.reset();canvas.invalidate();});
        dialog.getButton(-1).setOnClickListener(v->{
            if(path.isEmpty()){m.info("Draw your signature first.");return;}
            Bitmap image=Bitmap.createBitmap(canvas.getWidth(),canvas.getHeight(),Bitmap.Config.ARGB_8888);
            new Canvas(image).drawPath(path,pen);
            try{
                Bitmap ink=SignatureMark.clean(image);dialog.dismiss();m.startMark(ink,point);
            }catch(IOException error){m.info(error.getMessage());}
            finally{image.recycle();}
        });
    }
    static List<String> read(byte[] data,int index)throws IOException{
        List<String> text=new ArrayList<>();
        try(PDDocument doc=PDDocument.load(data)){
            for(PDAnnotation note:doc.getPage(index).getAnnotations())
                if(note instanceof PDAnnotationText)text.add(note.getContents()==null?"(empty)":note.getContents());
        }
        return text;
    }
    static byte[] write(byte[] data,int index,float x,float y,String text,int remove)throws IOException{
        try(PDDocument doc=PDDocument.load(data)){
            PDPage p=doc.getPage(index);List<PDAnnotation> items=p.getAnnotations();
            if(remove>=0){
                int n=0;
                for(int i=0;i<items.size();i++)if(items.get(i) instanceof PDAnnotationText&&n++==remove){items.remove(i);break;}
            }else{
                float u=x,v=1-y;
                switch(p.getRotation()){
                    case 90:u=y;v=x;break;
                    case 180:u=1-x;v=y;break;
                    case 270:u=1-y;v=1-x;break;
                }
                PDRectangle r=p.getCropBox();float edge=Math.min(20,Math.min(r.getWidth(),r.getHeight()));
                PDAnnotationText note=new PDAnnotationText();
                note.setRectangle(new PDRectangle(r.getLowerLeftX()+Math.min(r.getWidth()*u,r.getWidth()-edge),
                    r.getLowerLeftY()+Math.max(0,r.getHeight()*v-edge),edge,edge));
                note.setContents(text);note.setName("Comment");note.setTitlePopup("MH PDF Editor");
                note.setModifiedDate(Calendar.getInstance());items.add(note);
            }
            return Pdf.save(doc);
        }
    }
    static void add(Main m,float[] pos){
        EditText input=new EditText(m);input.setHint("Write a comment");
        new AlertDialog.Builder(m).setTitle("Page "+(m.page+1)).setView(input).setNegativeButton("Cancel",null)
        .setPositiveButton("Add",(d,i)->{
            String text=input.getText().toString().trim();
            if(!text.isEmpty())m.work("Adding comment…",()->write(m.data,m.page,pos[0],pos[1],text,-1),
                b->m.apply(b,m.page,()->m.info("Added to All tools → Comments")));
        }).show();
    }
    static void list(Main m){
        m.work("Reading comments…",()->read(m.data,m.page),items->{
            if(items.isEmpty()){m.info("No comments on this page.");return;}
            new AlertDialog.Builder(m).setTitle("Comments · Page "+(m.page+1)).setNegativeButton("Close",null)
              .setItems(items.toArray(new String[0]),(d,i)->new AlertDialog.Builder(m).setMessage(items.get(i))
              .setNegativeButton("Close",null).setPositiveButton("Delete",(dlg,k)->m.modify(()->write(m.data,m.page,0,0,null,i))).show()).show();
        });
    }
}
