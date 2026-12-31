package de.yumosh.nokta;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.ImageFormat;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Size;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Map;

/** Liest den Verbindungscode vom Bildschirm des Rechners. Es wird nichts gespeichert und nichts verschickt. */
public class Scanner extends Activity implements TextureView.SurfaceTextureListener {
    static final String ERGEBNIS = "text";
    private TextureView bild;
    private TextView hinweis;
    private HandlerThread faden;
    private Handler h;
    private CameraDevice kamera;
    private ImageReader leser;
    private Size groesse;
    private int drehung;
    private boolean sichtbar, offen;
    private volatile boolean fertig;

    @Override protected void onCreate(Bundle alt) {
        super.onCreate(alt);
        FrameLayout f = new FrameLayout(this);
        f.setBackgroundColor(getColor(R.color.grund));
        bild = new TextureView(this);
        bild.setSurfaceTextureListener(this);
        f.addView(bild);
        hinweis = new TextView(this);
        hinweis.setText("Kamera auf den Code am Rechner halten");
        hinweis.setTextColor(0xffeceae5);
        hinweis.setTextSize(17);
        hinweis.setGravity(Gravity.CENTER);
        hinweis.setShadowLayer(8, 0, 0, 0xff000000);
        int r = (int) (28 * getResources().getDisplayMetrics().density);
        hinweis.setPadding(r, r, r, 3 * r);
        f.addView(hinweis, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        setContentView(f);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
    }

    @Override public void onRequestPermissionsResult(int nr, String[] p, int[] r) {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) oeffne();
        else hinweis.setText("Ohne Kamerarecht geht das Scannen nicht. Zurück und den Rechner aus der Liste wählen.");
    }

    @Override protected void onResume() {
        super.onResume();
        sichtbar = true;
        faden = new HandlerThread("scanner");
        faden.start();
        h = new Handler(faden.getLooper());
        oeffne();
    }

    @Override protected void onPause() {
        sichtbar = false;
        schliesse();
        faden.quitSafely();
        super.onPause();
    }

    private void schliesse() {
        if (kamera != null) kamera.close();
        kamera = null;
        offen = false;
        if (leser != null) leser.close();
        leser = null;
    }

    private void oeffne() {
        if (!sichtbar || offen || !bild.isAvailable() || checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return;
        CameraManager m = (CameraManager) getSystemService(Context.CAMERA_SERVICE);
        try {
            String wahl = null;
            for (String id : m.getCameraIdList()) {
                Integer richtung = m.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING);
                if (wahl == null || richtung != null && richtung == CameraCharacteristics.LENS_FACING_BACK) wahl = id;
                if (richtung != null && richtung == CameraCharacteristics.LENS_FACING_BACK) break;
            }
            if (wahl == null) { hinweis.setText("Dieses Gerät hat keine Kamera"); return; }
            CameraCharacteristics c = m.getCameraCharacteristics(wahl);
            StreamConfigurationMap k = c.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            Integer d = c.get(CameraCharacteristics.SENSOR_ORIENTATION);
            drehung = d == null ? 90 : d;
            groesse = null;
            for (Size s : k.getOutputSizes(ImageFormat.YUV_420_888))      // um 1280 breit reicht für den Code und bleibt flüssig
                if (groesse == null || Math.abs(s.getWidth() - 1280) + Math.abs(s.getHeight() - 720) < Math.abs(groesse.getWidth() - 1280) + Math.abs(groesse.getHeight() - 720)) groesse = s;
            leser = ImageReader.newInstance(groesse.getWidth(), groesse.getHeight(), ImageFormat.YUV_420_888, 2);
            leser.setOnImageAvailableListener(this::lies, h);
            offen = true;
            m.openCamera(wahl, new CameraDevice.StateCallback() {
                @Override public void onOpened(CameraDevice k) { if (!offen) { k.close(); return; } kamera = k; zeige(); }
                @Override public void onDisconnected(CameraDevice k) { k.close(); }
                @Override public void onError(CameraDevice k, int fehler) { k.close(); hinweis.setText("Die Kamera lässt sich gerade nicht öffnen"); }
            }, new Handler(getMainLooper()));
        } catch (CameraAccessException | SecurityException | IllegalArgumentException | NullPointerException e) {
            hinweis.setText("Die Kamera lässt sich gerade nicht öffnen");
        }
    }

    @SuppressWarnings("deprecation") private void zeige() {
        try {
            SurfaceTexture t = bild.getSurfaceTexture();
            t.setDefaultBufferSize(groesse.getWidth(), groesse.getHeight());
            passe();
            Surface vorn = new Surface(t), daten = leser.getSurface();
            CaptureRequest.Builder b = kamera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            b.addTarget(vorn);
            b.addTarget(daten);
            b.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
            kamera.createCaptureSession(Arrays.asList(vorn, daten), new CameraCaptureSession.StateCallback() {
                @Override public void onConfigured(CameraCaptureSession s) {
                    try { s.setRepeatingRequest(b.build(), null, h); } catch (CameraAccessException | IllegalStateException ignored) { }
                }
                @Override public void onConfigureFailed(CameraCaptureSession s) { hinweis.setText("Die Kamera lässt sich gerade nicht öffnen"); }
            }, new Handler(getMainLooper()));
        } catch (CameraAccessException | IllegalStateException e) {
            hinweis.setText("Die Kamera lässt sich gerade nicht öffnen");
        }
    }

    /** Vorschau ohne Verzerren über die ganze Fläche legen (Hochformat). */
    private void passe() {
        float w = bild.getWidth(), hoch = bild.getHeight();
        if (w == 0 || hoch == 0 || groesse == null) return;
        boolean quer = drehung % 180 != 0;
        float bw = quer ? groesse.getHeight() : groesse.getWidth(), bh = quer ? groesse.getWidth() : groesse.getHeight(), z = Math.max(w / bw, hoch / bh);
        Matrix x = new Matrix();
        x.setScale(bw * z / w, bh * z / hoch, w / 2, hoch / 2);
        bild.setTransform(x);
    }

    private void lies(ImageReader r) {
        try (Image i = r.acquireLatestImage()) {
            if (i == null || fertig) return;
            Image.Plane p = i.getPlanes()[0];
            ByteBuffer b = p.getBuffer();
            byte[] y = new byte[b.remaining()];
            b.get(y);
            String text = entziffere(y, p.getRowStride(), i.getWidth(), i.getHeight());
            if (text == null || !text.startsWith("http") && !text.startsWith("yumoshnokta:")) return;
            fertig = true;
            runOnUiThread(() -> { setResult(RESULT_OK, new Intent().putExtra(ERGEBNIS, text)); finish(); });
        } catch (IllegalStateException ignored) { }
    }

    static String entziffere(byte[] grau, int zeile, int w, int hoch) {
        try {
            PlanarYUVLuminanceSource q = new PlanarYUVLuminanceSource(grau, zeile, hoch, 0, 0, w, hoch, false);
            return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(q)), Map.of(DecodeHintType.TRY_HARDER, Boolean.TRUE)).getText();
        } catch (ReaderException | IllegalArgumentException | ArrayIndexOutOfBoundsException e) {
            return null;
        }
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture t, int w, int h_) { oeffne(); }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture t, int w, int h_) { passe(); }
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture t) { return true; }
    @Override public void onSurfaceTextureUpdated(SurfaceTexture t) { }
}
