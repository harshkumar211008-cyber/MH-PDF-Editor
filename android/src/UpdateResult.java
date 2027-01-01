package com.mh.pdfeditor;

import android.content.*;
import android.content.pm.PackageInstaller;
import java.lang.ref.WeakReference;

public final class UpdateResult extends BroadcastReceiver {
    static WeakReference<AppUpdate> owner=new WeakReference<>(null);
    public void onReceive(Context context,Intent intent){
        AppUpdate update=owner.get();
        if(update==null||!update.installing||update.sessionId<0||
            intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID,-1)!=update.sessionId)return;
        int status=intent.getIntExtra(PackageInstaller.EXTRA_STATUS,PackageInstaller.STATUS_FAILURE);
        if(status==PackageInstaller.STATUS_PENDING_USER_ACTION){
            update.confirmation=intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if(update.confirmation==null)update.finish("Android couldn't confirm this update.");
            else update.confirm();
        }else if(status==PackageInstaller.STATUS_SUCCESS){
            update.discard();update.finish("Update installed");
        }else update.finish("Update stopped. Tap Check for updates to retry.");
    }
}
