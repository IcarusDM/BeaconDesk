package local.beacondesk.receiver;

import android.content.Context;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import org.json.JSONException;
import org.json.JSONObject;

/** One position of the phone held beside the server, kept until the server confirms it. */
final class ServerSnap {
    private static final int LISTEN_MS=15000, SEND_MS=60000;
    static volatile String state="";
    static volatile boolean busy;
    private static final Handler main=new Handler(Looper.getMainLooper());
    private static final java.util.List<Location> fixes=new java.util.ArrayList<>();
    private static LocationListener listener;
    private static volatile JSONObject pending;
    private static volatile long deadline;

    static void start(Context context){
        if(busy)return;
        LocationManager manager=context.getSystemService(LocationManager.class);
        long began=SystemClock.elapsedRealtimeNanos();
        fixes.clear();
        pending=null;
        listener=location->{
            if(location.getElapsedRealtimeNanos()>began && location.hasAccuracy() && location.getAccuracy()>0)
                fixes.add(location);
        };
        try{
            // The fused provider also uses nearby Wi-Fi, so it works indoors far better than GPS alone.
            manager.requestLocationUpdates(LocationManager.FUSED_PROVIDER,1000L,0f,listener);
        }catch(RuntimeException error){
            state="Allow precise location and turn Location on";
            return;
        }
        busy=true;
        state="Hold still beside the server… 15 seconds";
        main.postDelayed(()->finish(manager),LISTEN_MS);
    }

    private static void finish(LocationManager manager){
        if(listener==null)return;
        manager.removeUpdates(listener);
        listener=null;
        float best=Float.MAX_VALUE;
        for(Location fix:fixes)best=Math.min(best,fix.getAccuracy());
        if(best>WalkGuide.USABLE){
            busy=false;
            state=fixes.isEmpty()?"No position. Check that Location is on.":
                "Too rough (±"+Math.round(best)+" m). Move nearer a window and try again.";
            return;
        }
        double lat=0,lon=0,weight=0;
        for(Location fix:fixes){
            if(fix.getAccuracy()>best*1.5f)continue;
            double w=1.0/(fix.getAccuracy()*fix.getAccuracy());
            lat+=fix.getLatitude()*w;
            lon+=fix.getLongitude()*w;
            weight+=w;
        }
        try{
            pending=new JSONObject().put("lat",lat/weight).put("lon",lon/weight).put("accuracy",(double)best);
            deadline=SystemClock.elapsedRealtime()+SEND_MS;
            state="Sending to the server…";
        }catch(JSONException error){
            busy=false;
            state="Could not read the position";
        }
    }

    /** The position to upload, or null. */
    static JSONObject outgoing(){
        JSONObject spot=pending;
        if(spot!=null && SystemClock.elapsedRealtime()>deadline){
            pending=null;
            busy=false;
            state="The server did not answer. Try again.";
            return null;
        }
        return spot;
    }

    static void confirmed(JSONObject sent){
        if(sent!=pending)return;
        pending=null;
        busy=false;
        state="Server location saved (±"+Math.round(sent.optDouble("accuracy"))+" m)";
    }

    static void cancel(Context context){
        main.removeCallbacksAndMessages(null);
        if(listener!=null)context.getSystemService(LocationManager.class).removeUpdates(listener);
        listener=null;
        pending=null;
        busy=false;
        state="";
    }
}
