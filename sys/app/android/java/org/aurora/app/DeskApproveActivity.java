// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.app.Activity;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.util.Base64;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.security.PublicKey;
import java.security.Signature;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/**
 * N157, an action on the desktop to approve (native, never the WebView; not exported: only the line's notification
 * opens it). R comes from Aurora, who only carries it: it is shown only when the verifier's signature on its very
 * bytes holds (the key pinned at pairing), it is not long expired and its number is new. R is shown whole, invisible
 * and bidi characters written out. Before the fingerprint, a gesture that needs R read (the right program among
 * three): a confirmation by habit fails. The fingerprint (or PIN) unlocks the phone's key for one signature, on R's
 * bytes; that is the answer (ρ). Refusing sends nothing.
 */
public class DeskApproveActivity extends Activity {
    static final String R_BYTES = "r", SIG = "sig";
    private static final String[] PROGRAMS = {"kate", "kcalc", "dolphin", "konsole", "okular", "gwenview", "firefox", "spectacle"};
    private LinearLayout box;
    private byte[] r;
    private long number;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this);
        scroll.setFilterTouchesWhenObscured(true);
        box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(48, 64, 48, 48);
        scroll.addView(box);
        clearOfBars(scroll);
        setContentView(scroll);
        JSONObject d;
        try {
            d = check();
        } catch (Exception e) {
            say(getString(R.string.desk_dropped, String.valueOf(e.getMessage())));
            return;
        }
        show(d);
    }

    /** R verified as desk/verifier.py summary_ok does, or an exception saying why it is dropped. */
    private JSONObject check() throws Exception {
        if (!DeskKeys.supported()) throw new IllegalStateException(getString(R.string.desk_old_android));
        String pinned = DeskKeys.prefs(this).getString(DeskKeys.VERIFIER, null);
        if (pinned == null) throw new IllegalStateException(getString(R.string.desk_not_paired));
        PublicKey v = DeskCrypto.verifierKey(Base64.decode(pinned, Base64.DEFAULT));
        r = Base64.decode(getIntent().getStringExtra(R_BYTES), Base64.DEFAULT);
        byte[] sig = DeskCrypto.unhex(getIntent().getStringExtra(SIG));
        if (!DeskCrypto.signedByVerifier(v, r, sig)) throw new SecurityException(getString(R.string.desk_bad_signature));
        JSONObject d = new JSONObject(new String(r, "UTF-8"));
        if (!"r".equals(d.optString("type"))) throw new SecurityException(getString(R.string.desk_bad_signature));   // N2
        number = d.getLong("number");
        long last = DeskKeys.prefs(this).getLong(DeskKeys.LAST, 0);
        if (!DeskCrypto.fresh(d.getDouble("expires"), number, System.currentTimeMillis() / 1000.0, last))
            throw new IllegalStateException(getString(R.string.desk_stale));
        DeskKeys.prefs(this).edit().putLong(DeskKeys.LAST, number).apply();   // seen: never shown twice
        return d;
    }

    private void show(JSONObject d) {
        String title = title(d.optJSONObject("title"));
        String program = d.optString("program");
        say(getString(R.string.desk_wants));
        big(DeskCrypto.visible(title));
        say(getString(R.string.desk_program, DeskCrypto.visible(program)));
        say(getString("desktop".equals(d.optString("target")) ? R.string.desk_where_real : R.string.desk_where_virtual));
        JSONObject values = d.optJSONObject("values");
        StringBuilder all = new StringBuilder();
        if (values != null) {
            for (Iterator<String> k = values.keys(); k.hasNext(); ) {
                String name = k.next();
                String line = DeskCrypto.visible(name) + " = " + DeskCrypto.visible(String.valueOf(values.opt(name)));
                say(line);
                all.append(line).append('\n');
            }
        }
        long left = Math.round(d.optDouble("expires") - System.currentTimeMillis() / 1000.0);
        say(getString(R.string.desk_expires, Math.max(0, left), d.optString("procedure"), number));
        say(getString(R.string.desk_which_program));
        List<String> choices = new ArrayList<>();
        choices.add(program);
        List<String> others = new ArrayList<>();
        for (String p : PROGRAMS) if (!p.equals(program)) others.add(p);
        Collections.shuffle(others);
        choices.add(others.get(0));
        choices.add(others.get(1));
        Collections.shuffle(choices);
        for (String c : choices) {
            Button x = button(DeskCrypto.visible(c));
            x.setOnClickListener(v -> {
                if (c.equals(program)) ask(title, program, all.toString());
                else done(getString(R.string.desk_wrong_program));
            });
        }
        button(getString(R.string.desk_refuse)).setOnClickListener(v -> done(getString(R.string.desk_refused)));
    }

    private void ask(String title, String program, String values) {
        Signature s;
        try {
            s = DeskKeys.signer();
        } catch (Exception e) {
            done(getString(R.string.desk_key_gone));         // a new fingerprint enrolled, or the key removed: pair again
            return;
        }
        BiometricPrompt p = new BiometricPrompt.Builder(this)
            .setTitle(DeskCrypto.visible(title))
            .setSubtitle(DeskCrypto.visible(program))
            .setDescription(values)
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG
                                      | BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            .build();
        p.authenticate(new BiometricPrompt.CryptoObject(s), new CancellationSignal(), getMainExecutor(),
            new BiometricPrompt.AuthenticationCallback() {
                @Override
                public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult result) {
                    send(result.getCryptoObject().getSignature());
                }

                @Override
                public void onAuthenticationError(int code, CharSequence why) {
                    done(getString(R.string.desk_refused));
                }
            });
    }

    /** ρ: the phone's key signs R's very bytes, unlocked by the prompt for this one signature. */
    private void send(Signature unlocked) {
        box.removeAllViews();
        say(getString(R.string.desk_sending));
        new Thread(() -> {
            String text;
            try {
                unlocked.update(r);
                String rho = DeskCrypto.hex(unlocked.sign());
                int code = DeskNet.post(this, "/v1/aurora/desk/answer", new JSONObject().put("number", number).put("rho", rho));
                text = code == 200 ? getString(R.string.desk_sent) : getString(R.string.desk_not_sent, code);
            } catch (Exception e) {
                text = getString(R.string.desk_not_sent, 0);
            }
            String t = text;
            runOnUiThread(() -> done(t));
        }).start();
    }

    private String title(JSONObject t) {
        if (t == null) return "?";
        String lang = Locale.getDefault().getLanguage();
        if (t.has(lang)) return t.optString(lang);
        Iterator<String> k = t.keys();
        return k.hasNext() ? t.optString(k.next()) : "?";
    }

    private void done(String s) {
        box.removeAllViews();
        say(s);
        button(getString(R.string.desk_close)).setOnClickListener(v -> finish());
    }

    /** Owner, 2 Dec: the text ran under the clock and the wifi (Android 15 draws apps edge to edge): kept clear. */
    private static void clearOfBars(android.view.View v) {
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            v.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets b = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                                                             | android.view.WindowInsets.Type.displayCutout());
                view.setPadding(b.left, b.top, b.right, b.bottom);
                return android.view.WindowInsets.CONSUMED;
            });
        } else {
            v.setFitsSystemWindows(true);
        }
    }

    private void say(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(17);
        t.setTextIsSelectable(false);
        t.setPadding(0, 0, 0, 24);
        box.addView(t);
    }

    private void big(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(22);
        t.setPadding(0, 8, 0, 32);
        box.addView(t);
    }

    private Button button(String s) {
        Button x = new Button(this);
        x.setText(s);
        x.setAllCaps(false);
        x.setFilterTouchesWhenObscured(true);
        box.addView(x);
        return x;
    }
}
