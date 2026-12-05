package org.pcb.inputcheck;

import android.app.Activity;
import android.content.res.Configuration;
import android.os.Bundle;
import android.util.Log;
import android.view.InputDevice;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.BufferedReader;
import java.io.FileReader;

/** What an ordinary app sees of keyboards: the configuration, InputDevice and /proc/bus/input/devices. */
public class Main extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        StringBuilder s = new StringBuilder();
        Configuration c = getResources().getConfiguration();
        s.append("config: keyboard=").append(c.keyboard).append(" (1 nokeys, 2 qwerty)")
                .append(" hardKeyboardHidden=").append(c.hardKeyboardHidden).append(" (1 no, 2 yes)")
                .append(" keyboardHidden=").append(c.keyboardHidden)
                .append(" navigation=").append(c.navigation)
                .append(" touchscreen=").append(c.touchscreen).append('\n');
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null) continue;
            s.append("dev ").append(id).append(" '").append(d.getName()).append("'")
                    .append(" kbType=").append(d.getKeyboardType()).append(" (2 alphabetic)")
                    .append(" virtual=").append(d.isVirtual())
                    .append(" external=").append(d.isExternal())
                    .append(" enabled=").append(d.isEnabled())
                    .append(" sources=0x").append(Integer.toHexString(d.getSources()))
                    .append(" id=").append(Integer.toHexString(d.getVendorId())).append(':')
                    .append(Integer.toHexString(d.getProductId())).append('\n');
        }
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/bus/input/devices"))) {
            for (String l; (l = r.readLine()) != null; )
                if (l.startsWith("N: ")) s.append("proc ").append(l.substring(3)).append('\n');
        } catch (Exception e) {
            s.append("proc: ").append(e).append('\n');
        }
        for (String l : s.toString().split("\n")) Log.i("InputCheck", l);
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextIsSelectable(true);
        t.setPadding(24, 24, 24, 24);
        ScrollView v = new ScrollView(this);
        v.addView(t);
        setContentView(v);
    }
}
