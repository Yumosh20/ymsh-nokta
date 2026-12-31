package de.yumosh.nokta;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.graphics.Insets;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.media.audiofx.LoudnessEnhancer;
import android.net.Uri;
import android.os.Build;
import android.util.Base64;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Zeigt die Oberfläche (assets/index.html) und verbindet sie mit Aufnahme, Lager und Sender. */
public class MainActivity extends Activity {
    private static final int RECHT = 1, EXTERN = 2, SCAN = 3;
    private static final String SEITE = "file:///android_asset/index.html";
    private static final Pattern ZEIT = Pattern.compile("(?<!\\d)(20\\d\\d)[-_.]?(\\d\\d)[-_.]?(\\d\\d)[ T_-]+(\\d\\d)[-_.:h]?(\\d\\d)(?:[-_.:]?(\\d\\d))?(?!\\d)");
    private static final Pattern KURZ = Pattern.compile("(?<!\\d)(\\d\\d)(\\d\\d)(\\d\\d)[_ -](\\d\\d)(\\d\\d)(\\d\\d)(?!\\d)");
    private static final Set<String> ENDUNGEN = Set.of("m4a", "mp3", "wav", "flac", "ogg", "oga", "opus", "aac", "3gp", "3ga", "amr", "mp4", "webm", "mka", "wma");

    private final Handler h = new Handler(Looper.getMainLooper());
    private final ExecutorService faden = Executors.newSingleThreadExecutor();
    private final List<JSONObject> meldungen = new ArrayList<>();
    private int meldungNr;
    private WebView web;
    private volatile JSONObject koppeln;
    private volatile boolean koppelt, sucht;
    private volatile Sender.Anfrage anfrage;
    private volatile JSONArray gefunden = new JSONArray();
    private final AtomicInteger kopien = new AtomicInteger();
    private volatile String warteTitel, warteKurs;
    private MediaPlayer spieler;
    private LoudnessEnhancer lauter;
    private AudioFocusRequest ton;
    private final Ruf ruf = new Ruf();
    private String spielt;

    // ----- Fenster -----
    @Override protected void onCreate(Bundle alt) {
        super.onCreate(alt);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.grund));
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setAllowContentAccess(false);
        s.setTextZoom(100);          // die Größe regelt der eigene Schieber
        s.setBlockNetworkLoads(true);
        web.addJavascriptInterface(new Bruecke(), "Nokta");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r) { return true; }
        });
        FrameLayout f = new FrameLayout(this);
        f.setBackgroundColor(getColor(R.color.grund));
        f.addView(web);
        f.setOnApplyWindowInsetsListener((v, i) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets x = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(x.left, x.top, x.right, x.bottom);
                return WindowInsets.CONSUMED;
            }
            v.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(), i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom());
            return i.consumeSystemWindowInsets();
        });
        setContentView(f);
        web.loadUrl(SEITE);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);      // die Lautstärketasten meinen hier immer die Wiedergabe
        if (Build.VERSION.SDK_INT >= 33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0, this::zurueck);
        faden.execute(() -> Lager.aufraeumen(getApplicationContext(), Aufnahme.laufendeId()));
        if (alt == null) eingang(getIntent());
    }

    @SuppressWarnings("deprecation") @Override public void onBackPressed() { zurueck(); }

    private void zurueck() {
        web.evaluateJavascript("window.zurueck ? zurueck() : false", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); eingang(i); }

    @Override protected void onResume() {
        super.onResume();
        web.onResume();
        SendeJob.plane(this);
        Sender.los(this, null);
        Aktuell.suche(this, false);
        ruf.an(this, r -> h.post(() -> paare(r)));
    }

    @Override protected void onPause() { super.onPause(); web.onPause(); ruf.aus(); }

    @Override protected void onDestroy() {
        spielerAus();
        faden.shutdown();
        web.destroy();
        super.onDestroy();
    }

    private void melde(String text, boolean ernst) {
        synchronized (meldungen) {
            try {
                meldungen.add(new JSONObject().put("nr", ++meldungNr).put("text", text).put("ernst", ernst));
            } catch (JSONException ignored) { }
            if (meldungen.size() > 10) meldungen.remove(0);
        }
    }

    // ----- Teilen und Koppeln von außen -----
    private void eingang(Intent i) {
        if (i == null || i.getAction() == null || (i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return;
        List<Uri> l = new ArrayList<>();
        switch (i.getAction()) {
            case Intent.ACTION_VIEW:
                try { koppeln = Sender.deute(i.getDataString()); } catch (JSONException | IllegalArgumentException e) { melde("Der Verbindungscode ist ungültig", true); }
                return;
            case Intent.ACTION_SEND: l.add(i.getParcelableExtra(Intent.EXTRA_STREAM)); break;
            case Intent.ACTION_SEND_MULTIPLE: { List<Uri> m = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM); if (m != null) l.addAll(m); break; }
            default: return;
        }
        for (Uri u : l) hole(u, "Geteilt");
    }

    private void hole(Uri u, String woher) {
        // Nur fremde Inhalte: sonst könnte eine andere App uns unsere eigenen Dateien unterschieben
        if (u == null || !"content".equals(u.getScheme()) || "de.yumosh.nokta.datei".equals(u.getAuthority())) { melde("Diese App hat keine lesbare Audiodatei übergeben", true); return; }
        kopien.incrementAndGet();
        String typ = getContentResolver().getType(u);
        faden.execute(() -> {
            File f = null;
            try {
                String name = "", id = Lager.neueId();
                long geaendert = 0;
                try (Cursor c = getContentResolver().query(u, null, null, null, null)) {
                    if (c != null && c.moveToFirst()) for (int k = 0; k < c.getColumnCount(); k++) switch (c.getColumnName(k)) {
                        case "_display_name": name = c.getString(k) == null ? "" : c.getString(k); break;
                        case "last_modified": geaendert = Math.max(geaendert, c.getLong(k)); break;
                        case "date_modified": geaendert = Math.max(geaendert, c.getLong(k) * 1000); break;
                        default:
                    }
                } catch (RuntimeException ignored) { }
                String e = endung(name, typ);
                f = new File(Lager.ordner(this), id + "." + e);
                try (InputStream ein = getContentResolver().openInputStream(u); FileOutputStream aus = new FileOutputStream(f)) {
                    if (ein == null) throw new IOException("leer");
                    byte[] b = new byte[1 << 17];
                    for (int n; (n = ein.read(b)) > 0; ) {
                        aus.write(b, 0, n);
                        if (f.getParentFile().getUsableSpace() < 80_000_000L) throw new IOException("Kein Platz mehr auf dem Handy");
                    }
                    aus.getFD().sync();
                }
                double d = Lager.dauer(f);
                if (f.length() < 200 || d <= 0) throw new IOException("Die Datei enthält keinen lesbaren Ton");
                String summe = Sender.summe(f);
                JSONObject alt = Lager.gleiche(this, summe);
                if (alt != null) {      // schon einmal geteilt: kein zweiter Eintrag, nichts geht von selbst noch einmal raus
                    boolean fort = !Lager.ton(this, alt).exists(), dort = alt.optString("status").equals("gesendet");
                    if (fort && !f.renameTo(Lager.ton(this, alt))) throw new IOException("Kein Platz mehr auf dem Handy");
                    if (!fort) Lager.weg(f);
                    f = null;
                    Lager.fassung.incrementAndGet();
                    melde(dort ? "Schon übertragen. Mit dem Pfeil neben der Aufnahme schickst du sie noch einmal." : "Diese Aufnahme ist schon in der Liste", false);
                    return;
                }
                long jetzt = System.currentTimeMillis();
                if (geaendert < 946684800000L || geaendert > jetzt) geaendert = jetzt;
                String start = ausName(name);
                if (start == null) start = Instant.ofEpochMilli(geaendert - (long) (d * 1000)).atZone(ZoneId.systemDefault()).truncatedTo(ChronoUnit.SECONDS).toOffsetDateTime().toString();
                Lager.schreibe(this, new JSONObject().put("id", id).put("endung", e).put("name", name).put("titel", "").put("kurs", "").put("start", start).put("angelegt", jetzt)
                        .put("dauer", d).put("groesse", f.length()).put("status", "fertig").put("quelle", woher).put("summe", summe).put("ereignisse", new JSONArray()));
                f = null;
                melde("Übernommen: " + (name.isEmpty() ? "Aufnahme" : name), false);
            } catch (IOException | JSONException | RuntimeException x) {
                if (f != null) Lager.weg(f);
                melde(x instanceof IOException && x.getMessage() != null && x.getMessage().matches("(Kein|Die).*") ? x.getMessage() : "Die Datei ließ sich nicht übernehmen", true);
            } finally {
                kopien.decrementAndGet();
                SendeJob.plane(this);
                Sender.los(this, null);
            }
        });
    }

    private static String endung(String name, String typ) {
        int p = name.lastIndexOf('.');
        String e = p < 0 ? "" : name.substring(p + 1).toLowerCase(Locale.ROOT);
        if (ENDUNGEN.contains(e)) return e;
        String t = typ == null ? "" : typ;
        return t.contains("ogg") || t.contains("opus") ? "ogg" : t.contains("mpeg") ? "mp3" : t.contains("wav") ? "wav" : t.contains("amr") ? "amr" : t.contains("3gp") ? "3gp" : t.contains("aac") ? "aac" : t.contains("flac") ? "flac" : "m4a";
    }

    static String ausName(String name) {
        for (Pattern p : new Pattern[]{ZEIT, KURZ}) {
            Matcher m = p.matcher(name);
            if (m.find()) try {
                int j = Integer.parseInt(m.group(1));
                return LocalDateTime.of(j < 100 ? j + 2000 : j, Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)), Integer.parseInt(m.group(4)), Integer.parseInt(m.group(5)),
                        m.group(6) == null ? 0 : Integer.parseInt(m.group(6))).atZone(ZoneId.systemDefault()).toOffsetDateTime().toString();
            } catch (RuntimeException ignored) { }
        }
        return null;
    }

    // ----- Aufnehmen -----
    private void starte(String titel, String kurs) {
        warteTitel = titel;
        warteKurs = kurs;
        List<String> l = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) l.add(Manifest.permission.RECORD_AUDIO);
        // Nur einmal zusammen mit dem Mikrofon fragen. Ohne Benachrichtigung läuft die Aufnahme trotzdem.
        if (Build.VERSION.SDK_INT >= 33 && !Lager.wahl(this).getBoolean("gefragt", false) && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) l.add(Manifest.permission.POST_NOTIFICATIONS);
        if (l.isEmpty()) { Aufnahme.befehl(this, Aufnahme.START, titel, kurs); return; }
        Lager.wahl(this).edit().putBoolean("gefragt", true).apply();
        requestPermissions(l.toArray(new String[0]), RECHT);
    }

    @Override public void onRequestPermissionsResult(int nr, String[] p, int[] r) {
        if (nr != RECHT || p.length == 0) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) Aufnahme.befehl(this, Aufnahme.START, warteTitel, warteKurs);
        else melde("Ohne Mikrofonrecht geht es nicht. Du kannst es in den Android-Einstellungen unter Apps, ymshNokta, Berechtigungen erlauben.", true);
    }

    private void extern() {
        String paket = Lager.wahl(this).getString("extern", "");
        Intent i = new Intent(MediaStore.Audio.Media.RECORD_SOUND_ACTION);
        try {
            if (paket.isEmpty()) {
                startActivityForResult(Intent.createChooser(i, "Aufnehmen mit"), EXTERN);
            } else if (!getPackageManager().queryIntentActivities(i.setPackage(paket), 0).isEmpty()) {
                startActivityForResult(i, EXTERN);
            } else {
                Intent s = getPackageManager().getLaunchIntentForPackage(paket);
                if (s == null) { melde("Die gewählte App ist nicht mehr installiert", true); return; }
                startActivity(s);
            }
        } catch (ActivityNotFoundException | SecurityException e) {
            melde("Die App lässt sich so nicht öffnen. Nimm dort auf und teile die Aufnahme mit ymshNokta.", true);
        }
    }

    @Override protected void onActivityResult(int nr, int ergebnis, Intent d) {
        if (nr == SCAN && ergebnis == RESULT_OK && d != null) {
            try { koppeln = Sender.deute(d.getStringExtra(Scanner.ERGEBNIS)); } catch (JSONException | IllegalArgumentException e) { melde("Das ist kein Verbindungscode von ymshNokta", true); }
        }
        if (nr == EXTERN && ergebnis == RESULT_OK && d != null && d.getData() != null) hole(d.getData(), "Extern");
    }

    // ----- Anhören -----
    private void spielerAus() {
        if (lauter != null) lauter.release();
        lauter = null;
        if (ton != null) getSystemService(AudioManager.class).abandonAudioFocusRequest(ton);
        ton = null;
        if (spieler != null) spieler.release();
        spieler = null;
        spielt = null;
    }

    private void spiele(String id) {
        if (id.equals(spielt) && spieler != null) {
            if (spieler.isPlaying()) spieler.pause(); else { hoerbar(); spieler.start(); }
            return;
        }
        spielerAus();
        JSONObject m = Lager.lies(this, id);
        if (m == null || Aufnahme.laeuft()) return;
        try {
            MediaPlayer p = new MediaPlayer();
            spieler = p;
            spielt = id;
            AudioAttributes art = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build();
            p.setAudioAttributes(art);
            p.setDataSource(Lager.ton(this, m).getPath());
            ton = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT).setAudioAttributes(art)
                    .setOnAudioFocusChangeListener(w -> { if (w < 0 && spieler == p && p.isPlaying()) p.pause(); }, h).build();
            p.setOnErrorListener((x, a, b) -> { spielerAus(); melde("Die Aufnahme lässt sich hier nicht abspielen", true); return true; });
            p.setOnCompletionListener(x -> x.seekTo(0));
            p.setOnPreparedListener(x -> {
                verstaerke(x, id);
                hoerbar();
                x.start();
            });
            p.prepareAsync();
        } catch (IOException | RuntimeException e) {
            spielerAus();
            melde("Die Aufnahme lässt sich hier nicht abspielen", true);
        }
    }

    /** Sprache aus dem Handymikrofon ist oft sehr leise. Gehoben wird nur beim Abhören, die Datei bleibt. */
    private void verstaerke(MediaPlayer p, String id) {
        try {
            JSONArray w = Welle.hole(this, id).getJSONArray("werte");
            if (w.length() == 0) return;
            int[] v = new int[w.length()];
            for (int i = 0; i < v.length; i++) v[i] = w.getInt(i);
            Arrays.sort(v);
            int spitze = v[(int) ((v.length - 1) * .99)];
            if (spitze < 1) return;
            int mb = (int) Math.min(2000, Math.max(0, 100 * (-3 - 20 * Math.log10(spitze / 255.0))));
            lauter = new LoudnessEnhancer(p.getAudioSessionId());
            lauter.setTargetGain(mb);
            lauter.setEnabled(true);
        } catch (JSONException | RuntimeException ignored) { }      // dann eben ohne
    }

    private void hoerbar() {
        AudioManager a = getSystemService(AudioManager.class);
        if (ton != null) a.requestAudioFocus(ton);
        if (a.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) melde("Die Medienlautstärke ist aus. Mit den Lautstärketasten lauter stellen.", true);
    }

    // ----- Koppeln ohne QR-Code -----
    private void paare(JSONObject r) {
        if (anfrage != null || koppeln != null || isDestroyed()) return;
        Sender.Anfrage a = anfrage = new Sender.Anfrage();
        a.name = r.optString("name");
        new Thread(() -> {
            try {
                a.frage(getApplicationContext(), r);
                if (a.abbruch) a.weg();
            } catch (IOException | JSONException | RuntimeException e) {
                if (anfrage == a && !a.abbruch) { anfrage = null; melde(e.getMessage() == null ? "Verbinden hat nicht geklappt" : e.getMessage(), true); }
            }
        }).start();
    }

    // ----- Brücke zur Oberfläche -----
    private JSONObject spielstand = new JSONObject();

    private final class Bruecke {
        @JavascriptInterface public String rufe(String was, String json) {
            try {
                return new JSONObject().put("wert", tue(was, new JSONObject(json))).toString();
            } catch (JSONException | RuntimeException e) {
                return "{\"fehler\":" + JSONObject.quote(e.getMessage() == null ? "Interner Fehler" : e.getMessage()) + "}";
            }
        }
    }

    private Object tue(String was, JSONObject d) throws JSONException {
        SharedPreferences w = Lager.wahl(this);
        String id = d.optString("id");
        switch (was) {
            case "stand": {
                String f = Aufnahme.fehler, g = Sender.meldung, q = Aktuell.meldung;
                if (q != null) { Aktuell.meldung = null; melde(q, true); }
                if (g != null) { Sender.meldung = null; melde(g, false); }
                if (f != null) { Aufnahme.fehler = null; melde(f, true); }
                JSONObject pc = Sender.pc(this), k = koppeln, s = new JSONObject();
                s.put("aufnahme", Aufnahme.stand()).put("fassung", Lager.fassung.get()).put("groesse", w.getInt("groesse", 100)).put("aufnehmen", w.getString("aufnehmen", "intern"));
                s.put("extern", w.getString("extern", "")).put("externName", name(w.getString("extern", ""))).put("mikrofon", w.getString("mikrofon", ""));
                s.put("loeschen", w.getBoolean("loeschen", true)).put("fragen", w.getBoolean("fragen", true)).put("hinweis_gelesen", w.getBoolean("hinweis_gelesen", false)).put("version", BuildConfig.VERSION_NAME);
                if (pc != null) s.put("pc", new JSONObject().put("name", pc.optString("name")).put("fehler", Sender.fehler).put("sucht", Sender.sucht).put("sendet", Sender.jetzt).put("p", Sender.anteil));
                if (k != null) s.put("koppeln", new JSONObject().put("name", k.optString("name")).put("laeuft", koppelt));
                Sender.Anfrage af = anfrage;
                if (af != null) s.put("anfrage", new JSONObject().put("name", af.name).put("zahl", af.zahl).put("wartet", af.bestaetigt));
                s.put("rechner", gefunden).put("eigenname", Sender.eigenname(this));
                if (kopien.get() > 0) s.put("kopiert", kopien.get());
                h.post(() -> {
                    try {
                        MediaPlayer p = spieler;
                        spielstand = p == null ? new JSONObject() : new JSONObject().put("id", spielt).put("t", p.getCurrentPosition() / 1000.0).put("an", p.isPlaying());
                    } catch (JSONException | IllegalStateException ignored) { }
                });
                s.put("spieler", spielstand).put("update", Aktuell.stand(this));
                synchronized (meldungen) { s.put("meldungen", new JSONArray(meldungen)); }
                return s;
            }
            case "liste": {
                List<JSONObject> l = Lager.liste(this);
                for (JSONObject m : l) m.put("da", Lager.ton(this, m).exists());
                return new JSONArray(l);
            }
            case "tippen": h.post(() -> web.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)); return true;
            case "welle": return Welle.hole(this, id);
            case "erledigt": for (String i : ids(d)) Lager.aendere(this, i, "erledigt", d.getBoolean("an")); return true;
            case "start": h.post(() -> { spielerAus(); starte(d.optString("titel"), d.optString("kurs")); }); merkeKurs(w, d.optString("kurs")); return true;
            case "stopp": Aufnahme.befehl(this, Aufnahme.STOPP, null, null); return true;
            case "pause": Aufnahme.befehl(this, d.getBoolean("an") ? Aufnahme.PAUSE : Aufnahme.WEITER, null, null); return true;
            case "extern": h.post(this::extern); return true;
            case "aendern": {
                JSONObject alt = Lager.lies(this, id);
                if (alt == null) return false;
                boolean neu = d.has("titel") && !d.getString("titel").trim().equals(alt.optString("titel")) || d.has("kurs") && !d.getString("kurs").trim().equals(alt.optString("kurs"));
                if (d.has("titel")) Lager.aendere(this, id, "titel", d.getString("titel").trim());
                if (d.has("kurs")) { Lager.aendere(this, id, "kurs", d.getString("kurs").trim()); merkeKurs(w, d.getString("kurs")); }
                if (neu && alt.optString("status").equals("gesendet")) { Lager.aendere(this, id, "geaendert", true); SendeJob.plane(this); Sender.los(this, null); }
                return true;
            }
            case "kurse": return new JSONArray(w.getString("kurse", "[]"));
            case "pckurse": Sender.holeKurse(this); return new JSONObject(w.getString("pckurse", "{}"));
            case "loeschen":
                for (String i : ids(d)) {
                    if (i.equals(Aufnahme.laufendeId())) throw new IllegalStateException("Diese Aufnahme läuft noch");
                    if (i.equals(Sender.jetzt)) throw new IllegalStateException("Diese Aufnahme wird gerade übertragen");
                    h.post(() -> { if (i.equals(spielt)) spielerAus(); });
                    Lager.loesche(this, i);
                }
                return true;
            case "teilen": {
                JSONObject m = Lager.lies(this, id);
                if (m == null || !Lager.ton(this, m).exists()) throw new IllegalStateException("Die Datei liegt nicht mehr auf dem Handy");
                Uri u = Datei.fuer(m);
                Intent i = new Intent(Intent.ACTION_SEND).setType(Lager.mime(m.optString("endung"))).putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                i.setClipData(ClipData.newRawUri("", u));
                h.post(() -> startActivity(Intent.createChooser(i, null)));
                return true;
            }
            case "senden":
                for (String i : ids(d)) {
                    JSONObject m = Lager.lies(this, i);
                    if (m == null || !m.optString("status").equals("gesendet")) continue;
                    if (!Lager.ton(this, m).exists()) throw new IllegalStateException("Die Datei liegt nicht mehr auf dem Handy");
                    Lager.aendere(this, i, "status", "fertig", "neu", true);
                }
                SendeJob.plane(this);
                Sender.los(this, null);
                return true;
            case "spiele": h.post(() -> spiele(id)); return true;
            case "springe": h.post(() -> { if (spieler != null) spieler.seekTo((int) (d.optDouble("t") * 1000)); }); return true;
            case "einstellen": {
                SharedPreferences.Editor e = w.edit();
                if (d.has("groesse")) e.putInt("groesse", Math.min(200, Math.max(60, d.getInt("groesse"))));
                if (d.has("eigenname")) e.putString("eigenname", d.getString("eigenname").replaceAll("[^\\p{L}\\p{N}_ .()+-]", "").trim());
                for (String k : new String[]{"aufnehmen", "extern", "mikrofon"}) if (d.has(k)) e.putString(k, d.getString(k));
                for (String k : new String[]{"loeschen", "hinweis_gelesen", "fragen"}) if (d.has(k)) e.putBoolean(k, d.getBoolean(k));
                e.apply();
                return true;
            }
            case "mikrofone": return Aufnahme.mikrofone(this);
            case "apps": return apps();
            case "suche": {
                if (sucht) return false;
                sucht = true;
                String auch = BuildConfig.DEBUG ? d.optString("auch", null) : null;
                new Thread(() -> {
                    try { gefunden = Sender.rechner(getApplicationContext(), auch); } catch (JSONException | RuntimeException ignored) { }
                    sucht = false;
                }).start();
                return true;
            }
            case "paare": {
                JSONObject r = new JSONObject(d.toString());
                h.post(() -> paare(r));
                return true;
            }
            case "qrtest":      // nur in der Testfassung: der Emulator hat keine Kamera, die auf einen Bildschirm zeigt
                return BuildConfig.DEBUG ? Scanner.entziffere(Base64.decode(d.getString("bild"), Base64.DEFAULT), d.getInt("w"), d.getInt("w"), d.getInt("h")) : null;
            case "scannen": h.post(() -> startActivityForResult(new Intent(this, Scanner.class), SCAN)); return true;
            case "gleich": {
                Sender.Anfrage a = anfrage;
                if (a == null || a.zahl == null || a.bestaetigt) return false;
                if (!d.getBoolean("an")) { a.abbruch = true; anfrage = null; new Thread(a::weg).start(); return true; }
                a.bestaetigt = true;
                new Thread(() -> {
                    try {
                        if (a.warte(getApplicationContext())) { melde("Verbunden mit " + a.name, false); Sender.los(this, null); }
                    } catch (IOException | JSONException | RuntimeException e) {
                        melde(e.getMessage() == null ? "Verbinden hat nicht geklappt" : e.getMessage(), true);
                    } catch (InterruptedException ignored) { }
                    if (anfrage == a) anfrage = null;
                }).start();
                return true;
            }
            case "abbrechen": {
                Sender.Anfrage a = anfrage;
                if (a != null) { a.abbruch = true; anfrage = null; new Thread(a::weg).start(); }
                return true;
            }
            case "link": koppeln = Sender.deute(d.getString("link")); return true;
            case "koppeln": {
                JSONObject k = koppeln;
                if (k == null || koppelt) return false;
                if (!d.getBoolean("an")) { koppeln = null; return true; }
                koppelt = true;
                new Thread(() -> {
                    try {
                        Sender.kopple(getApplicationContext(), new JSONObject(k.toString()));
                        melde("Verbunden mit " + k.optString("name"), false);
                        koppeln = null;
                    } catch (IOException | JSONException | RuntimeException e) {
                        melde(e.getMessage() == null ? "Verbinden hat nicht geklappt" : e.getMessage(), true);
                        if (e instanceof IllegalArgumentException) koppeln = null;
                    } finally {
                        koppelt = false;
                    }
                    Sender.los(this, null);
                }).start();
                return true;
            }
            case "trennen": w.edit().remove("pc").apply(); Sender.fehler = null; SendeJob.plane(this); return true;
            case "update_suchen": Aktuell.suche(this, true); return true;
            case "update_basis": if (BuildConfig.DEBUG) w.edit().putString("github_basis", d.getString("basis")).apply(); return BuildConfig.DEBUG;
            case "github": {
                String url = "https://github.com/Yumosh20/ymsh-nokta" + (d.optString("was").equals("apk") ? "/releases/latest/download/yumosh-Nokta.apk" : "");
                h.post(() -> imBrowser(url));
                return true;
            }
            case "update": {
                Intent i = Aktuell.recht(this);
                if (i == null) { Aktuell.installiere(this); return true; }
                h.post(() -> startActivity(i));
                return false;
            }
            case "nochmal": Sender.los(this, null); return true;
            default: throw new IllegalArgumentException("Unbekannt: " + was);
        }
    }

    /** Ausdrücklich im Browser: nur dort ist man für das private Repository angemeldet und kann die APK laden. */
    private void imBrowser(String url) {
        Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url)), nur = new Intent(Intent.ACTION_VIEW, Uri.parse("https://example.com")).addCategory(Intent.CATEGORY_BROWSABLE);
        i.setSelector(nur);
        try { startActivity(i); }
        catch (android.content.ActivityNotFoundException e) { melde("Kein Browser gefunden", true); }
    }

    /** Eine Kennung unter „id“ oder mehrere unter „ids“ */
    private static List<String> ids(JSONObject d) throws JSONException {
        List<String> l = new ArrayList<>();
        JSONArray a = d.optJSONArray("ids");
        if (a == null) l.add(d.optString("id"));
        else for (int i = 0; i < a.length(); i++) l.add(a.getString(i));
        return l;
    }

    private static synchronized void merkeKurs(SharedPreferences w, String kurs) throws JSONException {
        kurs = kurs.trim();
        if (kurs.isEmpty()) return;
        JSONArray alt = new JSONArray(w.getString("kurse", "[]")), neu = new JSONArray().put(kurs);
        for (int i = 0; i < alt.length() && neu.length() < 30; i++) if (!alt.getString(i).equals(kurs)) neu.put(alt.getString(i));
        w.edit().putString("kurse", neu.toString()).apply();
    }

    private String name(String paket) {
        if (paket.isEmpty()) return "";
        try {
            return getPackageManager().getApplicationLabel(getPackageManager().getApplicationInfo(paket, 0)).toString();
        } catch (PackageManager.NameNotFoundException e) {
            return "";
        }
    }

    /** Alle Apps mit Startsymbol. „direkt“ heißt: gibt die Aufnahme von selbst zurück. */
    private JSONArray apps() throws JSONException {
        PackageManager p = getPackageManager();
        Set<String> direkt = new HashSet<>(), da = new HashSet<>();
        for (ResolveInfo r : p.queryIntentActivities(new Intent(MediaStore.Audio.Media.RECORD_SOUND_ACTION), 0)) direkt.add(r.activityInfo.packageName);
        List<JSONObject> l = new ArrayList<>();
        for (ResolveInfo r : p.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) {
            ActivityInfo a = r.activityInfo;
            if (!a.packageName.equals(getPackageName()) && da.add(a.packageName))
                l.add(new JSONObject().put("paket", a.packageName).put("name", a.applicationInfo.loadLabel(p).toString()).put("direkt", direkt.contains(a.packageName)));
        }
        l.sort((x, y) -> x.optBoolean("direkt") != y.optBoolean("direkt") ? (x.optBoolean("direkt") ? -1 : 1) : x.optString("name").compareToIgnoreCase(y.optString("name")));
        return new JSONArray(l);
    }
}
