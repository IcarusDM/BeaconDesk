package local.beacondesk.beacon;

import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.AdvertiseCallback;
import android.bluetooth.le.AdvertiseData;
import android.bluetooth.le.AdvertiseSettings;
import android.bluetooth.le.BluetoothLeAdvertiser;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanRecord;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;
import android.os.PowerManager;
import android.os.SystemClock;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * BLE advertising, BLE scanning and Wi-Fi scanning. Everything here runs on the main thread,
 * including the Android callbacks, so no locking is needed.
 */
final class Radios {
    static volatile String advertiseState = "Off";
    static volatile String bleState = "Off";
    static volatile String wifiState = "Off";

    private static final long TICK_MS = 2000;
    private static final long SCAN_GAP_MS = 10000;          // Android allows 5 starts in 30 s
    private static final long SCAN_REFRESH_MS = 10 * 60000; // long scans are downgraded at 30 min
    private static final long WIFI_GAP_MS = 31000;          // Android allows 4 scans in 2 min
    private static final long BLE_REPEAT_MS = 200;          // at most 5 readings a second per address
    private static final long RETRY_MS = 30000;
    private static final long ADVERTISE_REFRESH_MS = 10 * 60000;
    private static final long WIFI_MAX_AGE_MS = 15000;
    private static final int REMEMBERED = 1024;

    // Kept across restarts of the service so throttling limits are still respected.
    private static long lastScanStart = -SCAN_GAP_MS;
    private static long lastWifiStart = -WIFI_GAP_MS;

    private final Context context;
    private final Sender sender;
    private final String nodeId;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, Long> bleSeen = recent();
    private final Map<String, Long> wifiSeen = recent();

    private BluetoothLeScanner scanner;
    private BluetoothLeAdvertiser advertiser;
    private boolean scanning;
    private boolean advertising;
    private boolean filtered;
    private boolean running;
    private long scanRetryAt;
    private long advertiseRetryAt;
    private long advertiseStartedAt;

    Radios(Context context, Sender sender, String nodeId) {
        this.context = context;
        this.sender = sender;
        this.nodeId = nodeId;
    }

    private static Map<String, Long> recent() {
        return new LinkedHashMap<String, Long>(64, 0.75f, true) {
            @Override protected boolean removeEldestEntry(Map.Entry<String, Long> eldest) {
                return size() > REMEMBERED;
            }
        };
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (!running) return;
            noticeAdapterOff();
            keepAdvertising();
            keepScanning();
            keepWifi();
            main.postDelayed(this, TICK_MS);
        }
    };

    private final BroadcastReceiver changes = new BroadcastReceiver() {
        @Override public void onReceive(Context from, Intent intent) {
            if (!running) return;
            String action = intent.getAction();
            if (WifiManager.SCAN_RESULTS_AVAILABLE_ACTION.equals(action)) {
                readWifi();
            } else if (BluetoothAdapter.ACTION_STATE_CHANGED.equals(action)) {
                int state = intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR);
                if (state != BluetoothAdapter.STATE_ON) {
                    bluetoothGone();
                } else {
                    scanRetryAt = 0;
                    advertiseRetryAt = 0;
                }
            }
            // Screen on or off: the next tick switches between the full and filtered scan.
        }
    };

    void start() {
        IntentFilter filter = new IntentFilter();
        filter.addAction(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION);
        filter.addAction(BluetoothAdapter.ACTION_STATE_CHANGED);
        filter.addAction(Intent.ACTION_SCREEN_ON);
        filter.addAction(Intent.ACTION_SCREEN_OFF);
        // Exported because the Bluetooth stack does not run as the system UID, so a not-exported
        // receiver can miss it. All four actions are protected: only the system can send them.
        if (Build.VERSION.SDK_INT >= 33) {
            context.registerReceiver(changes, filter, Context.RECEIVER_EXPORTED);
        } else {
            context.registerReceiver(changes, filter);
        }
        running = true;
        main.post(tick);
    }

    void stop() {
        if (!running) return;
        running = false;
        main.removeCallbacks(tick);
        context.unregisterReceiver(changes);
        stopScan();
        stopAdvertising();
        advertiseState = "Off";
        bleState = "Off";
        wifiState = "Off";
    }

    private BluetoothAdapter adapter() {
        BluetoothManager manager = (BluetoothManager) context.getSystemService(Context.BLUETOOTH_SERVICE);
        return manager == null ? null : manager.getAdapter();
    }

    /** In case the state broadcast was missed. */
    private void noticeAdapterOff() {
        if (!scanning && !advertising) return;
        try {
            BluetoothAdapter adapter = adapter();
            if (adapter != null && adapter.isEnabled()) return;
        } catch (RuntimeException unknown) {
            return;
        }
        bluetoothGone();
    }

    private void bluetoothGone() {
        stopScan();
        stopAdvertising();
        advertiseState = "Bluetooth is off or restarting";
        bleState = "Bluetooth is off or restarting";
    }

    private void keepAdvertising() {
        long now = SystemClock.elapsedRealtime();
        if (now < advertiseRetryAt) return;
        // The stack can drop an advertisement without telling the app, so restart it now and then.
        if (advertising && now - advertiseStartedAt < ADVERTISE_REFRESH_MS) return;
        stopAdvertising();
        try {
            BluetoothAdapter adapter = adapter();
            if (adapter == null) {
                advertiseState = "This device has no Bluetooth: it cannot be a beacon";
                return;
            }
            if (!adapter.isEnabled()) {
                advertiseState = "Bluetooth is off";
                return;
            }
            advertiser = adapter.getBluetoothLeAdvertiser();
            if (advertiser == null) {
                advertiseState = "This device cannot advertise: it listens but is not a beacon";
                advertiseRetryAt = SystemClock.elapsedRealtime() + RETRY_MS;
                return;
            }
            AdvertiseSettings settings = new AdvertiseSettings.Builder()
                    .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
                    .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH)
                    .setConnectable(false)
                    .setTimeout(0)
                    .build();
            // "BD", version 1, then the four bytes of the node id.
            byte[] mark = new byte[7];
            mark[0] = 'B';
            mark[1] = 'D';
            mark[2] = 1;
            for (int i = 0; i < 4; i++) {
                mark[3 + i] = (byte) Integer.parseInt(nodeId.substring(3 + 2 * i, 5 + 2 * i), 16);
            }
            AdvertiseData data = new AdvertiseData.Builder()
                    .setIncludeDeviceName(false)
                    .addManufacturerData(0xFFFF, mark)
                    .build();
            // A callback left registered would fail with "already started" every time.
            stopAdvertising();
            advertiser.startAdvertising(settings, data, advertiseCallback);
            advertising = true;
            advertiseStartedAt = now;
            advertiseState = "Starting";
        } catch (RuntimeException failure) {
            advertiseState = "Advertising failed: check permissions and Bluetooth";
            advertiseRetryAt = SystemClock.elapsedRealtime() + RETRY_MS;
        }
    }

    private final AdvertiseCallback advertiseCallback = new AdvertiseCallback() {
        @Override public void onStartSuccess(AdvertiseSettings settingsInEffect) {
            if (advertising) advertiseState = "Advertising as a beacon";
        }

        @Override public void onStartFailure(int errorCode) {
            stopAdvertising();
            advertiseState = errorCode == ADVERTISE_FAILED_FEATURE_UNSUPPORTED
                    ? "This device cannot advertise: it listens but is not a beacon"
                    : "Advertising failed (code " + errorCode + ")";
            advertiseRetryAt = SystemClock.elapsedRealtime() + RETRY_MS;
        }
    };

    private void stopAdvertising() {
        // Harmless when nothing is registered.
        if (advertiser != null) {
            try {
                advertiser.stopAdvertising(advertiseCallback);
            } catch (RuntimeException adapterOff) {
                // Stopped again before the next start.
            }
        }
        advertising = false;
    }

    private void keepScanning() {
        long now = SystemClock.elapsedRealtime();
        PowerManager power = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        boolean wantFiltered = !power.isInteractive();
        if (scanning && filtered == wantFiltered && now - lastScanStart < SCAN_REFRESH_MS) return;
        if (now - lastScanStart < SCAN_GAP_MS || now < scanRetryAt) return;
        stopScan();
        try {
            BluetoothAdapter adapter = adapter();
            if (adapter == null || !adapter.isEnabled()) {
                bleState = adapter == null ? "This device has no Bluetooth" : "Bluetooth is off";
                return;
            }
            scanner = adapter.getBluetoothLeScanner();
            if (scanner == null) {
                bleState = "Bluetooth LE scanning is not available";
                return;
            }
            ScanSettings settings = new ScanSettings.Builder()
                    .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
                    .build();
            lastScanStart = now;
            stopScan();
            scanner.startScan(wantFiltered ? screenOffFilters() : null, settings, scanCallback);
            scanning = true;
            filtered = wantFiltered;
            bleState = wantFiltered ? "Scanning (screen off: common beacon types only)" : "Scanning";
        } catch (RuntimeException failure) {
            bleState = "BLE scan failed: check permissions and Bluetooth";
            scanRetryAt = now + RETRY_MS;
        }
    }

    /** Android stops unfiltered scans when the screen is off; these filtered ones carry on. */
    private static List<ScanFilter> screenOffFilters() {
        List<ScanFilter> filters = new ArrayList<ScanFilter>();
        // BeaconDesk, Apple, Microsoft, Samsung, Google.
        int[] companies = {0xFFFF, 0x004C, 0x0006, 0x0075, 0x00E0};
        for (int company : companies) {
            filters.add(new ScanFilter.Builder().setManufacturerData(company, new byte[0]).build());
        }
        // Eddystone, Fast Pair.
        String[] services = {"0000feaa-0000-1000-8000-00805f9b34fb", "0000fe2c-0000-1000-8000-00805f9b34fb"};
        for (String service : services) {
            filters.add(new ScanFilter.Builder().setServiceUuid(ParcelUuid.fromString(service)).build());
        }
        return filters;
    }

    private void stopScan() {
        // Harmless when nothing is registered.
        if (scanner != null) {
            try {
                scanner.stopScan(scanCallback);
            } catch (RuntimeException adapterOff) {
                // Stopped again before the next start.
            }
        }
        scanning = false;
    }

    private final ScanCallback scanCallback = new ScanCallback() {
        @Override public void onScanResult(int callbackType, ScanResult result) {
            readBle(result);
        }

        @Override public void onBatchScanResults(List<ScanResult> results) {
            for (ScanResult result : results) readBle(result);
        }

        @Override public void onScanFailed(int errorCode) {
            stopScan();
            bleState = "BLE scan failed (code " + errorCode + "), will retry";
            scanRetryAt = SystemClock.elapsedRealtime() + RETRY_MS;
        }
    };

    private void readBle(ScanResult result) {
        if (!running || result == null || result.getDevice() == null) return;
        String node = heardNode(result.getScanRecord());
        String sent = node != null ? node : result.getDevice().getAddress();
        long measured = result.getTimestampNanos() / 1000000L;
        Long previous = bleSeen.get(sent);
        if (previous != null && measured - previous < BLE_REPEAT_MS) return;
        if (queue("ble", sent, result.getRssi(), measured, null)) bleSeen.put(sent, measured);
    }

    /** The node id another BeaconDesk beacon advertises, else null. Anyone can forge it. */
    private static String heardNode(ScanRecord record) {
        if (record == null) return null;
        byte[] mark = record.getManufacturerSpecificData(0xFFFF);
        if (mark == null || mark.length != 7) return null;
        if (mark[0] != 'B' || mark[1] != 'D' || mark[2] != 1) return null;
        return String.format(Locale.US, "bd-%02x%02x%02x%02x",
                mark[3] & 0xff, mark[4] & 0xff, mark[5] & 0xff, mark[6] & 0xff);
    }

    private void keepWifi() {
        long now = SystemClock.elapsedRealtime();
        if (now - lastWifiStart < WIFI_GAP_MS) return;
        lastWifiStart = now;
        try {
            WifiManager wifi = (WifiManager) context.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wifi == null) {
                wifiState = "This device has no Wi-Fi";
            } else if (wifi.startScan()) {
                wifiState = "Scanning about every 30 s";
            } else {
                wifiState = wifi.isWifiEnabled() ? "Scan refused (Android throttling)" : "Wi-Fi is off";
            }
        } catch (RuntimeException failure) {
            wifiState = "Wi-Fi scan failed: check permissions";
        }
    }

    private void readWifi() {
        try {
            WifiManager wifi = (WifiManager) context.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wifi == null) return;
            long now = SystemClock.elapsedRealtime();
            for (android.net.wifi.ScanResult result : wifi.getScanResults()) {
                long measured = result.timestamp / 1000L; // microseconds since boot
                Long previous = wifiSeen.get(result.BSSID);
                // getScanResults also returns cached entries; those are not new measurements.
                if (now - measured > WIFI_MAX_AGE_MS || (previous != null && measured <= previous)) continue;
                if (queue("wifi", result.BSSID, result.level, measured, result.frequency)) {
                    wifiSeen.put(result.BSSID, measured);
                }
            }
        } catch (RuntimeException failure) {
            wifiState = "Wi-Fi results unavailable: check permissions and Location";
        }
    }

    /** measured is in milliseconds since boot. Returns false for a reading that cannot be sent. */
    private boolean queue(String radio, String addr, int rssi, long measured, Integer frequency) {
        if (addr == null) return false;
        boolean node = "ble".equals(radio) && addr.matches("bd-[0-9a-f]{8}");
        if (!node && !addr.matches("[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}")) return false;
        if (rssi >= 0 || rssi < -127) return false;
        long when = System.currentTimeMillis() - (SystemClock.elapsedRealtime() - measured);
        sender.add(Packet.json(nodeId, when, radio, addr, rssi, frequency));
        return true;
    }
}
