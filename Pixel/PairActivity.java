package local.beacondesk.receiver;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** Stores the PC link key. The manifest limits callers to android.permission.DUMP holders (adb's shell). */
public final class PairActivity extends Activity {
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        String value=getIntent().getStringExtra("sessionKey");
        if(value!=null && value.matches("[a-f0-9]{48}")){
            getSharedPreferences("local",0).edit().putString("sessionKey",value).commit();
            startActivity(new Intent(this,ReceiverActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }
        finish();
    }
}
