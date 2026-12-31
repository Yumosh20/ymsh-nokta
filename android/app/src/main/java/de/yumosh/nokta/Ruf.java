package de.yumosh.nokta;

import android.content.Context;
import android.net.wifi.WifiManager;
import android.util.Base64;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetSocketAddress;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.function.Consumer;

/**
 * Lässt den Rechner dieses Handy im WLAN finden, aber nur solange die App offen ist.
 * Eine Einladung öffnet bloß den Zahlenvergleich; gekoppelt wird erst, wenn beide Seiten bestätigen.
 */
final class Ruf {
    static final int HAFEN = 47832;
    private DatagramSocket s;
    private WifiManager.MulticastLock sperre;

    synchronized void an(Context c, Consumer<JSONObject> einladung) {
        if (s != null) return;
        try {
            WifiManager w = c.getApplicationContext().getSystemService(WifiManager.class);
            if (w != null) { sperre = w.createMulticastLock("nokta"); sperre.acquire(); }
            DatagramSocket neu = new DatagramSocket(null);
            neu.setReuseAddress(true);
            neu.bind(new InetSocketAddress(HAFEN));
            neu.setSoTimeout(500);
            s = neu;
            String name = Base64.encodeToString(Sender.eigenname(c).getBytes(StandardCharsets.UTF_8), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
            new Thread(() -> lauf(neu, name, einladung), "ruf").start();
        } catch (IOException | RuntimeException e) {
            aus();
        }
    }

    private void lauf(DatagramSocket mein, String name, Consumer<JSONObject> einladung) {
        while (!mein.isClosed()) {
            try {
                DatagramPacket p = new DatagramPacket(new byte[300], 300);
                mein.receive(p);
                String[] t = new String(p.getData(), 0, p.getLength(), StandardCharsets.US_ASCII).split(" ");
                if (t.length == 1 && t[0].equals("NOKTA-HANDY?")) {
                    byte[] b = ("NOKTA-HANDY! " + name).getBytes(StandardCharsets.US_ASCII);
                    mein.send(new DatagramPacket(b, b.length, p.getSocketAddress()));
                } else if (t.length == 3 && t[0].equals("NOKTA-KOMM") && t[1].matches("\\d{2,5}") && t[2].matches("[\\w-]{1,200}")) {
                    einladung.accept(new JSONObject().put("ip", p.getAddress().getHostAddress()).put("port", Integer.parseInt(t[1]))
                            .put("name", new String(Base64.decode(t[2], Base64.URL_SAFE), StandardCharsets.UTF_8)));
                }
            } catch (SocketTimeoutException ignored) {
            } catch (IOException | JSONException | IllegalArgumentException e) {
                if (mein.isClosed()) return;
            }
        }
    }

    synchronized void aus() {
        if (s != null) s.close();
        s = null;
        if (sperre != null && sperre.isHeld()) sperre.release();
        sperre = null;
    }
}
