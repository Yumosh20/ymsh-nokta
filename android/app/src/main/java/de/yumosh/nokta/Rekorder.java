package de.yumosh.nokta;

import android.annotation.SuppressLint;
import android.media.AudioDeviceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaCodec;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.media.MediaRecorder;
import android.os.Process;
import android.os.SystemClock;

import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;

/**
 * Mikrofon → Opus → Ogg in einem eigenen Faden. Anders als MediaRecorder vergleicht er laufend mit der Uhr:
 * fehlt Ton, kommt an die Stelle Stille, damit Zeitangaben stimmen, und es wird mitgezählt.
 */
final class Rekorder extends Thread {
    static final int RATE = 48000, BITRATE = 32000;
    private static final int STUECK = RATE / 10;
    private static final double LUECKE = .6;

    interface Horcher { void ausfall(String grund); }

    private final File datei;
    private final AudioDeviceInfo wunsch;
    private final Horcher horcher;
    private final Executor bote;
    private final AudioManager.AudioRecordingCallback rueckruf;
    private final CountDownLatch bereit = new CountDownLatch(1), zu = new CountDownLatch(1);
    private volatile boolean pause, schluss;
    private volatile String startfehler;
    private volatile long rahmen;      // geschriebene Abtastwerte, das ist die Zeit der Aufnahme
    volatile double gefuellt;
    private int spitze;
    private final Welle.Sammler welle = new Welle.Sammler(RATE);

    private AudioRecord mik;
    private MediaCodec codec;
    private MediaMuxer mux;
    private int spur = -1;
    private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();

    Rekorder(File datei, AudioDeviceInfo wunsch, Executor bote, AudioManager.AudioRecordingCallback rueckruf, Horcher horcher) {
        super("ton");
        this.datei = datei; this.wunsch = wunsch; this.bote = bote; this.rueckruf = rueckruf; this.horcher = horcher;
    }

    /** Startet und wartet, bis das Mikrofon offen ist. */
    void los() throws IOException {
        start();
        try {
            if (!bereit.await(4, TimeUnit.SECONDS)) startfehler = "Das Mikrofon antwortet nicht";
        } catch (InterruptedException e) {
            startfehler = "Abgebrochen";
        }
        if (startfehler != null) { schluss = true; throw new IOException(startfehler); }
    }

    void halte(boolean an) { pause = an; }

    double zeit() { return (double) rahmen / RATE; }

    synchronized int pegel() { int p = spitze; spitze = 0; return p; }

    void ende() {
        schluss = true;
        try { zu.await(10, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
    }

    @SuppressLint("MissingPermission")
    private void oeffne() throws IOException {
        AudioFormat f = new AudioFormat.Builder().setSampleRate(RATE).setChannelMask(AudioFormat.CHANNEL_IN_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build();
        int min = Math.max(4096, AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT));
        for (int n : new int[]{RATE * 2 * 6, RATE * 2 * 2, min * 4, min}) {      // großer Puffer übersteht auch lange Aussetzer der App
            AudioRecord a = null;
            try {
                a = new AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.MIC).setAudioFormat(f).setBufferSizeInBytes(Math.max(n, min)).build();
                if (a.getState() == AudioRecord.STATE_INITIALIZED) {
                    if (wunsch != null) a.setPreferredDevice(wunsch);
                    a.startRecording();
                    if (a.getRecordingState() == AudioRecord.RECORDSTATE_RECORDING) {
                        a.registerAudioRecordingCallback(bote, rueckruf);
                        mik = a;
                        return;
                    }
                }
            } catch (RuntimeException ignored) { }
            if (a != null) a.release();
        }
        throw new IOException("Das Mikrofon lässt sich nicht öffnen");
    }

    private void schliesse() {
        AudioRecord a = mik;
        mik = null;
        if (a == null) return;
        try { a.unregisterAudioRecordingCallback(rueckruf); } catch (RuntimeException ignored) { }
        try { a.stop(); } catch (RuntimeException ignored) { }
        a.release();
    }

    @Override public void run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO);
        String grund = null;
        try {
            oeffne();
            neuerCodec();
            mux = new MediaMuxer(datei.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_OGG);
            bereit.countDown();
            nimmAuf();
        } catch (IOException | RuntimeException e) {
            grund = bereit.getCount() > 0 ? "Das Mikrofon lässt sich nicht öffnen" : "Die Aufnahme ist abgebrochen (" + e.getClass().getSimpleName() + ")";
        }
        schliesse();
        try {
            if (codec != null && rahmen > 0) { gib(null, 0, true); }
        } catch (RuntimeException e) {
            if (grund == null) grund = "Das Ende der Aufnahme fehlt";
        }
        try { if (codec != null) codec.release(); } catch (RuntimeException ignored) { }
        try { if (mux != null) { if (spur >= 0) mux.stop(); mux.release(); } } catch (RuntimeException ignored) { }
        if (rahmen > 0) Welle.schreibe(datei, welle);
        if (bereit.getCount() > 0) { startfehler = grund; bereit.countDown(); }
        zu.countDown();
        if (grund != null && startfehler == null) horcher.ausfall(grund);
    }

    private void nimmAuf() throws IOException {
        short[] b = new short[STUECK];
        long basis = -1, basisRahmen = 0;      // Uhrzeit und Stand beim ersten Ton nach Start oder Pause
        int fehler = 0;
        while (!schluss) {
            if (pause) {
                schliesse();
                while (pause && !schluss) SystemClock.sleep(20);
                if (schluss) return;
                basis = -1;
            }
            if (mik == null) {
                try {
                    oeffne();
                    if (basis >= 0) fuelle(basis, basisRahmen);      // Ausfall überbrücken, bevor neuer Ton kommt
                } catch (IOException e) {
                    if (++fehler > 60) throw e;      // rund eine Minute lang versuchen
                    for (int i = 0; i < 50 && !schluss && !pause; i++) SystemClock.sleep(20);
                    if (basis >= 0) fuelle(basis, basisRahmen);
                    continue;
                }
            }
            int n = mik.read(b, 0, STUECK, AudioRecord.READ_NON_BLOCKING);
            if (n < 0) { schliesse(); SystemClock.sleep(200); continue; }
            if (n == 0) {       // Puffer ganz leer: was jetzt gegenüber der Uhr fehlt, kommt nicht mehr
                if (basis >= 0) fuelle(basis, basisRahmen);
                SystemClock.sleep(30);
                continue;
            }
            fehler = 0;
            if (basis < 0) { basis = SystemClock.elapsedRealtimeNanos() - n * 1_000_000_000L / RATE; basisRahmen = rahmen; }
            int p = 0;
            for (int i = 0; i < n; i++) p = Math.max(p, Math.abs((int) b[i]));
            synchronized (this) { spitze = Math.max(spitze, Math.min(32767, p)); }
            gib(b, n, false);
        }
        if (basis >= 0) fuelle(basis, basisRahmen);
    }

    private void fuelle(long basis, long basisRahmen) {
        double fehlt = (SystemClock.elapsedRealtimeNanos() - basis) / 1e9 - (double) (rahmen - basisRahmen) / RATE;
        if (fehlt < LUECKE) return;
        short[] still = new short[STUECK];
        long n = (long) (fehlt * RATE);
        gefuellt += fehlt;
        while (n > 0) { int k = (int) Math.min(n, STUECK); gib(still, k, false); n -= k; }
    }

    private void neuerCodec() throws IOException {
        MediaFormat f = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS, RATE, 1);
        f.setInteger(MediaFormat.KEY_BIT_RATE, BITRATE);
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, STUECK * 2);
        codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS);
        codec.configure(f, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
        codec.start();
    }

    /** Der Encoder läuft in einem Dienst von Android. Stirbt der oder nimmt ihn uns weg, geht es mit einem neuen in derselben Datei weiter. */
    private void gib(short[] b, int n, boolean ende) {
        long vor = rahmen;
        for (int versuch = 0; ; versuch++) {
            try {
                if (versuch > 0) neuerCodec();
                if (rahmen == vor || ende) kodiere(b, n, ende);
                return;
            } catch (IOException | IllegalStateException | IllegalArgumentException e) {
                try { codec.release(); } catch (RuntimeException ignored) { }
                if (versuch >= (ende ? 0 : 20)) throw new IllegalStateException(e);
                SystemClock.sleep(Math.min(500, 50L * versuch));
            }
        }
    }

    private void kodiere(short[] b, int n, boolean ende) {
        for (int versuch = 0; ; versuch++) {
            int i = codec.dequeueInputBuffer(20_000);
            if (i >= 0) {
                long us = rahmen * 1_000_000L / RATE;
                if (n > 0) {
                    ByteBuffer e = codec.getInputBuffer(i);
                    e.clear();
                    e.order(ByteOrder.nativeOrder()).asShortBuffer().put(b, 0, n);
                }
                codec.queueInputBuffer(i, 0, n * 2, us, ende ? MediaCodec.BUFFER_FLAG_END_OF_STREAM : 0);
                rahmen += n;
                if (n > 0) welle.dazu(b, n);
                break;
            }
            hole(false);
            if (versuch > 500) throw new IllegalStateException("Encoder hängt");
        }
        hole(ende);
    }

    private void hole(boolean bisEnde) {
        long frist = SystemClock.elapsedRealtime() + 5000;
        while (true) {
            int i = codec.dequeueOutputBuffer(info, bisEnde ? 20_000 : 0);
            if (i == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                if (spur >= 0) continue;      // neuer Encoder, dieselbe Spur
                spur = mux.addTrack(codec.getOutputFormat());
                mux.start();
            } else if (i >= 0) {
                if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0 && spur >= 0) mux.writeSampleData(spur, codec.getOutputBuffer(i), info);
                codec.releaseOutputBuffer(i, false);
                if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) return;
            } else if (!bisEnde || SystemClock.elapsedRealtime() > frist) {
                return;
            }
        }
    }

}
