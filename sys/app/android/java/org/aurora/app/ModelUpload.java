// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.app.Activity;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.webkit.CookieManager;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * N180 §14: a 3D model into the user's models folder on Aurora (POST /v1/aurora/models3d, the device's login), from
 * a download the user pressed inside the app's window (the community models site in the printers page's frame) or
 * from «Condividi → Aurora». The app fetches the file the user asked for (the site's file address is a signed one:
 * no cookie needed; the WebView's cookies for that address go along when it holds some), keeps it in its cache, opens
 * a zip into its model files, and sends each to Aurora. Aurora itself never contacts the site.
 */
final class ModelUpload {
    static final String[] MODELS = {".stl", ".3mf", ".obj", ".step", ".stp"};   // = prt_library.MODELS
    static final long LIMIT = 300L * 1024 * 1024;           // = prt_library.LIMIT and the PC's watcher
    static final int MOST_MEMBERS = 50;                     // a zip's model files, as the PC's watcher
    private static final long RECENT_MS = 180_000;
    private static final ArrayDeque<Object[]> SEEN = new ArrayDeque<>();   // {url, millis}: model files the page fetched

    private ModelUpload() {}

    static boolean model(String name) {
        String n = name == null ? "" : name.toLowerCase(Locale.ROOT);
        for (String s : MODELS) if (n.endsWith(s)) return true;
        return false;
    }

    static boolean wanted(String name) {
        return model(name) || (name != null && name.toLowerCase(Locale.ROOT).endsWith(".zip"));
    }

    /** A plain file name Aurora takes (no folder, no control character, at most 120 characters, not hidden). */
    static String clean(String raw) {
        if (raw == null) return "";
        String n = raw.replace('\\', '/');
        n = n.substring(n.lastIndexOf('/') + 1).replaceAll("[\\x00-\\x1f\\x7f]", "").trim();
        while (n.startsWith(".")) n = n.substring(1);
        if (n.length() > 120) {
            int dot = n.lastIndexOf('.');
            String ext = dot > 0 && n.length() - dot <= 6 ? n.substring(dot) : "";
            n = n.substring(0, 120 - ext.length()) + ext;
        }
        return n;
    }

    /** The file's name: the Content-Disposition's (filename* first), else the address's last path segment. */
    static String nameOf(String url, String disposition) {
        if (disposition != null) {
            java.util.regex.Matcher m = java.util.regex.Pattern
                .compile("filename\\*\\s*=\\s*(?:[\\w-]+)?'[^']*'([^;]+)", java.util.regex.Pattern.CASE_INSENSITIVE)
                .matcher(disposition);
            try {
                if (m.find()) return clean(URLDecoder.decode(m.group(1).trim(), "UTF-8"));
            } catch (Exception e) {
                // a bad escape: the plain filename below
            }
            m = java.util.regex.Pattern.compile("filename\\s*=\\s*\"?([^\";]+)\"?", java.util.regex.Pattern.CASE_INSENSITIVE)
                .matcher(disposition);
            if (m.find()) return clean(m.group(1));
        }
        if (url == null) return "";
        try {
            String path = Uri.parse(url).getPath();
            return clean(path == null ? "" : path);              // Uri decodes the path
        } catch (Exception e) {
            return "";
        }
    }

    /** From the WebView's request hook: an https request for a model file (the site's JavaScript fetching it before
     *  handing the page a blob: address) remembered a few minutes, never fetched here. */
    static void saw(String url) {
        if (url == null || !url.startsWith("https://") || !wanted(nameOf(url, null))) return;
        synchronized (SEEN) {
            SEEN.addFirst(new Object[] {url, System.currentTimeMillis()});
            while (SEEN.size() > 8) SEEN.removeLast();
        }
    }

    /** The newest remembered model address, the one of that name when there is one. */
    static String recent(String name) {
        long now = System.currentTimeMillis();
        String any = null;
        synchronized (SEEN) {
            for (Iterator<Object[]> i = SEEN.iterator(); i.hasNext();) {
                Object[] s = i.next();
                if (now - (Long) s[1] > RECENT_MS) { i.remove(); continue; }
                String u = (String) s[0];
                if (wanted(name) && name.equals(nameOf(u, null))) return u;
                if (any == null) any = u;
            }
        }
        return any;
    }

    /** A download the window was given (any frame, a popup): true when it is a 3D model and goes to Aurora; false
     *  leaves it to the window's usual way. */
    static boolean download(Context c, String url, String agent, String disposition) {
        String[] p = plan(url, disposition);
        if (p == null) return false;
        start(c, p[0], p[1], agent);
        return true;
    }

    /** C1076: what a download would send — {the https address, the file's name} — or null when it is not a 3D model.
     *  The window asks the person before {@link #start} (a frame's script could otherwise send files unasked). */
    static String[] plan(String url, String disposition) {
        String name = nameOf(url, disposition);
        if (url != null && (url.startsWith("blob:") || url.startsWith("data:"))) {
            // the site's JavaScript fetched the file and hands over a blob: the app cannot read it, so it fetches the
            // same signed address again
            String real = recent(name);
            if (real == null) return null;
            if (!wanted(name)) name = nameOf(real, null);
            url = real;
        }
        if (url == null || !url.startsWith("https://") || !wanted(name)) return null;
        return new String[] {url, name};
    }

    /** Fetch the model and send it to Aurora, in the background (after the person said yes). */
    static void start(Context c, String from, String file, String agent) {
        Context app = c.getApplicationContext();
        toast(app, app.getString(R.string.model_sending, file));
        new Thread(() -> {
            File tmp = null;
            try {
                tmp = temp(app);
                long got = fetch(from, agent, tmp);
                if (got < 0) { toast(app, app.getString(R.string.model_too_big, file)); return; }
                send(app, tmp, file, "https://" + Uri.parse(from).getHost());
            } catch (Throwable e) {                             // C1033: any failure is told, never a crash
                toast(app, app.getString(R.string.model_failed, file, why(e)));
                toast(app, why(e));                             // alone too: the first toast is cut at two lines
            } finally {
                if (tmp != null) tmp.delete();
            }
        }, "aurora-model").start();
    }

    /** «Condividi → Aurora»: the shared files' names (content: addresses only), as the sharing app gives them. */
    static List<String> names(Context c, List<Uri> uris) {
        List<String> out = new ArrayList<>();
        for (Uri u : uris) {
            String n = "";
            try (Cursor q = c.getContentResolver().query(u, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                if (q != null && q.moveToFirst() && !q.isNull(0)) n = q.getString(0);
            } catch (RuntimeException e) {
                // a provider that does not answer: its address's last segment
            }
            out.add(clean(n.isEmpty() ? u.getLastPathSegment() : n));
        }
        return out;
    }

    /** The shared files copied into the cache while the sharing screen still holds the permission to read them, the
     *  screen closed, then each sent to Aurora. */
    static void share(Activity a, List<Uri> uris, List<String> names) {
        Context app = a.getApplicationContext();
        new Thread(() -> {
            List<File> files = new ArrayList<>();
            List<String> kept = new ArrayList<>();
            for (int i = 0; i < uris.size(); i++) {
                File tmp = null;
                boolean ok = false;
                try (InputStream in = app.getContentResolver().openInputStream(uris.get(i))) {
                    tmp = temp(app);
                    if (in == null || copy(in, tmp, LIMIT) < 0) toast(app, app.getString(R.string.model_too_big, names.get(i)));
                    else ok = true;
                } catch (IOException | RuntimeException e) {
                    toast(app, app.getString(R.string.model_failed, names.get(i), String.valueOf(e.getMessage())));
                }
                if (ok) { files.add(tmp); kept.add(names.get(i)); }
                else if (tmp != null) tmp.delete();
            }
            a.runOnUiThread(a::finish);
            try {
                for (int i = 0; i < kept.size(); i++) {
                    try {
                        send(app, files.get(i), kept.get(i), "");
                    } catch (Throwable e) {                     // C1033
                        toast(app, app.getString(R.string.model_failed, kept.get(i), why(e)));
                    }
                }
            } finally {
                for (File f : files) f.delete();
            }
        }, "aurora-share").start();
    }

    // ---- the pieces ---------------------------------------------------------------------------------------------

    private static File temp(Context c) throws IOException {
        File dir = new File(c.getCacheDir(), "models");
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("cache");
        return File.createTempFile("model-", ".part", dir);  // C1033: the prefix needs 3 characters at least
    }

    /** Bytes copied, or -1 past `most` (what was written is left for the caller to delete). */
    private static long copy(InputStream in, File to, long most) throws IOException {
        long n = 0;
        byte[] b = new byte[1 << 16];
        try (OutputStream out = new FileOutputStream(to)) {
            for (int r; (r = in.read(b)) > 0;) {
                n += r;
                if (n > most) return -1;
                out.write(b, 0, r);
            }
        }
        return n;
    }

    /** The file of an https address (redirects within https only), -1 when larger than the cap. */
    private static long fetch(String url, String agent, File to) throws IOException {
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        try {
            h.setConnectTimeout(15000);
            h.setReadTimeout(60000);
            h.setInstanceFollowRedirects(true);                 // HttpURLConnection never follows https -> http
            String cookie = header(CookieManager.getInstance().getCookie(url));
            if (!cookie.isEmpty()) h.setRequestProperty("Cookie", cookie);
            if (agent != null) h.setRequestProperty("User-Agent", header(agent));
            int code = h.getResponseCode();
            if (code / 100 != 2) throw new IOException("HTTP " + code);
            if (!"https".equalsIgnoreCase(h.getURL().getProtocol())) throw new IOException("not https");
            if (h.getContentLengthLong() > LIMIT) return -1;
            try (InputStream in = h.getInputStream()) {
                return copy(in, to, LIMIT);
            }
        } finally {
            h.disconnect();
        }
    }

    /** One file to Aurora; a zip as its model files, each under its own name. */
    private static void send(Context c, File f, String name, String source) throws IOException {
        if (model(name)) { post(c, f, name, source); return; }
        int members = 0;
        long total = 0;
        try (ZipInputStream z = new ZipInputStream(new FileInputStream(f))) {
            for (ZipEntry e; (e = z.getNextEntry()) != null;) {
                String raw = e.getName().replace('\\', '/'), n = clean(raw);
                if (e.isDirectory() || !model(n) || raw.substring(raw.lastIndexOf('/') + 1).startsWith(".")
                        || raw.startsWith("__MACOSX/")) continue;                   // the Mac's ._ shadows

                if (++members > MOST_MEMBERS) throw new IOException("zip: more than " + MOST_MEMBERS + " models");
                File part = temp(c);
                try {
                    long got = copy(z, part, LIMIT - total);
                    if (got < 0) { toast(c, c.getString(R.string.model_too_big, name)); return; }
                    total += got;
                    post(c, part, n, source);
                } finally {
                    part.delete();
                }
            }
        }
        if (members == 0) toast(c, c.getString(R.string.model_none));
    }

    /** POST /v1/aurora/models3d with the device's login, the file as the body. */
    private static void post(Context c, File f, String name, String source) throws IOException {
        String base = c.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE).getString(MainActivity.ADDRESS, null);
        if (base == null) { toast(c, c.getString(R.string.model_login)); return; }
        String q = "/v1/aurora/models3d?name=" + URLEncoder.encode(name, "UTF-8") + "&kind=unknown"
            + (source.isEmpty() ? "" : "&source=" + URLEncoder.encode(source, "UTF-8"));
        HttpURLConnection h = (HttpURLConnection) new URL(base + q).openConnection();
        try {
            h.setRequestMethod("POST");
            h.setConnectTimeout(15000);
            h.setReadTimeout(300000);
            h.setDoOutput(true);
            h.setFixedLengthStreamingMode(f.length());
            String cookie = header(CookieManager.getInstance().getCookie(base));
            if (!cookie.isEmpty()) h.setRequestProperty("Cookie", cookie);
            h.setRequestProperty("Content-Type", "application/octet-stream");
            h.setRequestProperty("User-Agent", "AuroraApp/" + BuildConfig.VERSION + " models");
            try (OutputStream out = h.getOutputStream(); InputStream in = new FileInputStream(f)) {
                byte[] b = new byte[1 << 16];
                for (int r; (r = in.read(b)) > 0;) out.write(b, 0, r);
            }
            int code = h.getResponseCode();
            if (code == 401 || code == 403) toast(c, c.getString(R.string.model_login));
            else if (code / 100 == 2) toast(c, c.getString(R.string.model_sent, name));
            else toast(c, c.getString(R.string.model_failed, name, "HTTP " + code));
        } finally {
            h.disconnect();
        }
    }

    /** A header value the connection accepts: printable ASCII only (it refuses anything else with an
     *  IllegalArgumentException, C1033 — a site's cookie may carry other characters). */
    static String header(String v) {
        return v == null ? "" : v.replaceAll("[^\\x20-\\x7e]", "").trim();
    }

    /** A failure as the owner can report it: its kind, its message and where in the app it happened (C1033). */
    static String why(Throwable e) {
        String at = "";
        for (StackTraceElement f : e.getStackTrace()) {
            if (f.getClassName().startsWith("org.aurora.")) {
                at = " @" + f.getClassName().substring(f.getClassName().lastIndexOf('.') + 1) + ":" + f.getLineNumber();
                break;
            }
        }
        return e.getClass().getSimpleName() + at + ": " + e.getMessage();        // kind and place first: a toast cuts
    }

    private static void toast(Context c, String s) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(c, s, Toast.LENGTH_LONG).show());
    }
}
