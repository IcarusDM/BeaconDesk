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
    static final WalkGuide guide=new WalkGuide();
    static volatile float fixAccuracy, fixHeading=-1;
    static volatile long fixTick;
    private final Object queueLock=new Object();
    private android.database.sqlite.SQLiteDatabase journal;
    private String trip;
    private long previousFix;
    private final android.location.LocationListener listener=location->{
        long tick=location.getElapsedRealtimeNanos();
        if(!recording || tick<=previousFix || !location.hasAccuracy() || location.getAccuracy()<=0)return;
        fixAccuracy=location.getAccuracy();
        fixTick=tick;
        fixHeading=location.hasBearing() && location.hasSpeed() && location.getSpeed()>0.8f?location.getBearing():-1f;
        synchronized(guide){guide.update(location.getLatitude(),location.getLongitude(),location.getAccuracy());}
        android.content.ContentValues row=new android.content.ContentValues();
        row.put("trip",trip);
        row.put("elapsed",tick/1000000L);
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
                previousFix=SystemClock.elapsedRealtimeNanos();
                fixTick=0;
                synchronized(guide){
                    guide.reset();
                    android.content.SharedPreferences saved=getSharedPreferences("local",0);
                    if(saved.contains("homeLat"))guide.center(saved.getFloat("homeLat",0),saved.getFloat("homeLon",0));
                }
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
            try(android.database.Cursor rows=journal.rawQuery("SELECT trip,seq,stamp,lat,lon,accuracy,speed,heading,elapsed FROM fixes WHERE seq NOT IN (SELECT seq FROM held) ORDER BY seq LIMIT 80",null)){
                while(rows.moveToNext()){
                    org.json.JSONArray point=new org.json.JSONArray();
                    point.put(rows.getString(0)).put(rows.getLong(1)).put(rows.getLong(2));
                    for(int i=3;i<8;i++)point.put(rows.getDouble(i));
                    if(!rows.isNull(8))point.put(rows.getLong(8));
                    batch.put(point);
                }
            }
        }
        return batch;
    }

    private void acknowledge(org.json.JSONArray batch,long ack,org.json.JSONArray held) throws org.json.JSONException {
        if(batch.length()==0 || ack!=batch.getJSONArray(batch.length()-1).getLong(1))return;
        synchronized(queueLock){
            if(journal==null)return;
            journal.beginTransaction();
            try{
                for(int i=0;i<batch.length();i++){
                    org.json.JSONArray point=batch.getJSONArray(i);
                    boolean conflict=false;
                    for(int n=0;held!=null && n<held.length();n++){
                        if(held.getLong(n)==point.getLong(1))conflict=true;
                    }
                    if(conflict){
                        journal.execSQL("INSERT OR IGNORE INTO held VALUES(?)",new Object[]{point.getLong(1)});
                        continue;
                    }
                    journal.delete("fixes","trip=? AND seq=?",new String[]{point.getString(0),Long.toString(point.getLong(1))});
                }
                journal.setTransactionSuccessful();
            }finally{
                journal.endTransaction();
            }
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
            if(intent!=null && "snap".equals(intent.getAction()))ServerSnap.start(this);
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
            boolean upgraded=false;
            try(android.database.Cursor columns=journal.rawQuery("PRAGMA table_info(fixes)",null)){
                while(columns.moveToNext())if("elapsed".equals(columns.getString(1)))upgraded=true;
            }
            if(!upgraded)journal.execSQL("ALTER TABLE fixes ADD COLUMN elapsed INTEGER");
            journal.execSQL("CREATE TABLE IF NOT EXISTS held(seq INTEGER PRIMARY KEY)");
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
        ServerSnap.cancel(this);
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
    private volatile ScanCallback callback;
    private volatile long lastAdvertisement;
    private long nextScanCheck;
    private int quietWindows;
    private boolean legacyOnly;
    // Keep one recent observation per advertiser between authenticated uploads.
    private final java.util.LinkedHashMap<String, ScanResult> nearby=new java.util.LinkedHashMap<>();

    private synchronized org.json.JSONArray bluetoothBatch() throws org.json.JSONException {
        org.json.JSONArray rows=new org.json.JSONArray();
        long now=SystemClock.elapsedRealtimeNanos();
        java.util.Iterator<ScanResult> it=nearby.values().iterator();
        while(it.hasNext() && rows.length()<96){
            ScanResult result=it.next();
            it.remove();
            long tick=result.getTimestampNanos();
            long age=now-tick;
            if(age<0 || age>30000000000L)continue;
            ScanRecord scan=result.getScanRecord();
            JSONObject row=new JSONObject().put("mac",result.getDevice().getAddress())
                .put("rssi",result.getRssi()).put("tick",Long.toString(tick))
                .put("time",System.currentTimeMillis()-age/1000000L)
                .put("connectable",result.isConnectable()).put("legacy",result.isLegacy())
                .put("phy",result.getPrimaryPhy());
            if(scan!=null){
                String name=scan.getDeviceName();
                if(name!=null)row.put("name",name.substring(0,Math.min(80,name.length())));
                if(scan.getTxPowerLevel()!=Integer.MIN_VALUE)row.put("tx",scan.getTxPowerLevel());
                android.util.SparseArray<byte[]> makers=scan.getManufacturerSpecificData();
                org.json.JSONArray ids=new org.json.JSONArray();
                for(int i=0;makers!=null && i<makers.size() && i<8;i++)ids.put(makers.keyAt(i));
                row.put("makers",ids);
                java.util.Set<ParcelUuid> services=new java.util.LinkedHashSet<>();
                if(scan.getServiceUuids()!=null)services.addAll(scan.getServiceUuids());
                java.util.Map<ParcelUuid,byte[]> data=scan.getServiceData();
                if(data!=null)services.addAll(data.keySet());
                org.json.JSONArray uuids=new org.json.JSONArray();
                for(ParcelUuid uuid:services)if(uuids.length()<12)uuids.put(uuid.toString());
                row.put("services",uuids);
            }
            rows.put(row);
        }
        return rows;
    }

    private ScanCallback newCallback(){
        return new ScanCallback(){
            @Override public void onScanResult(int type,ScanResult r){
                synchronized(RangingService.this){
                    if(this!=callback || r==null || r.getDevice()==null)return;
                    String mac=r.getDevice().getAddress();
                    if(mac==null)return;
                    lastAdvertisement=SystemClock.elapsedRealtime();
                    if(!mac.equalsIgnoreCase(address)){
                        ScanResult previous=nearby.get(mac);
                        if(previous==null && nearby.size()>=1024)nearby.remove(nearby.keySet().iterator().next());
                        if(previous==null || previous.getTimestampNanos()<r.getTimestampNanos())nearby.put(mac,r);
                        return;
                    }
                    if(r.getTimestampNanos()<=last)return;
                    level=r.getRssi();
                    last=r.getTimestampNanos();
                    report="Receiving";
                }
            }
            @Override public void onScanFailed(int reason){
                if(this!=callback)return;
                if(reason==ScanCallback.SCAN_FAILED_FEATURE_UNSUPPORTED)legacyOnly=true;
                report="Scan failed ("+reason+"). Retrying after cooldown.";
            }
        };
    }

    private synchronized void stopWatcher(){
        if(scanner!=null) {
            try { scanner.stopScan(callback); } catch(RuntimeException ignored){}
            scanner=null;
        }
        callback=null;
    }

    private synchronized void detach(){
        stopWatcher();
        nextScanCheck=0;
        lastAdvertisement=0;
        quietWindows=0;
        nearby.clear();
        address="";
        session=-1;
        last=0;
    }

    private synchronized void select(int id,String mac){
        session=id;
        address=mac;
        last=0;
        nearby.remove(mac);
        listening=mac.isEmpty()?"All nearby Bluetooth advertisers":"Listening for "+mac+" and nearby radios";
        report=mac.isEmpty()?"Scanning nearby BLE":"Waiting for signal";
    }

    // Called only after a verified PC exchange. A running Android scan may go
    // silent without an error callback. Retry quiet sessions with a cooldown.
    private synchronized void checkScanner(){
        long now=SystemClock.elapsedRealtime();
        if(now<nextScanCheck)return;
        if(lastAdvertisement>0 && now-lastAdvertisement<30000L){
            quietWindows=0;
            return;
        }
        if(scanner!=null)stopWatcher();
        lastAdvertisement=0;
        nextScanCheck=now+Math.min(120000L,30000L << Math.min(quietWindows,2));
        quietWindows++;
        try {
            android.bluetooth.BluetoothAdapter adapter=getSystemService(BluetoothManager.class).getAdapter();
            scanner=adapter.getBluetoothLeScanner();
            ScanSettings.Builder settings=new ScanSettings.Builder()
                .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
                .setCallbackType(ScanSettings.CALLBACK_TYPE_ALL_MATCHES);
            if(!legacyOnly && adapter.isLeExtendedAdvertisingSupported()){
                settings.setLegacy(false).setPhy(ScanSettings.PHY_LE_ALL_SUPPORTED);
            }
            callback=newCallback();
            // Match every address, including advertisers without a name or service list.
            scanner.startScan(Collections.singletonList(new ScanFilter.Builder().build()),settings.build(),callback);
        }catch(RuntimeException e){
            stopWatcher();
            report="Check Bluetooth permissions. Retry scheduled.";
        }
    }

    private static class BatchConflict extends IOException {}
    private static class Unverified extends IOException {}

    // Loopback only. Another app can take this port while adb is not forwarding it.
    private static HttpURLConnection open(String path,String nonce) throws IOException {
        HttpURLConnection connection=(HttpURLConnection)new URL("http://127.0.0.1:18770"+path).openConnection(Proxy.NO_PROXY);
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(2500);
        connection.setReadTimeout(3000);
        connection.setRequestProperty("X-Nonce",nonce);
        return connection;
    }

    private void exchange(int run) {
        if(run!=generation)return;
        HttpURLConnection connection=null;
        try{
            // The PC proves it holds the key before any reading or GPS point leaves the phone.
            String hello=LinkAuth.nonce();
            connection=open("/hello",hello);
            connection.getResponseCode();
            if(!LinkAuth.matches(LinkAuth.sign(secret,"hello",hello,null),connection.getHeaderField("X-Proof")))
                throw new Unverified();
            connection.disconnect();
            long sample;
            JSONObject body;
            synchronized(this){
                sample=last;
                long age=SystemClock.elapsedRealtimeNanos()-sample;
                body=new JSONObject().put("mac",address).put("session",session).put("status",report);
                if(sample>0 && age>=0 && age<=3000000000L && sample!=sentSample){
                    body.put("rssi",level).put("sampleNanos",Long.toString(sample))
                        .put("sampleTime",System.currentTimeMillis()-age/1000000L);
                }
            }
            body.put("radio",stats.snapshot().put("ble",bluetoothBatch()));
            org.json.JSONArray batch=pending();
            body.put("points",batch).put("holdConflicts",true);
            JSONObject snap=ServerSnap.outgoing();
            if(snap!=null)body.put("server",snap);
            byte[] upload=body.toString().getBytes(StandardCharsets.UTF_8);
            String nonce=LinkAuth.nonce();
            connection=open("/pixel",nonce);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("X-Auth",LinkAuth.sign(secret,"phone",nonce,upload));
            connection.setRequestProperty("Content-Type","application/json");
            connection.setDoOutput(true);
            try(OutputStream out=connection.getOutputStream()){
                out.write(upload);
            }
            int responseCode=connection.getResponseCode();
            if(responseCode==409 || responseCode==400)throw new BatchConflict();
            byte[] answer;
            try(InputStream input=connection.getInputStream()){
                answer=LinkAuth.read(input,65536);
            }
            // Checked before acknowledge, which deletes queued points.
            if(!LinkAuth.matches(LinkAuth.sign(secret,"reply",nonce,answer),connection.getHeaderField("X-Proof")))
                throw new Unverified();
            JSONObject reply=new JSONObject(new String(answer,StandardCharsets.UTF_8));
            acknowledge(batch,reply.optLong("ack",0),reply.optJSONArray("held"));
            boolean hasConflict;
            synchronized(queueLock){
                if(journal==null)return;
                hasConflict=android.database.DatabaseUtils.longForQuery(journal,"SELECT EXISTS(SELECT 1 FROM held)",null)!=0;
            }
            failures=0;
            if(body.has("rssi"))sentSample=sample;
            if(snap!=null && reply.optBoolean("placed"))ServerSnap.confirmed(snap);
            org.json.JSONArray home=reply.optJSONArray("home");
            if(home!=null){
                float lat=(float)home.getDouble(0), lon=(float)home.getDouble(1);
                getSharedPreferences("local",0).edit().putFloat("homeLat",lat).putFloat("homeLon",lon).apply();
                synchronized(guide){guide.center(lat,lon);}
            }
            int id=reply.getInt("session");
            String mac=reply.getString("mac");
            main.post(()->{
                if(run!=generation)return;
                if(session!=id || !address.equals(mac))select(id,mac);
                checkScanner();
                if(hasConflict)show("GPS conflict saved locally - other readings syncing");
                else show("PC connected · "+(last>0 && (SystemClock.elapsedRealtimeNanos()-last)/1000000L>10000?"Signal quiet":report));
                reading=last>0 && (SystemClock.elapsedRealtimeNanos()-last)/1000000L<4000?level+" dBm":"— dBm";
            });
        }catch(Exception e){
            final boolean conflict=e instanceof BatchConflict;
            final boolean unverified=e instanceof Unverified;
            main.post(()->{
                if(run!=generation)return;
                if(++failures==3)detach();
                if(conflict){show("GPS conflict - queued points retained");return;}
                show(unverified?"PC not verified · restart BeaconDesk or pair again":"PC offline · retrying");
                reading="— dBm";
            });
        }finally{
            if(connection!=null)connection.disconnect();
            if(run==generation)worker.schedule(()->exchange(run),Math.min(30,1+failures*3),TimeUnit.SECONDS);
        }
    }

}
