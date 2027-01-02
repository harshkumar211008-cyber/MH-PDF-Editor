package com.mh.pdfeditor;

import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.widget.*;
import java.io.*;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import org.json.JSONObject;

/** Only checks the project release feed. No document data enters the updater. */
final class AppUpdate {
    static final String BASE="https://github.com/harshkumar211008-cyber/MH-PDF-Editor/releases/";
    static final int LIMIT=64*1024*1024;
    static String hex(byte[] bytes){
        StringBuilder b=new StringBuilder();
        for(byte x:bytes)b.append(String.format(Locale.ROOT,"%02x",x&255));
        return b.toString();
    }
    static String digest(byte[] bytes)throws Exception{return hex(MessageDigest.getInstance("SHA-256").digest(bytes));}
    static final class Release {
        final int code,size;
        final String sha,url;
        Release(JSONObject json)throws Exception{
            String tag=json.getString("tag");
            code=json.getInt("versionCode");size=json.getInt("size");sha=json.getString("sha256");
            if(!tag.matches("v[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}")||size<1||size>LIMIT||code<1||!sha.matches("[a-f0-9]{64}"))
                throw new IOException("Invalid release information");
            url=BASE+"download/"+tag+"/MH-PDF-Editor-Android.apk";
        }
        boolean newer(int installed){return code>installed;}
        void copy(InputStream in,OutputStream out)throws Exception{
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            byte[] buf=new byte[65536];int n,total=0;
            long end=SystemClock.elapsedRealtime()+120000;
            while((n=in.read(buf))!=-1){
                if(Thread.currentThread().isInterrupted()||SystemClock.elapsedRealtime()>end)throw new IOException("Download interrupted");
                total+=n;if(total>size)throw new IOException("Unexpected download size");
                hash.update(buf,0,n);out.write(buf,0,n);
            }
            if(total!=size||!sha.equals(hex(hash.digest())))throw new IOException("Incomplete or altered update");
        }
    }
    static Signature[] signers(PackageInfo p){
        if(Build.VERSION.SDK_INT>=28)return p.signingInfo==null?null:p.signingInfo.getApkContentsSigners();
        return p.signatures;
    }
    static long version(PackageInfo p){return Build.VERSION.SDK_INT>=28?p.getLongVersionCode():p.versionCode;}
    static void verify(Context ctx,File file,int expected,long installed)throws Exception{
        PackageManager pm=ctx.getPackageManager();
        int flags=Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES;
        PackageInfo current=pm.getPackageInfo(ctx.getPackageName(),flags);
        PackageInfo apk=pm.getPackageArchiveInfo(file.getPath(),flags);
        if(apk==null||!current.packageName.equals(apk.packageName)||version(apk)!=expected||version(apk)<=installed)
            throw new IOException("Incorrect app or version");
        Signature[] trusted=signers(current);
        if(trusted==null||trusted.length==0||!Arrays.equals(trusted,signers(apk)))throw new IOException("Unexpected app signer");
    }
    static HttpsURLConnection connect(String address)throws Exception{
        URL url=new URL(address);
        for(int i=0;i<5;i++){
            String host=url.getHost();
            if(!"https".equals(url.getProtocol())||!("github.com".equals(host)||host.endsWith(".githubusercontent.com")))
                throw new IOException("Unexpected download host");
            HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
            c.setConnectTimeout(10000);c.setReadTimeout(15000);c.setUseCaches(false);c.setInstanceFollowRedirects(false);
            c.setRequestProperty("Accept-Encoding","identity");
            int status=c.getResponseCode();
            if(status==200)return c;
            String next=c.getHeaderField("Location");c.disconnect();
            if(status<300||status>=400||next==null)throw new IOException("Update unavailable");
            url=new URL(url,next);
        }
        throw new IOException("Too many redirects");
    }
    interface Feed {Release latest()throws Exception;}
    Feed feed=AppUpdate::latest;
    static Release latest()throws Exception{
        HttpsURLConnection c=connect(BASE+"latest/download/android-update.json");
        try(InputStream in=c.getInputStream()){
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            byte[] buf=new byte[1024];int n;
            while((n=in.read(buf))!=-1){
                if(out.size()+n>4096)throw new IOException("Unexpected response");
                out.write(buf,0,n);
            }
            return new Release(new JSONObject(out.toString("UTF-8")));
        }finally{c.disconnect();}
    }
    final Main m;
    final SharedPreferences prefs;
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    final Handler handler=new Handler(Looper.getMainLooper());
    final Runnable timer=()->check(false);
    boolean active,checking,permission,installing,deferred;
    Intent confirmation;
    volatile int sessionId=-1;
    TextView hint;
    File ready;
    Release pending;
    AppUpdate(Main m){
        this.m=m;prefs=m.getSharedPreferences("updater",Context.MODE_PRIVATE);
    }
    boolean canStart(){return active&&!m.isFinishing()&&!m.isDestroyed()&&m.data==null&&m.entry==null&&m.converters.pending==null&&m.studio==null&&!m.busy&&!installing;}
    void controls(LinearLayout box){
        Switch auto=new Switch(m);auto.setText("Automatic updates");auto.setTextSize(15);auto.setTextColor(m.design.night?Main.WHITE:Main.INK);
        auto.setThumbTintList(android.content.res.ColorStateList.valueOf(Main.RED));auto.setChecked(prefs.getBoolean("auto",true));
        auto.setPadding(m.dp(8),m.dp(10),m.dp(8),m.dp(10));box.addView(auto,m.match,m.wrap);
        auto.setOnCheckedChangeListener((v,on)->{
            prefs.edit().putBoolean("auto",on).apply();
            if(on)check(true);else hint.setText("Automatic checks off");
        });
        Button check=m.button("Check for updates",false,()->check(true));
        m.design.compact(check,14);check.setTextColor(Main.RED);
        m.design.background(check,0xffffedf0,12,false);
        box.addView(check,m.match,m.wrap);m.design.vertical(box,8);
        hint=m.label(ready==null?"Checks GitHub for app updates only":"Update ready · Tap Check for updates",12,false);
        if(m.design.night){hint.setTextColor(Design.MUTED);m.design.background(check,0xff343549,12,false);check.setTextColor(Design.ROSE);}
        box.addView(hint);schedule();
    }
    void schedule(){
        handler.removeCallbacks(timer);
        if(active)handler.postDelayed(timer,2500);
    }
    void resume(){
        active=true;
        if(confirmation!=null){confirm();return;}
        if(permission){
            permission=false;
            if(m.getPackageManager().canRequestPackageInstalls()&&canStart())install();
            else hint.setText("Update paused. Tap Check for updates to retry.");
        }else schedule();
    }
    void pause(){active=false;handler.removeCallbacks(timer);}
    void stop(){pause();worker.shutdownNow();discard();}
    void discard(){
        if(ready!=null&&ready.exists()&&!ready.delete())android.util.Log.w("MHPDF","Could not remove cached update");
        ready=null;pending=null;
    }
    void check(boolean manual){
        if(!canStart()||checking)return;
        if(!manual&&!prefs.getBoolean("auto",true))return;
        if(ready!=null){if(manual||deferred)offer();return;}
        long age=System.currentTimeMillis()-prefs.getLong("last",0);
        if(!manual&&age>=0&&age<6*3600000L){
            handler.postDelayed(timer,6*3600000L-age+1000);return;
        }
        checking=true;hint.setText("Checking for updates…");
        worker.execute(()->{
            File file=null;
            try{
                long installed=version(m.getPackageManager().getPackageInfo(m.getPackageName(),0));
                Release rel=feed.latest();
                if(rel.newer((int)installed)){
                    handler.post(()->hint.setText("Downloading update…"));
                    file=File.createTempFile("release-",".apk",m.getCacheDir());
                    HttpsURLConnection c=connect(rel.url);
                    try(InputStream in=c.getInputStream();OutputStream out=new FileOutputStream(file)){rel.copy(in,out);}
                    finally{c.disconnect();}
                    verify(m,file,rel.code,installed);
                }
                File result=file;
                handler.post(()->{
                    checking=false;
                    if(m.isDestroyed()){if(result!=null&&!result.delete())android.util.Log.w("MHPDF","Cached download cleanup failed");return;}
                    prefs.edit().putLong("last",System.currentTimeMillis()).apply();
                    handler.removeCallbacks(timer);
                    if(active)handler.postDelayed(timer,6*3600000L);
                    if(result==null){hint.setText("You're up to date");return;}
                    ready=result;pending=rel;
                    hint.setText("Update ready · Tap Check for updates");
                    deferred=manual||prefs.getBoolean("auto",true);if(canStart()&&deferred)offer();
                });
            }catch(Exception e){
                if(file!=null&&!file.delete())android.util.Log.w("MHPDF","Could not remove partial download");
                android.util.Log.w("MHPDF","Update check failed: "+e.getClass().getSimpleName());
                handler.post(()->{
                    checking=false;
                    if(m.isDestroyed())return;
                    hint.setText("Could not check or verify the update. Try again later.");
                    handler.removeCallbacks(timer);
                    if(active&&prefs.getBoolean("auto",true))handler.postDelayed(timer,3600000L);
                });
            }
        });
    }
    void offer(){
        if(!canStart()||ready==null)return;
        if(!m.hasWindowFocus()){deferred=true;handler.postDelayed(timer,5000);return;}
        deferred=false;
        if(m.getPackageManager().canRequestPackageInstalls()){install();return;}
        new AlertDialog.Builder(m).setTitle("Update ready")
          .setMessage("Allow MH PDF Editor to install its own signed updates in Android settings. You can turn this off later.")
          .setNegativeButton("Later",null).setPositiveButton("Open settings",(d,i)->{
              permission=true;
              try{m.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+m.getPackageName())));}
              catch(ActivityNotFoundException|SecurityException e){permission=false;hint.setText("Allow installs for MH PDF Editor in Android settings.");}
          }).show();
    }
    static PackageInstaller.SessionParams params(Context ctx,int size){
        PackageInstaller.SessionParams p=new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        p.setAppPackageName(ctx.getPackageName());p.setSize(size);
        if(Build.VERSION.SDK_INT>=31)p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        return p;
    }
    static void stage(PackageInstaller.Session session,File file,Release rel)throws Exception{
        try(InputStream in=new FileInputStream(file);OutputStream out=session.openWrite("base.apk",0,rel.size)){
            rel.copy(in,out);session.fsync(out);
        }
    }
    void install(){
        if(!canStart()||ready==null)return;
        File file=ready;Release rel=pending;
        m.busy=installing=true;hint.setText("Installing update…");
        UpdateResult.owner=new java.lang.ref.WeakReference<>(this);
        worker.execute(()->{
            PackageInstaller pi=m.getPackageManager().getPackageInstaller();
            int id=-1;
            try{
                long current=version(m.getPackageManager().getPackageInfo(m.getPackageName(),0));
                verify(m,file,rel.code,current);
                id=pi.createSession(params(m,rel.size));
                try(PackageInstaller.Session session=pi.openSession(id)){
                    stage(session,file,rel);
                    Intent result=new Intent(m,UpdateResult.class).setAction(m.getPackageName()+".UPDATE");
                    int flags=PendingIntent.FLAG_UPDATE_CURRENT;
                    if(Build.VERSION.SDK_INT>=31)flags|=PendingIntent.FLAG_MUTABLE;
                    PendingIntent callback=PendingIntent.getBroadcast(m,id,result,flags);
                    sessionId=id;
                    session.commit(callback.getIntentSender());
                }
            }catch(Exception e){
                if(id!=-1)try{pi.abandonSession(id);}catch(RuntimeException closed){android.util.Log.w("MHPDF","Installer session already closed");}
                handler.post(()->finish("Update failed. Tap Check for updates to retry."));
            }
        });
    }
    void confirm(){
        if(!active||confirmation==null)return;
        Intent intent=confirmation;confirmation=null;
        try{m.startActivity(intent);}
        catch(ActivityNotFoundException|SecurityException e){finish("Android could not show the update prompt.");}
    }
    void finish(String message){
        sessionId=-1;confirmation=null;
        m.busy=installing=false;hint.setText(message);
    }
}
