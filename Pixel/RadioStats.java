package local.beacondesk.receiver;

import android.content.Context;
import android.net.wifi.*;
import android.telephony.*;
import android.hardware.*;
import android.os.SystemClock;
import java.util.*;
import org.json.*;

/** Statistics sent only through the paired local receiver connection. */
final class RadioStats implements SensorEventListener {
    private static volatile JSONArray broadcast;
    private static volatile long received;
    // Only the aircraft Location message, never System or Operator ID.
    static void aircraft(java.nio.ByteBuffer service,int frequency){
        java.nio.ByteBuffer b=service.duplicate().order(java.nio.ByteOrder.LITTLE_ENDIAN);
        int start=b.position();
        for(int p=start+4;p+25<=b.limit();p+=25){
            if((b.get(p)&240)!=16)continue;
            long now=SystemClock.elapsedRealtime();
            broadcast=new JSONArray().put(b.getInt(p+5)).put(b.getInt(p+9))
                .put(b.get(p+1)&255).put(b.get(p+2)&255).put(b.get(p+3)&255)
                .put(frequency).put(now);
            received=now;
            return;
        }
    }
    private final Context context;
    private long wifiAt,cellAt,moveAt,started,prior;
    private final float[] previous=new float[3];
    private boolean sensing;
    private volatile long movement,lastSensor;

    RadioStats(Context c){
        context=c;
        SensorManager manager=c.getSystemService(SensorManager.class);
        Sensor sensor=manager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        started=movement=SystemClock.elapsedRealtime();
        sensing=sensor!=null && manager.registerListener(this,sensor,SensorManager.SENSOR_DELAY_NORMAL);
    }
    void close(){context.getSystemService(SensorManager.class).unregisterListener(this);}

    @Override public void onSensorChanged(SensorEvent event){
        long t=SystemClock.elapsedRealtime();
        double diff=0;
        for(int i=0;i<3;i++){
            double step=event.values[i]-previous[i];
            previous[i]=event.values[i];
            diff+=step*step;
        }
        if(lastSensor>0 && diff>0.40)movement=t;
        lastSensor=t;
    }
    @Override public void onAccuracyChanged(Sensor sensor,int accuracy){}

    private volatile List<CellInfo> refreshed=null;
    private long lastRequest;
    private void cellRows(JSONObject data,long now) throws JSONException{
        JSONArray rows=new JSONArray();
        data.put("cells",rows);
        try{
            TelephonyManager tm=context.getSystemService(TelephonyManager.class);
            if(tm==null)return;
            if(lastRequest==0 || now-lastRequest>60000){
                lastRequest=now;
                try{
                    tm.requestCellInfoUpdate(context.getMainExecutor(),new TelephonyManager.CellInfoCallback(){
                        @Override public void onCellInfo(List<CellInfo> items){refreshed=items;}
                    });
                }catch(RuntimeException ignored){}
            }
            List<CellInfo> results=refreshed;
            refreshed=null;
            if(results==null || results.isEmpty())results=tm.getAllCellInfo();
            if(results!=null)for(CellInfo entry:results){
                String type="Other";
                int[] bands={};
                CellIdentity identity=entry.getCellIdentity();
                if(identity instanceof CellIdentityNr){
                    type="NR"; bands=((CellIdentityNr)identity).getBands();
                }else if(identity instanceof CellIdentityLte){
                    type="LTE";bands=((CellIdentityLte)identity).getBands();
                }else if(identity instanceof CellIdentityGsm)type="GSM";
                else if(identity instanceof CellIdentityWcdma)type="WCDMA";
                int number=-1;
                if(identity instanceof CellIdentityNr)number=((CellIdentityNr)identity).getNrarfcn();
                if(identity instanceof CellIdentityLte)number=((CellIdentityLte)identity).getEarfcn();
                if(identity instanceof CellIdentityGsm)number=((CellIdentityGsm)identity).getArfcn();
                if(identity instanceof CellIdentityWcdma)number=((CellIdentityWcdma)identity).getUarfcn();
                int level=entry.getCellSignalStrength().getDbm();
                long age=(now-entry.getTimestampMillis())/1000;
                if(age<0||age>=180||level< -159||level>=0)continue;
                rows.put(new JSONArray().put(type).put(bands.length==0?0:bands[0])
                    .put(number==Integer.MAX_VALUE?-1:number).put(level).put(age).put(entry.isRegistered()));
                if(rows.length()>=48)break;
            }
            data.put("status",rows.length()>0?"Android modem cache":"No fresh modem data");
        }catch(RuntimeException e){data.put("status","Cell info unavailable on this connection");}
        if(rows.length()==0)try{
            SignalStrength reading=context.getSystemService(TelephonyManager.class).getSignalStrength();
            if(reading==null)return;
            for(CellSignalStrength c:reading.getCellSignalStrengths()){
                int dbm=c.getDbm();
                if(dbm>=0 || dbm< -159)continue;
                String mode=c instanceof CellSignalStrengthNr?"NR":c instanceof CellSignalStrengthLte?"LTE":
                    c instanceof CellSignalStrengthGsm?"GSM":c instanceof CellSignalStrengthWcdma?"WCDMA":"Other";
                rows.put(new JSONArray().put(mode).put(0).put(-1).put(dbm).put(0).put(true));
            }
            if(rows.length()>0)data.put("status","Cached signal only · measurement age unknown");
        }catch(RuntimeException ignored){}
    }

    JSONObject snapshot() throws JSONException{
        long now=SystemClock.elapsedRealtime();
        String motion=!sensing||lastSensor==0||now-lastSensor>3500?"Unknown":now-movement<10000?"Moving":"Still";
        JSONObject data=new JSONObject().put("motion",motion);
        JSONArray frame=broadcast;
        if(frame!=null && now-received<10000)data.put("aircraft",frame);
        if(now-wifiAt>=4000 || wifiAt==0){
            wifiAt=now;
            JSONArray rows=new JSONArray();
            try{
                WifiManager mgr=context.getApplicationContext().getSystemService(WifiManager.class);
                List<ScanResult> networks=new ArrayList<>(mgr.getScanResults());
                networks.sort((x,y)->Integer.compare(y.level,x.level));
                for(ScanResult ap:networks){
                    long age=(now-ap.timestamp/1000)/1000;
                    if(age<0||age>=180||ap.BSSID==null||ap.level>=0)continue;
                    rows.put(new JSONArray().put(ap.BSSID).put(ap.frequency).put(ap.level).put(age)
                        .put(ap.timestamp).put(System.currentTimeMillis()-(now-ap.timestamp/1000))
                        .put(android.provider.Settings.Global.getInt(context.getContentResolver(),android.provider.Settings.Global.BOOT_COUNT,-1))
                        .put(ap.SSID).put(ap.capabilities).put(ap.channelWidth).put(ap.getWifiStandard()));
                    if(rows.length()>=100)break;
                }
            }catch(RuntimeException ignored){}
            data.put("aps",rows);
        }
        if(now-cellAt>=10000||cellAt==0){
            cellAt=now;
            cellRows(data,now);
        }
        return data;
    }
}
