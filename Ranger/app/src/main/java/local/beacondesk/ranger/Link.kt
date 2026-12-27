package local.beacondesk.ranger

import java.io.DataInputStream
import java.io.IOException
import java.io.InputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.ConcurrentLinkedDeque
import java.util.concurrent.TimeUnit

/**
 * A WebSocket client on its own thread: sealed packets as masked binary messages. It greets the
 * PC with a sealed hello and, on a second thread, takes the PC's list of devices in reply.
 * The queue is bounded and drops the oldest. Nothing is logged.
 */
class Link(
    private val key: ByteArray,
    private val address: InetAddress,
    private val port: Int,
    private val hello: () -> String,
    private val listed: (Set<String>) -> Unit, // called on the reading thread
) : Thread("ranger-link") {
    @Volatile var sent = 0L
        private set
    @Volatile var status = "Connecting"
        private set
    @Volatile private var stopped = false
    private val packet = Packet(key)
    private val queue = ArrayBlockingQueue<String>(1024)
    private val random = SecureRandom()
    @Volatile private var socket: Socket? = null

    /** One connection: the hellos sent on it, and whether the PC has given a list yet. */
    private class Connection(val socket: Socket) {
        val asked = ConcurrentLinkedDeque<String>()
        var askedAt: Long? = null // sending thread only
        @Volatile var answered = false
    }

    /** A whole corner fits: see MainActivity.CORNER_PACKETS. */
    fun add(json: String) {
        while (!queue.offer(json)) queue.poll()
    }

    fun close() {
        stopped = true
        interrupt()
        drop() // also ends the reading thread
    }

    override fun run() {
        var current: Connection? = null
        while (!stopped) {
            try {
                try {
                    if (current?.socket?.isClosed == true) {
                        current = null
                        status = "The connection closed: trying again"
                        sleep(2000)
                    }
                    val open = current ?: connect().also { current = it }
                    greet(open)
                    val json = queue.poll(200, TimeUnit.MILLISECONDS) ?: continue
                    write(open, packet.seal(json))
                    sent++
                    status = "Sending (the PC does not confirm)"
                } catch (failure: IOException) {
                    status = "Send failed: is the collector reachable?"
                    drop()
                    current = null
                    sleep(2000)
                }
            } catch (end: InterruptedException) {
                break
            }
        }
        drop()
    }

    private companion object {
        /** Until the PC gives a list; then often enough that it does not hang up as idle. */
        const val ASK_MS = 2_000L
        const val KEEP_MS = 20_000L
    }

    private fun greet(open: Connection) {
        val now = System.nanoTime()
        val wait = (if (open.answered) KEEP_MS else ASK_MS) * 1_000_000
        if (open.askedAt?.let { now - it < wait } == true) return
        val sealed = packet.seal(hello())
        open.asked.add(sealed.copyOfRange(4, 20).joinToString("") { "%02x".format(it) })
        while (open.asked.size > 8) open.asked.poll()
        write(open, sealed)
        open.askedAt = now
    }

    private fun write(open: Connection, payload: ByteArray) {
        val stream = open.socket.getOutputStream()
        stream.write(frame(payload))
        stream.flush()
    }

    private fun connect(): Connection {
        val opened = Socket()
        socket = opened
        if (stopped) opened.close()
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
        opened.soTimeout = 0 // the reading thread waits for as long as the socket is open
        val connection = Connection(opened)
        Thread({ receive(connection) }, "ranger-link-read").start()
        return connection
    }

    /**
     * Reads the PC's messages until the connection ends. Only a final, unmasked, short binary
     * frame with a good seal is taken; a close frame or anything else closes the socket.
     */
    private fun receive(open: Connection) {
        val downlink = Downlink(key)
        try {
            val input = DataInputStream(open.socket.getInputStream())
            while (true) {
                if (input.readUnsignedByte() != 0x82) break
                var size = input.readUnsignedByte() // a masked frame reads as over 125
                if (size == 126) size = input.readUnsignedShort() else if (size > 125) break
                if (size > MAX_REPLY) break
                val message = ByteArray(size)
                input.readFully(message)
                val (answered, list) = downlink.open(message) ?: break
                if (answered !in open.asked) continue // an old reply played again
                if (list.isNotEmpty()) open.answered = true
                status = if (list.isEmpty()) "The PC has no devices yet: it is still scanning" else "Connected"
                listed(list)
            }
        } catch (ended: IOException) {
        } finally {
            try {
                open.socket.close()
            } catch (ignored: IOException) {
            }
        }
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
