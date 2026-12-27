package local.beacondesk.ranger

import android.Manifest
import android.content.Context
import android.content.pm.ActivityInfo
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.VibratorManager
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import java.security.SecureRandom
import java.util.Locale
import kotlin.math.sqrt

private val CORNERS = listOf("bottom-left", "bottom-right", "top-right", "top-left")

/** Most packets sent for one corner, and per address; under the collector's burst of 1000. */
private const val CORNER_PACKETS = 500
private const val PER_ADDRESS = 10
/** A listed device counts as heard for this long. */
private const val HEARD_MS = 30_000L

/** Calibration, sending and the screen. All state is touched on the main thread and kept in memory. */
class MainActivity : ComponentActivity(), SensorEventListener {
    private lateinit var radios: Radios
    private lateinit var nodeId: String
    private val main = Handler(Looper.getMainLooper())

    private val records = List(4) { mutableListOf<Record>() }
    private val latest = LinkedHashMap<String, Record>()
    private val lastSent = HashMap<String, Long>()
    private val done = BooleanArray(4)
    private var corner = 0
    private var gate: StillGate? = null
    private var captureFrom = 0L
    private var accel = 0.0
    private var rate = 0.0
    private var accelAt = 0.0
    private var rateAt = 0.0
    private var sampleAt = 0.0
    private var link: Link? = null
    // The devices the PC picked (see targetKey). Only these are recorded and sent.
    private var targets by mutableStateOf(emptySet<String>()) // fixed while calibrating
    private var offered = emptySet<String>() // the PC's latest

    private var version by mutableIntStateOf(0) // bumped to redraw
    private var message by mutableStateOf("")
    private var rangingState by mutableStateOf("RangingManager not asked yet")
    private var diagonal by mutableStateOf("")
    private var aspect by mutableStateOf("16:9")
    private var customWide by mutableStateOf("")
    private var customHigh by mutableStateOf("")
    private var host by mutableStateOf("127.0.0.1")
    private var port by mutableStateOf("18872")
    private var keyText by mutableStateOf("") // never saved or logged
    private val truth = mutableStateMapOf<String, String>() // address to typed feet

    private val redraw = object : Runnable {
        override fun run() {
            version++
            main.postDelayed(this, 500)
        }
    }

    private val permissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        queryRanging()
        radios.stop()
        radios.start()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE) // addresses are on screen
        val preferences = getSharedPreferences("ranger", Context.MODE_PRIVATE)
        nodeId = preferences.getString("node_id", null)
            ?: String.format(Locale.US, "bd-%08x", SecureRandom().nextInt()).also {
                preferences.edit().putString("node_id", it).apply()
            }
        radios = Radios(applicationContext, ::heard)
        setContent { MaterialTheme(colorScheme = darkColorScheme()) { Surface(Modifier.fillMaxSize()) { Screen() } } }
        permissions.launch(
            arrayOf(
                Manifest.permission.RANGING,
                Manifest.permission.BLUETOOTH_SCAN,
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION,
                Manifest.permission.NEARBY_WIFI_DEVICES,
                "android.permission.ACCESS_LOCAL_NETWORK", // unverified: new for targetSdk 37
            )
        )
    }

    private fun queryRanging() {
        PlatformRanging(applicationContext).query { methods, text ->
            radios.phoneMethods = methods
            rangingState = text
        }
    }

    override fun onStart() {
        super.onStart()
        radios.start()
        val sensors = getSystemService(SensorManager::class.java)
        for (type in intArrayOf(Sensor.TYPE_LINEAR_ACCELERATION, Sensor.TYPE_GYROSCOPE)) {
            val sensor = sensors.getDefaultSensor(type)
            if (sensor == null) message = "A motion sensor is missing: corners cannot be captured"
            else sensors.registerListener(this, sensor, 10_000) // microseconds: 100 Hz
        }
        main.post(redraw)
    }

    /** Foreground only: everything stops when the screen leaves. */
    override fun onStop() {
        main.removeCallbacks(redraw)
        getSystemService(SensorManager::class.java).unregisterListener(this)
        radios.stop()
        if (gate != null) {
            gate = null
            records[corner].clear()
            message = "Capture stopped: rescan corner ${corner + 1}"
        }
        disconnect()
        super.onStop()
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) {}

    override fun onSensorChanged(event: SensorEvent) {
        val t = event.timestamp / 1e9
        val (x, y, z) = event.values
        val size = sqrt((x * x + y * y + z * z).toDouble())
        if (event.sensor.type == Sensor.TYPE_LINEAR_ACCELERATION) {
            accel = size
            accelAt = t
        } else {
            rate = size
            rateAt = t
        }
        val current = gate ?: return
        sampleAt = maxOf(sampleAt, t)
        // A silent sensor must show as a gap, so nothing is fed until both are fresh.
        if (sampleAt - minOf(accelAt, rateAt) > StillGate.MAX_SAMPLE_GAP) return
        val before = current.state
        when (current.sample(sampleAt, accel, rate)) {
            StillGate.State.CAPTURING -> if (before == StillGate.State.SETTLING) captureFrom = SystemClock.elapsedRealtime()
            StillGate.State.PASSED -> passed()
            StillGate.State.ABORTED ->
                retry("Movement detected — hold still to rescan corner ${corner + 1}")
            StillGate.State.FAILED -> retry(
                "Too few packets (${current.packets} of ${StillGate.MIN_PACKETS} needed) from the PC's devices — " +
                    "hold still to rescan corner ${corner + 1}"
            )
            StillGate.State.SETTLING -> {}
        }
    }

    private fun startCorner(which: Int) {
        corner = which
        done[which] = false
        records[which].clear()
        gate = StillGate()
        message = "Hold still at corner ${which + 1} (${CORNERS[which]})"
    }

    /** Restarts the corner with no tap, once the phone is briefly still. */
    private fun retry(why: String) {
        records[corner].clear()
        gate = StillGate(stillSeconds = StillGate.RESCAN_STILL_SECONDS)
        message = why
        getSystemService(VibratorManager::class.java).defaultVibrator
            .vibrate(VibrationEffect.createOneShot(400, VibrationEffect.DEFAULT_AMPLITUDE))
    }

    private fun passed() {
        done[corner] = true
        gate = null
        message = "Corner ${corner + 1} captured"
        sendCorner(corner)
        val tone = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 80)
        tone.startTone(ToneGenerator.TONE_PROP_ACK, 200)
        main.postDelayed({ tone.release() }, 400)
        if (corner < 3) corner++
    }

    /** Called only for a corner that just passed. The collector drops readings older than 60 s. */
    private fun sendCorner(which: Int) {
        val out = link
        val screen = screenSize()
        if (out == null || screen == null) {
            message = "Corner ${which + 1} captured but NOT sent: connect, then start calibration again"
            return
        }
        val at = AtCorner(which + 1, feet(screen.first), feet(screen.second))
        // Strongest addresses first, a few readings of each, spread over the capture.
        val groups = records[which].filter { it.radio != "rtt" }.groupBy { it.radio + it.addr }.values
            .sortedByDescending { group -> group.maxOf { it.rssi } }.take(128)
        if (groups.isEmpty()) return
        val each = (CORNER_PACKETS / groups.size).coerceIn(1, PER_ADDRESS)
        for (group in groups) {
            val count = minOf(each, group.size)
            for (i in 0 until count) wire(group[i * group.size / count], at)?.let(out::add)
        }
    }

    private fun feet(value: Double) = String.format(Locale.US, "%.3f", value)

    private fun heard(record: Record) {
        latest[record.radio + record.addr] = record
        if (latest.size > 512) latest.remove(latest.keys.first())
        val current = gate
        if (current != null && current.state == StillGate.State.CAPTURING &&
            record.measuredMs >= captureFrom && listed(record) && records[corner].size < 5000
        ) {
            records[corner].add(record)
            if (record.radio != "rtt") current.packet()
        }
        send(record)
    }

    /** Live mode, once all four corners have passed. */
    private fun send(record: Record) {
        val out = link ?: return
        if (!done.all { it }) return
        if (!listed(record)) return
        val json = wire(record) ?: return
        val key = record.radio + record.addr
        if (record.measuredMs - (lastSent[key] ?: -1000L) < 200) return // 5 a second per address
        if (lastSent.size > 1024) lastSent.clear()
        lastSent[key] = record.measuredMs
        out.add(json)
    }

    private fun listed(record: Record) = targetKey(record.radio, record.addr) in targets

    private fun heardTargets(): Int {
        val now = SystemClock.elapsedRealtime()
        return latest.values.filter { listed(it) && now - it.measuredMs < HEARD_MS }
            .map { targetKey(it.radio, it.addr) }.distinct().size
    }

    /** A new list from the PC. One that arrives during a calibration waits for the next. */
    private fun offer(list: Set<String>) {
        if (list.isEmpty()) return
        offered = list
        if (gate == null && done.none { it }) targets = list
    }

    /** Passive readings only: the collector accepts wire tier 3 (an RSSI estimate) and no other. */
    private fun wire(record: Record, at: AtCorner? = null): String? {
        if (record.radio == "rtt" || record.rssi !in -127..-1) return null
        if (!record.addr.matches(Regex("bd-[0-9a-f]{8}|[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}"))) return null
        if (record.ch != null && record.ch !in 2000..7200) return null
        val (dist, std) = estimateFeet(record.radio, record.rssi, calibrated(record.radio, record.addr))
        return packetJson(nodeId, record.epochMs, record.radio, record.addr, record.rssi, dist, std, record.ch, at)
    }

    /** TxPower_cal from the typed distance and the median RSSI heard at corner 1, else null. */
    private fun calibrated(radio: String, addr: String): Double? {
        val feet = truth[radio + addr]?.toDoubleOrNull()?.takeIf { it > 0 && it.isFinite() } ?: return null
        val values = records[0].filter { it.radio == radio && it.addr == addr }.map { it.rssi }.sorted()
        if (values.isEmpty()) return null
        val median = (values[(values.size - 1) / 2] + values[values.size / 2]) / 2.0
        return txPowerCal(median, feet)
    }

    private fun connect() {
        val address = privateAddress(host)
        val number = port.toIntOrNull()?.takeIf { it in 1..65535 }
        val key = parseKey(keyText)
        if (address == null || number == null || key == null) {
            message = "Need a private IPv4 address, a port and a key of at least 32 hex characters (an even number)"
            return
        }
        lastSent.clear()
        lateinit var made: Link
        made = Link(key, address, number, { helloJson(nodeId, radios.epoch(SystemClock.elapsedRealtime()).first) }) { list ->
            main.post { if (link === made) offer(list) }
        }
        link = made
        made.start()
        message = "Each corner is sent as it passes, then live readings"
    }

    private fun disconnect() {
        link?.close()
        link = null
    }

    private fun screenSize(): Pair<Double, Double>? {
        val inches = diagonal.toDoubleOrNull()?.takeIf { it > 0 && it <= 1000 } ?: return null
        val (wide, high) = when (aspect) {
            "16:9" -> 16.0 to 9.0
            "21:9" -> 21.0 to 9.0
            else -> (customWide.toDoubleOrNull() ?: return null) to (customHigh.toDoubleOrNull() ?: return null)
        }
        if (!(wide > 0 && high > 0)) return null
        // The collector takes sides from 0.1 to 100 ft.
        return screenFeet(inches, wide, high).takeIf { it.first in 0.1..100.0 && it.second in 0.1..100.0 }
    }

    @Composable
    private fun Screen() {
        version // read so that the plain fields above are redrawn
        Column(Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(16.dp)) {
            Text("For calibration, turn off Wi-Fi scan throttling in Developer Options.")
            Text(rangingState)
            Text("BLE: ${radios.bleState}")
            Text("Wi-Fi: ${radios.wifiState}")
            Text("Time: ${latest.values.lastOrNull()?.clock ?: "-"} clock. Id: $nodeId")

            // A changed size would make the PC drop corners already sent.
            val unlocked = gate == null && done.none { it }
            OutlinedTextField(diagonal, { diagonal = it }, label = { Text("TV diagonal, inches") }, enabled = unlocked)
            Row {
                for (choice in listOf("16:9", "21:9", "custom")) {
                    Button({ aspect = choice }, enabled = unlocked && aspect != choice) { Text(choice) }
                }
            }
            if (aspect == "custom") {
                OutlinedTextField(customWide, { customWide = it }, label = { Text("Aspect width") }, enabled = unlocked)
                OutlinedTextField(customHigh, { customHigh = it }, label = { Text("Aspect height") }, enabled = unlocked)
            }
            val screen = screenSize()
            if (screen != null) {
                Text(String.format(Locale.US, "Screen %.3f ft wide, %.3f ft high", screen.first, screen.second))
                Text("Origin bottom-left: x right, y up, z into the room.")
            }

            OutlinedTextField(host, { host = it }, label = { Text("Collector address (private)") }, enabled = link == null)
            OutlinedTextField(port, { port = it }, label = { Text("Port") }, enabled = link == null)
            OutlinedTextField(keyText, { keyText = it }, label = { Text("Shared key (hex)") },
                visualTransformation = PasswordVisualTransformation(), enabled = link == null,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false))
            Button({ if (link == null) connect() else { disconnect(); message = "Disconnected" } }) {
                Text(if (link == null) "Connect to collector" else "Disconnect")
            }
            link?.let { Text("${it.status}. Sent ${it.sent}") }

            Text(message, style = MaterialTheme.typography.titleMedium)
            for (i in 0..3) {
                val badge = if (done[i]) "DONE" else "-"
                Text("Corner ${i + 1} ${CORNERS[i]}: $badge (${records[i].size} readings)",
                    color = if (done[i]) Color.Green else Color.Unspecified)
            }
            val next = done.indexOfFirst { !it }
            val shown = if (gate != null || next < 0) corner else next
            // The TV is on the floor, so the bottom corners are scanned with the phone upside down.
            val flipped = (next >= 0 || gate != null) && shown < 2 && screen != null && targets.isNotEmpty()
            SideEffect {
                val wanted = if (flipped) ActivityInfo.SCREEN_ORIENTATION_REVERSE_PORTRAIT
                else ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                if (requestedOrientation != wanted) requestedOrientation = wanted
            }
            if (targets.isNotEmpty()) Text("Hearing ${heardTargets()} of the PC's ${targets.size} devices")
            if (next >= 0 || gate != null) {
                Diagram(shown, screen?.let { (it.first / it.second).toFloat() } ?: (16f / 9f))
                Text(
                    if (shown < 2) "Phone upside down, its top edge resting on the floor at the ${CORNERS[shown]} corner, " +
                        "screen facing you, 1.5 in forward of the bezel."
                    else "Phone upright, screen facing you, top edge at the ${CORNERS[shown]} corner, 1.5 in forward of the bezel."
                )
                gate?.let { Text("${it.state.name.lowercase()}: ${it.packets} packets") }
                if (targets.isEmpty()) {
                    Text(
                        if (link == null) "A corner cannot start yet: connect to the collector for the PC's list of devices."
                        else "A corner cannot start yet: waiting for the PC's list of devices."
                    )
                }
                Button({ startCorner(shown) }, enabled = gate == null && screen != null && targets.isNotEmpty()) {
                    Text("Scan corner ${shown + 1}")
                }
            }
            if (done.any { it }) {
                Button({
                    gate = null
                    done.fill(false)
                    records.forEach { it.clear() }
                    truth.clear()
                    targets = offered
                    corner = 0
                    message = ""
                }) { Text("Start calibration again") }
            }

            if (done[0]) {
                Text("Optional: true distance in feet from the bottom-left corner")
                val strongest = records[0].filter { it.radio != "rtt" }.distinctBy { it.radio + it.addr }
                    .sortedByDescending { it.rssi }.take(20)
                for (device in strongest) {
                    val key = device.radio + device.addr
                    OutlinedTextField(truth[key] ?: "", { truth[key] = it }, label = { Text("${device.radio} ${device.addr}") })
                    calibrated(device.radio, device.addr)?.let {
                        Text(String.format(Locale.US, "TxPower_cal %.1f dBm", it))
                    }
                }
            }

            Text("Heard now")
            val wanted = latest.values.filter { targets.isEmpty() || listed(it) }
            for (r in wanted.sortedByDescending { it.measuredMs }.take(20)) {
                val distance = r.distFt?.let { String.format(Locale.US, " %.1f ft (std %.1f)", it, r.stdFt ?: 0.0) } ?: ""
                Text("${r.method} ${r.radio} ${r.addr} ${r.rssi} dBm ${r.ch ?: ""}$distance")
            }
        }
    }

    /** The TV outline, the wanted corner, and the phone with its top edge on it. */
    @Composable
    private fun Diagram(which: Int, ratio: Float) {
        Canvas(Modifier.fillMaxWidth().height(220.dp)) {
            val wide = minOf(size.width * 0.8f, size.height * 0.55f * ratio)
            val high = wide / ratio
            val left = (size.width - wide) / 2
            // Room above the bottom corners for the phone, however wide the screen is.
            val top = maxOf(size.height * 0.05f, size.height * 0.34f - high)
            drawRect(Color.White, Offset(left, top), Size(wide, high), style = Stroke(4f))
            val at = Offset(
                if (which == 1 || which == 2) left + wide else left,
                if (which < 2) top + high else top,
            )
            val phone = Size(size.height * 0.16f, size.height * 0.33f)
            val end = if (which < 2) at.y - phone.height else at.y // above a bottom corner, below a top one
            drawRect(Color.Cyan, Offset(at.x - phone.width / 2, end), phone, style = Stroke(5f))
            drawRect(Color.Cyan.copy(alpha = 0.3f), Offset(at.x - phone.width * 0.4f, end + phone.height * 0.08f),
                Size(phone.width * 0.8f, phone.height * 0.84f))
            drawCircle(Color.Yellow, 14f, at)
        }
    }
}
