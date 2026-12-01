// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 A.U.R.O.R.A. Project
package org.aurora.app;

import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;

/**
 * N157: the desktop verifier's side the phone checks, in plain java.security (no Android class: a plain JVM test runs
 * it against the server's own verifier). The same rules as desk/verifier.py summary_ok: the verifier's signature on
 * these very bytes (SHA256withECDSA, P-256), not expired by more than LATE_S, a number above the last one seen.
 */
final class DeskCrypto {
    static final long LATE_S = 600;                       // the phone's clock may be off: the verifier checks the expiry

    private DeskCrypto() {}

    /** The verifier's key from its SubjectPublicKeyInfo (DER), as `aurora-root desk pair` prints it. */
    static PublicKey verifierKey(byte[] spki) throws Exception {
        return KeyFactory.getInstance("EC").generatePublic(new X509EncodedKeySpec(spki));
    }

    /** Whether `sig` is the verifier's signature on `r`'s bytes. */
    static boolean signedByVerifier(PublicKey v, byte[] r, byte[] sig) {
        try {
            Signature s = Signature.getInstance("SHA256withECDSA");
            s.initVerify(v);
            s.update(r);
            return s.verify(sig);
        } catch (Exception e) {
            return false;
        }
    }

    /** Not expired by more than LATE_S, and a number never seen (above the last one: the verifier's start time in ms). */
    static boolean fresh(double expires, long number, double nowS, long lastSeen) {
        return nowS <= expires + LATE_S && number > lastSeen;
    }

    /** The fingerprint compared by eye with the terminal's: sha256 of the DER, the first 16 bytes, groups of four. */
    static String fingerprint(byte[] der) throws Exception {
        byte[] h = MessageDigest.getInstance("SHA-256").digest(der);
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < 16; i++) {
            if (i > 0 && i % 2 == 0) b.append(' ');
            b.append(String.format("%02X", h[i] & 0xff));
        }
        return b.toString();
    }

    /** The attestation's challenge: it ties the phone's key to this installation and this verifier's key. */
    static byte[] challenge(String install, byte[] verifierSpki) throws Exception {
        MessageDigest d = MessageDigest.getInstance("SHA-256");
        d.update("aurora-desk-pair\0".getBytes(StandardCharsets.UTF_8));
        d.update(install.getBytes(StandardCharsets.UTF_8));
        d.update((byte) 0);
        d.update(verifierSpki);
        return d.digest();
    }

    /** Text as it must be read: invisible, bidi and control characters written out (‮), never acting. */
    static String visible(String s) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < s.length(); ) {
            int c = s.codePointAt(i);
            int t = Character.getType(c);
            boolean hidden = t == Character.CONTROL || t == Character.FORMAT || t == Character.LINE_SEPARATOR
                || t == Character.PARAGRAPH_SEPARATOR || t == Character.NON_SPACING_MARK && i == 0
                || t == Character.SPACE_SEPARATOR && c != ' ' || t == Character.PRIVATE_USE || t == Character.UNASSIGNED;
            if (hidden) b.append(String.format("\\u%04X", c));
            else b.appendCodePoint(c);
            i += Character.charCount(c);
        }
        return b.toString();
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format("%02x", x & 0xff));
        return s.toString();
    }

    static byte[] unhex(String h) {
        if (h.length() % 2 != 0) throw new IllegalArgumentException("odd hex");
        byte[] out = new byte[h.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(h.substring(2 * i, 2 * i + 2), 16);
        return out;
    }
}
