package com.atomgradient.chronos.scaffold;

import com.atomgradient.chronos.ChronosV9JniRunner;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Comparator;

public final class ChronosV9AndroidConsumer {
    private ChronosV9AndroidConsumer() {}

    private static String extractJsonStr(String json, String key) {
        String pat = "\"" + key + "\":\"";
        int idx = json.indexOf(pat);
        if (idx < 0) throw new IllegalStateException("Missing key " + key);
        int cur = idx + pat.length();
        StringBuilder sb = new StringBuilder();
        while (cur < json.length()) {
            char c = json.charAt(cur++);
            if (c == '"') return sb.toString();
            if (c == '\\') {
                char esc = json.charAt(cur++);
                if (esc == '"' || esc == '\\' || esc == '/') sb.append(esc);
                else if (esc == 'n') sb.append('\n');
                else if (esc == 'r') sb.append('\r');
                else if (esc == 't') sb.append('\t');
                else sb.append(esc);
            } else {
                sb.append(c);
            }
        }
        throw new IllegalStateException("Unterminated key " + key);
    }

    private static long extractJsonLong(String json, String key) {
        String pat = "\"" + key + "\":";
        int idx = json.indexOf(pat);
        if (idx < 0) throw new IllegalStateException("Missing long key " + key);
        int beg = idx + pat.length();
        while (beg < json.length() && json.charAt(beg) == ' ') beg++;
        int end = beg;
        while (end < json.length() && Character.isDigit(json.charAt(end))) end++;
        return Long.parseLong(json.substring(beg, end));
    }

    private static void deleteDir(Path root) throws Exception {
        if (!Files.exists(root, LinkOption.NOFOLLOW_LINKS)) return;
        Files.walk(root)
            .sorted(Comparator.reverseOrder())
            .forEach(p -> {
                try {
                    Files.deleteIfExists(p);
                } catch (Exception ignored) {
                }
            });
    }

    private static Path preparePrivateRunDir(String rawWorkDir) throws Exception {
        Path callerRoot = Paths.get(rawWorkDir).toAbsolutePath();
        if (Files.exists(callerRoot, LinkOption.NOFOLLOW_LINKS)) {
            if (Files.isSymbolicLink(callerRoot) || !Files.isDirectory(callerRoot, LinkOption.NOFOLLOW_LINKS)) {
                throw new IllegalArgumentException("Refusing non-directory or symlink --work-dir: " + callerRoot);
            }
        } else {
            Files.createDirectories(callerRoot);
        }
        return Files.createTempDirectory(callerRoot, "chronos-run-");
    }

    public static void main(String[] args) throws Exception {
        String contractPath = null;
        String workDir = null;
        String outputPath = null;
        for (int i = 0; i < args.length; i++) {
            if ("--contract".equals(args[i]) && i + 1 < args.length) contractPath = args[++i];
            else if ("--work-dir".equals(args[i]) && i + 1 < args.length) workDir = args[++i];
            else if ("--output".equals(args[i]) && i + 1 < args.length) outputPath = args[++i];
        }
        if (contractPath == null || workDir == null || outputPath == null) {
            throw new IllegalArgumentException("Expected --contract, --work-dir, --output");
        }

        Path root = preparePrivateRunDir(workDir);
        try {
            String contractJson = new String(Files.readAllBytes(Paths.get(contractPath)), StandardCharsets.UTF_8);
            if (ChronosV9JniRunner.nativeValidateVersionManifestJson(contractJson) != 0) {
                throw new IllegalStateException("Version contract validation failed");
            }

            Path ksFilePath = root.resolve("ks").resolve("android_scaffold.v9ks");
            String ksPath = ksFilePath.toString();
            String ks1 = ChronosV9JniRunner.nativeGetOrCreateOsOwnerKeyHex(
                "com.atomgradient.scaffold.android", "owner_default", ksPath
            );
            String ks2 = ChronosV9JniRunner.nativeGetOrCreateOsOwnerKeyHex(
                "com.atomgradient.scaffold.android", "owner_default", ksPath
            );
            if (ks1.startsWith("ERROR:") || !ks1.equals(ks2)) {
                throw new IllegalStateException("Keystore roundtrip failed: " + ks1);
            }
            if (!System.getProperty("os.name", "").toLowerCase().contains("win")) {
                Files.setPosixFilePermissions(ksFilePath, PosixFilePermissions.fromString("rw-r--r--"));
                String badPerm = ChronosV9JniRunner.nativeGetOrCreateOsOwnerKeyHex(
                    "com.atomgradient.scaffold.android", "owner_default", ksPath
                );
                Files.setPosixFilePermissions(ksFilePath, PosixFilePermissions.fromString("rw-------"));
                if (!"ERROR:-403".equals(badPerm)) {
                    throw new IllegalStateException("Expected ERROR:-403 on 0644 keystore, got: " + badPerm);
                }
            }
            if (!"ERROR:-1".equals(
                ChronosV9JniRunner.nativeGetOrCreateOsOwnerKeyHex("../bad", "owner_default", ksPath)
            )) {
                throw new IllegalStateException("Expected ERROR:-1 on unsafe keystore label");
            }
            String ownerKeyHex = ks1.split("\\|", 2)[0];

            String[] devA = ChronosV9JniRunner.nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            String[] devB = ChronosV9JniRunner.nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            String[] p256 = ChronosV9JniRunner.nativeGenerateDeviceIdentityJson("ECDSA-P256-SHA256", "DHKEM-P256-HKDF-SHA256");
            String devASha = extractJsonStr(devA[1], "signing_pubkey_sha256");
            String devAB64 = extractJsonStr(devA[1], "signing_pubkey_b64url");
            String devBSha = extractJsonStr(devB[1], "signing_pubkey_sha256");
            String p256SigB64 = extractJsonStr(p256[1], "signing_pubkey_b64url");
            String p256KemB64 = extractJsonStr(p256[1], "kem_pubkey_b64url");

            int[] outRc = new int[1];
            String projKey = "proj-android-scaffold";
            String sketchKey = "sketch-android-scaffold";
            String lastVerId = "";

            // Default (1024x256) and non-default (512x128) dimensions
            int[][] dims = new int[][] { { 1024, 256 }, { 512, 128 } };
            for (int dIdx = 0; dIdx < dims.length; dIdx++) {
                int dRaw = dims[dIdx][0];
                int dModel = dims[dIdx][1];
                Path sub = root.resolve("dim_" + dRaw);
                String stateA = sub.resolve("state_a").toString();
                String stateB = sub.resolve("state_b").toString();

                long hA = ChronosV9JniRunner.nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
                if (hA == 0L) throw new IllegalStateException("nativeCreate hA returned 0L");
                try {
                    if (ChronosV9JniRunner.nativeOpenOrRecoverStateDir(hA, stateA, 0).startsWith("ERROR:")) {
                        throw new IllegalStateException("open stateA failed");
                    }
                    if (ChronosV9JniRunner.nativeTransactLearnEvent(
                        hA, stateA, "owner", "2026-11-19T06:00:00Z", "flight_gate", "Flight NH108 boarding gate is C38.", 4, 0
                    ).startsWith("ERROR:")) {
                        throw new IllegalStateException("learn stateA failed");
                    }
                } finally {
                    ChronosV9JniRunner.nativeDestroy(hA);
                }

                String[] staged;
                String verId;
                byte[] hotCt;
                byte[] coldCt;
                long scA = ChronosV9JniRunner.nativeSyncOpenJson(
                    sub.resolve("sync_a").toString(),
                    "{\"space_id\":\"spc_andscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_andscaffa0123456789a\",\"device_signing_pubkey_sha256\":\""
                        + devASha + "\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}",
                    outRc
                );
                if (scA == 0L || outRc[0] != 0) {
                    throw new IllegalStateException("nativeSyncOpenJson scA failed: " + outRc[0]);
                }
                try {
                    staged = ChronosV9JniRunner.nativeSyncStageLocal(
                        scA, stateA, dRaw, dModel, projKey, sketchKey, ownerKeyHex, 1795000100L, devA[2]
                    );
                    verId = extractJsonStr(staged[1], "version_id");
                    lastVerId = verId;
                    String idemKey = extractJsonStr(staged[1], "idempotency_key");
                    String intentSha = extractJsonStr(staged[1], "intent_sha256");
                    long usedBytes = extractJsonLong(staged[1], "hot_bytes") + extractJsonLong(staged[1], "cold_bytes");
                    hotCt = Files.readAllBytes(Paths.get(extractJsonStr(staged[1], "staged_hot_path")));
                    coldCt = Files.readAllBytes(Paths.get(extractJsonStr(staged[1], "staged_cold_path")));

                    String receipt = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,"
                        + "\"space_id\":\"spc_andscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\","
                        + "\"version_id\":\"" + verId + "\",\"receipt_id\":\"rcp_andscaff0123456789ab\","
                        + "\"transaction_id\":\"txn_andscaff0123456789ab\",\"idempotency_key\":\"" + idemKey + "\","
                        + "\"intent_sha256\":\"" + intentSha + "\",\"disposition\":\"advanced_head\","
                        + "\"head_version_id\":\"" + verId + "\",\"used_ciphertext_bytes\":" + usedBytes
                        + ",\"committed_at\":1795000105}";
                    if (!ChronosV9JniRunner.nativeSyncApplyReceiptJson(scA, receipt, dRaw, dModel, projKey, sketchKey, ownerKeyHex)
                        .contains("\"advanced_head\":true")) {
                        throw new IllegalStateException("applyReceipt failed");
                    }
                } finally {
                    ChronosV9JniRunner.nativeSyncClose(scA);
                }

                long scB = ChronosV9JniRunner.nativeSyncOpenJson(
                    sub.resolve("sync_b").toString(),
                    "{\"space_id\":\"spc_andscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_andscaffb0123456789a\",\"device_signing_pubkey_sha256\":\""
                        + devBSha + "\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}",
                    outRc
                );
                if (scB == 0L || outRc[0] != 0) {
                    throw new IllegalStateException("nativeSyncOpenJson scB failed: " + outRc[0]);
                }
                String restoreOut;
                try {
                    restoreOut = ChronosV9JniRunner.nativeSyncRestore(
                        scB, staged[2], hotCt, coldCt, dRaw, dModel, projKey, sketchKey, ownerKeyHex, stateB, devASha, devAB64
                    );
                } finally {
                    ChronosV9JniRunner.nativeSyncClose(scB);
                }
                if (!restoreOut.contains(verId)) {
                    throw new IllegalStateException("restoreRemote failed: " + restoreOut);
                }

                long hB = ChronosV9JniRunner.nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
                if (hB == 0L) throw new IllegalStateException("nativeCreate hB returned 0L");
                try {
                    if (ChronosV9JniRunner.nativeOpenOrRecoverStateDir(hB, stateB, 0).startsWith("ERROR:")) {
                        throw new IllegalStateException("open stateB failed");
                    }
                    String cap1 = ChronosV9JniRunner.nativeRouteQueryCapsule(hB, "What is Flight NH108 boarding gate?", 0, "NOW", "NOW");
                    if (!cap1.contains("C38")) {
                        throw new IllegalStateException("Restored capsule missing C38");
                    }
                    if (ChronosV9JniRunner.nativeTransactLearnEvent(
                        hB, stateB, "owner", "2026-11-19T06:10:00Z", "hotel_room", "Hotel check-in suite is 1904.", 4, 0
                    ).startsWith("ERROR:")) {
                        throw new IllegalStateException("continued learn failed");
                    }
                    String cap2 = ChronosV9JniRunner.nativeRouteQueryCapsule(hB, "What is Hotel check-in suite?", 0, "NOW", "NOW");
                    if (!cap2.contains("1904")) {
                        throw new IllegalStateException("Continued capsule missing 1904");
                    }
                    String agentHandle = ChronosV9JniRunner.nativeMintPublicAgentHandle(hB, "chronos-v9-lineage-v1", 2, "nonce_android_scaffold");
                    if (!agentHandle.contains("\"chronos.v9.agent_public_handle.v1\"")
                        || agentHandle.contains(ownerKeyHex)
                        || agentHandle.contains("C38")) {
                        throw new IllegalStateException("Bad agent handle: " + agentHandle);
                    }
                    for (String badTok : new String[] { "\"B125\"", "-21.5", "021.5", "21." }) {
                        String badEnv = "{\"schema\":\"chronos.cloud.model_unlock_envelope.v1\",\"contract_version\":" + badTok + "}";
                        String badUl = ChronosV9JniRunner.nativeApplyModelUnlockP256(
                            hB, badEnv, "[]", "prj_andscaff0123456789ab", "live",
                            "dev_andp2560123456789abc", "grt_andscaff0123456789ab", "rls_andscaff0123456789ab",
                            "AtomGradient/Qwen3.5-0.8B-Chronos-4bit",
                            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                            p256[3], 1795000200L, "0_8b"
                        );
                        if (!badUl.startsWith("ERROR:")) {
                            throw new IllegalStateException("Expected ERROR: for malformed unlock envelope " + badTok);
                        }
                    }
                } finally {
                    ChronosV9JniRunner.nativeDestroy(hB);
                }

                // C-03 historical version delete staging + cross-instance outbox replay + quota watermark ack
                String syncACfg = "{\"space_id\":\"spc_andscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_andscaffa0123456789a\",\"device_signing_pubkey_sha256\":\""
                    + devASha + "\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
                String syncAPath = sub.resolve("sync_a").toString();
                String verId2;
                long v2QuotaBytes;
                String delIdemKey;
                String delIntentSha;
                long scA2 = ChronosV9JniRunner.nativeSyncOpenJson(syncAPath, syncACfg, outRc);
                if (scA2 == 0L || outRc[0] != 0) {
                    throw new IllegalStateException("nativeSyncOpenJson scA2 failed: " + outRc[0]);
                }
                try {
                    String[] staged2 = ChronosV9JniRunner.nativeSyncStageLocal(
                        scA2, stateB, dRaw, dModel, projKey, sketchKey, ownerKeyHex, 1795000110L, devA[2]
                    );
                    verId2 = extractJsonStr(staged2[1], "version_id");
                    String idemKey2 = extractJsonStr(staged2[1], "idempotency_key");
                    String intentSha2 = extractJsonStr(staged2[1], "intent_sha256");
                    v2QuotaBytes = extractJsonLong(staged2[1], "hot_bytes") + extractJsonLong(staged2[1], "cold_bytes");
                    long totalUsed = (long) hotCt.length + (long) coldCt.length + v2QuotaBytes;
                    String receipt2 = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,"
                        + "\"space_id\":\"spc_andscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\","
                        + "\"version_id\":\"" + verId2 + "\",\"receipt_id\":\"rcp_andscaf20123456789ab\","
                        + "\"transaction_id\":\"txn_andscaf20123456789ab\",\"idempotency_key\":\"" + idemKey2 + "\","
                        + "\"intent_sha256\":\"" + intentSha2 + "\",\"disposition\":\"advanced_head\","
                        + "\"head_version_id\":\"" + verId2 + "\",\"used_ciphertext_bytes\":" + totalUsed
                        + ",\"committed_at\":1795000115}";
                    if (!ChronosV9JniRunner.nativeSyncApplyReceiptJson(scA2, receipt2, dRaw, dModel, projKey, sketchKey, ownerKeyHex)
                        .contains("\"advanced_head\":true")) {
                        throw new IllegalStateException("applyReceipt v2 failed");
                    }
                    String delJson = ChronosV9JniRunner.nativeSyncStageDeleteJson(scA2, verId);
                    if (delJson.startsWith("ERROR:") || !delJson.contains("\"replayed_from_outbox\":false")) {
                        throw new IllegalStateException("stageDelete failed: " + delJson);
                    }
                    delIdemKey = extractJsonStr(delJson, "idempotency_key");
                    delIntentSha = extractJsonStr(delJson, "intent_sha256");
                    if (!delIdemKey.startsWith("idem_del_")) {
                        throw new IllegalStateException("Unexpected delete idempotency prefix: " + delIdemKey);
                    }
                } finally {
                    ChronosV9JniRunner.nativeSyncClose(scA2);
                }

                long scA3 = ChronosV9JniRunner.nativeSyncOpenJson(syncAPath, syncACfg, outRc);
                if (scA3 == 0L || outRc[0] != 0) {
                    throw new IllegalStateException("nativeSyncOpenJson scA3 failed: " + outRc[0]);
                }
                try {
                    String replayJson = ChronosV9JniRunner.nativeSyncStageDeleteJson(scA3, verId);
                    if (!replayJson.contains("\"replayed_from_outbox\":true")
                        || !delIdemKey.equals(extractJsonStr(replayJson, "idempotency_key"))
                        || !delIntentSha.equals(extractJsonStr(replayJson, "intent_sha256"))) {
                        throw new IllegalStateException("stageDelete outbox replay mismatch: " + replayJson);
                    }
                    for (String bad : new String[] { "B125", "-21.5", "021.5", "21." }) {
                        if (!"ERROR:-3".equals(ChronosV9JniRunner.nativeSyncStageDeleteJson(scA3, bad))) {
                            throw new IllegalStateException("Expected ERROR:-3 on stageDelete for " + bad);
                        }
                        if (ChronosV9JniRunner.nativeSyncApplyDeleteAck(scA3, verId, bad, v2QuotaBytes) != -409) {
                            throw new IllegalStateException("Expected -409 on applyDeleteAck for " + bad);
                        }
                    }
                    if (ChronosV9JniRunner.nativeSyncApplyDeleteAck(scA3, verId, delIdemKey, 9007199254740992L) != -3) {
                        throw new IllegalStateException("Expected -3 above v1 byteCount max");
                    }
                    if (ChronosV9JniRunner.nativeSyncApplyDeleteAck(scA3, verId, delIdemKey, v2QuotaBytes) != 0) {
                        throw new IllegalStateException("applyDeleteAck failed");
                    }
                    if (ChronosV9JniRunner.nativeSyncApplyDeleteAck(scA3, verId, delIdemKey, 999999999L) != 0) {
                        throw new IllegalStateException("applyDeleteAck idempotent replay failed");
                    }
                } finally {
                    ChronosV9JniRunner.nativeSyncClose(scA3);
                }

                long scA4 = ChronosV9JniRunner.nativeSyncOpenJson(syncAPath, syncACfg, outRc);
                if (scA4 == 0L || outRc[0] != 0) {
                    throw new IllegalStateException("nativeSyncOpenJson scA4 failed: " + outRc[0]);
                }
                try {
                    String stJson = ChronosV9JniRunner.nativeSyncStatusJson(scA4);
                    if (!verId2.equals(extractJsonStr(stJson, "head_version_id"))
                        || extractJsonLong(stJson, "used_ciphertext_bytes") != v2QuotaBytes) {
                        throw new IllegalStateException("Post-delete status mismatch: " + stJson);
                    }
                } finally {
                    ChronosV9JniRunner.nativeSyncClose(scA4);
                }
            }

            String fxPath = System.getenv("CHRONOS_V9_TEST_B1_FIXTURE_PATH");
            if (fxPath == null || fxPath.isEmpty()) {
                throw new IllegalStateException("Missing CHRONOS_V9_TEST_B1_FIXTURE_PATH");
            }
            String bundleJson = new String(Files.readAllBytes(Paths.get(fxPath)), StandardCharsets.UTF_8);
            String fxKid = extractJsonStr(bundleJson, "kid");
            String fxPrj = extractJsonStr(bundleJson, "project_id");
            String fxEnv = extractJsonStr(bundleJson, "environment");
            String fxDev = extractJsonStr(bundleJson, "device_id");
            String fxGrt = extractJsonStr(bundleJson, "grant_id");
            String fxLeaseId = extractJsonStr(bundleJson, "lease_id");
            String fxRls = extractJsonStr(bundleJson, "release_id");
            String modelId = extractJsonStr(bundleJson, "model_id");
            String modelSha = extractJsonStr(bundleJson, "model_sha256");
            String fxSigPriv = extractJsonStr(bundleJson, "signing_priv_hex");
            String fxSigPub = extractJsonStr(bundleJson, "signing_pubkey_b64url");
            String fxKemPriv = extractJsonStr(bundleJson, "kem_priv_hex");
            String fxKemPub = extractJsonStr(bundleJson, "kem_pubkey_b64url");
            String grantJson = extractJsonStr(bundleJson, "device_grant_json");
            String unlockEnvJson = extractJsonStr(bundleJson, "model_unlock_envelope_json");
            String activeKrJson = extractJsonStr(bundleJson, "platform_keyring_json");

            String leaseDir = root.resolve("lease_store").toString();
            String leaseCfg = "{\"project_id\":\"" + fxPrj + "\",\"environment\":\"" + fxEnv + "\",\"device_id\":\"" + fxDev + "\","
                + "\"signing_suite\":\"ECDSA-P256-SHA256\",\"signing_pubkey_b64url\":\"" + fxSigPub + "\","
                + "\"kem_suite\":\"DHKEM-P256-HKDF-SHA256\",\"kem_pubkey_b64url\":\"" + fxKemPub + "\",\"renewal_lead_seconds\":86400}";
            long lsWrite = ChronosV9JniRunner.nativeLeaseOpenJson(leaseDir, leaseCfg, outRc);
            if (lsWrite == 0L || outRc[0] != 0) throw new IllegalStateException("leaseOpen failed: " + outRc[0]);
            try {
                if (!"ERROR:-404".equals(ChronosV9JniRunner.nativeLeaseGetGrantBindingJson(lsWrite, modelId))) {
                    throw new IllegalStateException("Expected ERROR:-404 before grant save");
                }
                String regJson = ChronosV9JniRunner.nativeLeaseBuildRegistrationJson(
                    lsWrite, "0.1.0", "android", "com.atomgradient.scaffold.android",
                    "chl_andscaff0123456789ab", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    fxRls, modelId, modelSha, "idem_android_scaffold_reg_0001", null, 1795000120L, fxSigPriv
                );
                if (!regJson.contains("\"platform\":\"android\"")) {
                    throw new IllegalStateException("Bad registration json");
                }

                if (ChronosV9JniRunner.nativeLeaseSaveArtifactsWithKeyring(lsWrite, grantJson, null, activeKrJson, 1795000130L) != 0) {
                    throw new IllegalStateException("saveArtifacts grant-only failed");
                }
                String bindInit = ChronosV9JniRunner.nativeLeaseGetGrantBindingJson(lsWrite, modelId);
                if (bindInit.startsWith("ERROR:")
                    || !fxDev.equals(extractJsonStr(bindInit, "device_id"))
                    || !fxGrt.equals(extractJsonStr(bindInit, "grant_id"))
                    || !"".equals(extractJsonStr(bindInit, "prior_lease_id"))) {
                    throw new IllegalStateException("Unexpected grant-only binding: " + bindInit);
                }
                for (String bad : new String[] { "B125", "-21.5", "021.5", "21." }) {
                    String badRen = ChronosV9JniRunner.nativeLeaseBuildRenewalJson(
                        lsWrite, bad, "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
                        fxRls, modelId, modelSha, "idem_android_scaffold_ren_bad0", 1795000140L, fxSigPriv
                    );
                    if (!"ERROR:-3".equals(badRen)) {
                        throw new IllegalStateException("Expected ERROR:-3 on buildRenewal for " + bad + ", got " + badRen);
                    }
                }
                String initRen = ChronosV9JniRunner.nativeLeaseBuildRenewalJson(
                    lsWrite, "chl_andscaffren012345678", "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
                    fxRls, modelId, modelSha, "idem_android_scaffold_ren_0001", 1795000140L, fxSigPriv
                );
                if (!initRen.contains("\"chronos.cloud.model_unlock_request.v1\"")
                    || !initRen.contains("\"" + fxGrt + "\"")) {
                    throw new IllegalStateException("Bad initial renewal json: " + initRen);
                }

                if (ChronosV9JniRunner.nativeLeaseSaveArtifactsWithKeyring(lsWrite, null, unlockEnvJson, activeKrJson, 1795000150L) != 0) {
                    throw new IllegalStateException("saveArtifacts envelope failed");
                }
            } finally {
                ChronosV9JniRunner.nativeLeaseClose(lsWrite);
            }

            long lsRead = ChronosV9JniRunner.nativeLeaseOpenJson(leaseDir, leaseCfg, outRc);
            if (lsRead == 0L || outRc[0] != 0) throw new IllegalStateException("lease reopen failed");
            try {
                String bindReopen = ChronosV9JniRunner.nativeLeaseGetGrantBindingJson(lsRead, modelId);
                if (bindReopen.startsWith("ERROR:") || !fxLeaseId.equals(extractJsonStr(bindReopen, "prior_lease_id"))) {
                    throw new IllegalStateException("Expected prior_lease_id after reopen: " + bindReopen);
                }
                String[] chk = ChronosV9JniRunner.nativeLeaseCheckOfflineJson(lsRead, fxRls, modelId, modelSha, 1795000200L);
                if (!"OK".equals(chk[0])) throw new IllegalStateException("checkOffline failed: " + chk[0]);
                String ren2 = ChronosV9JniRunner.nativeLeaseBuildRenewalJson(
                    lsRead, "chl_andscaffren201234567", "IIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIII",
                    fxRls, modelId, modelSha, "idem_android_scaffold_ren_0002", 1795000205L, fxSigPriv
                );
                if (!ren2.contains("\"chronos.cloud.model_unlock_request.v1\"")) {
                    throw new IllegalStateException("Bad reopened renewal json: " + ren2);
                }

                long hUl = ChronosV9JniRunner.nativeCreate(1024, 256, projKey, sketchKey, ownerKeyHex);
                if (hUl == 0L) throw new IllegalStateException("nativeCreate hUl failed");
                try {
                    if (ChronosV9JniRunner.nativeGetSovereignHasFaUnlockKernel(hUl) != 0) {
                        throw new IllegalStateException("Expected unlocked=0 before B1 unlock");
                    }
                    String ulMeta = ChronosV9JniRunner.nativeApplyModelUnlockP256(
                        hUl, chk[2], activeKrJson, fxPrj, fxEnv,
                        fxDev, fxGrt, fxRls,
                        modelId, modelSha, fxKemPriv, 1795000200L, "0_8b"
                    );
                    if (ulMeta.startsWith("ERROR:") || ChronosV9JniRunner.nativeGetSovereignHasFaUnlockKernel(hUl) != 1) {
                        throw new IllegalStateException("B1 unlock failed: " + ulMeta);
                    }
                } finally {
                    ChronosV9JniRunner.nativeDestroy(hUl);
                }

                if (ChronosV9JniRunner.nativeLeaseRecordRevocation(lsRead, fxKid, null, null) != 0) {
                    throw new IllegalStateException("recordRevocation failed");
                }
                String[] chkRev = ChronosV9JniRunner.nativeLeaseCheckOfflineJson(lsRead, fxRls, modelId, modelSha, 1795000210L);
                String bindRev = ChronosV9JniRunner.nativeLeaseGetGrantBindingJson(lsRead, modelId);
                String renRev = ChronosV9JniRunner.nativeLeaseBuildRenewalJson(
                    lsRead, "chl_andscaffren301234567", "MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM",
                    fxRls, modelId, modelSha, "idem_android_scaffold_ren_0003", 1795000215L, fxSigPriv
                );
                if (!"ERROR:-403".equals(chkRev[0]) || !"ERROR:-403".equals(bindRev) || !"ERROR:-403".equals(renRev)) {
                    throw new IllegalStateException("Expected ERROR:-403 after revocation, got: " + chkRev[0] + " / " + bindRev + " / " + renRev);
                }
            } finally {
                ChronosV9JniRunner.nativeLeaseClose(lsRead);
            }

            for (String badNum : new String[] { "B125", "-21.5", "021.5", "21." }) {
                String badCfg = "{\"project_id\":\"prj_andscaff0123456789ab\",\"environment\":\"live\",\"signing_pubkey_b64url\":\""
                    + p256SigB64 + "\",\"kem_pubkey_b64url\":\"" + p256KemB64 + "\",\"renewal_lead_seconds\":" + badNum + "}";
                long badLs = ChronosV9JniRunner.nativeLeaseOpenJson(root.resolve("bad_ls").toString(), badCfg, outRc);
                if (badLs != 0L || outRc[0] != -3) {
                    throw new IllegalStateException("Expected 0L / -3 on LeaseStore for " + badNum);
                }
                long badSc = ChronosV9JniRunner.nativeSyncOpenJson(root.resolve("bad_sc").toString(), badCfg, outRc);
                if (badSc != 0L || outRc[0] != -3) {
                    throw new IllegalStateException("Expected 0L / -3 on SyncClient for " + badNum);
                }
            }

            // C-04 KeyEnvelope v1 (`device_to_device` + `recovery_rebind`), offline RecoveryKey, anti-downgrade (-403), & 3-class counterexamples
            String[] devC = ChronosV9JniRunner.nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            String devBKemB64 = extractJsonStr(devB[1], "kem_pubkey_b64url");
            String devCSigB64 = extractJsonStr(devC[1], "signing_pubkey_b64url");
            String devCKemB64 = extractJsonStr(devC[1], "kem_pubkey_b64url");

            String recCode = ChronosV9JniRunner.nativeRecoveryGenerateCode();
            if (!recCode.startsWith("CHRK-") || recCode.length() < 50) {
                throw new IllegalStateException("Invalid recovery key code");
            }
            String comJson = ChronosV9JniRunner.nativeRecoveryCreateCommitmentJson(
                "spc_andscaff0123456789ab", 1, "HKDF-SHA256-RECOVERY-256", 1,
                recCode, projKey, sketchKey, ownerKeyHex,
                "dev_andscaffa0123456789a", devA[2], 1795000220L
            );
            if (comJson.startsWith("ERROR:")) {
                throw new IllegalStateException("createRecoveryCommitment failed: " + comJson);
            }
            String recVerPub = extractJsonStr(comJson, "recovery_verifier_pubkey_b64url");

            String d2dEnvJson = ChronosV9JniRunner.nativeKeyEnvelopeSealDeviceToDeviceJson(
                "env_andd2d0123456789abcde", "spc_andscaff0123456789ab", "chronos-v9-lineage-v1", 1,
                "dev_andscaffa0123456789a", devA[2], "dev_andscaffb0123456789a", devBKemB64,
                projKey, sketchKey, ownerKeyHex, 1795000230L, 1795000830L
            );
            if (d2dEnvJson.startsWith("ERROR:")) {
                throw new IllegalStateException("sealDeviceToDevice failed: " + d2dEnvJson);
            }
            String[] d2dUnseal = ChronosV9JniRunner.nativeKeyEnvelopeUnsealCredentialsJson(
                d2dEnvJson, "spc_andscaff0123456789ab", "chronos-v9-lineage-v1",
                "dev_andscaffb0123456789a", devAB64, devB[3],
                null, null, null, 1795000240L
            );
            if (!"OK".equals(d2dUnseal[0]) || !ownerKeyHex.equals(extractJsonStr(d2dUnseal[1], "owner_key"))) {
                throw new IllegalStateException("d2d unseal failed: " + d2dUnseal[0]);
            }

            String chalId = "chl_andrec0123456789abcde";
            String chalNonce = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
            String[] rebound = ChronosV9JniRunner.nativeRecoveryRebindAndSealEnvelopeJson(
                comJson, recCode, "spc_andscaff0123456789ab", devAB64,
                "env_andrec0123456789abcde", "chronos-v9-lineage-v1",
                "dev_andscaffc0123456789a", devC[2], devCKemB64,
                chalId, chalNonce, 1795000250L, 1795000550L
            );
            if (!"OK".equals(rebound[0]) || !ownerKeyHex.equals(extractJsonStr(rebound[2], "owner_key"))) {
                throw new IllegalStateException("recoveryRebind failed: " + rebound[0]);
            }

            String[] downgrade = ChronosV9JniRunner.nativeKeyEnvelopeUnsealCredentialsJson(
                d2dEnvJson, "spc_andscaff0123456789ab", "chronos-v9-lineage-v1",
                "dev_andscaffb0123456789a", devAB64, devB[3],
                recVerPub, chalId, chalNonce, 1795000260L
            );
            if (!"ERROR:-403".equals(downgrade[0])) {
                throw new IllegalStateException("Expected ERROR:-403 on downgrade, got " + downgrade[0]);
            }

            String[] recUnseal = ChronosV9JniRunner.nativeKeyEnvelopeUnsealCredentialsJson(
                rebound[1], "spc_andscaff0123456789ab", "chronos-v9-lineage-v1",
                "dev_andscaffc0123456789a", devCSigB64, devC[3],
                recVerPub, chalId, chalNonce, 1795000260L
            );
            if (!"OK".equals(recUnseal[0]) || !ownerKeyHex.equals(extractJsonStr(recUnseal[1], "owner_key"))) {
                throw new IllegalStateException("recovery_rebind unseal failed: " + recUnseal[0]);
            }

            for (String badKg : new String[] { "\"B125\"", "-21.5", "021.5", "21." }) {
                String badEnv = d2dEnvJson.replace("\"key_generation\":1", "\"key_generation\":" + badKg);
                String[] badRes = ChronosV9JniRunner.nativeKeyEnvelopeUnsealCredentialsJson(
                    badEnv, "spc_andscaff0123456789ab", "chronos-v9-lineage-v1",
                    "dev_andscaffb0123456789a", devAB64, devB[3],
                    null, null, null, 1795000240L
                );
                if (!"ERROR:-3".equals(badRes[0])) {
                    throw new IllegalStateException("Expected ERROR:-3 for bad key_generation " + badKg + ", got " + badRes[0]);
                }
            }

            String devBSigB64 = extractJsonStr(devB[1], "signing_pubkey_b64url");
            String spcRegJson = ChronosV9JniRunner.nativeSpaceBuildDeviceRegistrationJson(
                "spc_andscaff0123456789ab", "Ed25519", devBSigB64,
                "DHKEM-X25519-HKDF-SHA256", devBKemB64,
                chalId, chalNonce, "idem_and_space_enroll_000100", devB[2]
            );
            if (spcRegJson.startsWith("ERROR:") || !spcRegJson.contains("\"chronos.cloud.space_device_registration.v1\"")) {
                throw new IllegalStateException("spaceBuildDeviceRegistration failed: " + spcRegJson);
            }
            String wrongSpcReg = ChronosV9JniRunner.nativeSpaceBuildDeviceRegistrationJson(
                "spc_andscaff0123456789ab", "Ed25519", devBSigB64,
                "DHKEM-X25519-HKDF-SHA256", devBKemB64,
                chalId, chalNonce, "idem_and_space_enroll_000100", devA[2]
            );
            if (!"ERROR:-403".equals(wrongSpcReg)) {
                throw new IllegalStateException("Expected ERROR:-403 on wrong space reg key, got " + wrongSpcReg);
            }
            for (String badTok : new String[] { "B125", "-21.5", "021.5", "21." }) {
                String badSpc = ChronosV9JniRunner.nativeSpaceBuildDeviceRegistrationJson(
                    badTok, "Ed25519", devBSigB64,
                    "DHKEM-X25519-HKDF-SHA256", devBKemB64,
                    chalId, chalNonce, "idem_and_space_enroll_000100", devB[2]
                );
                if (!"ERROR:-3".equals(badSpc)) {
                    throw new IllegalStateException("Expected ERROR:-3 on bad space reg " + badTok + ", got " + badSpc);
                }
            }

            Path outFile = Paths.get(outputPath).toAbsolutePath();
            if (outFile.getParent() != null) {
                Files.createDirectories(outFile.getParent());
            }
            String outJson = "{\n"
                + "  \"consumer\": \"android_jni_kotlin\",\n"
                + "  \"release_tier\": \"ga\",\n"
                + "  \"restored_version_id\": \"" + lastVerId + "\",\n"
                + "  \"b1_fa_unlock_kernel_active\": true,\n"
                + "  \"c03_delete_and_c04_lease_renewal_verified\": true,\n"
                + "  \"c04_key_envelope_and_recovery_verified\": true,\n"
                + "  \"c04_space_device_enrollment_verified\": true,\n"
                + "  \"agent_handle_schema\": \"chronos.v9.agent_public_handle.v1\"\n"
                + "}\n";
            Files.write(outFile, outJson.getBytes(StandardCharsets.UTF_8));
        } finally {
            deleteDir(root);
        }
    }
}
