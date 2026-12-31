package de.yumosh.nokta;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Sucht neue Fassungen: mit eigenem Schlüssel direkt bei GitHub, sonst über den gekoppelten Rechner.
 * Installieren fragt Android immer selbst nach, und es nimmt nur Pakete mit derselben Signatur an.
 */
public class Aktuell extends BroadcastReceiver {
    private static final String REPO = "/Yumosh20/ymsh-nokta/releases";
    private static final long STUNDEN6 = 6 * 3600_000L;
    private static final ExecutorService faden = Executors.newSingleThreadExecutor();
    static volatile String fehler, lauf, meldung;
    static volatile double anteil;
    private static volatile JSONObject neu;      // version, groesse, sha256, adresse (fehlt, wenn der Rechner es liefert)
    private static volatile long geprueft;

    static int zahl(String v) {
        Matcher m = Pattern.compile("v?(\\d{1,3})\\.(\\d{1,2})\\.(\\d{1,2})").matcher(v);
        return m.matches() ? Integer.parseInt(m.group(1)) * 10000 + Integer.parseInt(m.group(2)) * 100 + Integer.parseInt(m.group(3)) : 0;
    }

    static JSONObject stand(Context c) throws JSONException {
        JSONObject n = neu;
        return new JSONObject().put("neu", n == null ? null : n.optString("version")).put("groesse", n == null ? 0 : n.optLong("groesse")).put("fehler", fehler).put("lauf", lauf).put("p", anteil)
                .put("geprueft", geprueft);
    }

    static void suche(Context c, boolean gleich) {
        Context a = c.getApplicationContext();
        if (!gleich && System.currentTimeMillis() - geprueft < STUNDEN6 || lauf != null) return;
        lauf = "Sucht";
        faden.execute(() -> {
            try {
                JSONObject n;
                try {
                    n = github(a);
                } catch (IOException e) {
                    if (Sender.pc(a) == null) throw e;
                    n = Sender.update(a);      // ohne Internet kann der gekoppelte Rechner das Update liefern
                }
                neu = n != null && zahl(n.optString("version")) > BuildConfig.VERSION_CODE ? n : null;
                fehler = null;
                geprueft = System.currentTimeMillis();
            } catch (IOException | JSONException | RuntimeException e) {
                fehler = e instanceof IllegalStateException ? e.getMessage() : "Gerade nicht erreichbar";
            } finally {
                lauf = null;
            }
        });
    }

    // ----- GitHub -----
    private static String basis(Context c) {
        return BuildConfig.DEBUG ? Lager.wahl(c).getString("github_basis", "https://github.com") : "https://github.com";
    }

    private static HttpURLConnection oeffne(String adresse) throws IOException {
        URL u = new URL(adresse);
        if (!u.getProtocol().equals("https") && !BuildConfig.DEBUG) throw new IOException("unsicher");
        HttpURLConnection v = (HttpURLConnection) u.openConnection();
        v.setInstanceFollowRedirects(false);
        v.setConnectTimeout(10_000);
        v.setReadTimeout(40_000);
        return v;
    }

    /** GitHub leitet auf andere Rechner um; jeder Schritt muss wieder verschlüsselt sein. */
    private static HttpURLConnection folge(String adresse) throws IOException {
        for (int i = 0; i < 6; i++) {
            HttpURLConnection v = oeffne(adresse);
            int code = v.getResponseCode();
            if (code < 300 || code >= 400) {
                if (code == 200) return v;
                v.disconnect();
                throw new IOException("Fehler " + code);
            }
            String ziel = v.getHeaderField("Location");
            v.disconnect();
            if (ziel == null) throw new IOException("Umleitung ohne Ziel");
            adresse = new URL(new URL(adresse), ziel).toString();
        }
        throw new IOException("Zu viele Umleitungen");
    }

    /** version.json der neuesten öffentlichen Veröffentlichung: ohne Schlüssel und ohne die GitHub-Schnittstelle. */
    private static JSONObject github(Context c) throws IOException, JSONException {
        HttpURLConnection v = folge(basis(c) + REPO + "/latest/download/version.json");
        try {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            try (InputStream e = v.getInputStream()) {
                byte[] b = new byte[1 << 14];
                for (int n; (n = e.read(b)) > 0 && o.size() < 1_000_000; ) o.write(b, 0, n);
            }
            JSONObject r = new JSONObject(o.toString("UTF-8"));
            JSONObject x = r.getJSONObject("dateien").optJSONObject("yumosh-Nokta.apk");
            return x == null ? null : new JSONObject().put("version", r.getString("version")).put("groesse", x.getLong("groesse")).put("sha256", x.getString("sha256"))
                    .put("adresse", basis(c) + REPO + "/download/v" + r.getString("version") + "/yumosh-Nokta.apk");
        } finally {
            v.disconnect();
        }
    }

    private static void vonGithub(Context c, JSONObject n, File f) throws IOException {
        String adresse = n.optString("adresse");
        if (!adresse.startsWith(basis(c) + REPO + "/download/")) throw new IOException("Fremde Adresse");
        HttpURLConnection v = folge(adresse);
        try (InputStream e = v.getInputStream(); FileOutputStream o = new FileOutputStream(f)) {
            kopiere(e, o, n.optLong("groesse"));
        } finally {
            v.disconnect();
        }
    }

    private static void kopiere(InputStream e, OutputStream o, long soll) throws IOException {
        byte[] b = new byte[1 << 16];
        long da = 0;
        for (int n; (n = e.read(b)) > 0; ) {
            da += n;
            if (da > soll) throw new IOException("Zu groß");
            o.write(b, 0, n);
            anteil = (double) da / soll;
        }
    }

    // ----- Installieren -----
    /** Fehlt noch das Recht, Apps zu installieren, führt das in die Einstellung dafür. */
    static Intent recht(Context c) {
        return c.getPackageManager().canRequestPackageInstalls() ? null : new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + c.getPackageName()));
    }

    static void installiere(Context c) {
        Context a = c.getApplicationContext();
        JSONObject n = neu;
        if (n == null || lauf != null) return;
        if (Aufnahme.laeuft()) throw new IllegalStateException("Während einer Aufnahme geht kein Update");
        lauf = "Lädt";
        anteil = 0;
        faden.execute(() -> {
            File f = new File(a.getCacheDir(), "update.apk");
            try {
                if (n.has("adresse")) vonGithub(a, n, f); else Sender.updateLaden(a, n.optLong("groesse"), f);
                if (!n.optString("sha256").matches("[0-9a-f]{64}") || !Sender.summe(f).equals(n.optString("sha256"))) throw new IllegalStateException("Der Download ist beschädigt");
                PackageInfo p = a.getPackageManager().getPackageArchiveInfo(f.getPath(), 0);
                if (p == null || !p.packageName.equals(a.getPackageName()) || p.getLongVersionCode() <= BuildConfig.VERSION_CODE) throw new IllegalStateException("Das ist kein passendes Update");
                if (Aufnahme.laeuft()) throw new IllegalStateException("Während einer Aufnahme geht kein Update");
                PackageInstaller i = a.getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams sp = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                sp.setAppPackageName(a.getPackageName());
                try (PackageInstaller.Session s = i.openSession(i.createSession(sp))) {
                    try (InputStream e = new FileInputStream(f); OutputStream o = s.openWrite("nokta", 0, f.length())) {
                        kopiere(e, o, f.length());
                        s.fsync(o);
                    }
                    s.commit(PendingIntent.getBroadcast(a, 3, new Intent(a, Aktuell.class), PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0)).getIntentSender());
                }
            } catch (IOException | RuntimeException e) {
                fehler = e instanceof IllegalStateException && e.getMessage() != null ? e.getMessage() : "Das Update ließ sich nicht laden";
                meldung = fehler;
            } finally {
                lauf = null;
                Lager.weg(f);
            }
        });
    }

    /** Antwort von Android auf die Installation. Der Empfänger ist nicht nach außen offen. */
    @SuppressWarnings("deprecation") @Override public void onReceive(Context c, Intent i) {
        int s = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (s == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent frage = i.getParcelableExtra(Intent.EXTRA_INTENT);
            if (frage != null) c.startActivity(frage.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } else if (s == PackageInstaller.STATUS_FAILURE_CONFLICT || s == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE) {
            meldung = "Das Update ist anders signiert als diese App";
        } else if (s != PackageInstaller.STATUS_SUCCESS && s != PackageInstaller.STATUS_FAILURE_ABORTED) {
            meldung = "Android hat das Update nicht installiert";
        }
    }

}
