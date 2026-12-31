package de.yumosh.nokta;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.media.AudioRecordingConfiguration;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.List;
import java.util.Locale;

/** Nimmt im Hintergrund auf, auch bei ausgeschaltetem Bildschirm. Opus in Ogg bleibt auch nach einem Absturz lesbar. */
public class Aufnahme extends Service {
    static final String START = "start", STOPP = "stopp", PAUSE = "pause", WEITER = "weiter";
    private static final int NR = 1;
    private static final String KANAL = "aufnahme";
    private static volatile Aufnahme ich;
    static volatile String fehler;

    private HandlerThread faden;
    private Handler h;
    private Rekorder rek;
    private PowerManager.WakeLock wach;
    private String id, hinweis = "";
    private File datei;
    private boolean pause, stumm;
    private int spitze, leer;
    private long letzterTon;

    // ----- Von außen -----
    static boolean laeuft() { return ich != null && ich.id != null; }

    static String laufendeId() { Aufnahme a = ich; return a == null ? null : a.id; }

    static void befehl(Context c, String was, String titel, String kurs) {
        Intent i = new Intent(c, Aufnahme.class).setAction(was).putExtra("titel", titel).putExtra("kurs", kurs);
        if (was.equals(START)) { fehler = null; c.startForegroundService(i); } else if (laeuft()) c.startService(i);
    }

    static JSONObject stand() throws JSONException {
        Aufnahme a = ich;
        if (a == null) return null;
        synchronized (a) {
            if (a.id == null) return null;
            int p = Math.max(a.miss(), a.spitze);
            a.spitze = 0;
            return new JSONObject().put("id", a.id).put("zeit", a.zeit()).put("pause", a.pause).put("pegel", p / 32767.0).put("hinweis", a.hinweis);
        }
    }

    // ----- Dienst -----
    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        faden = new HandlerThread("aufnahme");
        faden.start();
        h = new Handler(faden.getLooper());
        NotificationChannel k = new NotificationChannel(KANAL, "Laufende Aufnahme", NotificationManager.IMPORTANCE_LOW);
        k.setShowBadge(false);
        getSystemService(NotificationManager.class).createNotificationChannel(k);
    }

    @Override public int onStartCommand(Intent i, int flags, int nr) {
        String was = i == null ? "" : String.valueOf(i.getAction());
        if (was.equals(START)) {
            try {
                startForeground(NR, meldung(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            } catch (RuntimeException e) {       // Mikrofonrecht fehlt oder die App ist nicht im Vordergrund
                fehler = "Android erlaubt die Aufnahme gerade nicht";
                stopSelf();
                return START_NOT_STICKY;
            }
            if (id == null) los(i.getStringExtra("titel"), i.getStringExtra("kurs"));
        } else if (id == null) {
            stopSelf();
        } else if (was.equals(STOPP)) {
            ende(null);
        } else if (was.equals(PAUSE) || was.equals(WEITER)) {
            halte(was.equals(PAUSE));
        }
        return START_NOT_STICKY;
    }

    @Override public void onDestroy() {
        if (id != null) ende("Android hat die Aufnahme beendet");
        faden.quitSafely();
        if (ich == this) ich = null;
    }

    private synchronized double zeit() {
        return rek == null ? 0 : rek.zeit();
    }

    private synchronized int miss() {
        return rek == null || pause ? 0 : rek.pegel();
    }

    private void los(String titel, String kurs) {
        String neu = Lager.neueId();
        File f = new File(Lager.ordner(this), neu + ".ogg");
        Rekorder r = new Rekorder(f, mikrofon(this, Lager.wahl(this).getString("mikrofon", "")), h::post, new AudioManager.AudioRecordingCallback() {
            @Override public void onRecordingConfigChanged(List<AudioRecordingConfiguration> l) {
                boolean s = false;
                for (AudioRecordingConfiguration k : l) s |= k.isClientSilenced();
                stummgeschaltet(s);
            }
        }, grund -> h.post(() -> ende(grund)));
        try {
            if (f.getParentFile().getUsableSpace() < 300_000_000L) throw new IOException("Zu wenig Speicher frei (unter 300 MB)");
            Lager.schreibe(this, new JSONObject().put("id", neu).put("endung", "ogg").put("titel", leer(titel)).put("kurs", leer(kurs)).put("start", Lager.jetzt())
                    .put("angelegt", System.currentTimeMillis()).put("dauer", 0).put("status", "aufnahme").put("ereignisse", new JSONArray()));
            r.los();
        } catch (IOException | JSONException | RuntimeException e) {
            Lager.loesche(this, neu);
            Lager.weg(f);
            fehler = e instanceof IOException && e.getMessage() != null ? e.getMessage() : "Das Mikrofon lässt sich nicht öffnen";
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return;
        }
        synchronized (this) {
            rek = r; id = neu; datei = f; pause = false; stumm = false; hinweis = ""; leer = 0;
            letzterTon = SystemClock.elapsedRealtime();
        }
        ich = this;
        wach = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "nokta:aufnahme");
        wach.setReferenceCounted(false);
        wach.acquire(24 * 3600_000L);
        melde();
        h.postDelayed(takt, 5000);
    }

    /** Alle 5 s: Stand sichern, Speicher und Ton prüfen. */
    private final Runnable takt = new Runnable() {
        @Override public void run() {
            String i = id;
            if (i == null) return;
            int p = miss();
            synchronized (Aufnahme.this) {
                spitze = Math.max(spitze, p);
                if (p > 0 || pause) letzterTon = SystemClock.elapsedRealtime();
                if (!stumm) hinweis = !pause && SystemClock.elapsedRealtime() - letzterTon > 14_000 ? "Es kommt kein Ton vom Mikrofon an" : "";
            }
            if (++leer % 3 == 0) Lager.aendere(Aufnahme.this, i, "dauer", zeit());
            if (datei.getParentFile().getUsableSpace() < 80_000_000L) { ende("Speicher voll, Aufnahme gesichert und beendet"); return; }
            h.postDelayed(this, 5000);
        }
    };

    private void stummgeschaltet(boolean s) {
        String i = id;
        synchronized (this) {
            if (i == null || s == stumm) return;
            stumm = s;
            hinweis = s ? "Eine andere App oder ein Anruf benutzt gerade das Mikrofon" : "";
        }
        Lager.ereignis(this, i, zeit(), s ? "Mikrofon von anderer App oder Anruf belegt" : "Mikrofon wieder frei");
        melde();
    }

    private void halte(boolean an) {
        synchronized (this) {
            if (rek == null || an == pause) return;
            rek.halte(an);
            letzterTon = SystemClock.elapsedRealtime();
            pause = an;
        }
        melde();
    }

    private void ende(String grund) {
        String i;
        Rekorder r;
        double d;
        synchronized (this) {
            if (id == null) return;
            d = zeit(); i = id; r = rek; id = null;
        }
        h.removeCallbacks(takt);
        r.ende();
        synchronized (this) { rek = null; }
        d = Math.max(d, r.zeit());
        if (datei.length() < 200) {
            Lager.loesche(this, i);
            fehler = grund != null ? grund : "Die Aufnahme war zu kurz";
        } else {
            double genau = Lager.dauer(datei);
            Lager.aendere(this, i, "status", "fertig", "dauer", genau > 0 ? genau : d, "groesse", datei.length());
            if (r.gefuellt > 1) Lager.ereignis(this, i, d, String.format(Locale.GERMANY, "Insgesamt %.0f s ohne Ton vom Mikrofon, dort ist Stille", r.gefuellt));
            if (grund != null) { Lager.ereignis(this, i, d, grund); fehler = grund; }
        }
        if (wach != null) wach.release();
        ich = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
        SendeJob.plane(this);
        Sender.los(this, null);
    }

    // ----- Benachrichtigung -----
    private PendingIntent knopf(String was) {
        return PendingIntent.getService(this, was.hashCode(), new Intent(this, Aufnahme.class).setAction(was), PendingIntent.FLAG_IMMUTABLE);
    }

    private Notification meldung() {
        Notification.Builder b = new Notification.Builder(this, KANAL).setSmallIcon(R.drawable.punkt).setColor(0xfff0524f).setOngoing(true)
                .setContentTitle(pause ? "Aufnahme pausiert" : "Aufnahme läuft").setCategory(Notification.CATEGORY_SERVICE)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE));
        if (!hinweis.isEmpty()) b.setContentText(hinweis);
        if (!pause) b.setUsesChronometer(true).setShowWhen(true).setWhen(System.currentTimeMillis() - (long) (zeit() * 1000)); else b.setShowWhen(false);
        b.addAction(new Notification.Action.Builder(null, pause ? "Weiter" : "Pause", knopf(pause ? WEITER : PAUSE)).build());
        b.addAction(new Notification.Action.Builder(null, "Stopp", knopf(STOPP)).build());
        if (Build.VERSION.SDK_INT >= 31) b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return b.build();
    }

    private void melde() {
        if (id != null) getSystemService(NotificationManager.class).notify(NR, meldung());
    }

    // ----- Mikrofone -----
    private static String leer(String s) { return s == null ? "" : s.trim(); }

    static String kennung(AudioDeviceInfo g) { return g.getType() + "|" + g.getProductName() + "|" + g.getAddress(); }

    private static AudioDeviceInfo mikrofon(Context c, String k) {
        if (!k.isEmpty()) for (AudioDeviceInfo g : c.getSystemService(AudioManager.class).getDevices(AudioManager.GET_DEVICES_INPUTS)) if (kennung(g).equals(k)) return g;
        return null;       // Standard, auch wenn das gewählte Mikrofon gerade fehlt
    }

    static JSONArray mikrofone(Context c) throws JSONException {
        JSONArray a = new JSONArray();
        for (AudioDeviceInfo g : c.getSystemService(AudioManager.class).getDevices(AudioManager.GET_DEVICES_INPUTS)) {
            String n;
            switch (g.getType()) {
                case AudioDeviceInfo.TYPE_BUILTIN_MIC:
                    n = "Handy" + (g.getAddress().isEmpty() ? "" : g.getAddress().equals("bottom") ? " (unten)" : g.getAddress().equals("back") ? " (hinten)" : " (" + g.getAddress() + ")"); break;
                case AudioDeviceInfo.TYPE_WIRED_HEADSET: n = "Kabel-Headset"; break;
                case AudioDeviceInfo.TYPE_USB_DEVICE: case AudioDeviceInfo.TYPE_USB_HEADSET: case AudioDeviceInfo.TYPE_USB_ACCESSORY: n = "USB: " + g.getProductName(); break;
                case AudioDeviceInfo.TYPE_BLE_HEADSET: n = "Bluetooth: " + g.getProductName(); break;
                default: continue;      // Telefonie, Radio und älteres Bluetooth liefern so keinen brauchbaren Ton
            }
            a.put(new JSONObject().put("id", kennung(g)).put("name", n));
        }
        return a;
    }
}
