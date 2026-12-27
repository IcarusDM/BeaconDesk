package local.beacondesk.beacon;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.provider.Settings;

/** Resumes after a restart, only if the user set the app up, pressed Start and has not pressed Stop. */
public final class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) return;
        if (!Setup.ready(context)) return;
        if (Setup.hasNeeded(context) && Setup.hasBackgroundLocation(context)) {
            try {
                context.startForegroundService(new Intent(context, BeaconService.class));
            } catch (RuntimeException refused) {
                BeaconService.alert(context, "Tap to resume the beacon");
            }
        } else {
            BeaconService.alert(context, "Tap to resume the beacon (background location is off)");
        }
        // Android allows this from the background only with the overlay permission the user granted.
        // Without it the notifications above open the app instead.
        if (Setup.saved(context).getBoolean("openAtStart", false) && Settings.canDrawOverlays(context)) {
            try {
                context.startActivity(new Intent(context, MainActivity.class)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            } catch (RuntimeException refused) {
                BeaconService.alert(context, "Tap to open the beacon screen");
            }
        }
    }
}
