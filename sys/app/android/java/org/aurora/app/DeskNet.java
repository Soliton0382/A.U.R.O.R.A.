// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.content.Context;
import android.webkit.CookieManager;

import org.json.JSONObject;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** N157: the two answers the phone sends Aurora (the postman) for the desktop verifier, with the device's login. */
final class DeskNet {
    private DeskNet() {}

    /** POST a JSON body to Aurora; the HTTP status (0: not reached). Never on the main thread. */
    static int post(Context c, String path, JSONObject body) {
        String base = c.getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE).getString(MainActivity.ADDRESS, null);
        if (base == null) return 0;
        try {
            HttpURLConnection h = (HttpURLConnection) new URL(base + path).openConnection();
            try {
                h.setRequestMethod("POST");
                h.setConnectTimeout(10000);
                h.setReadTimeout(15000);
                h.setDoOutput(true);
                String cookie = CookieManager.getInstance().getCookie(base);
                if (cookie != null) h.setRequestProperty("Cookie", cookie);
                h.setRequestProperty("Content-Type", "application/json");
                h.setRequestProperty("User-Agent", "AuroraApp/" + BuildConfig.VERSION + " desk");
                try (OutputStream out = h.getOutputStream()) {
                    out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
                return h.getResponseCode();
            } finally {
                h.disconnect();
            }
        } catch (Exception e) {
            return 0;
        }
    }
}
