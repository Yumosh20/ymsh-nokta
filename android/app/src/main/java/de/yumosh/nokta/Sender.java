package de.yumosh.nokta;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.provider.Settings;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.math.BigInteger;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URLEncoder;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** Schickt Aufnahmen an den gekoppelten Rechner. Gelöscht wird erst, wenn er den vollständigen Erhalt bestätigt hat. */
final class Sender {
    private static final int STUECK = 1 << 20, HAFEN = 47830;
    private static final ExecutorService faden = Executors.newSingleThreadExecutor();
    private static final AtomicBoolean wartet = new AtomicBoolean();
    private static final HostnameVerifier ALLE = (name, s) -> true;      // geprüft wird der Fingerabdruck, Namen gibt es im Heimnetz keine
    private static final Map<String, SSLSocketFactory> fabriken = new ConcurrentHashMap<>();      // dieselbe je Rechner, sonst baut jede Anfrage eine neue Verbindung auf
    private static volatile long kurseWann;
    static volatile String jetzt, fehler, meldung;
    static volatile double anteil;
    static volatile boolean sucht;

    // Dieselbe Fabrik und derselbe Prüfer für alle Anfragen: nur dann hält Android die Verbindung offen
    // und baut nicht für jedes Stück eine neue samt TLS-Handschlag auf.

    private Sender() {}

    static final class Getrennt extends IOException {
        Getrennt() { super("Der Rechner kennt dieses Handy nicht mehr. Bitte neu verbinden."); }
    }

    static final class Antwort { int code; JSONObject d; }

    // ----- Kopplung -----
    static JSONObject pc(Context c) {
        try {
            String s = Lager.wahl(c).getString("pc", null);
            return s == null ? null : new JSONObject(s);
        } catch (JSONException e) {
            return null;
        }
    }

    /** Liest die Angaben aus dem QR-Code: Fingerabdruck~Code~Port~Adressen~Name */
    static JSONObject deute(String link) throws JSONException {
        String d = link == null ? "" : link.trim();
        d = d.substring(Math.max(d.lastIndexOf('#'), d.lastIndexOf('=')) + 1);
        String[] t = d.split("~");
        if (t.length != 5 || !t[0].matches("[\\w-]{43}") || !t[1].matches("[\\w-]{16}") || !t[2].matches("\\d{2,5}") || !t[3].matches("[\\d.,]{7,80}") || !t[4].matches("[\\w-]{1,90}"))
            throw new IllegalArgumentException("Das ist kein gültiger Verbindungscode");
        return new JSONObject().put("finger", t[0]).put("code", t[1]).put("port", Integer.parseInt(t[2])).put("ips", new JSONArray(t[3].split(",")))
                .put("name", new String(Base64.decode(t[4], Base64.URL_SAFE), StandardCharsets.UTF_8));
    }

    /** Eigener Name dieses Handys, ohne Eingabe der Name aus den Android-Einstellungen. */
    static String eigenname(Context c) {
        String n = Lager.wahl(c).getString("eigenname", "");
        if (n.isEmpty()) n = Settings.Global.getString(c.getContentResolver(), Settings.Global.DEVICE_NAME);
        return n == null || n.isEmpty() ? Build.MANUFACTURER + " " + Build.MODEL : n;
    }

    private static String geraet(Context c) {
        SharedPreferences w = Lager.wahl(c);
        String g = w.getString("geraet", null);
        if (g == null) w.edit().putString("geraet", g = UUID.randomUUID().toString()).apply();
        return g;
    }

    static void kopple(Context c, JSONObject k) throws IOException, JSONException {
        SharedPreferences w = Lager.wahl(c);
        JSONObject frage = new JSONObject().put("code", k.getString("code")).put("name", eigenname(c)).put("geraet", geraet(c));
        k.remove("code");
        IOException letzter = null;
        for (Ziel z : ziele(c, k)) {
            try {
                Antwort a = z.frage("POST", "/koppeln", frage.toString().getBytes(StandardCharsets.UTF_8), 0, -1);
                if (a.code != 200) throw new IllegalArgumentException(a.d.optString("fehler", "Der Rechner hat abgelehnt"));
                k.put("id", a.d.getString("id")).put("schluessel", a.d.getString("schluessel")).put("name", a.d.optString("name", k.optString("name"))).put("zuletzt", z.ip);
                w.edit().putString("pc", k.toString()).apply();
                fehler = null;
                SendeJob.plane(c);
                return;
            } catch (IOException e) {
                letzter = e;
            }
        }
        throw new IOException("Der Rechner ist nicht erreichbar. Sind beide im selben WLAN, und darf ymshNokta durch die Firewall?", letzter);
    }

    // ----- Koppeln ohne QR-Code -----
    /** Fragt alle im Netz, wer gerade auf ein Handy wartet. „auch“ ist nur für den Test im Emulator. */
    static JSONArray rechner(Context c, String auch) throws JSONException {
        ConnectivityManager m = c.getSystemService(ConnectivityManager.class);
        Map<String, JSONObject> da = new LinkedHashMap<>();
        for (Network n : netze(c)) {
            if (n == null) continue;
            try (DatagramSocket s = new DatagramSocket()) {
                n.bindSocket(s);
                s.setBroadcast(true);
                s.setSoTimeout(300);
                byte[] b = "NOKTA?".getBytes(StandardCharsets.US_ASCII);
                List<InetAddress> wohin = rundruf(m, n);
                if (auch != null) wohin.add(InetAddress.getByName(auch));
                for (InetAddress w : wohin) try { s.send(new DatagramPacket(b, b.length, w, HAFEN)); } catch (IOException ignored) { }
                for (long ende = System.currentTimeMillis() + 900; System.currentTimeMillis() < ende && da.size() < 20; ) {
                    DatagramPacket a = new DatagramPacket(new byte[300], 300);
                    try { s.receive(a); } catch (SocketTimeoutException e) { continue; }
                    String[] t = new String(a.getData(), 0, a.getLength(), StandardCharsets.US_ASCII).split(" ");
                    if (t.length != 3 || !t[0].equals("NOKTA!") || !t[1].matches("\\d{2,5}") || !t[2].matches("[\\w-]{1,200}")) continue;
                    String ip = a.getAddress().getHostAddress();
                    da.put(ip, new JSONObject().put("ip", ip).put("port", Integer.parseInt(t[1])).put("name", new String(Base64.decode(t[2], Base64.URL_SAFE), StandardCharsets.UTF_8)));
                }
            } catch (IOException | IllegalArgumentException ignored) { }
        }
        return new JSONArray(da.values());
    }

    /** Eine laufende Anfrage an einen gefundenen Rechner. */
    static final class Anfrage {
        volatile String name, zahl;
        volatile boolean bestaetigt, abbruch;
        private Ziel ziel;
        private JSONObject pc, ich;

        /** Holt den Fingerabdruck, tauscht die Zufallszahlen und berechnet die sechs Ziffern. */
        void frage(Context c, JSONObject r) throws IOException, JSONException {
            String ip = r.getString("ip");
            name = r.getString("name");
            byte[] finger = null;
            Network netz = null;
            for (Network n : netze(c)) {
                try {
                    finger = fingerabdruck(n, ip, r.getInt("port"));
                    netz = n;
                    break;
                } catch (IOException ignored) { }
            }
            if (finger == null) throw new IOException("Der Rechner ist nicht erreichbar. Darf ymshNokta durch die Firewall?");
            pc = new JSONObject().put("finger", Base64.encodeToString(finger, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING))
                    .put("port", r.getInt("port")).put("ips", new JSONArray().put(ip)).put("zuletzt", ip);
            ziel = new Ziel(netz, ip, pc);
            byte[] meins = new byte[32];
            new SecureRandom().nextBytes(meins);
            String z = Base64.encodeToString(meins, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
            JSONObject a = schritt("/anfrage", new JSONObject().put("bund", Base64.encodeToString(sha(meins), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING))
                    .put("name", eigenname(c)).put("geraet", geraet(c)));
            ich = new JSONObject().put("nr", a.getString("nr")).put("zufall", z);
            byte[] rechner = Base64.decode(a.getString("zufall"), Base64.URL_SAFE);
            schritt("/anfrage/zeigen", ich);
            byte[] h = sha("NOKTA-ZAHL".getBytes(StandardCharsets.US_ASCII), finger, rechner, meins);
            zahl = String.format(Locale.ROOT, "%06d", new BigInteger(1, Arrays.copyOf(h, 8)).mod(BigInteger.valueOf(1_000_000)).intValue());
            name = a.optString("name", name);
        }

        /** Nach dem Ja am Handy: warten, bis auch am Rechner bestätigt wurde. false heißt abgebrochen. */
        boolean warte(Context c) throws IOException, JSONException, InterruptedException {
            for (int i = 0; i < 90; i++) {
                if (abbruch) break;
                JSONObject a = schritt("/anfrage/stand", ich);
                if (a.has("schluessel") && !abbruch) {
                    pc.put("id", a.getString("id")).put("schluessel", a.getString("schluessel")).put("name", a.optString("name", name));
                    Lager.wahl(c).edit().putString("pc", pc.toString()).apply();
                    fehler = null;
                    SendeJob.plane(c);
                    return true;
                }
                Thread.sleep(1000);
            }
            weg();
            if (!abbruch) throw new IOException("Am Rechner wurde nicht bestätigt.");
            return false;
        }

        void weg() {
            try { if (ich != null) schritt("/anfrage/weg", ich); } catch (IOException | JSONException ignored) { }
        }

        private JSONObject schritt(String pfad, JSONObject d) throws IOException, JSONException {
            Antwort a = ziel.frage("POST", pfad, d.toString().getBytes(StandardCharsets.UTF_8), 0, -1);
            if (a.code != 200) throw new IOException(a.d.optString("fehler", "Der Rechner hat abgelehnt. Ist ymshNokta dort aktuell?"));
            return a.d;
        }
    }

    private static byte[] sha(byte[]... teile) throws IOException {
        try {
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            for (byte[] t : teile) d.update(t);
            return d.digest();
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }

    /** Nur zum Ablesen des Zertifikats, es geht nichts über diese Verbindung. Ob es das richtige ist, prüfen die sechs Ziffern. */
    private static byte[] fingerabdruck(Network n, String ip, int port) throws IOException {
        X509Certificate[] gesehen = new X509Certificate[1];
        TrustManager t = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] k, String a) throws CertificateException { throw new CertificateException(); }

            @Override public void checkServerTrusted(X509Certificate[] k, String a) { gesehen[0] = k[0]; }

            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        try {
            SSLContext s = SSLContext.getInstance("TLS");
            s.init(null, new TrustManager[]{t}, null);
            try (Socket roh = new Socket()) {
                if (n != null) n.bindSocket(roh);
                roh.connect(new InetSocketAddress(ip, port), 3000);
                roh.setSoTimeout(5000);
                try (SSLSocket v = (SSLSocket) s.getSocketFactory().createSocket(roh, ip, port, true)) {
                    v.startHandshake();
                }
            }
            if (gesehen[0] == null) throw new IOException("Kein Zertifikat");
            return sha(gesehen[0].getEncoded());
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }

    // ----- Verbindung -----
    /** Eine mögliche Adresse des Rechners in einem bestimmten Netz. */
    static final class Ziel {
        final Network netz; final String ip; final JSONObject pc;

        Ziel(Network netz, String ip, JSONObject pc) { this.netz = netz; this.ip = ip; this.pc = pc; }

        private HttpsURLConnection verbinde(String pfad) throws IOException {
            URL u = new URL("https://" + ip + ":" + pc.optInt("port") + pfad);
            HttpsURLConnection v = (HttpsURLConnection) (netz == null ? u.openConnection(java.net.Proxy.NO_PROXY) : netz.openConnection(u, java.net.Proxy.NO_PROXY));
            v.setSSLSocketFactory(nur(pc.optString("finger")));
            v.setHostnameVerifier(ALLE);
            v.setConnectTimeout(3000);
            v.setReadTimeout(40_000);
            v.setUseCaches(false);
            if (pc.has("schluessel")) v.setRequestProperty("Authorization", "Nokta " + pc.optString("id") + "." + pc.optString("schluessel"));
            return v;
        }

        Antwort frage(String art, String pfad, byte[] b, int ab, int n) throws IOException, JSONException {
            HttpsURLConnection v = verbinde(pfad);
            try {
                v.setRequestMethod(art);
                if (b != null) {
                    if (n < 0) n = b.length;
                    v.setDoOutput(true);
                    v.setRequestProperty("Content-Type", "application/octet-stream");
                    v.setFixedLengthStreamingMode(n);
                    try (OutputStream o = v.getOutputStream()) { o.write(b, ab, n); }
                }
                Antwort a = new Antwort();
                a.code = v.getResponseCode();
                try (InputStream e = a.code < 400 ? v.getInputStream() : v.getErrorStream()) { a.d = lies(e); }
                return a;
            } catch (IOException e) {
                v.disconnect();
                throw e;
            }
        }

        byte[] stueck(String pfad) throws IOException {
            HttpsURLConnection v = verbinde(pfad);
            try {
                if (v.getResponseCode() != 200) throw new IOException("Fehler " + v.getResponseCode());
                ByteArrayOutputStream o = new ByteArrayOutputStream();
                byte[] b = new byte[1 << 16];
                try (InputStream e = v.getInputStream()) { for (int n; (n = e.read(b)) > 0 && o.size() <= STUECK; ) o.write(b, 0, n); }
                return o.toByteArray();
            } catch (IOException e) {
                v.disconnect();
                throw e;
            }
        }

        private static JSONObject lies(InputStream e) throws IOException {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[4096];
            if (e != null) for (int n; (n = e.read(b)) > 0 && o.size() < 100_000; ) o.write(b, 0, n);
            try {
                return new JSONObject(o.toString("UTF-8"));
            } catch (JSONException x) {
                return new JSONObject();
            }
        }
    }

    /** Vertraut genau einem Zertifikat: dem, dessen Fingerabdruck im QR-Code stand. */
    private static synchronized SSLSocketFactory nur(String finger) throws IOException {
        SSLSocketFactory da = fabriken.get(finger);
        if (da != null) return da;
        byte[] soll = Base64.decode(finger, Base64.URL_SAFE);
        TrustManager t = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] k, String a) throws CertificateException { throw new CertificateException(); }

            @Override public void checkServerTrusted(X509Certificate[] k, String a) throws CertificateException {
                try {
                    if (soll.length != 32 || !MessageDigest.isEqual(soll, MessageDigest.getInstance("SHA-256").digest(k[0].getEncoded()))) throw new CertificateException("Fremder Rechner");
                } catch (GeneralSecurityException e) {
                    throw e instanceof CertificateException ? (CertificateException) e : new CertificateException(e);
                }
            }

            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        try {
            SSLContext s = SSLContext.getInstance("TLS");
            s.init(null, new TrustManager[]{t}, null);
            fabriken.put(finger, s.getSocketFactory());
            return fabriken.get(finger);
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }

    /** WLAN und Kabel zuerst, zuletzt der normale Weg. Ohne Internet am WLAN nähme Android sonst das Mobilnetz. */
    private static List<Network> netze(Context c) {
        List<Network> l = new ArrayList<>();
        ConnectivityManager m = c.getSystemService(ConnectivityManager.class);
        for (Network n : m.getAllNetworks()) {
            NetworkCapabilities f = m.getNetworkCapabilities(n);
            if (f != null && !f.hasTransport(NetworkCapabilities.TRANSPORT_VPN) && (f.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || f.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))) l.add(n);
        }
        l.add(null);
        return l;
    }

    private static List<Ziel> ziele(Context c, JSONObject pc) {
        List<Ziel> l = new ArrayList<>();
        ConnectivityManager m = c.getSystemService(ConnectivityManager.class);
        for (Network n : netze(c)) {
            Set<String> ips = new LinkedHashSet<>(suche(m, n, pc));
            if (pc.has("zuletzt")) ips.add(pc.optString("zuletzt"));
            JSONArray a = pc.optJSONArray("ips");
            for (int i = 0; a != null && i < a.length(); i++) ips.add(a.optString(i));
            for (String ip : ips) l.add(new Ziel(n, ip, pc));
        }
        return l;
    }

    private static List<InetAddress> rundruf(ConnectivityManager m, Network n) throws IOException {
        List<InetAddress> wohin = new ArrayList<>();
        wohin.add(InetAddress.getByName("255.255.255.255"));
        LinkProperties p = m.getLinkProperties(n);
        if (p != null) for (LinkAddress a : p.getLinkAddresses())
            if (a.getAddress() instanceof Inet4Address && a.getPrefixLength() < 31) {
                byte[] x = a.getAddress().getAddress();
                for (int i = a.getPrefixLength(); i < 32; i++) x[i / 8] |= (byte) (0x80 >> (i % 8));
                wohin.add(InetAddress.getByAddress(x));
            }
        return wohin;
    }

    /** Fragt per Rundruf, wo der Rechner gerade ist, denn seine Adresse kann sich ändern. */
    private static List<String> suche(ConnectivityManager m, Network n, JSONObject pc) {
        List<String> l = new ArrayList<>();
        if (n == null) return l;
        try (DatagramSocket s = new DatagramSocket()) {
            n.bindSocket(s);
            s.setBroadcast(true);
            s.setSoTimeout(700);
            byte[] b = ("NOKTA1 " + pc.optString("finger")).getBytes(StandardCharsets.US_ASCII);
            List<InetAddress> wohin = rundruf(m, n);
            for (InetAddress w : wohin) try { s.send(new DatagramPacket(b, b.length, w, pc.optInt("port"))); } catch (IOException ignored) { }
            DatagramPacket a = new DatagramPacket(new byte[64], 64);
            s.receive(a);
            if (new String(a.getData(), 0, a.getLength(), StandardCharsets.US_ASCII).startsWith("NOKTA1 ")) l.add(a.getAddress().getHostAddress());
        } catch (IOException ignored) { }
        return l;
    }

    private static Ziel finde(Context c, JSONObject pc) throws IOException, JSONException {
        boolean getrennt = false;
        for (Ziel z : ziele(c, pc)) {
            try {
                Antwort a = z.frage("GET", "/hallo?name=" + URLEncoder.encode(eigenname(c), "UTF-8"), null, 0, 0);
                if (a.code == 401) { getrennt = true; continue; }
                if (a.code != 200) continue;
                if (!z.ip.equals(pc.optString("zuletzt"))) {
                    pc.put("zuletzt", z.ip);
                    Lager.wahl(c).edit().putString("pc", pc.toString()).apply();
                }
                String n = a.d.optString("name");
                if (!n.isEmpty() && !n.equals(pc.optString("name"))) {      // am Rechner umbenannt
                    pc.put("name", n);
                    Lager.wahl(c).edit().putString("pc", pc.toString()).apply();
                }
                return z;
            } catch (IOException ignored) { }
        }
        if (getrennt) throw new Getrennt();
        return null;
    }

    // ----- Senden -----
    static void los(Context c, Runnable danach) {
        Context a = c.getApplicationContext();
        if (danach == null && !wartet.compareAndSet(false, true)) return;
        faden.execute(() -> {
            if (danach == null) wartet.set(false);
            try {
                alles(a);
            } catch (Getrennt e) {
                fehler = e.getMessage();
            } catch (IOException | JSONException | RuntimeException e) {
                fehler = "Übertragung unterbrochen, geht später von selbst weiter";
            } finally {
                jetzt = null;
                sucht = false;
                if (danach != null) danach.run();
            }
        });
    }

    private static void alles(Context c) throws IOException, JSONException {
        JSONObject pc = pc(c);
        if (pc == null || !Lager.offen(c)) { fehler = null; return; }
        sucht = true;
        Ziel z = finde(c, pc);
        sucht = false;
        if (z == null) { fehler = "Wartet auf " + pc.optString("name") + ". Beide müssen im selben WLAN sein und ymshNokta muss dort laufen."; return; }
        fehler = null;
        kurse(c, z);
        for (JSONObject m : Lager.liste(c)) if (Lager.umbenannt(m)) {
            JSONObject e = new JSONObject().put("titel", m.optString("titel")).put("kurs", m.optString("kurs"));
            pruefe(z.frage("POST", "/aufnahme/" + m.getString("id") + "/aendern", e.toString().getBytes(StandardCharsets.UTF_8), 0, -1));
            Lager.wennGleich(c, m, "geaendert", false);
        }
        List<JSONObject> l = Lager.liste(c);
        for (int i = l.size() - 1; i >= 0; i--) {      // älteste zuerst
            if (!l.get(i).optString("status").equals("fertig")) continue;
            try {
                eins(c, z, l.get(i).getString("id"));
            } catch (IllegalStateException e) {        // der Rechner lehnt genau diese ab, die anderen trotzdem schicken
                fehler = e.getMessage();
            }
        }
    }

    /** Kurse vom Rechner, darunter die Seiten aus Notion. Ältere Fassungen am Rechner kennen das noch nicht. */
    private static void kurse(Context c, Ziel z) {
        if (System.currentTimeMillis() - kurseWann < 60_000) return;
        try {
            Antwort a = z.frage("GET", "/kurse", null, 0, 0);
            if (a.code != 200) return;
            kurseWann = System.currentTimeMillis();
            SharedPreferences w = Lager.wahl(c);
            if (a.d.toString().equals(w.getString("pckurse", ""))) return;
            w.edit().putString("pckurse", a.d.toString()).apply();
            Lager.fassung.incrementAndGet();
        } catch (IOException | JSONException ignored) { }
    }

    /** Für das Blatt „Umbenennen“: Kurse auffrischen, auch wenn nichts zu senden ist. */
    static void holeKurse(Context c) {
        Context a = c.getApplicationContext();
        if (pc(a) == null || System.currentTimeMillis() - kurseWann < 60_000) return;
        faden.execute(() -> {
            try {
                Ziel z = finde(a, pc(a));
                if (z != null) kurse(a, z);
            } catch (IOException | JSONException | RuntimeException ignored) { }
        });
    }

    // ----- Updates über den Rechner -----
    static JSONObject update(Context c) throws IOException, JSONException {
        Ziel z = finde(c, pc(c));
        if (z == null) throw new IllegalStateException("Dein Rechner ist gerade nicht erreichbar");
        Antwort a = z.frage("GET", "/update?" + BuildConfig.VERSION_NAME, null, 0, 0);
        return a.code == 200 ? a.d : null;
    }

    static void updateLaden(Context c, long groesse, File f) throws IOException {
        try (java.io.FileOutputStream o = new java.io.FileOutputStream(f)) {
            Ziel z = finde(c, pc(c));
            if (z == null) throw new IllegalStateException("Dein Rechner ist gerade nicht erreichbar");
            for (long da = 0; da < groesse; ) {
                byte[] b = z.stueck("/update/apk?" + da);
                if (b.length == 0 || (da += b.length) > groesse) throw new IOException("Falsche Größe");
                o.write(b);
                Aktuell.anteil = (double) da / groesse;
            }
        } catch (JSONException e) {
            throw new IOException(e);
        }
    }

    private static void eins(Context c, Ziel z, String id) throws IOException, JSONException {
        JSONObject m = Lager.lies(c, id);
        if (m == null) return;
        File f = Lager.ton(c, m);
        if (!f.exists()) { Lager.loesche(c, id); return; }
        jetzt = id;
        anteil = 0;
        boolean neu = m.optBoolean("neu");      // von Hand noch einmal gesendet
        String summe = null;
        for (int versuch = 0; ; versuch++) {
            Antwort s = pruefe(z.frage("GET", "/aufnahme/" + id + (neu ? "?neu=1" : ""), null, 0, 0));
            if (s.d.optBoolean("fertig")) {
                if (neu) meldung = "Liegt schon auf dem Rechner";
                break;
            }
            long da = s.d.optLong("da"), n = f.length();
            if (da > n) throw new IllegalStateException("Der Rechner hat eine andere Fassung dieser Aufnahme");
            try (RandomAccessFile r = new RandomAccessFile(f, "r")) {
                byte[] b = new byte[STUECK];
                r.seek(da);
                while (da < n) {
                    int k = (int) Math.min(STUECK, n - da);
                    r.readFully(b, 0, k);
                    pruefe(z.frage("POST", "/aufnahme/" + id + "?ab=" + da + "&von=" + n, b, 0, k));
                    da += k;
                    anteil = (double) da / n;
                }
            }
            m = Lager.lies(c, id);      // Titel kann sich inzwischen geändert haben
            if (m == null) return;
            JSONObject e = new JSONObject().put("groesse", n).put("sha256", summe = summe(f)).put("endung", m.optString("endung")).put("titel", m.optString("titel"))
                    .put("kurs", m.optString("kurs")).put("start", m.optString("start")).put("name", m.optString("name")).put("ereignisse", m.optJSONArray("ereignisse"));
            Antwort a = z.frage("POST", "/aufnahme/" + id + "/fertig", e.toString().getBytes(StandardCharsets.UTF_8), 0, -1);
            if (a.code == 200 && a.d.optBoolean("fertig")) break;
            if (a.code == 401) throw new Getrennt();
            if (versuch >= 2) throw new IllegalStateException("Der Rechner nimmt die Aufnahme nicht an: " + a.d.optString("fehler"));
        }
        JSONObject jetztM = Lager.lies(c, id);
        boolean anders = jetztM != null && (!jetztM.optString("titel").equals(m.optString("titel")) || !jetztM.optString("kurs").equals(m.optString("kurs")));
        Lager.aendere(c, id, "status", "gesendet", "gesendet", System.currentTimeMillis(), "neu", false, "geaendert", anders, "summe", summe != null ? summe : m.optString("summe"));
        if (Lager.wahl(c).getBoolean("loeschen", true)) Lager.weg(f);
        Lager.fassung.incrementAndGet();
    }

    private static Antwort pruefe(Antwort a) throws IOException {
        if (a.code == 401) throw new Getrennt();
        if (a.code == 507) throw new IllegalStateException(a.d.optString("fehler", "Der Rechner hat keinen Platz mehr"));
        if (a.code != 200) throw new IOException(a.d.optString("fehler"));
        return a;
    }

    static String summe(File f) throws IOException {
        try (InputStream e = new FileInputStream(f)) {
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            byte[] b = new byte[1 << 18];
            for (int n; (n = e.read(b)) > 0; ) d.update(b, 0, n);
            StringBuilder s = new StringBuilder();
            for (byte x : d.digest()) s.append(String.format("%02x", x));
            return s.toString();
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }
}
