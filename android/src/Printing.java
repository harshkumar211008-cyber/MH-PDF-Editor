package com.mh.pdfeditor;
import android.app.*;
import android.os.*;
import android.print.*;
import android.content.*;
import android.hardware.usb.*;
import android.graphics.*;
import java.util.*;
import java.io.*;
import com.tom_roush.pdfbox.pdmodel.*;

final class Printing {
    static void choose(Main m){
        new AlertDialog.Builder(m).setTitle("Print PDF").setItems(new String[]{"Android print service","USB cable · Direct print"},(dialog,i)->{
            if(i==1){usb(m);return;}
            byte[] data=m.data;int count=m.count;
            m.getSystemService(PrintManager.class).print("MH PDF",new PrintDocumentAdapter(){
                public void onLayout(PrintAttributes old,PrintAttributes current,CancellationSignal cancel,LayoutResultCallback cb,Bundle b){
                    if(cancel.isCanceled())cb.onLayoutCancelled();
                    else cb.onLayoutFinished(new PrintDocumentInfo.Builder("MH.pdf").setPageCount(count).setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT).build(),true);
                }
                public void onWrite(PageRange[] ranges,ParcelFileDescriptor dest,CancellationSignal cancel,WriteResultCallback cb){
                    m.executor.execute(()->{
                        try(OutputStream out=new ParcelFileDescriptor.AutoCloseOutputStream(dest)){
                            if(cancel.isCanceled()){cb.onWriteCancelled();return;}
                            if(ranges.length==1&&PageRange.ALL_PAGES.equals(ranges[0]))out.write(data);
                            else try(PDDocument doc=PDDocument.load(data)){
                                for(int i=count-1;i>=0;i--){
                                    boolean keep=false;for(PageRange r:ranges)if(i>=r.getStart()&&i<=r.getEnd())keep=true;
                                    if(!keep)doc.removePage(i);
                                }
                                out.write(Pdf.save(doc));
                            }
                            out.flush();cb.onWriteFinished(ranges);
                        }catch(Exception e){cb.onWriteFailed("Could not prepare PDF.");}
                    });
                }
            },null);
        }).show();
    }
    static UsbEndpoint endpoint(UsbInterface port){
        if(port.getInterfaceClass()!=7||port.getInterfaceSubclass()!=1||port.getInterfaceProtocol()<1||port.getInterfaceProtocol()>2)return null;
        for(int i=0;i<port.getEndpointCount();i++){
            UsbEndpoint e=port.getEndpoint(i);if(e.getDirection()==0&&e.getType()==2)return e;
        }
        return null;
    }
    static void usb(Main m){
        UsbManager mgr=m.getSystemService(UsbManager.class);List<UsbDevice> devices=new ArrayList<>();List<String> names=new ArrayList<>();
        if(mgr!=null)for(UsbDevice d:mgr.getDeviceList().values()){
            for(int i=0;i<d.getInterfaceCount();i++)if(endpoint(d.getInterface(i))!=null){
                devices.add(d);names.add(d.getProductName()==null?"USB printer "+d.getDeviceId():d.getProductName());break;
            }
        }
        if(devices.isEmpty()){
            new AlertDialog.Builder(m).setTitle("Connect a USB printer").setMessage("Use a USB OTG cable, power on your printer and try again. Direct print supports compatible PCL 5 / 5e and PostScript printers.").setPositiveButton("OK",null).show();return;
        }
        new AlertDialog.Builder(m).setTitle("Choose USB printer").setItems(names.toArray(new String[0]),(dlg,n)->{
            UsbDevice device=devices.get(n);
            new AlertDialog.Builder(m).setTitle("Black and white · "+(m.letter?"Letter":"A4")).setItems(new String[]{
                "PCL 5e · HP 1022 · This page","PCL 5e · All pages","PostScript · This page","PostScript · All pages"},(d,i)->{
                Runnable send=()->m.work("Sending to printer…",()->{
                    UsbDeviceConnection connection=mgr.openDevice(device);
                    try{
                        if(connection==null)throw new IOException("USB permission unavailable.");
                        for(int j=0;j<device.getInterfaceCount();j++){
                            UsbInterface port=device.getInterface(j);UsbEndpoint out=endpoint(port);
                            if(out==null||!connection.claimInterface(port,true))continue;
                            try{
                                for(int k=0;k<m.count;k++)if(i%2==1||m.page==k){
                                    Bitmap source=Main.renderPage(m,m.data,k,3308);
                                    byte[] bytes=encode(source,m.letter,i>=2);source.recycle();
                                    for(int pos=0;pos<bytes.length;){
                                        int len=Math.min(16384,bytes.length-pos);
                                        int sent=connection.bulkTransfer(out,bytes,pos,len,20000);
                                        if(sent<=0)throw new IOException("USB transfer stopped. Check printer before retrying.");
                                        pos+=sent;
                                    }
                                }
                                return "Sent to printer. Check the tray.";
                            }finally{connection.releaseInterface(port);}
                        }
                        throw new IOException("USB printer is busy.");
                    }finally{if(connection!=null)connection.close();}
                },m::info);
                if(mgr.hasPermission(device)){send.run();return;}
                String action=m.getPackageName()+".USB."+UUID.randomUUID();
                BroadcastReceiver receiver=new BroadcastReceiver(){
                    public void onReceive(Context context,Intent intent){
                        m.unregisterReceiver(this);
                        if(!m.isDestroyed()&&mgr.hasPermission(device))send.run();else m.info("USB permission required.");
                    }
                };
                if(Build.VERSION.SDK_INT>=33)m.registerReceiver(receiver,new IntentFilter(action),Context.RECEIVER_NOT_EXPORTED);
                else m.registerReceiver(receiver,new IntentFilter(action));
                mgr.requestPermission(device,PendingIntent.getBroadcast(m,0,new Intent(action).setPackage(m.getPackageName()),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_ONE_SHOT));
            }).show();
        }).show();
    }
    static byte[] encode(Bitmap src,boolean letter,boolean ps)throws IOException{
        int w=letter?2350:2280,h=letter?3100:3308,stride=(w+7)/8;
        Bitmap page=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);page.eraseColor(Color.WHITE);
        float scale=Math.min((float)w/src.getWidth(),(float)h/src.getHeight());
        float x=(w-src.getWidth()*scale)/2,y=(h-src.getHeight()*scale)/2;
        new Canvas(page).drawBitmap(src,null,new RectF(x,y,w-x,h-y),new Paint(3));
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        String head=ps?"%!PS-Adobe-3.0\n<< /PageSize ["+(letter?"612 792":"595 842")+"] >> setpagedevice\n24 24 translate\n"+w*.24+" "+h*.24+" scale\n"+w+" "+h+" 1 ["+w+" 0 0 -"+h+" 0 "+h+"] {currentfile "+stride+" string readhexstring pop} image\n":
            "\033E\033&l"+(letter?2:26)+"A\033&l0O\033&l0E\033*t300R\033*r"+w+"S\033*r"+h+"T\033*p45X\033*p110Y\033*r1A\033*b0M";
        bytes.write(head.getBytes("US-ASCII"));
        byte[] row=new byte[stride],cmd=("\033*b"+stride+"W").getBytes("US-ASCII");
        int[] pixels=new int[w],dither={0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5};
        for(int j=0;j<h;j++){
            Arrays.fill(row,(byte)0);page.getPixels(pixels,0,w,0,j,w,1);
            for(int i=0;i<w;i++)if(Scan.gray(pixels[i])<8+16*dither[j%4*4+i%4])row[i/8]|=128>>(i%8);
            if(ps)for(byte val:row){int v=255-(val&255);bytes.write("0123456789ABCDEF".charAt(v>>4));bytes.write("0123456789ABCDEF".charAt(v&15));}
            else{bytes.write(cmd);bytes.write(row);}
        }
        page.recycle();bytes.write((ps?"\nshowpage\n%%EOF\n":"\033*rB\f\033E").getBytes("US-ASCII"));return bytes.toByteArray();
    }
}