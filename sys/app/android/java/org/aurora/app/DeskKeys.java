// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.security.keystore.StrongBoxUnavailableException;
import android.util.Base64;

import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.cert.Certificate;
import java.security.spec.ECGenParameterSpec;

/**
 * N157: the phone's approval key. Made in Android's Keystore (StrongBox when the phone has one), never leaving it;
 * every use needs the fingerprint or the phone's PIN (no time window); a new fingerprint enrolled kills it. The
 * attestation's chain goes to root, which checks it is this app's key in the phone's hardware before trusting it.
 * The verifier's public key and installation are pinned here at pairing: what comes later is checked against them.
 */
final class DeskKeys {
    static final String ALIAS = "aurora-desk";
    static final String INSTALL = "desk_install", VERIFIER = "desk_verifier", LAST = "desk_last", PAIRED = "desk_paired";
    static final String CONFIRMED = "desk_confirmed";       // the installation root said it trusts (news from Aurora)

    private DeskKeys() {}

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("aurora_desk", Context.MODE_PRIVATE);
    }

    static boolean supported() {
        return Build.VERSION.SDK_INT >= 30;               // per-use auth with the fingerprint OR the PIN, and CryptoObject
    }

    /** A new key (the old one deleted: a new pairing revokes the old), its attestation chain as base64 DER. */
    static String[] make(Context c, String install, byte[] verifierSpki) throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(ALIAS)) ks.deleteEntry(ALIAS);
        byte[] challenge = DeskCrypto.challenge(install, verifierSpki);
        boolean strong = c.getPackageManager().hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE);
        try {
            generate(challenge, strong);
        } catch (StrongBoxUnavailableException e) {
            generate(challenge, false);
        }
        Certificate[] chain = ks.getCertificateChain(ALIAS);
        String[] out = new String[chain.length];
        for (int i = 0; i < chain.length; i++) out[i] = Base64.encodeToString(chain[i].getEncoded(), Base64.NO_WRAP);
        return out;
    }

    private static void generate(byte[] challenge, boolean strongBox) throws Exception {
        KeyGenParameterSpec.Builder b = new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG | KeyProperties.AUTH_DEVICE_CREDENTIAL)
            .setInvalidatedByBiometricEnrollment(true)
            .setAttestationChallenge(challenge);
        if (strongBox) b.setIsStrongBoxBacked(true);
        KeyPairGenerator g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
        g.initialize(b.build());
        g.generateKeyPair();
    }

    /** The phone key's public half (DER), for its fingerprint. */
    static byte[] publicDer() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        Certificate cert = ks.getCertificate(ALIAS);
        return cert == null ? null : cert.getPublicKey().getEncoded();
    }

    /** A signature object on the key, to be unlocked by the BiometricPrompt (CryptoObject): usable once, after it. */
    static Signature signer() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        Signature s = Signature.getInstance("SHA256withECDSA");
        s.initSign((PrivateKey) ks.getKey(ALIAS, null));
        return s;
    }
}
