package local.beacondesk.beacon;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import java.net.InetAddress;
import java.net.UnknownHostException;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Saved settings, input checks and permission lists. Nothing here is ever logged. */
final class Setup {
    static final int DEFAULT_PORT = 18871;
    private static final Pattern IPV4 = Pattern.compile(
            "(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})");

    static SharedPreferences saved(Context context) {
        return context.getSharedPreferences("beacon", Context.MODE_PRIVATE);
    }

    /**
     * A literal private, link-local or loopback IPv4 address, else null. Never resolves a name,
     * so data cannot be pointed at a public host.
     */
    static InetAddress privateAddress(String text) {
        if (text == null) return null;
        Matcher match = IPV4.matcher(text.trim());
        if (!match.matches()) return null;
        int[] part = new int[4];
        byte[] raw = new byte[4];
        for (int i = 0; i < 4; i++) {
            part[i] = Integer.parseInt(match.group(i + 1));
            if (part[i] > 255) return null;
            raw[i] = (byte) part[i];
        }
        boolean allowed = part[0] == 10
                || part[0] == 127
                || (part[0] == 172 && part[1] >= 16 && part[1] <= 31)
                || (part[0] == 192 && part[1] == 168)
                || (part[0] == 169 && part[1] == 254);
        if (!allowed) return null;
        try {
            return InetAddress.getByAddress(raw);
        } catch (UnknownHostException impossible) {
            return null;
        }
    }

    /** At least 32 hex characters, whole bytes, spaces ignored. Null when not valid. */
    static byte[] key(String text) {
        if (text == null) return null;
        String hex = text.replaceAll("\\s", "");
        if (hex.length() < 32 || hex.length() % 2 != 0 || !hex.matches("[0-9a-fA-F]+")) return null;
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++) {
            out[i] = (byte) Integer.parseInt(hex.substring(2 * i, 2 * i + 2), 16);
        }
        return out;
    }

    static boolean validPort(int port) {
        return port >= 1 && port <= 65535;
    }

    static boolean configured(Context context) {
        SharedPreferences saved = saved(context);
        return privateAddress(saved.getString("address", "")) != null
                && validPort(saved.getInt("port", DEFAULT_PORT))
                && key(saved.getString("key", "")) != null;
    }

    /** The not-set-up guard: true only after valid settings and Start, until Stop. */
    static boolean ready(Context context) {
        return saved(context).getBoolean("enabled", false) && configured(context);
    }

    static synchronized String nodeId(Context context) {
        String id = saved(context).getString("nodeId", "");
        if (!id.matches("bd-[0-9a-f]{8}")) {
            id = String.format(Locale.US, "bd-%08x", new SecureRandom().nextInt());
            saved(context).edit().putString("nodeId", id).commit();
        }
        return id;
    }

    static boolean granted(Context context, String permission) {
        return context.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    /** Permissions without which scanning cannot run. */
    static List<String> needed() {
        List<String> list = new ArrayList<String>();
        list.add(Manifest.permission.ACCESS_FINE_LOCATION);
        list.add(Manifest.permission.ACCESS_COARSE_LOCATION);
        if (Build.VERSION.SDK_INT >= 31) {
            list.add(Manifest.permission.BLUETOOTH_SCAN);
            list.add(Manifest.permission.BLUETOOTH_ADVERTISE);
            list.add(Manifest.permission.BLUETOOTH_CONNECT);
        }
        return list;
    }

    static boolean hasNeeded(Context context) {
        for (String permission : needed()) {
            if (!granted(context, permission)) return false;
        }
        return true;
    }

    static boolean hasBackgroundLocation(Context context) {
        return Build.VERSION.SDK_INT < 29
                || granted(context, Manifest.permission.ACCESS_BACKGROUND_LOCATION);
    }
}
