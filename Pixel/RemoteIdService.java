package local.beacondesk.receiver;

import android.app.*;
import android.content.*;
import android.net.wifi.*;
import android.net.wifi.aware.*;
import android.os.*;
import java.nio.ByteBuffer;
import java.text.DateFormat;
import java.util.Date;

public final class RemoteIdService extends Service {
    private static final String MONITOR="remote_id_monitor", ALERTS="remote_id_alerts";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final RemoteId detector=new RemoteId();
    private NotificationManager notifications;
    private WifiManager wifi;
    private WifiAwareManager aware;
    private WifiAwareSession client;
    private SubscribeDiscoverySession subscription;
    private String nan="Checking Aware", beacon="Waiting for results", lastMatch="";
    private long start, newest;
    private boolean alive, attaching;
    private int alerts;
    static String display="Remote ID monitor stopped";
    static boolean started;

    @Override public IBinder onBind(Intent intent){return null;}

    static void channels(Context context){
        NotificationManager n=context.getSystemService(NotificationManager.class);
        n.createNotificationChannel(new NotificationChannel(MONITOR,"Wi-Fi receiver status",NotificationManager.IMPORTANCE_LOW));
        n.createNotificationChannel(new NotificationChannel(ALERTS,"Drone Remote ID alerts",NotificationManager.IMPORTANCE_HIGH));
    }

    private static Notification.Builder base(Context context,String channel) {
        Intent open=new Intent(context,ReceiverActivity.class);
        return new Notification.Builder(context,channel)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentIntent(PendingIntent.getActivity(context,1,open,PendingIntent.FLAG_IMMUTABLE))
            .setLocalOnly(true);
    }

    static boolean canNotify(Context c) {
        NotificationManager n=c.getSystemService(NotificationManager.class);
        return n.areNotificationsEnabled() && n.getNotificationChannel(ALERTS).getImportance()!=NotificationManager.IMPORTANCE_NONE;
    }

    static void testAlert(Context c){
        channels(c);
        c.getSystemService(NotificationManager.class).notify(45,base(c,ALERTS)
            .setContentTitle("BeaconDesk test")
            .setContentText("Local notification test. Simulated signal only.")
            .setAutoCancel(true).build());
    }

    private Notification runningNotification(){
        PendingIntent stop=PendingIntent.getService(this,2,
            new Intent(this,RemoteIdService.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        return base(this,MONITOR).setContentTitle("BeaconDesk · Wi-Fi Remote ID")
            .setContentText(display).setStyle(new Notification.BigTextStyle().bigText(display))
            .setOnlyAlertOnce(true).setOngoing(true)
            .addAction(new Notification.Action.Builder(android.R.drawable.ic_menu_close_clear_cancel,"Stop",stop).build()).build();
    }

    private void update(){
        if(!alive)return;
        display=beacon+" · "+nan+lastMatch;
        notifications.notify(43,runningNotification());
    }

    private String clock(long when){
        return DateFormat.getTimeInstance(DateFormat.MEDIUM).format(new Date(when));
    }

    private void match(String source,String transport){
        if(!alive)return;
        long now=SystemClock.elapsedRealtime();
        lastMatch="\nLast match "+clock(System.currentTimeMillis())+" · "+transport;
        if(detector.shouldAlert(source,now) && canNotify(this)){
            notifications.notify(44,base(this,ALERTS)
                .setContentTitle("Possible drone Remote ID nearby")
                .setContentText(transport+" broadcast received. Flight status unverified.")
                .setAutoCancel(true).setCategory(Notification.CATEGORY_EVENT).build());
            alerts++;
        }
        update();
    }

    private void results(){
        if(!alive)return;
        try{
            long now=SystemClock.elapsedRealtime();
            long previous=newest;
            for(ScanResult result:wifi.getScanResults()){
                long time=result.timestamp/1000;
                if(time<start || time<=previous || time>now || now-time>45000)continue;
                newest=Math.max(newest,time);
                for(ScanResult.InformationElement ie:result.getInformationElements()){
                    if(ie.getId()==221 && RemoteId.beacon(ie.getBytes())){
                        java.nio.ByteBuffer service=ie.getBytes().duplicate();
                        service.position(service.position()+4);
                        RadioStats.aircraft(service,result.frequency);
                        match("b"+result.BSSID,"Wi-Fi beacon");
                        break;
                    }
                }
            }
            if(newest>previous){
                beacon="Last Wi-Fi result "+clock(System.currentTimeMillis()-(now-newest));
                update();
            }
        }catch(RuntimeException e){beacon="Check precise Location and Wi-Fi permissions";update();}
    }

    private final WifiManager.ScanResultsCallback listener = new WifiManager.ScanResultsCallback(){
        @Override public void onScanResultsAvailable(){results();}
    };

    private void closeAware(){
        if(subscription!=null)subscription.close();
        if(client!=null)client.close();
        subscription=null;
        client=null;
    }

    private void attach(){
        if(aware==null){nan="Aware unsupported";return;}
        if(!aware.isAvailable()){
            closeAware();
            nan="Aware unavailable";
            return;
        }
        if(client!=null || attaching)return;
        attaching=true;
        nan="Starting Aware";
        aware.attach(new AttachCallback(){
            @Override public void onAttachFailed(){attaching=false;nan="Aware unavailable";update();}
            @Override public void onAttached(WifiAwareSession session){
                attaching=false;
                if(!alive){session.close();return;}
                client=session;
                try{
                    SubscribeConfig cfg=new SubscribeConfig.Builder()
                        .setServiceName("org.opendroneid.remoteid")
                        .setSubscribeType(SubscribeConfig.SUBSCRIBE_TYPE_PASSIVE).build();
                    session.subscribe(cfg,new DiscoverySessionCallback(){
                        @Override public void onSubscribeStarted(SubscribeDiscoverySession s){
                            if(!alive||session!=client){s.close();return;}
                            subscription=s;
                            nan="Aware listening";
                            update();
                        }
                        @Override public void onSessionConfigFailed(){
                            if(client==session){closeAware();nan="Aware failed";update();}
                        }
                        @Override public void onSessionTerminated(){
                            if(client==session){closeAware();nan="Aware paused";update();}
                        }
                        @Override public void onServiceDiscovered(PeerHandle peer,byte[] bytes,java.util.List<byte[]> filter){
                            if(session==client && bytes!=null && RemoteId.service(ByteBuffer.wrap(bytes))){
                                RadioStats.aircraft(ByteBuffer.wrap(bytes),0);
                                match("a"+peer.hashCode(),"Wi-Fi Aware");
                            }
                        }
                    },main);
                }catch(RuntimeException e){closeAware();nan="Aware unavailable";update();}
            }
        },main);
    }

    private final Runnable tick = new Runnable(){
        @Override public void run(){
            if(!alive)return;
            try {
                if(!wifi.isWifiEnabled()||!getSystemService(android.location.LocationManager.class).isLocationEnabled()){
                    beacon="Enable Wi-Fi and Location";
                }else if(wifi.startScan()){
                    beacon="Scan requested"+(newest==0?"":" · Last result "+clock(System.currentTimeMillis()-(SystemClock.elapsedRealtime()-newest)));
                }else{
                    beacon=newest==0?"Waiting for Android scan":"Last result "+clock(System.currentTimeMillis()-(SystemClock.elapsedRealtime()-newest));
                }
            }catch(RuntimeException e){beacon="Wi-Fi scan unavailable";}
            try{attach();}catch(RuntimeException e){attaching=false;nan="Aware unavailable";}
            update();
            main.postDelayed(this,35000);
        }
    };

    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent!=null && "stop".equals(intent.getAction())){
            stopSelf();
            return START_NOT_STICKY;
        }
        if(alive)return START_STICKY;
        channels(this);
        notifications=getSystemService(NotificationManager.class);
        display="Starting Wi-Fi receiver…";
        try{
            startForeground(43,runningNotification());
            wifi=getApplicationContext().getSystemService(WifiManager.class);
            aware=getSystemService(WifiAwareManager.class);
            start=SystemClock.elapsedRealtime();
            alive=started=true;
            wifi.registerScanResultsCallback(getMainExecutor(),listener);
            main.post(tick);
            return START_STICKY;
        }catch(RuntimeException error){
            display="Wi-Fi receiver could not start. Check permissions.";
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    @Override public void onDestroy(){
        main.removeCallbacksAndMessages(null);
        if(alive){
            alive=started=false;
            try{wifi.unregisterScanResultsCallback(listener);}catch(RuntimeException ignored){}
            closeAware();
            display="Remote ID monitor stopped"+lastMatch;
        }
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
