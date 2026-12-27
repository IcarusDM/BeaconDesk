package local.beacondesk.beacon;

import android.net.Network;
import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.security.GeneralSecurityException;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * Sends queued readings over UDP from one thread. The queue is bounded and drops the oldest.
 * Sends only while bound to a Wi-Fi network (loopback excepted), so mobile data is not used.
 */
final class Sender implements Runnable {
    static final int QUEUE_LIMIT = 256;

    static volatile long sent;
    static volatile long dropped;
    static volatile String state = "Not sending";

    private final ArrayBlockingQueue<String> queue = new ArrayBlockingQueue<String>(QUEUE_LIMIT);
    private final Packet packet;
    private final InetAddress address;
    private final int port;
    private final Thread thread;
    private volatile boolean stopped;
    private final Set<Network> networks = new LinkedHashSet<Network>(); // guarded by this
    private DatagramSocket socket;
    private Network socketNetwork;

    Sender(byte[] key, InetAddress address, int port) throws GeneralSecurityException {
        this.packet = new Packet(key);
        this.address = address;
        this.port = port;
        thread = new Thread(this, "beacon-sender");
    }

    void start() {
        state = "Waiting for readings";
        thread.start();
    }

    void stop() {
        stopped = true;
        thread.interrupt();
        state = "Not sending";
    }

    synchronized void network(Network value) {
        networks.add(value);
    }

    synchronized void lost(Network value) {
        networks.remove(value);
    }

    /** The newest Wi-Fi network still available, or null. */
    private synchronized Network wifi() {
        Network newest = null;
        for (Network value : networks) newest = value;
        return newest;
    }

    void add(String json) {
        while (!queue.offer(json)) {
            if (queue.poll() != null) dropped++;
        }
    }

    @Override public void run() {
        while (!stopped) {
            try {
                String json = queue.poll(1, TimeUnit.SECONDS);
                if (json == null) continue;
                Network network = address.isLoopbackAddress() ? null : wifi();
                if (network == null && !address.isLoopbackAddress()) {
                    dropped++;
                    state = "No Wi-Fi network: not sending";
                    close();
                    continue;
                }
                try {
                    if (socket == null || (network != null && !network.equals(socketNetwork))) {
                        close();
                        socket = new DatagramSocket();
                        if (network != null) network.bindSocket(socket);
                        socketNetwork = network;
                    }
                    byte[] data = packet.seal(json);
                    socket.send(new DatagramPacket(data, data.length, address, port));
                    sent++;
                    state = "Sending (UDP, the PC does not confirm)";
                } catch (IOException | RuntimeException failure) {
                    // The message could name the address, so it is neither shown nor logged.
                    dropped++;
                    state = "Send failed: check the network";
                    close();
                    Thread.sleep(2000);
                }
            } catch (InterruptedException end) {
                break;
            }
        }
        close();
    }

    private void close() {
        if (socket != null) {
            socket.close();
            socket = null;
        }
        socketNetwork = null;
    }
}
