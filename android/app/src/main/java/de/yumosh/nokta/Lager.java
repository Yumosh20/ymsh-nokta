package de.yumosh.nokta;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.MediaMetadataRetriever;
import android.util.AtomicFile;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;

/** Aufnahmen auf dem Handy: je Aufnahme eine Tondatei und daneben eine JSON-Datei mit den Angaben. */
final class Lager {
    static final AtomicInteger fassung = new AtomicInteger();
    private static final long WOCHEN2 = 14L * 24 * 3600 * 1000;

    private Lager() {}

    static SharedPreferences wahl(Context c) {
        return c.getSharedPreferences("nokta", Context.MODE_PRIVATE);
    }

    static File ordner(Context c) {
        File o = new File(c.getFilesDir(), "aufnahmen");
        if (!o.isDirectory() && !o.mkdirs() && !o.isDirectory()) throw new IllegalStateException("Kein Speicher");
        return o;
    }

    static String neueId() {
        return UUID.randomUUID().toString().replace("-", "");
    }

    static String jetzt() {
        return OffsetDateTime.now().truncatedTo(ChronoUnit.SECONDS).toString();
    }

    static File ton(Context c, JSONObject m) {
        return new File(ordner(c), m.optString("id") + "." + m.optString("endung", "ogg"));
    }

    static synchronized JSONObject lies(Context c, String id) {
        if (id == null || !id.matches("[0-9a-f]{32}")) return null;
        try {
            return new JSONObject(new String(new AtomicFile(new File(ordner(c), id + ".json")).readFully(), StandardCharsets.UTF_8));
        } catch (IOException | JSONException e) {
            return null;
        }
    }

    static synchronized void schreibe(Context c, JSONObject m) throws IOException {
        AtomicFile f = new AtomicFile(new File(ordner(c), m.optString("id") + ".json"));
        FileOutputStream o = f.startWrite();
        try {
            o.write(m.toString().getBytes(StandardCharsets.UTF_8));
            f.finishWrite(o);
        } catch (IOException e) {
            f.failWrite(o);
            throw e;
        }
        fassung.incrementAndGet();
    }

    /** Ändert einzelne Felder, ohne dass sich zwei Stellen gegenseitig überschreiben. */
    static synchronized JSONObject aendere(Context c, String id, Object... paare) {
        JSONObject m = lies(c, id);
        if (m == null) return null;
        try {
            for (int i = 0; i < paare.length; i += 2) m.put((String) paare[i], paare[i + 1]);
            schreibe(c, m);
        } catch (JSONException | IOException e) {
            return null;
        }
        return m;
    }

    /** Setzt ein Feld nur, wenn Titel und Kurs seit m gleich geblieben sind. */
    static synchronized void wennGleich(Context c, JSONObject m, String feld, Object wert) {
        JSONObject n = lies(c, m.optString("id"));
        if (n != null && n.optString("titel").equals(m.optString("titel")) && n.optString("kurs").equals(m.optString("kurs"))) aendere(c, m.optString("id"), feld, wert);
    }

    static synchronized void ereignis(Context c, String id, double t, String text) {
        JSONObject m = lies(c, id);
        if (m == null) return;
        try {
            JSONArray a = m.optJSONArray("ereignisse");
            if (a == null) a = new JSONArray();
            a.put(new JSONObject().put("t", Math.round(t * 10) / 10.0).put("text", text));
            m.put("ereignisse", a);
            schreibe(c, m);
        } catch (JSONException | IOException ignored) { }
    }

    static synchronized void loesche(Context c, String id) {
        JSONObject m = lies(c, id);
        if (m == null) return;
        weg(ton(c, m));
        weg(Welle.datei(ton(c, m)));
        new AtomicFile(new File(ordner(c), id + ".json")).delete();
        fassung.incrementAndGet();
    }

    static boolean weg(File f) {
        return !f.exists() || f.delete();
    }

    static synchronized List<JSONObject> liste(Context c) {
        List<JSONObject> l = new ArrayList<>();
        String[] n = ordner(c).list();
        if (n != null) for (String f : n)
            if (f.endsWith(".json") && !f.endsWith(".welle.json")) {
                JSONObject m = lies(c, f.substring(0, f.length() - 5));
                if (m != null) l.add(m);
            }
        l.sort((a, b) -> Long.compare(zeit(b), zeit(a)));
        return l;
    }

    static long zeit(JSONObject m) {
        try {
            return OffsetDateTime.parse(m.optString("start")).toInstant().toEpochMilli();
        } catch (RuntimeException e) {
            return m.optLong("angelegt");
        }
    }

    /** Dauer in Sekunden, 0 wenn sie sich nicht lesen lässt. */
    static double dauer(File f) {
        MediaMetadataRetriever r = new MediaMetadataRetriever();
        try {
            r.setDataSource(f.getPath());
            String d = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
            return d == null ? 0 : Long.parseLong(d) / 1000.0;
        } catch (RuntimeException e) {
            return 0;
        } finally {
            try { r.release(); } catch (IOException | RuntimeException ignored) { }
        }
    }

    /** Beim Start der App: abgebrochene Aufnahmen retten, Reste und alte Einträge wegräumen. */
    static synchronized void aufraeumen(Context c, String laeuft) {
        List<String> bekannt = new ArrayList<>();
        for (JSONObject m : liste(c)) {
            String id = m.optString("id"), s = m.optString("status");
            File f = ton(c, m);
            if (id.equals(laeuft)) {
                bekannt.add(f.getName());
            } else if (s.equals("aufnahme")) {
                if (f.length() < 200) { loesche(c, id); continue; }
                double d = dauer(f);
                aendere(c, id, "status", "fertig", "dauer", d > 0 ? d : m.optDouble("dauer", 0), "groesse", f.length());
                ereignis(c, id, d, "Nach Abbruch gerettet");
                bekannt.add(f.getName());
            } else if (s.equals("gesendet") && System.currentTimeMillis() - m.optLong("gesendet") > WOCHEN2 && !f.exists()) {
                loesche(c, id);
            } else {
                bekannt.add(f.getName());
            }
        }
        File[] alle = ordner(c).listFiles();
        if (alle != null) for (File f : alle)      // Kopien, die beim Teilen abgebrochen sind
            if (!f.getName().contains(".json") && !bekannt.contains(f.getName()) && System.currentTimeMillis() - f.lastModified() > 3600_000) weg(f);
    }

    /** Wartet noch etwas auf den Rechner? Übertragenes nicht, außer es wurde danach umbenannt. */
    static boolean offen(Context c) {
        for (JSONObject m : liste(c)) if (m.optString("status").equals("fertig") || umbenannt(m)) return true;
        return false;
    }

    static boolean umbenannt(JSONObject m) {
        return m.optString("status").equals("gesendet") && m.optBoolean("geaendert");
    }

    /** Sucht eine schon bekannte Datei mit gleichem Inhalt. */
    static synchronized JSONObject gleiche(Context c, String summe) {
        for (JSONObject m : liste(c)) if (summe.equals(m.optString("summe"))) return m;
        return null;
    }

    static String mime(String endung) {
        switch (endung) {
            case "ogg": case "oga": case "opus": return "audio/ogg";
            case "m4a": return "audio/mp4";
            case "mp3": return "audio/mpeg";
            case "3gp": case "3ga": return "audio/3gpp";
            case "wav": return "audio/x-wav";
            default: return "audio/" + endung.toLowerCase(Locale.ROOT);
        }
    }
}
