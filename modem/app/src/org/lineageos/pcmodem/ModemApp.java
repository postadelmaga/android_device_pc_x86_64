package org.lineageos.pcmodem;

import android.app.Application;

/** Persistent: the modem's network follows pc-modemd from boot. */
public class ModemApp extends Application {
    private ModemNetwork mNetwork;

    @Override
    public void onCreate() {
        super.onCreate();
        mNetwork = new ModemNetwork(this);
        mNetwork.start();
    }
}
