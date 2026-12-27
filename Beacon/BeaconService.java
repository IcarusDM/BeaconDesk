package local.beacondesk.beacon;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import java.security.GeneralSecurityException;

/** The foreground service that owns the radios and the sender. */
public final class BeaconService extends Service {
    static final String STOP = "stop";
    static final String APPLY = "apply";
    private static final String CHANNEL = "beacon";
    private static final String ALERTS = "beacon_alerts";
    private static final int ONGOING = 1;
    private static final int ALERT = 2;

    static volatile boolean running;

    private Sender sender;
    private Radios radios;
    private PowerManager.WakeLock wake;
    private WifiManager.WifiLock wifiLock;
    private ConnectivityManager.NetworkCallback networkCallback;
    private boolean foreground;

    @Override public IBinder onBind(Intent intent) {
        return null;
    }

    @Override public void onCreate() {
        super.onCreate();
        // Called here so a quick Stop cannot leave a startForegroundService call unanswered.
        foreground = enterForeground();
    }

    private boolean enterForeground() {
        Notification notification = ongoing(this);
        try {
            if (Build.VERSION.SDK_INT < 29) {
                startForeground(ONGOING, notification);
                return true;
            }
            try {
                startForeground(ONGOING, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
                        | ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
                return true;
            } catch (SecurityException noLocation) {
                // Android 14+ refuses the location type without the permission. Show the
                // notification so the start is answered, then give up below.
                startForeground(ONGOING, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
                return false;
            }
        } catch (RuntimeException refused) {
            return false;
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (STOP.equals(action)) {
            Setup.saved(this).edit().putBoolean("enabled", false).commit();
            shutdown();
            stopSelf();
            return START_NOT_STICKY;
        }
        // Nothing is advertised, scanned or sent without valid settings and Start.
        if (!Setup.ready(this)) {
            shutdown();
            stopSelf();
            return START_NOT_STICKY;
        }
        // Again, in case this start reached an instance that was already stopping.
        foreground = enterForeground();
        if (!foreground || !Setup.hasNeeded(this)) {
            alert(this, "Open the app to resume the beacon");
            shutdown();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (APPLY.equals(action)) shutdown();
        if (!running) begin();
        return running ? START_STICKY : START_NOT_STICKY;
    }

    private void begin() {
        SharedPreferences saved = Setup.saved(this);
        try {
            sender = new Sender(Setup.key(saved.getString("key", "")),
                    Setup.privateAddress(saved.getString("address", "")),
                    saved.getInt("port", Setup.DEFAULT_PORT));
            sender.start();
            watchWifi(sender);
            PowerManager power = (PowerManager) getSystemService(Context.POWER_SERVICE);
            wake = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "beacondesk:beacon");
            wake.setReferenceCounted(false);
            wake.acquire();
            WifiManager wifi = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wifi != null) {
                wifiLock = wifi.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "beacondesk:beacon");
                wifiLock.setReferenceCounted(false);
                wifiLock.acquire();
            }
            radios = new Radios(this, sender, Setup.nodeId(this));
            radios.start();
            running = true;
        } catch (GeneralSecurityException | RuntimeException failure) {
            alert(this, "The beacon could not start. Open the app.");
            shutdown();
            stopSelf();
        }
    }

    private void watchWifi(final Sender target) {
        ConnectivityManager connectivity = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        NetworkRequest request = new NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                .build();
        ConnectivityManager.NetworkCallback callback = new ConnectivityManager.NetworkCallback() {
            @Override public void onAvailable(Network network) {
                target.network(network);
            }

            @Override public void onLost(Network network) {
                target.lost(network);
            }
        };
        connectivity.registerNetworkCallback(request, callback);
        networkCallback = callback;
    }

    private void shutdown() {
        running = false;
        if (radios != null) radios.stop();
        radios = null;
        if (networkCallback != null) {
            ((ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE))
                    .unregisterNetworkCallback(networkCallback);
            networkCallback = null;
        }
        if (sender != null) sender.stop();
        sender = null;
        if (wifiLock != null) wifiLock.release();
        wifiLock = null;
        if (wake != null) wake.release();
        wake = null;
    }

    @Override public void onDestroy() {
        shutdown();
        super.onDestroy();
    }

    private static NotificationManager channels(Context context) {
        NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Beacon running",
                NotificationManager.IMPORTANCE_LOW));
        manager.createNotificationChannel(new NotificationChannel(ALERTS, "Beacon needs attention",
                NotificationManager.IMPORTANCE_DEFAULT));
        return manager;
    }

    private static PendingIntent open(Context context) {
        return PendingIntent.getActivity(context, 1, new Intent(context, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
    }

    private static Notification ongoing(Context context) {
        channels(context);
        PendingIntent stop = PendingIntent.getService(context, 2,
                new Intent(context, BeaconService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(context, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("BeaconDesk Beacon")
                .setContentText("Beacon on. Tap to open.")
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setLocalOnly(true)
                .setContentIntent(open(context))
                .addAction(new Notification.Action.Builder(
                        android.R.drawable.ic_menu_close_clear_cancel, "Stop", stop).build())
                .build();
    }

    static void alert(Context context, String text) {
        channels(context).notify(ALERT, new Notification.Builder(context, ALERTS)
                .setSmallIcon(android.R.drawable.stat_notify_error)
                .setContentTitle("BeaconDesk Beacon")
                .setContentText(text)
                .setAutoCancel(true)
                .setLocalOnly(true)
                .setContentIntent(open(context))
                .build());
    }
}
