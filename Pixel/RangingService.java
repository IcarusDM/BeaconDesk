package local.beacondesk.receiver;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.*;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.WindowManager;
import android.widget.*;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.concurrent.*;

import android.app.*;
import android.os.*;
import android.content.pm.ServiceInfo;

public final class RangingService extends Service {
    static volatile boolean running;
    static volatile String status="Stopped", listening="", reading="— dBm";
    private static final String CHANNEL="distance_receiver";
    private final Handler main=new Handler(Looper.getMainLooper());
    private RadioStats stats;
    static volatile String routeState="GPS off";
    static volatile boolean recording;
    private final Object queueLock=new Object();
    private android.database.sqlite.SQLiteDatabase journal;
    private String trip;
    private long previousFix;
    private final android.location.LocationListener listener=location->{
        long tick=location.getElapsedRealtimeNanos();
        if(!recording || tick<=previousFix || !location.hasAccuracy() || location.getAccuracy()<=0)return;
        android.content.ContentValues row=new android.content.ContentValues();
        row.put("trip",trip);
        row.put("stamp",location.getTime());
        row.put("lat",location.getLatitude());
        row.put("lon",location.getLongitude());
        row.put("accuracy",location.getAccuracy());
        row.put("speed",location.hasSpeed()?location.getSpeed():-1f);
        row.put("heading",location.hasBearing()?location.getBearing():-1f);
        try{
            journal.insertOrThrow("fixes",null,row);
            previousFix=tick;
            routeState="Recording · ±"+Math.round(location.getAccuracy())+" m";
        }catch(RuntimeException error){
            routeState="GPS storage error";
        }
    };

    private void toggleRoute(){
        android.location.LocationManager gps=getSystemService(android.location.LocationManager.class);
        if(recording){
            recording=false;
            gps.removeUpdates(listener);
            routeState="GPS stopped · queued points sync with PC";
        }else{
            try{
                if(!gps.isProviderEnabled(android.location.LocationManager.GPS_PROVIDER)){
                    routeState="Enable GPS first";
                    return;
                }
                trip=java.util.UUID.randomUUID().toString().replace("-","");
                previousFix=0;
                gps.requestLocationUpdates(android.location.LocationManager.GPS_PROVIDER,1000L,0f,listener);
                recording=true;
                routeState="Recording · waiting for GPS";
            }catch(RuntimeException error){
                routeState="Allow precise location and enable GPS";
            }
        }
        getSystemService(NotificationManager.class).notify(46,notification());
    }

    private org.json.JSONArray pending() throws org.json.JSONException {
        org.json.JSONArray batch=new org.json.JSONArray();
        synchronized(queueLock){
            if(journal==null)return batch;
            try(android.database.Cursor rows=journal.rawQuery("SELECT trip,seq,stamp,lat,lon,accuracy,speed,heading FROM fixes ORDER BY seq LIMIT 80",null)){
                while(rows.moveToNext()){
                    org.json.JSONArray point=new org.json.JSONArray();
                    point.put(rows.getString(0)).put(rows.getLong(1)).put(rows.getLong(2));
                    for(int i=3;i<8;i++)point.put(rows.getDouble(i));
                    batch.put(point);
                }
            }
        }
        return batch;
    }

    private void acknowledge(long seq){
        synchronized(queueLock){
            if(seq>0 && journal!=null)journal.delete("fixes","seq<=?",new String[]{Long.toString(seq)});
        }
    }
    private BluetoothLeScanner scanner;
    private final ScheduledExecutorService worker=Executors.newSingleThreadScheduledExecutor();
    private volatile String secret="", address="", report="Ready";
    private volatile int session=-1,level,generation;
    private volatile long last=0;
    private long sentSample=0;
    private int failures=0;

    @Override public IBinder onBind(Intent intent){return null;}

    private void show(String message){
        if(status.equals(message))return;
        status=message;
        if(running)getSystemService(NotificationManager.class).notify(46,notification());
    }

    private Notification notification(){
        PendingIntent open=PendingIntent.getActivity(this,5,new Intent(this,ReceiverActivity.class),PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop=PendingIntent.getService(this,6,new Intent(this,RangingService.class)
            .setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle(recording?"BeaconDesk · Recording GPS route":"BeaconDesk · Bluetooth receiver")
            .setOngoing(true).setOnlyAlertOnce(true).setLocalOnly(true)
            .setContentText(status).setContentIntent(open)
            .addAction(new Notification.Action.Builder(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).build()).build();
    }

    @Override public int onStartCommand(Intent intent,int flags,int startId){
        if(intent!=null && "stop".equals(intent.getAction())){
            stopSelf();
            return START_NOT_STICKY;
        }
        if(running){
            if(intent!=null && "route".equals(intent.getAction()))toggleRoute();
            return START_STICKY;
        }
        secret=getSharedPreferences("local",0).getString("sessionKey","");
        if(secret.isEmpty()){stopSelf();return START_NOT_STICKY;}
        try{
            getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL,"Bluetooth measurements",NotificationManager.IMPORTANCE_LOW));
            status="Connecting to PC…";
            startForeground(46,notification(),ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE|ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
            journal=openOrCreateDatabase("outbox.db",MODE_PRIVATE,null);
            journal.execSQL("CREATE TABLE IF NOT EXISTS fixes(trip TEXT,seq INTEGER PRIMARY KEY AUTOINCREMENT,stamp INTEGER,lat REAL,lon REAL,accuracy REAL,speed REAL,heading REAL)");
            stats=new RadioStats(this);
            running=true;
            int run=++generation;
            worker.execute(()->exchange(run));
            return START_STICKY;
        }catch(RuntimeException error){
            status="Check Bluetooth and Location permissions.";
            stopSelf();
            return START_NOT_STICKY;
        }
    }

    @Override public void onDestroy(){
        if(recording)toggleRoute();
        running=false;
        generation++;
        if(stats!=null)stats.close();
        worker.shutdownNow();
        synchronized(queueLock){
            if(journal!=null)journal.close();
            journal=null;
        }
        main.removeCallbacksAndMessages(null);
        detach();
        stopForeground(STOP_FOREGROUND_REMOVE);
        if(status.startsWith("PC")||status.startsWith("Connecting"))status="Stopped";
        reading="— dBm";
        listening="";
        super.onDestroy();
    }
    private final ScanCallback callback = new ScanCallback(){
        @Override public void onScanResult(int type,ScanResult r){
            if(r.getDevice().getAddress().equalsIgnoreCase(address)){
                level=r.getRssi();
                last=SystemClock.elapsedRealtime();
                report="Receiving";
            }
        }
        @Override public void onScanFailed(int reason){
            report="Scan failed ("+reason+"). Stop and retry in 30 seconds.";
        }
    };

    private void detach(){
        if(scanner!=null) {
            try { scanner.stopScan(callback); } catch(RuntimeException ignored){}
            scanner=null;
        }
        address="";
        session=-1;
        last=0;
    }

    private void select(int id,String mac){
        detach();
        session=id;
        address=mac;
        listening=mac.isEmpty()?"Select a Bluetooth signal on the PC":"Listening for "+mac;
        report=mac.isEmpty()?"Ready":"Waiting for signal";
        if(mac.isEmpty())return;
        try {
            scanner=getSystemService(BluetoothManager.class).getAdapter().getBluetoothLeScanner();
            ScanFilter filter=new ScanFilter.Builder().setDeviceAddress(mac).build();
            ScanSettings settings=new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build();
            scanner.startScan(Collections.singletonList(filter),settings,callback);
        }catch(RuntimeException e){report="Check Bluetooth permissions and retry.";}
    }

    private void exchange(int run) {
        if(run!=generation)return;
        HttpURLConnection connection=null;
        try{
            long sample=last;
            boolean fresh=sample>0 && SystemClock.elapsedRealtime()-sample<=3000;
            JSONObject body=new JSONObject().put("mac",address).put("session",session).put("status",report);
            body.put("radio",stats.snapshot());
            body.put("points",pending());
            if(fresh && sample!=sentSample)body.put("rssi",level);
            connection=(HttpURLConnection)new URL("http://127.0.0.1:18770/pixel").openConnection(Proxy.NO_PROXY);
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(2500);
            connection.setReadTimeout(3000);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("X-Receiver",secret);
            connection.setRequestProperty("Content-Type","application/json");
            connection.setDoOutput(true);
            try(OutputStream out=connection.getOutputStream()){
                out.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            JSONObject reply;
            try(BufferedReader input=new BufferedReader(new InputStreamReader(connection.getInputStream(),StandardCharsets.UTF_8))){
                reply=new JSONObject(input.readLine());
            }
            acknowledge(reply.optLong("ack",0));
            failures=0;
            sentSample=sample;
            int id=reply.getInt("session");
            String mac=reply.getString("mac");
            main.post(()->{
                if(run!=generation)return;
                if(session!=id || !address.equals(mac))select(id,mac);
                show("PC connected · "+(address.isEmpty()?"Ready":last>0 && SystemClock.elapsedRealtime()-last>10000?"Signal quiet":report));
                reading=last>0 && SystemClock.elapsedRealtime()-last<4000?level+" dBm":"— dBm";
            });
        }catch(Exception e){
            main.post(()->{
                if(run!=generation)return;
                if(++failures==3)detach();
                show("PC offline · retrying");
                reading="— dBm";
            });
        }finally{
            if(connection!=null)connection.disconnect();
            if(run==generation)worker.schedule(()->exchange(run),Math.min(30,1+failures*3),TimeUnit.SECONDS);
        }
    }

}
