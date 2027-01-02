package com.mh.pdfeditor;

import android.app.AlertDialog;
import android.widget.*;
import android.view.*;
import android.text.InputType;

final class Workspace {
    final Main m;
    Workspace(Main main){m=main;}
    Spinner choices(LinearLayout box,String... entries){
        Spinner spinner=new Spinner(m);
        spinner.setAdapter(new ArrayAdapter<>(m,android.R.layout.simple_spinner_dropdown_item,entries));
        box.addView(spinner,m.match,m.dp(48));return spinner;
    }
    EditText number(LinearLayout box,String hint,String value){
        EditText field=new EditText(m);field.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL);
        field.setHint(hint);field.setContentDescription(hint);field.setText(value);field.setSelectAllOnFocus(true);
        box.addView(field);return field;
    }
    void create(){
        ScrollView scroll=new ScrollView(m);LinearLayout box=m.col();scroll.addView(box);
        box.setPadding(m.dp(18),0,m.dp(18),0);
        Spinner paper=choices(box,"A4","Letter","Legal","A3","Custom · mm","Custom · inches");
        LinearLayout dims=m.col();box.addView(dims);
        EditText width=number(dims,"Width",""),height=number(dims,"Height","");
        dims.setVisibility(View.GONE);
        paper.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> p){dims.setVisibility(View.GONE);}
            public void onItemSelected(AdapterView<?> p,View v,int i,long id){dims.setVisibility(i>=4?View.VISIBLE:View.GONE);}
        });
        Spinner direction=choices(box,"Portrait","Landscape");
        Spinner color=choices(box,"White paper","Cream paper","Blue paper");
        Spinner pattern=choices(box,"Plain","Grid","Ruled");
        box.addView(m.label("Number of pages",14,true));
        EditText pages=number(box,"Pages","1");pages.setInputType(InputType.TYPE_CLASS_NUMBER);
        AlertDialog dialog=new AlertDialog.Builder(m).setTitle("New PDF").setView(scroll)
            .setNegativeButton("Cancel",null).setPositiveButton("Create",null).show();
        dialog.getButton(-1).setOnClickListener(v->{
            try{
                int i=paper.getSelectedItemPosition(),n=Integer.parseInt(pages.getText().toString());
                float factor=i==4?72/25.4f:72;
                float w=i<4?new float[]{595.28f,612,612,841.89f}[i]:Float.parseFloat(width.getText().toString())*factor;
                float h=i<4?new float[]{841.89f,792,1008,1190.55f}[i]:Float.parseFloat(height.getText().toString())*factor;
                if(n<1||n>200||Math.min(w,h)<72||Math.max(w,h)>2880){m.info("Use 1–200 pages and dimensions from 1 to 40 inches.");return;}
                boolean wide=direction.getSelectedItemPosition()==1;
                int lines=pattern.getSelectedItemPosition(),bg=color.getSelectedItemPosition();
                dialog.dismiss();
                m.work("Creating…",()->Pages.blank(wide?Math.max(w,h):Math.min(w,h),wide?Math.min(w,h):Math.max(w,h),n,lines,bg),b->m.open(b,true));
            }catch(NumberFormatException e){m.info("Enter the page count and paper dimensions.");}
        });
    }
    void jump(boolean move){
        LinearLayout box=m.col();
        EditText dest=number(box,"Page number",""+(m.page+1));dest.setInputType(InputType.TYPE_CLASS_NUMBER);
        AlertDialog dialog=new AlertDialog.Builder(m).setTitle(move?"Move page to":"Go to page").setMessage("1 – "+m.count)
          .setView(box).setNegativeButton("Cancel",null).setPositiveButton(move?"Move":"Go",null).show();
        dialog.getButton(-1).setOnClickListener(v->{
            try{
                int target=Integer.parseInt(dest.getText().toString())-1;
                if(target<0||target>=m.count)throw new NumberFormatException();
                dialog.dismiss();
                if(target!=m.page){if(move)change("Move",target);else m.go(target-m.page);}
            }catch(NumberFormatException e){dest.setError("Choose a page from 1 to "+m.count);}
        });
    }
    void change(String op,int target){
        m.work("Updating pages…",()->Pages.change(m.data,m.page,op,target),b->m.apply(b,target));
    }
    void find(){
        LinearLayout box=m.col();EditText input=new EditText(m);input.setSingleLine();input.setHint("Search this PDF");box.addView(input);
        CheckBox exact=new CheckBox(m);exact.setText("Match case");box.addView(exact);
        new AlertDialog.Builder(m).setTitle("Find text").setView(box).setNegativeButton("Cancel",null)
        .setPositiveButton("Find",(d,i)->{
            String term=input.getText().toString().trim();boolean match=exact.isChecked();
            if(term.isEmpty()){m.info("Enter a word or phrase.");return;}
            m.work("Searching…",()->Pages.find(m.data,term,match),hits->{
                if(hits.isEmpty()){m.info("No matching text. Image-only pages need OCR.");return;}
                String[] names=new String[hits.size()];
                for(int k=0;k<hits.size();k++)names[k]="Page "+(hits.get(k)+1);
                new AlertDialog.Builder(m).setTitle("Matching pages · "+names.length).setItems(names,(dlg,k)->m.go(hits.get(k)-m.page))
                .setNegativeButton("Close",null).show();
            });
        }).show();
    }
    void ranges(){
        LinearLayout box=m.col();box.setPadding(m.dp(20),0,m.dp(20),0);
        Spinner action=choices(box,"Keep selected pages","Delete selected pages","Rotate clockwise","Rotate counterclockwise");
        EditText spec=new EditText(m);spec.setSingleLine(true);spec.setHint("1-3, 5, 8-10");spec.setContentDescription("Page numbers");
        spec.setText(String.valueOf(m.page+1));spec.selectAll();box.addView(spec);
        TextView hint=m.label("",14,false);box.addView(hint);
        AlertDialog dialog=new AlertDialog.Builder(m).setTitle("Page ranges").setView(box)
            .setPositiveButton("Apply",null).setNegativeButton("Cancel",null).show();
        Runnable preview=()->{
            try{
                int chosen=Pages.range(spec.getText().toString(),m.count).cardinality();
                int op=action.getSelectedItemPosition();
                int result=op==0?chosen:op==1?m.count-chosen:m.count;
                hint.setText(result<1?"Keep at least one page.":chosen+" of "+m.count+" selected · "+result+" after editing");
                dialog.getButton(-1).setEnabled(result>0);
            }catch(IllegalArgumentException error){
                hint.setText(error.getMessage());dialog.getButton(-1).setEnabled(false);
            }
        };
        spec.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){preview.run();}
            public void afterTextChanged(android.text.Editable text){}
        });
        action.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> p,View v,int i,long id){preview.run();}
            public void onNothingSelected(AdapterView<?> p){}
        });
        preview.run();
        dialog.getButton(-1).setOnClickListener(v->{
            java.util.BitSet set=Pages.range(spec.getText().toString(),m.count);
            int op=action.getSelectedItemPosition();
            dialog.dismiss();
            int focus=op==0?0:op==1?Math.min(set.nextSetBit(0),m.count-set.cardinality()-1):set.nextSetBit(0);
            m.work("Updating pages…",()->Pages.batch(m.data,set,op),b->m.apply(b,focus,()->m.info("Pages updated · Undo or save a copy")));
        });
    }
    void watermark(){
        EditText field=new EditText(m);field.setSingleLine(true);field.setHint("e.g. COPY");
        new AlertDialog.Builder(m).setTitle("Watermark all pages").setView(field)
            .setMessage("Diagonal text at 22% opacity. You can undo before saving.")
            .setNegativeButton("Cancel",null).setPositiveButton("Apply",(d,i)->{
                String text=field.getText().toString();m.modify(()->Pdf.watermark(m.data,text));
            }).show();
    }
    void tools(){
        ScrollView scroll=new ScrollView(m);LinearLayout box=m.col();scroll.addView(box);
        box.setPadding(m.dp(14),0,m.dp(14),m.dp(12));
        AlertDialog menu=new AlertDialog.Builder(m).setTitle("All tools").setView(scroll).setNegativeButton("Close",null).create();
        group(menu,box,"Read","View","Find text","Go to page","Fit");
        group(menu,box,"Edit","Add text","Edit text","Draw","Highlight","Table","Sign","Comment","Comments");
        group(menu,box,"Pages","Page ranges","Move","Duplicate","Rotate","Delete","Scan","Add photo page");
        group(menu,box,"Output","Watermark","Compress","Print","Direct USB print","Save copy");
        menu.show();
        android.view.Window window=menu.getWindow();
        if(window!=null){
            window.setGravity(Gravity.BOTTOM);window.setBackgroundDrawable(m.bg(Design.PAGE,22));
            window.setLayout(m.match,Math.min((int)(m.getResources().getDisplayMetrics().heightPixels*.84),m.dp(760)));
        }
    }
    void group(AlertDialog menu,LinearLayout box,String title,String... items){
        TextView heading=m.label(title,15,true);heading.setTextColor(Main.RED);heading.setGravity(Gravity.START);
        heading.setPadding(0,m.dp(12),0,m.dp(4));box.addView(heading);
        LinearLayout row=null;
        for(int i=0;i<items.length;i++){
            if(i%2==0){row=m.row();row.setPadding(0,0,0,m.dp(6));box.addView(row);}else m.design.space(row,7);
            String name=items[i];m.fill(row,m.design.card(name,m.design.symbol(name),name.equals("Delete")?Main.RED:Design.GRAY,()->{menu.dismiss();run(name);}));
        }
    }
    void run(String name){
        switch(name){
            case "Find text":find();break;
            case "Go to page":jump(false);break;
            case "Fit":m.paper.fit();break;
            case "Page ranges":ranges();break;
            case "Move":jump(true);break;
            case "Duplicate":change(name,m.page+1);break;
            case "Delete":
                if(m.count==1){m.info("Keep at least one page.");return;}
                new AlertDialog.Builder(m).setTitle("Delete page "+(m.page+1)+"?")
                  .setNegativeButton("Cancel",null).setPositiveButton("Delete",(d,i)->change(name,Math.min(m.page,m.count-2))).show();break;
            case "Add photo page":m.pick(Main.PHOTO);break;
            case "Direct USB print":Printing.usb(m);break;
            case "Save copy":m.save();break;
            case "Watermark":watermark();break;
            case "Print":Printing.choose(m);break;
            case "Comments":Notes.list(m);break;
            default:m.select(name);
        }
    }
}
