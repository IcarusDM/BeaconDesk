package local.beacondesk.ranger

import java.net.InetAddress
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Locale
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow

// Plain logic, no Android classes.

const val FT_PER_M = 3.28084

/** Ranging method, best first. This is not the wire "tier". */
enum class Method { UWB, CHANNEL_SOUNDING, RTT, PASSIVE }

/** The best method that both this phone and the peer support. */
fun pickMethod(phone: Set<Method>, peer: Set<Method>): Method =
    Method.entries.firstOrNull { it in phone && it in peer } ?: Method.PASSIVE

/** (width, height) in feet from a diagonal in inches and an aspect such as 16 by 9. */
fun screenFeet(diagonalIn: Double, wide: Double, high: Double): Pair<Double, Double> {
    val unit = diagonalIn / hypot(wide, high) / 12.0
    return unit * wide to unit * high
}

/** Path loss exponent for calibrated devices; the same as PATH_LOSS_N in calibrate.py. */
const val CAL_N = 2.0

/** TxPower (dBm at 1 m) from an RSSI heard at a typed, known distance. */
fun txPowerCal(rssi: Double, distanceFt: Double, n: Double = CAL_N): Double =
    rssi + 10 * n * log10(distanceFt / FT_PER_M)

/** (dist_ft, std_ft): rough log-distance estimates, the Beacon app's constants unless calibrated. */
fun estimateFeet(radio: String, rssi: Int, calibrated: Double?): Pair<Double, Double> {
    val ble = radio == "ble"
    val reference = calibrated ?: if (ble) -59.0 else -40.0
    val n = if (calibrated != null) CAL_N else if (ble) 2.5 else 3.0
    val dist = (FT_PER_M * 10.0.pow((reference - rssi) / (10 * n))).coerceIn(0.3, 1000.0)
    val std = max(3.0, dist * ln(10.0) * 8.0 / (10 * n)).coerceAtMost(1000.0)
    return dist to std
}

/** One corner capture, with the rules of StillGate in calibrate.py. */
class StillGate(private val minPackets: Int = MIN_PACKETS, private val stillSeconds: Double = STILL_SECONDS) {
    enum class State { SETTLING, CAPTURING, PASSED, FAILED, ABORTED }

    var state = State.SETTLING
        private set
    var reason = ""
        private set
    var packets = 0
        private set
    private var glide = 0.0 // metres the bursts so far could carry the phone in a dwell
    private var last: Double? = null
    private var since: Double? = null
    private var start = 0.0

    fun packet() {
        if (state == State.CAPTURING) packets++
    }

    /** t in seconds, accel = |linear acceleration| (m/s^2), rate = |angular rate| (rad/s). */
    fun sample(t: Double, accel: Double, rate: Double): State {
        if (state != State.SETTLING && state != State.CAPTURING) return state
        val dt = last?.let { t - it } ?: 0.0
        last = t
        val still = accel < STILL_ACCEL && rate < STILL_RATE
        if (state == State.SETTLING) {
            val from = since
            if (!still) {
                since = null
            } else if (from == null || dt > MAX_SAMPLE_GAP) {
                since = t
            } else if (t - from >= stillSeconds - 1e-9) {
                state = State.CAPTURING
                start = t
            }
            return state
        }
        // Quiet after a burst may be rest or a steady glide, so every burst counts for the whole dwell.
        if (accel >= STILL_ACCEL) glide += accel * dt * DWELL_SECONDS
        if (dt > MAX_SAMPLE_GAP) return end(State.ABORTED, "motion samples stopped")
        if (accel > ABORT_ACCEL || rate > ABORT_RATE || glide > ABORT_METRES) {
            return end(State.ABORTED, "the phone moved")
        }
        if (t - start >= DWELL_SECONDS - 1e-9) {
            return if (packets < minPackets) end(State.FAILED, "too few packets") else end(State.PASSED, "")
        }
        return state
    }

    private fun end(to: State, why: String): State {
        state = to
        reason = why
        return to
    }

    companion object {
        const val STILL_SECONDS = 0.8
        /** A corner restarted after movement or too few packets. calibrate.py has no such shortcut. */
        const val RESCAN_STILL_SECONDS = 0.3
        const val DWELL_SECONDS = 6.0
        const val STILL_ACCEL = 0.25
        const val STILL_RATE = 0.12
        const val ABORT_ACCEL = 0.45
        const val ABORT_RATE = 0.25
        const val ABORT_METRES = 0.05
        const val MAX_SAMPLE_GAP = 0.25
        const val MIN_PACKETS = 10
    }
}

private fun hmac(key: ByteArray): Mac =
    Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(key, "HmacSHA256")) }

private fun derived(key: ByteArray, label: String): Mac = hmac(hmac(key).doFinal(label.toByteArray()))

private fun crypt(encrypt: Mac, nonce: ByteArray, data: ByteArray): ByteArray {
    val out = ByteArray(data.size)
    var stream = ByteArray(0)
    for (i in data.indices) {
        if (i % 32 == 0) {
            encrypt.update(nonce)
            stream = encrypt.doFinal(ByteBuffer.allocate(4).putInt(i / 32).array())
        }
        out[i] = (data[i].toInt() xor stream[i % 32].toInt()).toByte()
    }
    return out
}

/** Largest message taken from the PC, and most devices in its list. */
const val MAX_REPLY = 1024
const val MAX_TARGETS = 15

/** How a device on the PC's list is matched: radio and address, any case. RTT counts as Wi-Fi. */
fun targetKey(radio: String, addr: String): String =
    (if (radio == "rtt") "wifi" else radio) + " " + addr.lowercase(Locale.ROOT)

/** Asks the PC for its list, sealed like any packet. */
fun helloJson(nodeId: String, tMs: Long): String = """{"hello":1,"node_id":"$nodeId","t_ms":$tMs}"""

private val REPLY = Regex("""\{"re":"([0-9a-f]{32})","targets":\[(.*)\]\}""")
private val ENTRY = Regex("""\["(ble|wifi)","([0-9A-F]{2}(?::[0-9A-F]{2}){5}|bd-[0-9a-f]{8})"\]""")

/**
 * The PC's messages: "BDT1" | nonce(16) | ciphertext | tag(32), with their own keys so that a
 * packet of ours sent back is refused. Use from one thread.
 */
class Downlink(key: ByteArray) {
    private val encrypt = derived(key, "beacon-down-enc")
    private val authenticate = derived(key, "beacon-down-mac")

    /** (the nonce, in hex, of the hello it answers, the listed target keys), else null. */
    fun open(message: ByteArray): Pair<String, Set<String>>? {
        if (message.size !in 52..MAX_REPLY || !message.copyOf(4).contentEquals("BDT1".toByteArray())) return null
        val signed = message.copyOf(message.size - 32)
        val tag = message.copyOfRange(message.size - 32, message.size)
        if (!MessageDigest.isEqual(tag, authenticate.doFinal(signed))) return null
        val plain = crypt(encrypt, signed.copyOfRange(4, 20), signed.copyOfRange(20, signed.size))
        val (answered, list) = REPLY.matchEntire(plain.toString(Charsets.UTF_8))?.destructured ?: return null
        val entries = ENTRY.findAll(list).toList()
        if (entries.size > MAX_TARGETS || entries.joinToString(",") { it.value } != list) return null
        return answered to entries.map { targetKey(it.groupValues[1], it.groupValues[2]) }.toSet()
    }
}

/** "BDB1" | nonce(16) | ciphertext | tag(32), as docs/BEACON.md. Use from one thread. */
class Packet(key: ByteArray) {
    private val random = SecureRandom()
    private val encrypt = derived(key, "beacon-enc")
    private val authenticate = derived(key, "beacon-mac")

    fun seal(json: String): ByteArray {
        val plain = json.toByteArray(Charsets.UTF_8)
        val nonce = ByteArray(16).also { random.nextBytes(it) }
        val body = crypt(encrypt, nonce, plain)
        val signed = "BDB1".toByteArray() + nonce + body
        return signed + authenticate.doFinal(signed)
    }
}

/** The only wire tier the collector accepts: an RSSI estimate. */
const val WIRE_TIER = 3

/** Where a calibration reading was taken: corner 1 to 4 (BL, BR, TR, TL) and the screen size. */
data class AtCorner(val corner: Int, val wFt: String, val hFt: String)

/** radio is "ble" or "wifi", addr a MAC (or heard bd- id), ch the Wi-Fi MHz or null for BLE. */
fun packetJson(nodeId: String, tMs: Long, radio: String, addr: String, rssi: Int, distFt: Double, stdFt: Double, ch: Int?, at: AtCorner? = null): String {
    val dist = String.format(Locale.US, "%.2f", distFt)
    val std = String.format(Locale.US, "%.2f", stdFt)
    val corners = if (at == null) "" else ""","corner":${at.corner},"w_ft":${at.wFt},"h_ft":${at.hFt}"""
    return """{"node_id":"$nodeId","t_ms":$tMs,"tier":$WIRE_TIER,"radio":"$radio","addr":"$addr","rssi":$rssi,"dist_ft":$dist,"std_ft":$std,"ch":${ch ?: "null"}$corners}"""
}

/** A literal loopback, private or link-local IPv4 address, else null. No name is looked up. */
fun privateAddress(text: String): InetAddress? {
    val parts = text.trim().split(".")
    if (parts.size != 4 || parts.any { !it.matches(Regex("[0-9]{1,3}")) || it.toInt() > 255 }) return null
    val (a, b) = parts.map { it.toInt() }
    val allowed = a == 127 || a == 10 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || (a == 169 && b == 254)
    return if (allowed) InetAddress.getByAddress(ByteArray(4) { parts[it].toInt().toByte() }) else null
}

/** The typed hex key as collector.py accepts it, else null. */
fun parseKey(text: String): ByteArray? {
    val digits = text.filterNot { it.isWhitespace() }
    if (digits.length % 2 != 0 || !digits.matches(Regex("[0-9a-fA-F]{32,}"))) return null
    return ByteArray(digits.length / 2) { digits.substring(2 * it, 2 * it + 2).toInt(16).toByte() }
}
