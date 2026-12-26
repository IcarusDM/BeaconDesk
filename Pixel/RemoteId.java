package local.beacondesk.receiver;

import java.nio.ByteBuffer;
import java.util.HashMap;
import java.util.Map;

/** Checks OpenDroneID framing only. Only checks frame boundaries and types. */
final class RemoteId {
    static boolean beacon(ByteBuffer ie) {
        if (ie == null) return false;
        ByteBuffer data = ie.duplicate();
        if (data.remaining() < 33 || (data.get() & 255) != 0xfa ||
            data.get() != 0x0b || (data.get() & 255) != 0xbc || data.get() != 0x0d) {
            return false;
        }
        return service(data);
    }

    static boolean service(ByteBuffer data) {
        if (data.remaining() < 29) return false;
        data.get(); // Message counter
        int header = data.get() & 255;
        int version = header & 15;
        if ((header >> 4) != 15 || version > 2 || data.get() != 25) return false;
        int count = data.get() & 255;
        if (count < 1 || count > 9 || data.remaining() != 25 * count) return false;
        for (int n = 0; n < count; n++) {
            int type = data.get() & 255;
            if ((type >> 4) > 5 || (type & 15) != version) return false;
            data.position(data.position()+24);
        }
        return true;
    }

    // Repeated packets from the same transmitter form a single encounter.
    private final Map<String,Long> observed = new HashMap<>();

    boolean shouldAlert(String source, long now) {
        observed.entrySet().removeIf(entry -> now-entry.getValue() >= 120000);
        return observed.put(source,now)==null;
    }
}
