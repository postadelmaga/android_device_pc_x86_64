package org.lineageos.pcmodem;

import android.os.SystemProperties;

import java.util.Objects;

/**
 * What pc-modemd published about the data connection (vendor.pc.modem.*): the interface and its
 * configuration. Null from read() while the state is not "connected".
 */
final class ModemSnapshot {
    private static final String PREFIX = "vendor.pc.modem.";

    final String iface;
    final String ip4;   // "10.1.2.3/30" or ""
    final String ip6;
    final String dns4;  // "a,b" or ""
    final String dns6;
    final int mtu;

    private ModemSnapshot(String iface, String ip4, String ip6, String dns4, String dns6, int mtu) {
        this.iface = iface;
        this.ip4 = ip4;
        this.ip6 = ip6;
        this.dns4 = dns4;
        this.dns6 = dns6;
        this.mtu = mtu;
    }

    static ModemSnapshot read() {
        if (!"connected".equals(get("state"))) return null;
        String iface = get("iface");
        if (iface.isEmpty()) return null;
        return new ModemSnapshot(iface, get("ip4"), get("ip6"), get("dns4"), get("dns6"), getInt("mtu"));
    }

    private static String get(String name) {
        return SystemProperties.get(PREFIX + name, "");
    }

    private static int getInt(String name) {
        return SystemProperties.getInt(PREFIX + name, 0);
    }

    @Override
    public boolean equals(Object other) {
        if (!(other instanceof ModemSnapshot)) return false;
        ModemSnapshot o = (ModemSnapshot) other;
        return mtu == o.mtu && iface.equals(o.iface) && ip4.equals(o.ip4) && ip6.equals(o.ip6)
                && dns4.equals(o.dns4) && dns6.equals(o.dns6);
    }

    @Override
    public int hashCode() {
        return Objects.hash(iface, ip4, ip6, dns4, dns6, mtu);
    }
}
