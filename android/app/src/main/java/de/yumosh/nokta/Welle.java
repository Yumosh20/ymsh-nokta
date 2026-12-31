package de.yumosh.nokta;

import android.content.Context;
import android.media.AudioFormat;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.util.AtomicFile;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.ShortBuffer;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Wellenform einer Aufnahme: höchstens 2000 Spitzenwerte, beim Aufnehmen mitgeschrieben oder einmal aus der Datei gelesen. */
final class Welle {
    private static final int MENGE = 2000;
    private static final ExecutorService faden = Executors.newSingleThreadExecutor(r -> { Thread t = new Thread(r, "welle"); t.setPriority(Thread.MIN_PRIORITY); return t; });
    private static volatile String jetzt;
    private static volatile Sammler lauf;

    private Welle() {}

    /** Fasst je Zehntelsekunde die Spitze zusammen. Wird es zu viel, verdoppelt sich die Schrittweite. */
    static final class Sammler {
        private final int[] v = new int[MENGE];
        private int n, spitze;
        private long je, da;

        Sammler(long werteJeSekunde) { je = Math.max(1, werteJeSekunde / 10); }

        synchronized void dazu(int betrag) {
            if (betrag > spitze) spitze = betrag;
            if (++da < je) return;
            if (n == MENGE) {
                for (int i = 0; i < MENGE / 2; i++) v[i] = Math.max(v[2 * i], v[2 * i + 1]);
                n = MENGE / 2;
                je *= 2;
                return;      // dieser Schritt läuft mit der neuen Länge weiter
            }
            v[n++] = spitze;
            spitze = 0;
            da = 0;
        }

        synchronized void dazu(short[] b, int anzahl) { for (int i = 0; i < anzahl; i++) dazu(Math.abs((int) b[i])); }

        synchronized JSONArray werte() {
            JSONArray a = new JSONArray();
            for (int i = 0; i < n; i++) a.put(Math.min(255, v[i] >> 7));
            return a;
        }
    }

    static File datei(File ton) {
        String s = ton.getName();
        return new File(ton.getParentFile(), s.substring(0, s.lastIndexOf('.')) + ".welle.json");
    }

    static void schreibe(File ton, Sammler s) {
        AtomicFile f = new AtomicFile(datei(ton));
        FileOutputStream o = null;
        try {
            o = f.startWrite();
            o.write(s.werte().toString().getBytes(StandardCharsets.UTF_8));
            f.finishWrite(o);
        } catch (IOException e) {
            if (o != null) f.failWrite(o);
        }
    }

    /** Sofort, was da ist. „fertig“ ist falsch, solange noch gelesen wird. */
    static JSONObject hole(Context c, String id) throws JSONException {
        JSONObject m = Lager.lies(c, id), a = new JSONObject().put("fertig", true).put("werte", new JSONArray());
        if (m == null) return a;
        File ton = Lager.ton(c, m), f = datei(ton);
        if (f.exists()) try {
            return a.put("werte", new JSONArray(new String(new AtomicFile(f).readFully(), StandardCharsets.UTF_8)));
        } catch (IOException | JSONException e) {
            Lager.weg(f);
        }
        if (!ton.exists() || m.optString("status").equals("aufnahme")) return a;
        Sammler s = lauf;
        if (id.equals(jetzt)) return a.put("fertig", false).put("werte", s == null ? new JSONArray() : s.werte());
        jetzt = id;
        lauf = null;
        faden.execute(() -> {
            if (!id.equals(jetzt)) return;      // inzwischen wurde eine andere geöffnet
            Sammler x = lies(ton, id);
            if (x != null && id.equals(jetzt) && ton.exists()) schreibe(ton, x);
            if (id.equals(jetzt)) { lauf = null; jetzt = null; }
        });
        return a.put("fertig", false);
    }

    private static Sammler lies(File ton, String id) {
        MediaExtractor e = new MediaExtractor();
        MediaCodec d = null;
        Sammler s = null;
        try {
            e.setDataSource(ton.getPath());
            MediaFormat f = null;
            for (int i = 0; i < e.getTrackCount() && f == null; i++) {
                MediaFormat x = e.getTrackFormat(i);
                String art = x.getString(MediaFormat.KEY_MIME);
                if (art != null && art.startsWith("audio/")) { f = x; e.selectTrack(i); }
            }
            if (f == null) return new Sammler(1);
            d = MediaCodec.createDecoderByType(f.getString(MediaFormat.KEY_MIME));
            d.configure(f, null, null, 0);
            d.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            boolean zu = false, gleit = false;
            MediaFormat aus = f;
            for (int leer = 0; leer < 500; ) {
                if (!id.equals(jetzt)) return null;
                int i = zu ? -1 : d.dequeueInputBuffer(2000);
                if (i >= 0) {
                    int n = e.readSampleData(d.getInputBuffer(i), 0);
                    zu = n < 0;
                    d.queueInputBuffer(i, 0, Math.max(0, n), zu ? 0 : e.getSampleTime(), zu ? MediaCodec.BUFFER_FLAG_END_OF_STREAM : 0);
                    if (!zu) e.advance();
                }
                int k = d.dequeueOutputBuffer(info, 10_000);
                if (k == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    aus = d.getOutputFormat();
                    gleit = aus.containsKey(MediaFormat.KEY_PCM_ENCODING) && aus.getInteger(MediaFormat.KEY_PCM_ENCODING) == AudioFormat.ENCODING_PCM_FLOAT;
                } else if (k >= 0) {
                    leer = 0;
                    if (s == null) lauf = s = new Sammler((long) aus.getInteger(MediaFormat.KEY_SAMPLE_RATE) * aus.getInteger(MediaFormat.KEY_CHANNEL_COUNT));
                    ByteBuffer b = d.getOutputBuffer(k);
                    b.position(info.offset).limit(info.offset + info.size);
                    b.order(ByteOrder.nativeOrder());
                    if (gleit) {
                        java.nio.FloatBuffer q = b.asFloatBuffer();
                        while (q.hasRemaining()) s.dazu((int) (Math.min(1f, Math.abs(q.get())) * 32767));
                    } else {
                        ShortBuffer q = b.asShortBuffer();
                        while (q.hasRemaining()) s.dazu(Math.abs((int) q.get()));
                    }
                    d.releaseOutputBuffer(k, false);
                    if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break;
                } else {
                    leer++;
                }
            }
            return s == null ? new Sammler(1) : s;
        } catch (IOException | RuntimeException x) {
            return s == null ? new Sammler(1) : s;      // nicht jedes Mal neu versuchen
        } finally {
            if (d != null) d.release();
            e.release();
        }
    }
}
