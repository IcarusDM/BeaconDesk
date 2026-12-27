package local.beacondesk.beacon;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Locale;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * The wire format. One datagram = "BDB1" | nonce(16) | ciphertext | tag(32).
 * See docs/BEACON.md before changing anything here: a PC collector must match it.
 * Not thread safe. Only the sender thread uses an instance.
 */
final class Packet {
    static final int TIER_RSSI = 3;

    // Log-distance constants. The PC recomputes from rssi, so these are only a first guess.
    static final double BLE_RSSI_AT_1M = -59.0;
    static final double BLE_EXPONENT = 2.5;
    static final double WIFI_RSSI_AT_1M = -40.0;
    static final double WIFI_EXPONENT = 3.0;
    static final double SHADOW_DB = 8.0;
    static final double MIN_STD_FT = 3.0;
    static final double FEET_PER_METRE = 3.28084;

    private final SecureRandom random = new SecureRandom();
    private final Mac encrypt;
    private final Mac authenticate;

    Packet(byte[] key) throws GeneralSecurityException {
        encrypt = hmac(derive(key, "beacon-enc"));
        authenticate = hmac(derive(key, "beacon-mac"));
    }

    private static Mac hmac(byte[] key) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac;
    }

    private static byte[] derive(byte[] key, String label) throws GeneralSecurityException {
        return hmac(key).doFinal(label.getBytes(StandardCharsets.US_ASCII));
    }

    byte[] seal(String json) {
        byte[] plain = json.getBytes(StandardCharsets.UTF_8);
        byte[] magic = "BDB1".getBytes(StandardCharsets.US_ASCII);
        byte[] nonce = new byte[16];
        random.nextBytes(nonce);
        byte[] body = new byte[plain.length];
        int offset = 0;
        for (int block = 0; offset < plain.length; block++) {
            encrypt.update(nonce);
            encrypt.update(ByteBuffer.allocate(4).putInt(block).array());
            byte[] stream = encrypt.doFinal();
            for (int i = 0; i < stream.length && offset < plain.length; i++, offset++) {
                body[offset] = (byte) (plain[offset] ^ stream[i]);
            }
        }
        authenticate.update(magic);
        authenticate.update(nonce);
        authenticate.update(body);
        byte[] tag = authenticate.doFinal();
        return ByteBuffer.allocate(magic.length + nonce.length + body.length + tag.length)
                .put(magic).put(nonce).put(body).put(tag).array();
    }

    static double distanceFeet(String radio, int rssi) {
        boolean ble = "ble".equals(radio);
        double reference = ble ? BLE_RSSI_AT_1M : WIFI_RSSI_AT_1M;
        double exponent = ble ? BLE_EXPONENT : WIFI_EXPONENT;
        double feet = FEET_PER_METRE * Math.pow(10.0, (reference - rssi) / (10.0 * exponent));
        return Math.max(0.3, Math.min(1000.0, feet));
    }

    /** One SHADOW_DB of signal error carried through the log-distance formula. */
    static double deviationFeet(String radio, int rssi) {
        double exponent = "ble".equals(radio) ? BLE_EXPONENT : WIFI_EXPONENT;
        double feet = distanceFeet(radio, rssi) * Math.log(10.0) * SHADOW_DB / (10.0 * exponent);
        return Math.max(MIN_STD_FT, feet);
    }

    /** radio is "ble" or "wifi", addr a checked MAC string, frequency null for BLE. */
    static String json(String nodeId, long timeMs, String radio, String addr, int rssi, Integer frequency) {
        StringBuilder out = new StringBuilder(200);
        out.append("{\"node_id\":\"").append(nodeId)
           .append("\",\"t_ms\":").append(timeMs)
           .append(",\"tier\":").append(TIER_RSSI)
           .append(",\"radio\":\"").append(radio)
           .append("\",\"addr\":\"").append(addr)
           .append("\",\"rssi\":").append(rssi)
           .append(",\"dist_ft\":").append(String.format(Locale.US, "%.2f", distanceFeet(radio, rssi)))
           .append(",\"std_ft\":").append(String.format(Locale.US, "%.2f", deviationFeet(radio, rssi)))
           .append(",\"ch\":").append(frequency == null ? "null" : frequency.toString())
           .append('}');
        return out.toString();
    }
}
