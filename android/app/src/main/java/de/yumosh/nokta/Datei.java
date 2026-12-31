package de.yumosh.nokta;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import org.json.JSONObject;

import java.io.File;
import java.io.FileNotFoundException;
import java.util.List;

/** Gibt eine einzelne Aufnahme zum Teilen an andere Apps frei, nur lesbar und nur für die gewählte App. */
public class Datei extends ContentProvider {
    static Uri fuer(JSONObject m) {
        String t = (m.optString("kurs") + " " + m.optString("titel")).replaceAll("[^\\p{L}\\p{N} ._-]", "").trim();
        String s = m.optString("start"), w = s.length() >= 16 ? s.substring(0, 16).replace('T', ' ').replace(':', '.') : "Aufnahme";
        return new Uri.Builder().scheme("content").authority("de.yumosh.nokta.datei").appendPath(m.optString("id"))
                .appendPath((w + " " + t).trim() + "." + m.optString("endung")).build();
    }

    private JSONObject von(Uri u) throws FileNotFoundException {
        List<String> p = u.getPathSegments();
        JSONObject m = p.size() == 2 ? Lager.lies(getContext(), p.get(0)) : null;
        if (m == null) throw new FileNotFoundException();
        return m;
    }

    @Override public boolean onCreate() { return true; }

    @Override public ParcelFileDescriptor openFile(Uri u, String modus) throws FileNotFoundException {
        if (!"r".equals(modus)) throw new FileNotFoundException("Nur lesen");
        return ParcelFileDescriptor.open(Lager.ton(getContext(), von(u)), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override public Cursor query(Uri u, String[] spalten, String a, String[] b, String c) {
        try {
            File f = Lager.ton(getContext(), von(u));
            if (spalten == null) spalten = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
            MatrixCursor k = new MatrixCursor(spalten, 1);
            Object[] z = new Object[spalten.length];
            for (int i = 0; i < z.length; i++) z[i] = spalten[i].equals(OpenableColumns.DISPLAY_NAME) ? u.getLastPathSegment() : spalten[i].equals(OpenableColumns.SIZE) ? f.length() : null;
            k.addRow(z);
            return k;
        } catch (FileNotFoundException e) {
            return null;
        }
    }

    @Override public String getType(Uri u) {
        try { return Lager.mime(von(u).optString("endung")); } catch (FileNotFoundException e) { return null; }
    }

    @Override public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri u, String a, String[] b) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri u, ContentValues v, String a, String[] b) { throw new UnsupportedOperationException(); }
}
