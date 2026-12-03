package org.lineageos.pcmodem;

import android.content.Context;
import android.net.IpPrefix;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkAgent;
import android.net.NetworkAgentConfig;
import android.net.NetworkCapabilities;
import android.net.NetworkScore;
import android.net.RouteInfo;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;

import java.net.InetAddress;
import java.net.UnknownHostException;

/**
 * Gives Android the network of the modem. pc-modemd (root) connects the modem and puts its addresses on
 * wwan0; this registers a NetworkAgent for that interface, so ConnectivityService adds the routes and
 * the DNS servers, validates the network and makes it the default when nothing better is up. It is a
 * metered cellular network, so data saver and the per-app blocks of Network manager see it as mobile data.
 *
 * Why not Ethernet: EthernetTracker would run DHCP on wwan0 (the modem has no DHCP server) and cannot be
 * given an address that changes with every connection; a NetworkAgent takes the configuration as it comes.
 */
final class ModemNetwork implements Runnable {
    private static final String TAG = "PcModem";
    private static final long POLL_MILLIS = 2000;
    private static final int SCORE = 50;
    private static final int BANDWIDTH_KBPS = 20000;

    private final Context mContext;
    private final Handler mHandler;
    private NetworkAgent mAgent;
    private ModemSnapshot mCurrent;

    ModemNetwork(Context context) {
        mContext = context;
        HandlerThread thread = new HandlerThread(TAG);
        thread.start();
        mHandler = new Handler(thread.getLooper());
    }

    void start() {
        mHandler.post(this);
    }

    @Override
    public void run() {
        try {
            follow(ModemSnapshot.read());
        } catch (RuntimeException e) {
            Log.e(TAG, "cannot follow pc-modemd", e);
        } finally {
            mHandler.postDelayed(this, POLL_MILLIS);
        }
    }

    private void follow(ModemSnapshot next) {
        if (next == null) {
            dropNetwork();
            return;
        }
        boolean isNewInterface = mCurrent == null || !mCurrent.iface.equals(next.iface);
        if (mAgent != null && isNewInterface) dropNetwork();
        if (mAgent == null) {
            createNetwork(next);
        } else if (!next.equals(mCurrent)) {
            Log.i(TAG, "the configuration of " + next.iface + " changed");
            mAgent.sendLinkProperties(buildLinkProperties(next));
        }
        mCurrent = next;
    }

    private void createNetwork(ModemSnapshot snapshot) {
        NetworkAgentConfig config = new NetworkAgentConfig.Builder()
                .setLegacyType(android.net.ConnectivityManager.TYPE_MOBILE)
                .setLegacyTypeName("MOBILE")
                .build();
        NetworkScore score = new NetworkScore.Builder().setLegacyInt(SCORE).build();
        mAgent = new NetworkAgent(mContext, mHandler.getLooper(), TAG, buildCapabilities(),
                buildLinkProperties(snapshot), score, config, null) {
            @Override
            public void onNetworkUnwanted() {
                // Nobody asks for it right now (Wi-Fi is better): it stays up for when they do.
                Log.i(TAG, "the network is unwanted for now");
            }
        };
        Network network = mAgent.register();
        mAgent.markConnected();
        mCurrent = snapshot;
        Log.i(TAG, "network " + network + " on " + snapshot.iface + " registered");
    }

    private void dropNetwork() {
        if (mAgent == null) return;
        Log.i(TAG, "network removed");
        mAgent.unregister();
        mAgent = null;
        mCurrent = null;
    }

    private static NetworkCapabilities buildCapabilities() {
        return new NetworkCapabilities.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_CELLULAR)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_RESTRICTED)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_TRUSTED)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VCN_MANAGED)
                // ConnectivityService expects a cellular network to say these itself.
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_ROAMING)
                .addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_SUSPENDED)
                .setLinkUpstreamBandwidthKbps(BANDWIDTH_KBPS)
                .setLinkDownstreamBandwidthKbps(BANDWIDTH_KBPS)
                .build();
    }

    private static LinkProperties buildLinkProperties(ModemSnapshot snapshot) {
        LinkProperties properties = new LinkProperties();
        properties.setInterfaceName(snapshot.iface);
        if (snapshot.mtu > 0) properties.setMtu(snapshot.mtu);
        addAddress(properties, snapshot.ip4, "0.0.0.0");
        addAddress(properties, snapshot.ip6, "::");
        addDns(properties, snapshot.dns4);
        addDns(properties, snapshot.dns6);
        return properties;
    }

    // The address, its connected route and a default route out of the interface. The default route has no
    // gateway: wwan0 is a point-to-point link in practice (no ARP), and a gateway outside the address's
    // subnet would be refused by the kernel.
    private static void addAddress(LinkProperties properties, String cidr, String anyAddress) {
        if (cidr.isEmpty()) return;
        try {
            LinkAddress address = new LinkAddress(cidr);
            properties.addLinkAddress(address);
            String iface = properties.getInterfaceName();
            properties.addRoute(new RouteInfo(new IpPrefix(address.getAddress(), address.getPrefixLength()),
                    null, iface, RouteInfo.RTN_UNICAST));
            properties.addRoute(new RouteInfo(new IpPrefix(InetAddress.getByName(anyAddress), 0), null,
                    iface, RouteInfo.RTN_UNICAST));
        } catch (IllegalArgumentException | UnknownHostException e) {
            Log.w(TAG, "ignoring address " + cidr, e);
        }
    }

    private static void addDns(LinkProperties properties, String list) {
        if (list.isEmpty()) return;
        for (String text : list.split(",")) {
            try {
                properties.addDnsServer(InetAddress.getByName(text.trim()));
            } catch (UnknownHostException e) {
                Log.w(TAG, "ignoring DNS server " + text, e);
            }
        }
    }
}
