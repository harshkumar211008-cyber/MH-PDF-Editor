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
    AlertDialog palette;
    static final String[][] GROUPS={
        {"Edit","Add text","Edit text","Table","Sign"},
        {"Annotate","Draw","Highlight","Comment","Comments"},
        {"Pages","Page ranges","Move","Duplicate","Rotate","Scan","Add photo page","Delete"},
        {"Read","View","Find text","Go to page","Fit"},
        {"Output","Watermark","Compress","Print","Direct USB print","Save copy"}
    };
    static String aliases(String name){
        switch(name){
            case "Page ranges":return "extract remove keep multiple split";
            case "Compress":return "resize size kb mb reduce shrink";
            case "Add photo page":return "image picture import";
            case "Direct USB print":return "printer cable";
            case "Edit text":return "replace change font";
            case "Find text":return "search";
            case "Sign":return "signature";
            case "Comment":return "note";
            default:return "";
        }
    }
    void tools(){
        LinearLayout surface=m.col();
        surface.setPadding(m.dp(16),m.dp(14),m.dp(16),0);
        LinearLayout head=m.row();surface.addView(head);
        TextView title=m.label("All tools",21,true);title.setGravity(Gravity.START);
        m.fill(head,title);
        Button close=m.button("Close",false,()->palette.dismiss());close.setTextColor(Main.RED);
        m.design.background(close,0,10,false);head.addView(close);
        EditText query=new EditText(m);query.setTag("tool-query");
        query.setHint("Find a tool");query.setTextSize(16);query.setSingleLine();
        query.setTextColor(Main.INK);query.setHintTextColor(Design.GRAY);
        query.setPadding(m.dp(14),0,m.dp(10),0);
        query.setCompoundDrawables(m.design.glyph(R.drawable.mh_search,Design.GRAY,20),null,null,null);
        query.setCompoundDrawablePadding(m.dp(10));m.design.background(query,Main.WHITE,16,true);
        surface.addView(query,m.match,m.dp(50));
        ScrollView scroll=new ScrollView(m);LinearLayout box=m.col();scroll.addView(box);
        surface.addView(scroll,new LinearLayout.LayoutParams(m.match,0,1));
        palette=new AlertDialog.Builder(m).setView(surface).create();
        Runnable refresh=()->{
            String term=query.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);
            box.removeAllViews();
            for(String[] group:GROUPS){
                LinearLayout row=null;int count=0;
                for(int i=1;i<group.length;i++){
                    String name=group[i];
                    String keywords=group[0]+" "+name+" "+aliases(name);
                    if(!keywords.toLowerCase(java.util.Locale.ROOT).contains(term))continue;
                    if(count==0)m.design.title(box,group[0]);
                    if(count++%2==0){
                        row=m.row();row.setPadding(0,0,0,m.dp(7));box.addView(row);
                    }else m.design.space(row,8);
                    int color=name.equals(m.tool)||name.equals("Delete")?Main.RED:Design.BLUE;
                    Button card=m.design.card(name,m.design.symbol(name),color,()->{palette.dismiss();run(name);});
                    if(name.equals(m.tool)){card.setSelected(true);m.design.background(card,Main.LIGHT,14,false);}
                    m.fill(row,card);
                }
            }
            if(box.getChildCount()==0){
                TextView empty=m.label("No matching tools. Try “text” or “pages”.",15,false);
                empty.setTag("no-results");empty.setPadding(0,m.dp(32),0,m.dp(20));box.addView(empty);
                Button clear=m.button("Clear search",false,()->query.setText(""));box.addView(clear,m.match,m.wrap);
            }
            m.design.vertical(box,24);scroll.scrollTo(0,0);
        };
        query.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int i,int n,int a){}
            public void afterTextChanged(android.text.Editable e){refresh.run();}
            public void onTextChanged(CharSequence s,int i,int n,int a){}
        });
        refresh.run();palette.show();
        android.view.Window window=palette.getWindow();
        if(window!=null){
            window.setGravity(Gravity.BOTTOM);window.setBackgroundDrawable(m.bg(Design.PAGE,22));
            window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN);
            window.setLayout(Math.min(m.dp(640),m.getResources().getDisplayMetrics().widthPixels),
                Math.min((int)(m.getResources().getDisplayMetrics().heightPixels*.87),m.dp(780)));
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
