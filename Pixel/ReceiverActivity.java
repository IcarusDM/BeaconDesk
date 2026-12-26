package local.beacondesk.receiver;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Bundle;
import android.widget.*;
public class ReceiverActivity extends Activity {
    private TextView state, signal, target, radioStatus;
    private Button radioButton;
    private boolean wantsTest;
    private final android.os.Handler ui = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Runnable refreshRadio = new Runnable(){
        @Override public void run(){
            radioButton.setText(RemoteIdService.started?"Stop Wi-Fi monitoring":"Start Wi-Fi monitoring");
            radioStatus.setText(RemoteIdService.display);
            button.setText(RangingService.running?"Stop Bluetooth receiver":"Start Bluetooth receiver");
            state.setText(RangingService.running?RangingService.status:
                secret.isEmpty()?"Connect the Pixel on the PC first.":RangingService.status);
            target.setText(RangingService.running?RangingService.listening:"Choose a test signal in BeaconDesk.");
            signal.setText(RangingService.reading);
            ui.postDelayed(this,1500);
        }
    };
    private Button button;
    private boolean awaiting;
    private String secret="";

    private TextView line(String text, int size, String color) {
        TextView v = new TextView(this);
        v.setText(text);
        v.setTextSize(size);
        v.setTextColor(Color.parseColor(color));
        v.setPadding(0,22,0,22);
        return v;
    }

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(54,96,54,70);
        box.setBackgroundColor(Color.parseColor("#0d1822"));
        box.addView(line("BeaconDesk",28,"#72ebd4"));
        box.addView(line("Server location",21,"#76ebca"));
        box.addView(line("Hold the Pixel next to the server PC, then tap.",14,"#a1bacb"));
        Button snapButton=new Button(this);
        snapButton.setOnClickListener(v->{
            if(RangingService.running)startService(new Intent(this,RangingService.class).setAction("snap"));
            else start();
        });
        box.addView(snapButton);
        TextView snapInfo=line("",17,"#ffd34d");
        box.addView(snapInfo);
        snapButton.post(new Runnable(){
            @Override public void run(){
                snapButton.setText(RangingService.running?"Set server location here":"Start receiver first");
                snapButton.setEnabled(!ServerSnap.busy);
                snapInfo.setText(ServerSnap.state);
                if(snapButton.isAttachedToWindow())snapButton.postDelayed(this,500);
            }
        });
        box.addView(line("My routes",21,"#76ebca"));
        TextView gpsInfo=line("",22,"#ffffff");
        gpsInfo.setPadding(30,30,30,30);
        TextView walkInfo=line("",24,"#ffd34d");
        WalkView walk=new WalkView(this);
        Button routeButton=new Button(this);
        routeButton.setOnClickListener(v->{
            if(RangingService.running)startService(new Intent(this,RangingService.class).setAction("route"));
            else start();
        });
        Button skip=new Button(this);
        skip.setText("Can't get there · skip this spot");
        skip.setOnClickListener(v->{
            synchronized(RangingService.guide){RangingService.guide.skip();}
            walk.invalidate();
        });
        TextView routeInfo=line("",15,"#76ebca");
        for(android.view.View v:new android.view.View[]{routeButton,gpsInfo,walkInfo,walk,skip,routeInfo})box.addView(v);
        box.addView(line("Yellow is your next spot, green is done, north is up. Stay on ground you may walk on. Points stay on this phone until saved to your PC.",14,"#a1bacb"));
        routeButton.post(new Runnable(){
            @Override public void run(){
                boolean on=RangingService.recording;
                routeButton.setText(!RangingService.running?"Start receiver first":on?"Finish GPS route":"Record my GPS route");
                routeInfo.setText(RangingService.routeState);
                int shown=on?android.view.View.VISIBLE:android.view.View.GONE;
                for(android.view.View v:new android.view.View[]{gpsInfo,walkInfo,walk,skip})v.setVisibility(shown);
                if(on){
                    float accuracy=RangingService.fixAccuracy;
                    boolean fresh=RangingService.fixTick>0 &&
                        android.os.SystemClock.elapsedRealtimeNanos()-RangingService.fixTick<5000000000L;
                    int level=!fresh || accuracy>WalkGuide.USABLE?0:accuracy>WalkGuide.GOOD?1:2;
                    gpsInfo.setText((!fresh?"WAIT · searching for GPS":level==0?"WAIT · GPS too rough":
                        level==1?"OK · GPS usable":"GOOD · GPS is good")+(fresh?" · ±"+Math.round(accuracy)+" m":""));
                    gpsInfo.setBackgroundColor(Color.parseColor(new String[]{"#8c2f2f","#806018","#17704a"}[level]));
                    synchronized(RangingService.guide){
                        walkInfo.setText(level==0?"Stand still under open sky":
                            RangingService.guide.instruction(RangingService.fixHeading)+"\n"+
                            RangingService.guide.reached()+" of "+WalkGuide.COUNT+" spots covered");
                    }
                    walk.invalidate();
                }
                if(routeButton.isAttachedToWindow())routeButton.postDelayed(this,1000);
            }
        });
        RemoteIdService.channels(this);
        box.addView(line("Drone Remote ID",21,"#e8f1fa"));
        radioStatus=line(RemoteIdService.display,15,"#b9cce0");
        box.addView(radioStatus);
        radioButton=new Button(this);
        radioButton.setOnClickListener(v->{
            if(RemoteIdService.started)stopService(new Intent(this,RemoteIdService.class));
            else enableRadio(false);
        });
        box.addView(radioButton);
        Button test=new Button(this);
        test.setText("Test phone notification");
        test.setOnClickListener(v->enableRadio(true));
        box.addView(test);
        box.addView(line("Local alerts for matching Wi-Fi broadcasts. Keep Wi-Fi and Location on. Android limits scans. Monitoring continues while the ongoing notification is visible.",14,"#a1bacb"));
        box.addView(line("PC radio link",21,"#e8f1fa"));
        state = line("Ready",16,"#b9cce0");
        target = line("Choose a test signal on the PC",16,"#b9cce0");
        signal = line("— dBm",35,"#76ebca");
        box.addView(state);
        box.addView(target);
        box.addView(signal);
        button = new Button(this);
        button.setOnClickListener(v -> { if (RangingService.running) stopService(new Intent(this,RangingService.class)); else start(); });
        box.addView(button);
        box.addView(line("Background mode sends Wi-Fi channel and strength readings, cellular band summaries, motion state and nearby Bluetooth advertisements to this PC. Stop from the notification.",15,"#a1bacb"));
        ScrollView scroll = new ScrollView(this);
        scroll.addView(box);
        setContentView(scroll);
        configure();
    }

    @Override protected void onResume(){
        super.onResume();
        ui.removeCallbacks(refreshRadio);
        refreshRadio.run();
    }

    private void enableRadio(boolean test){
        wantsTest=test;
        java.util.ArrayList<String> ask=new java.util.ArrayList<>();
        if(android.os.Build.VERSION.SDK_INT>=33){
            ask.add(Manifest.permission.POST_NOTIFICATIONS);
            if(!test)ask.add(Manifest.permission.NEARBY_WIFI_DEVICES);
        }
        if(!test){
            ask.add(Manifest.permission.ACCESS_COARSE_LOCATION);
            ask.add(Manifest.permission.ACCESS_FINE_LOCATION);
        }
        boolean missing=false;
        for(String permission:ask)if(checkSelfPermission(permission)!=PackageManager.PERMISSION_GRANTED)missing=true;
        if(missing){
            requestPermissions(ask.toArray(new String[0]),42);
            return;
        }
        if(!RemoteIdService.canNotify(this)){
            Toast.makeText(this,"Enable Drone Remote ID alerts in Android notification settings.",Toast.LENGTH_LONG).show();
            return;
        }
        if(test){RemoteIdService.testAlert(this);return;}
        if(!getSystemService(android.location.LocationManager.class).isLocationEnabled() ||
           !getSystemService(android.net.wifi.WifiManager.class).isWifiEnabled()){
            Toast.makeText(this,"Turn on Wi-Fi and Location first.",Toast.LENGTH_LONG).show();
            return;
        }
        startForegroundService(new Intent(this,RemoteIdService.class));
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        configure();
    }

    // This screen is open to every app, so it takes no data from whoever started it.
    private void configure() {
        secret = getSharedPreferences("local",0).getString("sessionKey","");
        button.setText("Start Bluetooth receiver");
        state.setText(secret.isEmpty()?"Run Connect Pixel on the PC to pair.":"PC link configured. Enable Bluetooth and Location before starting.");
    }

    private void start() {
        if (secret.isEmpty())return;
        String[] permissions = {Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT,
            Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION};
        for(String p:permissions) {
            if(checkSelfPermission(p)!=PackageManager.PERMISSION_GRANTED) {
                if(!awaiting) {
                    awaiting=true;
                    requestPermissions(permissions,11);
                }
                return;
            }
        }
        if(!getSystemService(android.location.LocationManager.class).isLocationEnabled()){
            state.setText("Enable Location in Quick Settings for Bluetooth ranging.");
            return;
        }
        if(!getSystemService(BluetoothManager.class).getAdapter().isEnabled()){
            state.setText("Turn Bluetooth on and tap Start receiver.");
            return;
        }
        startForegroundService(new Intent(this,RangingService.class));
    }

    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){
        super.onRequestPermissionsResult(code,permissions,results);
        if(code==42){
            for(int grant:results)if(grant!=PackageManager.PERMISSION_GRANTED){
                Toast.makeText(this,"Check notifications, precise Location and Nearby devices permissions.",Toast.LENGTH_LONG).show();
                return;
            }
            if(results.length>0)enableRadio(wantsTest);
            return;
        }
        awaiting=false;
        for(int result:results)if(result!=PackageManager.PERMISSION_GRANTED){
            state.setText("Allow Nearby devices and precise Location for ranging, then tap Start.");
            return;
        }
        if(results.length>0)start();
    }

    @Override protected void onStop(){
        ui.removeCallbacks(refreshRadio);
        super.onStop();
    }
}
