package local.beacondesk.beacon;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;

/** The only screen. It reads nothing from the intent that opened it. */
public final class MainActivity extends Activity {
    private static final int FOREGROUND_REQUEST = 1;
    private static final int BACKGROUND_REQUEST = 2;

    private final Handler main = new Handler(Looper.getMainLooper());
    private EditText address;
    private EditText port;
    private EditText key;
    private CheckBox openAtStart;
    private TextView status;
    private boolean startPending;
    private String message = "";

    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            status.setText(describe());
            main.postDelayed(this, 1000);
        }
    };

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        SharedPreferences saved = Setup.saved(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(16 * getResources().getDisplayMetrics().density);
        page.setPadding(pad, pad, pad, pad);

        label(page, "BeaconDesk Beacon · node " + Setup.nodeId(this), 20);
        status = label(page, "", 16);
        label(page, "PC address (private IPv4, for example 192.168.x.x)", 14);
        address = field(page, saved.getString("address", ""), InputType.TYPE_CLASS_TEXT
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        label(page, "Port", 14);
        port = field(page, Integer.toString(saved.getInt("port", Setup.DEFAULT_PORT)),
                InputType.TYPE_CLASS_NUMBER);
        label(page, "Key (at least 32 hex characters)", 14);
        key = field(page, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        key.setSaveEnabled(false);
        key.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        if (Setup.key(saved.getString("key", "")) != null) key.setHint("Saved. Leave empty to keep it.");

        button(page, "Start", new View.OnClickListener() {
            @Override public void onClick(View view) {
                startPressed();
            }
        });
        button(page, "Stop", new View.OnClickListener() {
            @Override public void onClick(View view) {
                stopPressed();
            }
        });

        final CheckBox keepOn = check(page, "Keep the screen on while this screen shows (full BLE scan)",
                saved.getBoolean("keepScreenOn", true));
        keepOn.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override public void onCheckedChanged(CompoundButton box, boolean checked) {
                Setup.saved(MainActivity.this).edit().putBoolean("keepScreenOn", checked).apply();
                keepScreen(checked);
            }
        });
        keepScreen(keepOn.isChecked());

        openAtStart = check(page, "Open this screen when the device starts",
                saved.getBoolean("openAtStart", false));
        openAtStart.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override public void onCheckedChanged(CompoundButton box, boolean checked) {
                Setup.saved(MainActivity.this).edit().putBoolean("openAtStart", checked).apply();
                if (checked && !Settings.canDrawOverlays(MainActivity.this)) explainOverlay();
            }
        });

        button(page, "Grant permissions", new View.OnClickListener() {
            @Override public void onClick(View view) {
                startPending = false;
                askPermissions();
            }
        });
        button(page, "App settings (refused permissions, and permission removal)", new View.OnClickListener() {
            @Override public void onClick(View view) {
                openSettings(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + getPackageName())));
            }
        });
        button(page, "Location settings", new View.OnClickListener() {
            @Override public void onClick(View view) {
                openSettings(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS));
            }
        });
        button(page, "Bluetooth settings", new View.OnClickListener() {
            @Override public void onClick(View view) {
                openSettings(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS));
            }
        });
        button(page, "Battery optimisation (set this app to not optimised)", new View.OnClickListener() {
            @Override public void onClick(View view) {
                openSettings(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            }
        });

        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        // The padding goes on a frame around the ScrollView, so the keyboard shrinks the
        // scrolling area and the focused field stays reachable.
        FrameLayout root = new FrameLayout(this);
        root.addView(scroll);
        // Android 15+ draws this app edge to edge. Older versions already keep it clear.
        if (Build.VERSION.SDK_INT >= 35) {
            root.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override public WindowInsets onApplyWindowInsets(View view, WindowInsets insets) {
                    android.graphics.Insets taken = insets.getInsets(WindowInsets.Type.systemBars()
                            | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                    view.setPadding(taken.left, taken.top, taken.right, taken.bottom);
                    return WindowInsets.CONSUMED;
                }
            });
        }
        setContentView(root);

        if (state == null && !Setup.hasNeeded(this)) askPermissions();
    }

    @Override protected void onResume() {
        super.onResume();
        // Resume after a crash or forced stop, only if Start was pressed and Stop was not.
        if (!BeaconService.running && Setup.ready(this) && Setup.hasNeeded(this)) launch(null);
        main.post(refresh);
    }

    @Override protected void onPause() {
        main.removeCallbacks(refresh);
        super.onPause();
    }

    private TextView label(LinearLayout page, String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        page.addView(view);
        return view;
    }

    private EditText field(LinearLayout page, String text, int type) {
        EditText view = new EditText(this);
        view.setSingleLine(true);
        view.setInputType(type);
        view.setText(text);
        page.addView(view);
        return view;
    }

    private void button(LinearLayout page, String text, View.OnClickListener action) {
        Button view = new Button(this);
        view.setText(text);
        view.setOnClickListener(action);
        page.addView(view);
    }

    private CheckBox check(LinearLayout page, String text, boolean checked) {
        CheckBox view = new CheckBox(this);
        view.setText(text);
        view.setChecked(checked);
        page.addView(view);
        return view;
    }

    private void keepScreen(boolean on) {
        if (on) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    private void startPressed() {
        String host = address.getText().toString().trim();
        if (Setup.privateAddress(host) == null) {
            message = "Enter a private IPv4 address. Names and public addresses are refused.";
            return;
        }
        int number;
        try {
            number = Integer.parseInt(port.getText().toString().trim());
        } catch (NumberFormatException notANumber) {
            number = 0;
        }
        if (!Setup.validPort(number)) {
            message = "Enter a port from 1 to 65535.";
            return;
        }
        String typed = key.getText().toString().replaceAll("\\s", "");
        String secret = typed.isEmpty() ? Setup.saved(this).getString("key", "") : typed;
        if (Setup.key(secret) == null) {
            message = "The key needs an even number of hex characters, at least 32.";
            return;
        }
        Setup.saved(this).edit().putString("address", host).putInt("port", number)
                .putString("key", secret).commit();
        key.setText("");
        key.setHint("Saved. Leave empty to keep it.");
        message = "";
        startPending = true;
        if (!Setup.hasNeeded(this)) {
            askPermissions();
        } else if (!Setup.hasBackgroundLocation(this)) {
            explainBackground();
        } else {
            finishStart();
        }
    }

    private void finishStart() {
        if (!startPending) return;
        startPending = false;
        if (!Setup.hasNeeded(this)) {
            message = "Not started: Location (precise) and Bluetooth permissions are needed.";
            return;
        }
        Setup.saved(this).edit().putBoolean("enabled", true).commit();
        launch(BeaconService.APPLY);
    }

    private void launch(String action) {
        try {
            startForegroundService(new Intent(this, BeaconService.class).setAction(action));
        } catch (RuntimeException refused) {
            message = "Android would not start the beacon. Keep this screen open and press Start.";
        }
    }

    private void stopPressed() {
        startPending = false;
        Setup.saved(this).edit().putBoolean("enabled", false).commit();
        stopService(new Intent(this, BeaconService.class));
        message = "Stopped. It stays stopped after a restart.";
    }

    private void askPermissions() {
        List<String> wanted = new ArrayList<String>();
        for (String permission : Setup.needed()) {
            if (!Setup.granted(this, permission)) wanted.add(permission);
        }
        // Android 12+ wants fine and coarse location requested together.
        if (wanted.contains(Manifest.permission.ACCESS_FINE_LOCATION)
                && !wanted.contains(Manifest.permission.ACCESS_COARSE_LOCATION)) {
            wanted.add(Manifest.permission.ACCESS_COARSE_LOCATION);
        }
        if (Build.VERSION.SDK_INT >= 33 && !Setup.granted(this, Manifest.permission.POST_NOTIFICATIONS)) {
            wanted.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (!wanted.isEmpty()) {
            requestPermissions(wanted.toArray(new String[0]), FOREGROUND_REQUEST);
        } else if (!Setup.hasBackgroundLocation(this)) {
            explainBackground();
        } else {
            finishStart();
        }
    }

    /** Background location is asked on its own; Android 11+ sends the user to a settings page. */
    private void explainBackground() {
        new AlertDialog.Builder(this)
                .setTitle("Location all the time")
                .setMessage("To keep scanning after a restart and in the background, choose "
                        + "\"Allow all the time\" for Location on the next page.")
                .setPositiveButton("Continue", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface dialog, int which) {
                        requestPermissions(new String[] {Manifest.permission.ACCESS_BACKGROUND_LOCATION},
                                BACKGROUND_REQUEST);
                    }
                })
                .setNegativeButton("Not now", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface dialog, int which) {
                        finishStart();
                    }
                })
                .setCancelable(false)
                .show();
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        if (request == BACKGROUND_REQUEST) {
            finishStart();
        } else if (request == FOREGROUND_REQUEST) {
            if (Setup.hasNeeded(this) && !Setup.hasBackgroundLocation(this)) {
                explainBackground();
            } else {
                finishStart();
            }
        }
    }

    private void explainOverlay() {
        new AlertDialog.Builder(this)
                .setTitle("Open at startup")
                .setMessage("Android only lets an app open itself after a restart if you allow it to "
                        + "\"display over other apps\". This app draws nothing over other apps. "
                        + "Without this, tap its notification instead.")
                .setPositiveButton("Open settings", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface dialog, int which) {
                        openSettings(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                                Uri.parse("package:" + getPackageName())));
                    }
                })
                .setNegativeButton("Not now", null)
                .show();
    }

    private void openSettings(Intent intent) {
        try {
            startActivity(intent);
        } catch (RuntimeException missing) {
            message = "This device has no such settings page. Use the Android Settings app.";
        }
    }

    private String describe() {
        StringBuilder text = new StringBuilder();
        boolean on = BeaconService.running;
        text.append(on ? "Running" : "Not running").append('\n');
        if (!message.isEmpty()) text.append(message).append('\n');
        if (!Setup.hasNeeded(this)) text.append("Permissions are missing.\n");
        if (!Setup.hasBackgroundLocation(this)) {
            text.append("Background location is off: it will not resume by itself after a restart.\n");
        }
        LocationManager location = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        if (location != null && !location.isLocationEnabled()) {
            text.append("Location is OFF: scans return nothing.\n");
        }
        text.append(bluetoothWarning());
        if (Build.VERSION.SDK_INT >= 30 && !getPackageManager().isAutoRevokeWhitelisted()) {
            text.append("Android may remove permissions if this app is not opened for a while. In App "
                    + "settings, turn off \"Pause app activity if unused\" or \"Remove permissions\".\n");
        }
        if (openAtStart.isChecked() && !Settings.canDrawOverlays(this)) {
            text.append("Opening at startup is not allowed yet.\n");
        }
        if (on) {
            text.append("Beacon: ").append(Radios.advertiseState)
                    .append("\nBLE: ").append(Radios.bleState)
                    .append("\nWi-Fi: ").append(Radios.wifiState)
                    .append("\nPC: ").append(Sender.state)
                    .append("\nSent ").append(Sender.sent).append(", dropped ").append(Sender.dropped);
        }
        return text.toString();
    }

    private String bluetoothWarning() {
        try {
            BluetoothManager manager = (BluetoothManager) getSystemService(Context.BLUETOOTH_SERVICE);
            BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
            if (adapter == null) return "No Bluetooth on this device: it cannot be a beacon.\n";
            if (!adapter.isEnabled()) return "Bluetooth is OFF.\n";
            if (adapter.getBluetoothLeAdvertiser() == null) {
                return "This hardware does not support BLE advertising: it cannot be a beacon.\n";
            }
            return "";
        } catch (RuntimeException failure) {
            return "Bluetooth state unknown: check permissions.\n";
        }
    }
}
