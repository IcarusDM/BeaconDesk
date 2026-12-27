package local.beacondesk.ranger

import java.io.IOException
import java.io.InputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * A send-only WebSocket client on its own thread: sealed packets as masked binary messages.
 * The queue is bounded and drops the oldest. Nothing is logged.
 */
class Link(key: ByteArray, private val address: InetAddress, private val port: Int) : Thread("ranger-link") {
    @Volatile var sent = 0L
        private set
    @Volatile var status = "Waiting for readings"
        private set
    @Volatile private var stopped = false
    private val packet = Packet(key)
    private val queue = ArrayBlockingQueue<String>(1024)
    private val random = SecureRandom()
    private var socket: Socket? = null
    private var sentAt = 0L

    /** A whole corner fits: see MainActivity.CORNER_PACKETS. */
    fun add(json: String) {
        while (!queue.offer(json)) queue.poll()
    }

    fun close() {
        stopped = true
        interrupt()
    }

    override fun run() {
        while (!stopped) {
            try {
                val json = queue.poll(1, TimeUnit.SECONDS) ?: continue
                try {
                    var open = socket
                    // The collector only ever sends a close frame, so any input means reconnect.
                    // It also hangs up without one after 120 s idle, so an old socket is not reused.
                    if (open != null && (open.getInputStream().available() > 0 ||
                            System.nanoTime() - sentAt > IDLE_MS * 1_000_000)
                    ) {
                        drop()
                        open = null
                    }
                    val stream = (open ?: connect()).getOutputStream()
                    stream.write(frame(packet.seal(json)))
                    stream.flush()
                    sent++
                    sentAt = System.nanoTime()
                    status = "Sending (the PC does not confirm)"
                } catch (failure: IOException) {
                    status = "Send failed: is the collector reachable?"
                    drop()
                    sleep(2000)
                }
            } catch (end: InterruptedException) {
                break
            }
        }
        drop()
    }

    private companion object {
        const val IDLE_MS = 60_000L
    }

    private fun connect(): Socket {
        val opened = Socket()
        socket = opened
        opened.connect(InetSocketAddress(address, port), 3000)
        opened.soTimeout = 3000
        val key = Base64.getEncoder().encodeToString(ByteArray(16).also { random.nextBytes(it) })
        // No Origin header: the collector refuses any request that has one.
        val request = "GET / HTTP/1.1\r\nHost: ${address.hostAddress}:$port\r\nUpgrade: websocket\r\n" +
            "Connection: Upgrade\r\nSec-WebSocket-Key: $key\r\nSec-WebSocket-Version: 13\r\n\r\n"
        opened.getOutputStream().write(request.toByteArray(Charsets.US_ASCII))
        val reply = header(opened.getInputStream())
        val accept = Base64.getEncoder().encodeToString(
            MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray()))
        if (!reply.startsWith("HTTP/1.1 101") || accept !in reply) throw IOException("refused")
        return opened
    }

    private fun header(input: InputStream): String {
        val text = StringBuilder()
        while (!text.endsWith("\r\n\r\n")) {
            val byte = input.read()
            if (byte < 0 || text.length > 4096) throw IOException("bad reply")
            text.append(byte.toChar())
        }
        return text.toString()
    }

    /** One final binary frame, masked as a client must. Packets are far below 64 KiB. */
    private fun frame(payload: ByteArray): ByteArray {
        val mask = ByteArray(4).also { random.nextBytes(it) }
        val size = payload.size
        val head = if (size < 126) {
            byteArrayOf(0x82.toByte(), (0x80 or size).toByte())
        } else {
            byteArrayOf(0x82.toByte(), (0x80 or 126).toByte(), (size shr 8).toByte(), size.toByte())
        }
        return head + mask + ByteArray(size) { (payload[it].toInt() xor mask[it % 4].toInt()).toByte() }
    }

    private fun drop() {
        try {
            socket?.close()
        } catch (ignored: IOException) {
        }
        socket = null
    }
}
