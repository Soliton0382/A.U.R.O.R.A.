// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.app.Activity;
import android.os.Bundle;
import android.util.Base64;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * N157, pairing the phone with the desktop verifier (native, never the WebView; not exported: only the line's
 * notification opens it). Aurora brings the verifier's public key; the owner compares its fingerprint with the one
 * `sudo aurora-root desk pair` printed in their terminal — Aurora could bring another key, the fingerprint would not
 * match. Only then the key is pinned and the phone makes its own (Keystore), whose attestation goes to root, and whose
 * fingerprint the owner compares again in the terminal (`sudo aurora-root desk phone`).
 */
public class DeskPairActivity extends Activity {
    static final String PAYLOAD = "payload";
    private LinearLayout box;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this);
        scroll.setFilterTouchesWhenObscured(true);           // nothing drawn over it may press its buttons
        box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(48, 64, 48, 48);
        scroll.addView(box);
        setContentView(scroll);
        String install;
        byte[] spki;
        try {
            JSONObject p = new JSONObject(getIntent().getStringExtra(PAYLOAD));
            if (p.getInt("v") != 1) throw new IllegalArgumentException("version");
            install = p.getString("install");
            spki = Base64.decode(p.getString("pub"), Base64.DEFAULT);
            DeskCrypto.verifierKey(spki);                     // a real P-256 key, or refused
        } catch (Exception e) {
            say(getString(R.string.desk_pair_bad));
            return;
        }
        if (!DeskKeys.supported()) {
            say(getString(R.string.desk_old_android));
            return;
        }
        try {
            say(getString(R.string.desk_pair_compare));
            big(DeskCrypto.fingerprint(spki));
        } catch (Exception e) {
            say(getString(R.string.desk_pair_bad));
            return;
        }
        Button same = button(getString(R.string.desk_pair_same));
        Button differ = button(getString(R.string.desk_pair_differ));
        differ.setOnClickListener(v -> {
            box.removeAllViews();
            say(getString(R.string.desk_pair_refused));
        });
        same.setOnClickListener(v -> {
            box.removeAllViews();
            say(getString(R.string.desk_pair_making));
            new Thread(() -> make(install, spki)).start();
        });
    }

    private void make(String install, byte[] spki) {
        String done;
        String phone = null;
        try {
            String[] chain = DeskKeys.make(this, install, spki);
            JSONArray c = new JSONArray();
            for (String one : chain) c.put(one);
            int code = DeskNet.post(this, "/v1/aurora/desk/phone", new JSONObject().put("install", install).put("chain", c));
            if (code != 200) throw new IllegalStateException("HTTP " + code);
            DeskKeys.prefs(this).edit().putString(DeskKeys.INSTALL, install)
                .putString(DeskKeys.VERIFIER, Base64.encodeToString(spki, Base64.NO_WRAP))
                .putLong(DeskKeys.LAST, 0).putBoolean(DeskKeys.PAIRED, true).apply();
            phone = DeskCrypto.fingerprint(DeskKeys.publicDer());
            done = getString(R.string.desk_pair_done);
        } catch (Exception e) {
            done = getString(R.string.desk_pair_failed, String.valueOf(e.getMessage()));
        }
        String text = done, fp = phone;
        runOnUiThread(() -> {
            box.removeAllViews();
            say(text);
            if (fp != null) big(fp);
        });
    }

    private void say(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(17);
        t.setPadding(0, 0, 0, 32);
        box.addView(t);
    }

    private void big(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(24);
        t.setTypeface(android.graphics.Typeface.MONOSPACE);
        t.setGravity(Gravity.CENTER);
        t.setPadding(0, 16, 0, 48);
        box.addView(t);
    }

    private Button button(String s) {
        Button x = new Button(this);
        x.setText(s);
        x.setFilterTouchesWhenObscured(true);
        box.addView(x);
        return x;
    }
}
