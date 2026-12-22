// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

/**
 * N180 §14, «Condividi → Aurora»: a 3D model shared from another app (the printer maker's app, the browser's
 * downloads) goes to the user's models folder on Aurora, after a «yes» on the phone — another app starting this screen
 * by itself sends nothing. Only content: addresses (never file:), only .stl/.3mf/.obj/.step and a .zip of them.
 */
public class ShareActivity extends Activity {
    @Override
    @SuppressWarnings("deprecation")
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Intent i = getIntent();
        List<Uri> uris = new ArrayList<>();
        if (Intent.ACTION_SEND.equals(i.getAction())) {
            Uri u = i.getParcelableExtra(Intent.EXTRA_STREAM);
            if (u != null) uris.add(u);
        } else if (Intent.ACTION_SEND_MULTIPLE.equals(i.getAction())) {
            ArrayList<Uri> l = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (l != null) uris.addAll(l);
        }
        uris.removeIf(u -> u == null || !"content".equals(u.getScheme()));
        if (getSharedPreferences(MainActivity.PREFS, Context.MODE_PRIVATE).getString(MainActivity.ADDRESS, null) == null) {
            done(getString(R.string.model_login));
            return;
        }
        List<String> all = ModelUpload.names(this, uris), names = new ArrayList<>();
        List<Uri> keep = new ArrayList<>();
        for (int k = 0; k < uris.size(); k++) {
            if (ModelUpload.wanted(all.get(k))) { keep.add(uris.get(k)); names.add(all.get(k)); }
        }
        if (keep.isEmpty()) { done(getString(R.string.model_none)); return; }
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(R.string.share_label)
            .setMessage(getString(R.string.share_ask, String.join("\n", names)))
            .setPositiveButton(R.string.share_send, (d, w) -> {
                Toast.makeText(this, getString(R.string.model_sending, String.join(", ", names)), Toast.LENGTH_LONG).show();
                ModelUpload.share(this, keep, names);                // closes this screen once the files are copied
            })
            .setNegativeButton(R.string.share_cancel, (d, w) -> finish())
            .setOnCancelListener(d -> finish())
            .show();
    }

    private void done(String why) {
        Toast.makeText(this, why, Toast.LENGTH_LONG).show();
        finish();
    }
}
