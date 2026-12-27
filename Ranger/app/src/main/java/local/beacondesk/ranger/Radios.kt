package local.beacondesk.ranger

import android.bluetooth.BluetoothManager
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.wifi.WifiManager
import android.net.wifi.rtt.RangingRequest
import android.net.wifi.rtt.RangingResultCallback
import android.net.wifi.rtt.WifiRttManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import java.time.DateTimeException
import java.util.Locale
import android.net.wifi.ScanResult as WifiResult
import android.net.wifi.rtt.RangingResult as RttResult

/** One measurement. radio "rtt" is a Wi-Fi RTT distance; the others are passive. */
data class Record(
    val epochMs: Long,
    val clock: String, // "network" or "device"
    val measuredMs: Long, // since boot
    val method: Method,
    val radio: String,
    val addr: String,
    val rssi: Int,
    val distFt: Double? = null, // measured only, never from RSSI
    val stdFt: Double? = null,
    val ch: Int? = null,
    val extras: String = "",
)

/** Passive BLE, Wi-Fi scans and Wi-Fi RTT. Main thread only; runs while the screen is in front. */
class Radios(private val context: Context, private val heard: (Record) -> Unit) {
    var bleState = "Off"
        private set
    var wifiState = "Off"
        private set
    var phoneMethods: Set<Method> = emptySet()

    private val main = Handler(Looper.getMainLooper())
    private val wifi = context.getSystemService(WifiManager::class.java)
    private var running = false
    private var ranging = false
    private var responders: List<WifiResult> = emptyList()
    private val wifiSeen = HashMap<String, Long>()
    private val rttSupported = context.packageManager.hasSystemFeature(PackageManager.FEATURE_WIFI_RTT)

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(from: Context, intent: Intent) = readWifi()
    }

    private val tick = object : Runnable {
        override fun run() {
            if (!running) return
            scanWifi()
            rangeRtt()
            main.postDelayed(this, 2000)
        }
    }

    private val ble = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) = readBle(result)
        override fun onScanFailed(errorCode: Int) {
            bleState = "BLE scan failed (code $errorCode): leave and reopen the app"
        }
    }

    private fun scanner() = context.getSystemService(BluetoothManager::class.java)?.adapter?.bluetoothLeScanner

    fun start() {
        if (running) return
        running = true
        context.registerReceiver(receiver, IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION), Context.RECEIVER_EXPORTED)
        try {
            val scanner = scanner()
            if (scanner == null) {
                bleState = "Bluetooth is off or missing"
            } else {
                // legacy=false also reports extended advertisements.
                val settings = ScanSettings.Builder()
                    .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
                    .setLegacy(false)
                    .build()
                scanner.startScan(null, settings, ble)
                bleState = "Scanning (Android does not say which channel, 37, 38 or 39, was heard)"
            }
        } catch (failure: RuntimeException) {
            bleState = "BLE scan failed: check permissions and Bluetooth"
        }
        main.post(tick)
    }

    fun stop() {
        if (!running) return
        running = false
        main.removeCallbacks(tick)
        context.unregisterReceiver(receiver)
        try {
            scanner()?.stopScan(ble)
        } catch (ignored: RuntimeException) {
        }
        bleState = "Off"
        wifiState = "Off"
    }

    /** Epoch ms of something measured at measuredMs since boot, and which clock gave it. */
    private fun epoch(measuredMs: Long): Pair<Long, String> {
        val age = SystemClock.elapsedRealtime() - measuredMs
        return try {
            SystemClock.currentNetworkTimeClock().millis() - age to "network"
        } catch (unavailable: DateTimeException) {
            System.currentTimeMillis() - age to "device"
        }
    }

    private fun readBle(result: ScanResult) {
        if (!running) return
        val measured = result.timestampNanos / 1_000_000
        val (time, clock) = epoch(measured)
        // Another BeaconDesk beacon is named by its id, as the Beacon app does. Anyone can forge it.
        val mark = result.scanRecord?.getManufacturerSpecificData(0xFFFF)
        val addr = if (mark != null && mark.size == 7 && mark[0] == 'B'.code.toByte() &&
            mark[1] == 'D'.code.toByte() && mark[2] == 1.toByte()
        ) {
            "bd-" + mark.drop(3).joinToString("") { String.format(Locale.US, "%02x", it) }
        } else {
            result.device.address
        }
        val advertised = result.scanRecord?.txPowerLevel?.takeIf { it != Int.MIN_VALUE }
        val radioTx = result.txPower.takeIf { it != ScanResult.TX_POWER_NOT_PRESENT }
        heard(
            Record(
                time, clock, measured, Method.PASSIVE, "ble", addr, result.rssi,
                extras = "txPower=${radioTx ?: "absent"} advertisedTxPower=${advertised ?: "absent"} " +
                    "primaryPhy=${result.primaryPhy} channel=not exposed",
            )
        )
    }

    private fun scanWifi() {
        try {
            wifiState = when {
                wifi == null -> "No Wi-Fi"
                wifi.startScan() -> "Scanning"
                else -> "Scan refused: is Wi-Fi scan throttling still on?"
            }
        } catch (failure: RuntimeException) {
            wifiState = "Wi-Fi scan failed: check permissions"
        }
    }

    private fun readWifi() {
        if (!running) return
        try {
            val results = wifi?.scanResults ?: return
            val now = SystemClock.elapsedRealtime()
            responders = results.filter { it.is80211mcResponder && now - it.timestamp / 1000 < 15_000 }
            for (result in results) {
                val measured = result.timestamp / 1000 // microseconds since boot
                val addr = result.BSSID ?: continue
                // Cached results come back again; they are not new measurements.
                if (now - measured > 15_000 || measured <= (wifiSeen[addr] ?: -1L)) continue
                wifiSeen[addr] = measured
                val (time, clock) = epoch(measured)
                val method = pickMethod(phoneMethods + rttMethods(), peerMethods(result))
                heard(
                    Record(
                        time, clock, measured, method, "wifi", addr, result.level, ch = result.frequency,
                        extras = "channelWidth=${result.channelWidth}",
                    )
                )
            }
        } catch (failure: RuntimeException) {
            wifiState = "Wi-Fi results unavailable: check permissions and Location"
        }
    }

    private fun rttMethods() = if (rttSupported) setOf(Method.RTT) else emptySet()

    private fun peerMethods(result: WifiResult) =
        if (result.is80211mcResponder) setOf(Method.RTT, Method.PASSIVE) else setOf(Method.PASSIVE)

    /** Ranges to access points that say they answer 802.11mc. */
    private fun rangeRtt() {
        if (!rttSupported || ranging || responders.isEmpty()) return
        val manager = context.getSystemService(WifiRttManager::class.java) ?: return
        try {
            if (!manager.isAvailable) return
            val request = RangingRequest.Builder()
            responders.take(RangingRequest.getMaxPeers()).forEach { request.addAccessPoint(it) }
            ranging = true
            manager.startRanging(request.build(), context.mainExecutor, object : RangingResultCallback() {
                override fun onRangingFailure(code: Int) {
                    ranging = false
                }

                override fun onRangingResults(results: List<RttResult>) {
                    ranging = false
                    if (!running) return
                    for (result in results) {
                        if (result.status != RttResult.STATUS_SUCCESS) continue
                        val addr = result.macAddress?.toString() ?: continue
                        val measured = result.rangingTimestampMillis
                        val (time, clock) = epoch(measured)
                        heard(
                            Record(
                                time, clock, measured, Method.RTT, "rtt", addr, result.rssi,
                                distFt = result.distanceMm / 1000.0 * FT_PER_M,
                                stdFt = result.distanceStdDevMm / 1000.0 * FT_PER_M,
                                extras = "measurements=${result.numSuccessfulMeasurements}/${result.numAttemptedMeasurements}",
                            )
                        )
                    }
                }
            })
        } catch (failure: RuntimeException) {
            ranging = false
        }
    }
}
