package com.atomgradient.chronos;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * JNI Bridge & Verification Runner for ULTRA-P4-1 / DEBT-3 (`libchronos_v9.so` / `libchronos_v9_jni.dylib`).
 */
public final class ChronosV9JniRunner {
    static {
        System.loadLibrary("chronos_v9");
    }

    public static native String nativeVersion();

    public static native String nativeVersionManifestJson();

    public static native int nativeValidateVersionManifestJson(String jsonUtf8);

    public static native String nativeComputeModelFingerprint(String modelPath);

    public static native String nativeKeyProviderName();

    public static native String nativeDeriveStrongBoxKey(String keyAlias);

    static String deriveAndroidKeystoreHmacHex(String keyAlias) throws Exception {
        if (keyAlias == null || keyAlias.isEmpty()) {
            throw new IllegalArgumentException("keyAlias must not be empty");
        }
        java.security.KeyStore ks = java.security.KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        String masterAlias = "com.atomgradient.chronos.v9.owner_master_key";
        javax.crypto.SecretKey sk = (javax.crypto.SecretKey) ks.getKey(masterAlias, null);
        if (sk == null) {
            Class<?> builderCls = Class.forName("android.security.keystore.KeyGenParameterSpec$Builder");
            Object builder = builderCls.getConstructor(String.class, int.class).newInstance(masterAlias, 4);
            java.security.spec.AlgorithmParameterSpec spec =
                (java.security.spec.AlgorithmParameterSpec) builderCls.getMethod("build").invoke(builder);
            javax.crypto.KeyGenerator kg = javax.crypto.KeyGenerator.getInstance("HmacSHA256", "AndroidKeyStore");
            kg.init(spec);
            sk = kg.generateKey();
        }
        javax.crypto.Mac mac = javax.crypto.Mac.getInstance("HmacSHA256");
        mac.init(sk);
        byte[] digest = mac.doFinal(("CHRONOS_V9_STRONGBOX:" + keyAlias).getBytes(StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder(64);
        for (byte b : digest) {
            sb.append(String.format("%02x", b & 0xFF));
        }
        java.util.Arrays.fill(digest, (byte) 0);
        return sb.toString();
    }

    public static native long nativeCreate(
        int dRaw,
        int dModel,
        String projKey,
        String sketchKey,
        String ownerKey
    );

    public static native void nativeDestroy(long handlePtr);

    public static native int nativeConfigureSovereignPolicy(
        long handlePtr,
        int emProtectionMode,
        int requireSealedEmCache,
        int colockEnforcementMode,
        String lineageId,
        String expectedModelFp
    );

    public static native int nativeConfigureEmPrefixCache(
        long handlePtr,
        String cacheDir,
        int maxQaEntries,
        int maxStressEntries,
        int maxPrefixBudgetTokens
    );

    public static native int nativeBindModelPath(
        long handlePtr,
        String modelSafetensorsPath
    );

    public static native int nativeBindModelPathEx(
        long handlePtr,
        String modelSafetensorsPath,
        int maxSeqTokens,
        int maxMemoEntries
    );

    public static native int nativeSetPreferMetalBackend(
        long handlePtr,
        int enable
    );

    public static native String nativeQueryExecutionMode(
        long handlePtr
    );

    public static native String nativeQueryExecutionModeJson(
        long handlePtr
    );

    public static native int nativeRotateOwnerCredentials(
        long handlePtr,
        String currentOwnerKey,
        String newLineageId,
        String newOwnerKey
    );

    public static native String nativeCommitGenerationalState(
        long handlePtr,
        String stateDir,
        int generationId,
        int faultMode
    );

    public static native String nativeLoadGenerationalState(
        long handlePtr,
        String stateDir
    );

    public static native String nativeDescribeLoadResult(
        String loadRes
    );

    public static native String nativeReinterpretColdClue(
        long handlePtr,
        String sourceUtf8,
        String timestampIso,
        String topicUtf8,
        String clueTextUtf8
    );

    public static native String nativeIngestEvent(
        long handlePtr,
        String sourceUtf8,
        String timestampIso,
        String topicUtf8,
        String textUtf8
    );

    public static native String nativeSaveStateBundle(
        long handlePtr,
        String bundlePath,
        String ownerKey
    );

    public static native String nativeLoadStateBundle(
        long handlePtr,
        String bundlePath,
        String ownerKey
    );

    public static native String nativeRouteQueryCapsule(
        long handlePtr,
        String queryUtf8,
        int mode,
        String validAtStart,
        String validAtEnd
    );

    @FunctionalInterface
    public interface TokenStreamCallback {
        boolean onToken(int stepIndex, int tokenId, String pieceUtf8);
    }

    public static native void nativeRuntimeRequestCancel(long handlePtr);

    public static native String nativeRuntimeQueryAnswerStreaming(
        long handlePtr,
        String modelSafetensorsPath,
        String queryUtf8,
        int mode,
        String validAtIso,
        String knownAtIso,
        String priorToolCallUtf8,
        String toolObservationUtf8,
        int maxNewTokens,
        TokenStreamCallback callback
    );

    public static native String nativeRuntimeQueryAnswer(
        long handlePtr,
        String modelSafetensorsPath,
        String queryUtf8,
        int mode,
        String validAtIso,
        String knownAtIso,
        int maxNewTokens
    );

    public static native String nativeRuntimeQueryAnswerWithObservation(
        long handlePtr,
        String modelSafetensorsPath,
        String queryUtf8,
        int mode,
        String validAtIso,
        String knownAtIso,
        String priorToolCallUtf8,
        String toolObservationUtf8,
        int maxNewTokens
    );

    public static native String nativeBuildAutoToolPlannerPrompt(
        long handlePtr,
        String questionUtf8,
        String nowUtcIso,
        String nowLocalStr,
        String sessionHistoryJson
    );

    public static native String nativeParseMemoryToolCallJson(
        String rawModelText,
        String nowUtcIso
    );

    public static native String nativeDetectGenerationDegeneration(
        String questionUtf8,
        String answerUtf8,
        String finishReasonUtf8
    );

    public static native String nativeRuntimeAnswerAutoTool(
        long handlePtr,
        String modelSafetensorsPath,
        String questionUtf8,
        String nowUtcIso,
        String nowLocalStr,
        String sessionHistoryJson,
        int routeMode,
        int maxNewTokens,
        int allowMemoReuse
    );

    public static native String nativeRuntimeQueryWithPrefixCache(
        long handlePtr,
        String modelSafetensorsPath,
        String queryUtf8,
        int mode,
        String validAtIso,
        String knownAtIso,
        int maxNewTokens,
        int allowReuse
    );

    public static native String nativeVerifyAndMigrateBundle(
        String bundlePath,
        String ownerKey,
        String migratedOutPath
    );

    public static native float[] nativeSinkhorn4xK(
        float[] scores4xK,
        int k,
        int nIters,
        float colDamping
    );

    public static native int nativeGetStepCounter(long handlePtr);

    public static native int nativeGetSupersessionCount(long handlePtr);

    public static native String nativeGetLifecycleStatusJson(long handlePtr);

    public static native String nativeOpenOrRecoverStateDir(
        long handlePtr,
        String stateDir,
        int allowRollback
    );

    public static native int nativeAdoptExternalToolReceipt(
        long handlePtr,
        int expectedGenerationId,
        String catalogSha256,
        String materialSha256,
        int toolCount
    );

    public static native String nativeComputeToolCatalogDigests(
        String[] topics,
        String[] texts
    );

    public static native String nativeReconcileToolCatalog(
        long handlePtr,
        String stateDirOrEmpty,
        String timestampIso,
        String catalogSha256,
        String materialSha256,
        String[] topics,
        String[] texts,
        int pruneMissing,
        int allowMaterialMigration,
        int nTok,
        int faultMode
    );

    public static native String nativeTransactLearnEvent(
        long handlePtr,
        String stateDir,
        String sourceUtf8,
        String timestampIso,
        String topicUtf8,
        String textUtf8,
        int nTok,
        int faultMode
    );

    public static native String nativeTransactReinterpretClue(
        long handlePtr,
        String stateDir,
        String clueSource,
        String clueTimestampIso,
        String clueTopic,
        String clueText,
        int nTok,
        int faultMode
    );

    public static native int nativeMarkLifecycleNeedsReload(long handlePtr);

    // Slice A6: OS Keystore, Device Identity, SyncClient, LeaseStore & ModelUnlock
    public static native String nativeGetOrCreateOsOwnerKeyHex(
        String serviceDomain,
        String accountAlias,
        String fallbackKeystoreFile
    );

    public static native String[] nativeGenerateDeviceIdentityJson(
        String signingSuite,
        String kemSuite
    );

    public static native long nativeSyncOpenJson(
        String syncStoreDir,
        String configJson,
        int[] outRc
    );

    public static native void nativeSyncClose(long syncHandle);

    public static native String nativeSyncStatusJson(long syncHandle);

    public static native String[] nativeSyncStageLocal(
        long syncHandle,
        String activeStateDir,
        int dRaw,
        int dModel,
        String projKey,
        String sketchKey,
        String ownerKey,
        long issuedAtUnixSec,
        String deviceSigningPrivHex
    );

    public static native String nativeSyncApplyReceiptJson(
        long syncHandle,
        String commitReceiptJson,
        int dRaw,
        int dModel,
        String projKey,
        String sketchKey,
        String ownerKey
    );

    public static native String nativeSyncRestore(
        long syncHandle,
        String generationManifestJson,
        byte[] hotCiphertext,
        byte[] coldCiphertext,
        int dRaw,
        int dModel,
        String projKey,
        String sketchKey,
        String ownerKey,
        String targetStateDir,
        String trustedIssuerPubkeySha256,
        String trustedIssuerPubkeyB64url
    );

    public static native String nativeSyncStageDeleteJson(
        long syncHandle,
        String versionId
    );

    public static native int nativeSyncApplyDeleteAck(
        long syncHandle,
        String versionId,
        String idempotencyKey,
        long updatedUsedCiphertextBytes
    );

    public static native long nativeLeaseOpenJson(
        String leaseStoreDir,
        String configJson,
        int[] outRc
    );

    public static native void nativeLeaseClose(long leaseHandle);

    public static native String nativeLeaseBuildRegistrationJson(
        long leaseHandle,
        String sdkVersion,
        String platform,
        String appIdOrNull,
        String challengeId,
        String challengeNonceB64url,
        String releaseId,
        String modelId,
        String modelSha256,
        String idempotencyKey,
        String enrollmentTicketJsonOrNull,
        long nowUnixSec,
        String deviceSigningPrivHex
    );

    public static native String nativeLeaseGetGrantBindingJson(
        long leaseHandle,
        String modelIdOrNull
    );

    public static native String nativeLeaseBuildRenewalJson(
        long leaseHandle,
        String challengeId,
        String challengeNonceB64url,
        String releaseId,
        String modelId,
        String modelSha256,
        String idempotencyKey,
        long nowUnixSec,
        String deviceSigningPrivHex
    );

    public static native int nativeLeaseSaveArtifactsWithKeyring(
        long leaseHandle,
        String deviceGrantJsonOrNull,
        String modelUnlockEnvelopeJsonOrNull,
        String platformKeyringJson,
        long nowUnixSec
    );

    public static native String[] nativeLeaseCheckOfflineJson(
        long leaseHandle,
        String expectedReleaseIdOrNull,
        String modelId,
        String expectedModelSha256,
        long nowUnixSec
    );

    public static native int nativeLeaseRecordRevocation(
        long leaseHandle,
        String revokedKidOrNull,
        String revokedGrantIdOrNull,
        String revokedLeaseIdOrNull
    );

    public static native String nativeApplyModelUnlockP256(
        long handlePtr,
        String envelopeJson,
        String platformKeyringJson,
        String expectedProjectId,
        String expectedEnvironment,
        String expectedDeviceId,
        String expectedGrantId,
        String expectedReleaseId,
        String expectedModelId,
        String expectedModelSha256,
        String deviceP256KemPrivHex,
        long nowUnixSec,
        String archTagOrNull
    );

    public static native String nativeMintPublicAgentHandle(
        long handlePtr,
        String lineageId,
        int generationId,
        String taskNonce
    );

    public static native int nativeGetSovereignHasFaUnlockKernel(long handlePtr);

    // Slice A11: C-04 End-Side KeyEnvelope v1 & Offline RecoveryKey JNI Bridge
    public static native String nativeRecoveryGenerateCode();

    public static native String nativeRecoveryCreateCommitmentJson(
        String spaceId,
        int keyGeneration,
        String kdfSuite,
        int kdfIterations,
        String recoveryCode,
        String projKey,
        String sketchKey,
        String ownerKey,
        String createdByDeviceId,
        String creatorEd25519PrivHex,
        long createdAtUnixSec
    );

    public static native String nativeKeyEnvelopeSealDeviceToDeviceJson(
        String envelopeId,
        String spaceId,
        String lineageId,
        int keyGeneration,
        String issuerDeviceId,
        String issuerEd25519PrivHex,
        String recipientDeviceId,
        String recipientX25519PubkeyB64url,
        String projKey,
        String sketchKey,
        String ownerKey,
        long iatUnixSec,
        long expUnixSec
    );

    public static native String[] nativeRecoveryRebindAndSealEnvelopeJson(
        String commitmentJson,
        String recoveryCode,
        String expectedSpaceId,
        String trustedCreatorEd25519PubkeyB64urlOrNull,
        String envelopeId,
        String lineageId,
        String newDeviceId,
        String newDeviceEd25519PrivHex,
        String newDeviceX25519PubkeyB64url,
        String recoveryChallengeId,
        String recoveryChallengeNonceB64url,
        long iatUnixSec,
        long expUnixSec
    );

    public static native String[] nativeKeyEnvelopeUnsealCredentialsJson(
        String envelopeJson,
        String expectedSpaceId,
        String expectedLineageIdOrNull,
        String expectedRecipientDeviceId,
        String trustedIssuerEd25519PubkeyB64url,
        String recipientX25519PrivHex,
        String expectedRecoveryVerifierPubkeyB64urlOrNull,
        String expectedRecoveryChallengeIdOrNull,
        String expectedRecoveryChallengeNonceB64urlOrNull,
        long nowUnixSec
    );

    public static native String nativeSpaceBuildDeviceRegistrationJson(
        String spaceId,
        String signingSuite,
        String signingPubkeyB64url,
        String kemSuite,
        String kemPubkeyB64url,
        String challengeId,
        String challengeNonceB64url,
        String idempotencyKey,
        String deviceSigningPrivHex
    );

    private static String escapeJson(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r");
    }

    private static String extractJsonStr(String json, String key) {
        String pat = "\"" + key + "\":\"";
        int idx = json.indexOf(pat);
        if (idx < 0) {
            throw new RuntimeException("Missing string key " + key + " in: " + json);
        }
        int cur = idx + pat.length();
        StringBuilder sb = new StringBuilder();
        while (cur < json.length()) {
            char c = json.charAt(cur++);
            if (c == '"') {
                return sb.toString();
            }
            if (c == '\\') {
                if (cur >= json.length()) {
                    throw new RuntimeException("Unterminated escape in key " + key);
                }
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
        throw new RuntimeException("Unterminated string key " + key + " in: " + json);
    }

    private static long extractJsonLong(String json, String key) {
        String pat = "\"" + key + "\":";
        int idx = json.indexOf(pat);
        if (idx < 0) {
            throw new RuntimeException("Missing long key " + key + " in: " + json);
        }
        int beg = idx + pat.length();
        while (beg < json.length() && json.charAt(beg) == ' ') beg++;
        int end = beg;
        while (end < json.length() && Character.isDigit(json.charAt(end))) end++;
        return Long.parseLong(json.substring(beg, end));
    }

    private static void deleteDirRecursive(java.nio.file.Path root) throws Exception {
        if (!java.nio.file.Files.exists(root)) return;
        java.nio.file.Files.walk(root)
            .sorted(java.util.Comparator.reverseOrder())
            .forEach(p -> {
                try {
                    java.nio.file.Files.deleteIfExists(p);
                } catch (Exception ignored) {
                }
            });
    }

    private static void runSliceA11C04Verification(String scratchDir) throws Exception {
        java.nio.file.Path root = java.nio.file.Paths.get(scratchDir);
        deleteDirRecursive(root);
        java.nio.file.Files.createDirectories(root);

        String spaceId = "spc_androida11c040123456789a";
        String devAId = "dev_androida11deva0123456789";
        String devBId = "dev_androida11devb0123456789";
        String devCId = "dev_androida11devc0123456789";
        long nowTs = 1795040000L;

        int[][] dims = new int[][] { {1024, 256}, {512, 128} };
        for (int idx = 0; idx < dims.length; idx++) {
            int dRaw = dims[idx][0];
            int dModel = dims[idx][1];
            String tag = dRaw + "x" + dModel;
            String lineage = "chronos-android-c04-" + tag;
            String projKey = "proj-android-c04-" + tag;
            String sketchKey = "sketch-android-c04-" + tag;
            String ownerKey = (dRaw == 1024)
                ? "44556677889900aabbccddeeff11223344556677889900aabbccddeeff112233"
                : "ccbbaa00998877665544332211ffeeddccbbaa00998877665544332211ffeedd";

            String[] idA = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            String[] idB = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            String[] idC = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            if (!"OK".equals(idA[0]) || !"OK".equals(idB[0]) || !"OK".equals(idC[0])) {
                throw new RuntimeException("nativeGenerateDeviceIdentityJson failed");
            }
            String aSignB64 = extractJsonStr(idA[1], "signing_pubkey_b64url");
            String aSignSha = extractJsonStr(idA[1], "signing_pubkey_sha256");
            String bSignB64 = extractJsonStr(idB[1], "signing_pubkey_b64url");
            String bSignSha = extractJsonStr(idB[1], "signing_pubkey_sha256");
            String bKemB64 = extractJsonStr(idB[1], "kem_pubkey_b64url");
            String cSignB64 = extractJsonStr(idC[1], "signing_pubkey_b64url");
            String cSignSha = extractJsonStr(idC[1], "signing_pubkey_sha256");
            String cKemB64 = extractJsonStr(idC[1], "kem_pubkey_b64url");

            java.nio.file.Path sub = root.resolve(tag);
            String stateA = sub.resolve("state_a").toString();
            String syncA = sub.resolve("sync_a").toString();
            long hA = nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKey);
            if (hA == 0L) throw new RuntimeException("nativeCreate hA failed");
            if (nativeOpenOrRecoverStateDir(hA, stateA, 0).startsWith("ERROR:")) {
                throw new RuntimeException("openA failed");
            }
            String txA = nativeTransactLearnEvent(
                hA, stateA, "owner", "2026-11-19T15:00:00Z",
                "hangar_code", "Hangar " + tag + " override pin is HG-3309.", 4, 0
            );
            if (txA.startsWith("ERROR:")) throw new RuntimeException("txA failed: " + txA);
            nativeDestroy(hA);

            String cfgA = "{\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"device_id\":\"" + devAId + "\",\"device_signing_pubkey_sha256\":\"" + aSignSha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            int[] rcOut = new int[1];
            long scA = nativeSyncOpenJson(syncA, cfgA, rcOut);
            if (scA == 0L || rcOut[0] != 0) throw new RuntimeException("syncOpen scA failed");
            String[] staged = nativeSyncStageLocal(scA, stateA, dRaw, dModel, projKey, sketchKey, ownerKey, nowTs, idA[2]);
            nativeSyncClose(scA);
            if (!"OK".equals(staged[0])) throw new RuntimeException("stageLocal failed: " + staged[0]);
            byte[] hotCt = java.nio.file.Files.readAllBytes(
                java.nio.file.Paths.get(extractJsonStr(staged[1], "staged_hot_path"))
            );
            byte[] coldCt = java.nio.file.Files.readAllBytes(
                java.nio.file.Paths.get(extractJsonStr(staged[1], "staged_cold_path"))
            );

            // 1. device_to_device seal + wrong-key rejection + unseal + restore + continued learn
            String envIdD2d = (dRaw == 1024) ? "env_jnia11d2d10240123456789a" : "env_jnia11d2d05120123456789a";
            String envD2d = nativeKeyEnvelopeSealDeviceToDeviceJson(
                envIdD2d, spaceId, lineage, 1, devAId, idA[2], devBId, bKemB64,
                projKey, sketchKey, ownerKey, nowTs, nowTs + 600L
            );
            if (envD2d.startsWith("ERROR:") || envD2d.contains(ownerKey)) {
                throw new RuntimeException("seal d2d failed: " + envD2d);
            }
            String[] wrongKem = nativeKeyEnvelopeUnsealCredentialsJson(
                envD2d, spaceId, lineage, devBId, aSignB64, idC[3], null, null, null, nowTs + 10L
            );
            if (!"ERROR:-403".equals(wrongKem[0])) {
                throw new RuntimeException("Expected ERROR:-403 on wrong recipient KEM, got: " + wrongKem[0]);
            }
            String[] unsealedB = nativeKeyEnvelopeUnsealCredentialsJson(
                envD2d, spaceId, lineage, devBId, aSignB64, idB[3], null, null, null, nowTs + 10L
            );
            if (!"OK".equals(unsealedB[0]) || !ownerKey.equals(extractJsonStr(unsealedB[1], "owner_key"))) {
                throw new RuntimeException("unseal d2d failed: " + unsealedB[0]);
            }

            String stateB = sub.resolve("state_b").toString();
            String syncB = sub.resolve("sync_b").toString();
            String cfgB = "{\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"device_id\":\"" + devBId + "\",\"device_signing_pubkey_sha256\":\"" + bSignSha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            long scB = nativeSyncOpenJson(syncB, cfgB, rcOut);
            String restB = nativeSyncRestore(
                scB, staged[2], hotCt, coldCt, dRaw, dModel,
                extractJsonStr(unsealedB[1], "projection_key"),
                extractJsonStr(unsealedB[1], "sketch_key"),
                extractJsonStr(unsealedB[1], "owner_key"),
                stateB, aSignSha, aSignB64
            );
            nativeSyncClose(scB);
            if (restB.startsWith("ERROR:")) throw new RuntimeException("restore B failed: " + restB);

            long hB = nativeCreate(
                dRaw, dModel,
                extractJsonStr(unsealedB[1], "projection_key"),
                extractJsonStr(unsealedB[1], "sketch_key"),
                extractJsonStr(unsealedB[1], "owner_key")
            );
            nativeOpenOrRecoverStateDir(hB, stateB, 0);
            String capB = nativeRouteQueryCapsule(hB, "What is Hangar override pin?", 0, "", "");
            if (!capB.contains("HG-3309")) throw new RuntimeException("Recall miss on B: " + capB);
            String txB2 = nativeTransactLearnEvent(
                hB, stateB, "owner", "2026-11-19T15:05:00Z",
                "hangar_aux", "Aux fuel bay is FB-7.", 4, 0
            );
            if (txB2.startsWith("ERROR:")) throw new RuntimeException("continued learn B failed: " + txB2);
            nativeDestroy(hB);

            // 2. RecoveryKey + RecoveryCommitment + recovery_rebind + anti-downgrade check
            String recCode = nativeRecoveryGenerateCode();
            if (recCode.length() != 70 || !recCode.startsWith("CHRK-")) {
                throw new RuntimeException("Bad recovery code: " + recCode);
            }
            String kdfSuite = (dRaw == 1024) ? "HKDF-SHA256-RECOVERY-256" : "PBKDF2-HMAC-SHA256-600K";
            int kdfIters = (dRaw == 1024) ? 1 : 600000;
            String commitJson = nativeRecoveryCreateCommitmentJson(
                spaceId, 1, kdfSuite, kdfIters, recCode, projKey, sketchKey, ownerKey, devAId, idA[2], nowTs
            );
            if (commitJson.startsWith("ERROR:") || commitJson.contains(ownerKey)) {
                throw new RuntimeException("createCommitment failed: " + commitJson);
            }
            String recVerPubB64 = extractJsonStr(commitJson, "recovery_verifier_pubkey_b64url");
            String chalId = (dRaw == 1024) ? "chl_jnia11chal10240123456789" : "chl_jnia11chal05120123456789";
            String chalNonce = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
            String envIdReb = (dRaw == 1024) ? "env_jnia11reb10240123456789a" : "env_jnia11reb05120123456789a";

            String[] rebound = nativeRecoveryRebindAndSealEnvelopeJson(
                commitJson, recCode, spaceId, aSignB64, envIdReb, lineage,
                devCId, idC[2], cKemB64, chalId, chalNonce, nowTs, nowTs + 300L
            );
            if (!"OK".equals(rebound[0])) throw new RuntimeException("recoveryRebind failed: " + rebound[0]);

            // Self-signed d2d downgrade must return ERROR:-403
            String selfD2dC = nativeKeyEnvelopeSealDeviceToDeviceJson(
                (dRaw == 1024) ? "env_jnia11self10240123456789" : "env_jnia11self05120123456789",
                spaceId, lineage, 1, devCId, idC[2], devCId, cKemB64,
                projKey, sketchKey, ownerKey, nowTs, nowTs + 300L
            );
            String[] downgrade = nativeKeyEnvelopeUnsealCredentialsJson(
                selfD2dC, spaceId, lineage, devCId, cSignB64, idC[3], recVerPubB64, chalId, chalNonce, nowTs + 5L
            );
            if (!"ERROR:-403".equals(downgrade[0])) {
                throw new RuntimeException("Expected ERROR:-403 on mode downgrade, got: " + downgrade[0]);
            }

            String[] unsealedC = nativeKeyEnvelopeUnsealCredentialsJson(
                rebound[1], spaceId, lineage, devCId, cSignB64, idC[3], recVerPubB64, chalId, chalNonce, nowTs + 5L
            );
            if (!"OK".equals(unsealedC[0]) || !"recovery_rebind".equals(extractJsonStr(unsealedC[2], "envelope_mode"))) {
                throw new RuntimeException("unseal recovery_rebind failed: " + unsealedC[0]);
            }

            String stateC = sub.resolve("state_c").toString();
            String syncC = sub.resolve("sync_c").toString();
            String cfgC = "{\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"device_id\":\"" + devCId + "\",\"device_signing_pubkey_sha256\":\"" + cSignSha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            long scC = nativeSyncOpenJson(syncC, cfgC, rcOut);
            String restC = nativeSyncRestore(
                scC, staged[2], hotCt, coldCt, dRaw, dModel,
                extractJsonStr(unsealedC[1], "projection_key"),
                extractJsonStr(unsealedC[1], "sketch_key"),
                extractJsonStr(unsealedC[1], "owner_key"),
                stateC, aSignSha, aSignB64
            );
            nativeSyncClose(scC);
            if (restC.startsWith("ERROR:")) throw new RuntimeException("restore C failed: " + restC);

            // 3. 3-class destructive counterexamples (`B125`, `-21.5`, `021.5`, `21.`) -> ERROR:-3
            for (String badTok : new String[] {"B125", "-21.5", "021.5", "21."}) {
                String badSeal = nativeKeyEnvelopeSealDeviceToDeviceJson(
                    envIdD2d, spaceId, lineage, 1, devAId, idA[2], devBId, bKemB64,
                    projKey, sketchKey, badTok, nowTs, nowTs + 600L
                );
                if (!"ERROR:-3".equals(badSeal)) {
                    throw new RuntimeException("Expected ERROR:-3 on " + badTok + ", got: " + badSeal);
                }
                String badSpcReg = nativeSpaceBuildDeviceRegistrationJson(
                    badTok, "Ed25519", bSignB64, "DHKEM-X25519-HKDF-SHA256", bKemB64,
                    chalId, chalNonce, "idem_android_spc_enroll_012345", idB[2]
                );
                if (!"ERROR:-3".equals(badSpcReg)) {
                    throw new RuntimeException("Expected ERROR:-3 on space reg " + badTok + ", got: " + badSpcReg);
                }
            }
            String spcReg = nativeSpaceBuildDeviceRegistrationJson(
                spaceId, "Ed25519", bSignB64, "DHKEM-X25519-HKDF-SHA256", bKemB64,
                chalId, chalNonce, "idem_android_spc_enroll_012345", idB[2]
            );
            if (spcReg.startsWith("ERROR:") || !spcReg.contains("\"chronos.cloud.space_device_registration.v1\"")) {
                throw new RuntimeException("nativeSpaceBuildDeviceRegistrationJson failed: " + spcReg);
            }
            String wrongSpcKey = nativeSpaceBuildDeviceRegistrationJson(
                spaceId, "Ed25519", bSignB64, "DHKEM-X25519-HKDF-SHA256", bKemB64,
                chalId, chalNonce, "idem_android_spc_enroll_012345", idA[2]
            );
            if (!"ERROR:-403".equals(wrongSpcKey)) {
                throw new RuntimeException("Expected ERROR:-403 on wrong space reg key, got: " + wrongSpcKey);
            }
        }
        System.out.println("ANDROID_JNI_SLICE_A11_C04_ALL_PASSED");
    }

    private static void runSliceA6Verification(String scratchDir) throws Exception {
        java.nio.file.Path root = java.nio.file.Paths.get(scratchDir);
        deleteDirRecursive(root);
        java.nio.file.Files.createDirectories(root);

        // 1. OS Keystore 0600 creation, idempotent reload, and unsafe label rejection
        java.nio.file.Path ksFile = root.resolve("ks").resolve("android_owner.v9ks");
        String ksRes1 = nativeGetOrCreateOsOwnerKeyHex(
            "com.atomgradient.chronos.android.test",
            "acct_android_a6",
            ksFile.toString()
        );
        if (ksRes1 == null || ksRes1.startsWith("ERROR:")) {
            throw new RuntimeException("nativeGetOrCreateOsOwnerKeyHex failed: " + ksRes1);
        }
        String ownerKeyHex = ksRes1.split("\\|", 2)[0];
        if (ownerKeyHex.length() != 64) {
            throw new RuntimeException("Bad ownerKeyHex length: " + ownerKeyHex.length());
        }
        String ksRes2 = nativeGetOrCreateOsOwnerKeyHex(
            "com.atomgradient.chronos.android.test",
            "acct_android_a6",
            ksFile.toString()
        );
        if (!ksRes1.equals(ksRes2)) {
            throw new RuntimeException("Keystore reload mismatch: " + ksRes1 + " vs " + ksRes2);
        }
        String badLabel = nativeGetOrCreateOsOwnerKeyHex("../bad", "acct", ksFile.toString());
        if (!"ERROR:-1".equals(badLabel)) {
            throw new RuntimeException("Expected ERROR:-1 on unsafe label, got: " + badLabel);
        }

        // 2. Device identities (Ed25519+X25519 active; ECDSA-P256+DHKEM-P256 retired -403)
        String[] devA = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
        String[] devB = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
        String[] p256Id = nativeGenerateDeviceIdentityJson("ECDSA-P256-SHA256", "DHKEM-P256-HKDF-SHA256");
        if (!"OK".equals(devA[0]) || !"OK".equals(devB[0])) {
            throw new RuntimeException("nativeGenerateDeviceIdentityJson Ed25519 failed");
        }
        if (p256Id.length == 0 || !"ERROR:-403".equals(p256Id[0])) {
            throw new RuntimeException("Expected ERROR:-403 for retired P-256 identity, got: " + (p256Id.length > 0 ? p256Id[0] : "empty"));
        }
        String devASha = extractJsonStr(devA[1], "signing_pubkey_sha256");
        String devAB64 = extractJsonStr(devA[1], "signing_pubkey_b64url");
        String devBSha = extractJsonStr(devB[1], "signing_pubkey_sha256");

        // 3. Cross-instance SyncClient stage -> CommitReceipt -> remote restore -> continued learn & readout
        //    across BOTH default (1024x256) and non-default (512x128) dimensions!
        int[][] dims = new int[][] { {1024, 256}, {512, 128} };
        for (int idx = 0; idx < dims.length; idx++) {
            int dRaw = dims[idx][0];
            int dModel = dims[idx][1];
            java.nio.file.Path sub = root.resolve("dim_" + dRaw);
            String stateA = sub.resolve("state_a").toString();
            String stateB = sub.resolve("state_b").toString();
            String syncADir = sub.resolve("sync_a").toString();
            String syncBDir = sub.resolve("sync_b").toString();
            String projKey = "proj-android-a6";
            String sketchKey = "sketch-android-a6";

            long hA = nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
            if (hA == 0L) throw new RuntimeException("nativeCreate hA failed");
            String openA = nativeOpenOrRecoverStateDir(hA, stateA, 0);
            if (openA.startsWith("ERROR:")) throw new RuntimeException("openA failed: " + openA);
            String txA = nativeTransactLearnEvent(
                hA, stateA, "owner", "2026-11-19T02:00:00Z",
                "flight_gate", "Flight NH108 boarding gate is C38.", 4, 0
            );
            if (txA.startsWith("ERROR:")) throw new RuntimeException("txA failed: " + txA);

            String agentHandle = nativeMintPublicAgentHandle(hA, "chronos-v9-lineage-v1", 1, "nonce_android_a6");
            if (!agentHandle.contains("\"chronos.v9.agent_public_handle.v1\"")
                || agentHandle.contains(ownerKeyHex)
                || agentHandle.contains("C38")) {
                throw new RuntimeException("Bad agentHandle: " + agentHandle);
            }
            nativeDestroy(hA);

            String syncCfgA = "{\"space_id\":\"spc_androida60123456789a\",\"lineage_id\":\"chronos-v9-lineage-v1\","
                + "\"device_id\":\"dev_androida6a0123456789\",\"device_signing_pubkey_sha256\":\"" + devASha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            int[] rcOut = new int[1];
            long scA = nativeSyncOpenJson(syncADir, syncCfgA, rcOut);
            if (scA == 0L || rcOut[0] != 0 || scA >= 0L) {
                throw new RuntimeException("nativeSyncOpenJson scA failed or missing TBI sign tag: h=" + scA + " rc=" + rcOut[0]);
            }
            String[] staged = nativeSyncStageLocal(
                scA, stateA, dRaw, dModel, projKey, sketchKey, ownerKeyHex, 1795000100L, devA[2]
            );
            if (!"OK".equals(staged[0])) throw new RuntimeException("nativeSyncStageLocal failed: " + staged[0]);
            String verId = extractJsonStr(staged[1], "version_id");
            String idemKey = extractJsonStr(staged[1], "idempotency_key");
            String intentSha = extractJsonStr(staged[1], "intent_sha256");
            long hotLen = extractJsonLong(staged[1], "hot_bytes");
            long coldLen = extractJsonLong(staged[1], "cold_bytes");
            byte[] hotCt = java.nio.file.Files.readAllBytes(
                java.nio.file.Paths.get(extractJsonStr(staged[1], "staged_hot_path"))
            );
            byte[] coldCt = java.nio.file.Files.readAllBytes(
                java.nio.file.Paths.get(extractJsonStr(staged[1], "staged_cold_path"))
            );

            String receipt = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,"
                + "\"space_id\":\"spc_androida60123456789a\",\"lineage_id\":\"chronos-v9-lineage-v1\","
                + "\"version_id\":\"" + verId + "\",\"receipt_id\":\"rcp_androida60123456789a\","
                + "\"transaction_id\":\"txn_androida60123456789a\",\"idempotency_key\":\"" + idemKey + "\","
                + "\"intent_sha256\":\"" + intentSha + "\",\"disposition\":\"advanced_head\","
                + "\"head_version_id\":\"" + verId + "\",\"used_ciphertext_bytes\":" + (hotLen + coldLen)
                + ",\"committed_at\":1795000105}";
            String applyOut = nativeSyncApplyReceiptJson(scA, receipt, dRaw, dModel, projKey, sketchKey, ownerKeyHex);
            if (!applyOut.contains("\"advanced_head\":true")) {
                throw new RuntimeException("nativeSyncApplyReceiptJson failed: " + applyOut);
            }
            String stJson = nativeSyncStatusJson(scA);
            if (!stJson.contains(verId)) {
                throw new RuntimeException("nativeSyncStatusJson missing verId: " + stJson);
            }
            nativeSyncClose(scA);

            String syncCfgB = "{\"space_id\":\"spc_androida60123456789a\",\"lineage_id\":\"chronos-v9-lineage-v1\","
                + "\"device_id\":\"dev_androida6b0123456789\",\"device_signing_pubkey_sha256\":\"" + devBSha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            long scB = nativeSyncOpenJson(syncBDir, syncCfgB, rcOut);
            if (scB == 0L || rcOut[0] != 0 || scB >= 0L) {
                throw new RuntimeException("nativeSyncOpenJson scB failed: h=" + scB + " rc=" + rcOut[0]);
            }
            String restoreOut = nativeSyncRestore(
                scB, staged[2], hotCt, coldCt, dRaw, dModel, projKey, sketchKey, ownerKeyHex,
                stateB, devASha, devAB64
            );
            nativeSyncClose(scB);
            if (!restoreOut.contains(verId)) {
                throw new RuntimeException("nativeSyncRestore failed: " + restoreOut);
            }

            long hB = nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
            if (hB == 0L) throw new RuntimeException("nativeCreate hB failed");
            String openB = nativeOpenOrRecoverStateDir(hB, stateB, 0);
            if (openB.startsWith("ERROR:")) throw new RuntimeException("openB failed: " + openB);

            String cap1 = nativeRouteQueryCapsule(hB, "What is Flight NH108 boarding gate?", 0, "NOW", "NOW");
            if (!cap1.contains("C38")) {
                throw new RuntimeException("Restored capsule missing C38: " + cap1);
            }

            String txB = nativeTransactLearnEvent(
                hB, stateB, "owner", "2026-11-19T02:10:00Z",
                "hotel_room", "Hotel check-in suite is 1904.", 4, 0
            );
            if (txB.startsWith("ERROR:")) throw new RuntimeException("txB failed: " + txB);
            String cap2 = nativeRouteQueryCapsule(hB, "What is Hotel check-in suite?", 0, "NOW", "NOW");
            if (!cap2.contains("1904")) {
                throw new RuntimeException("Continued capsule missing 1904: " + cap2);
            }

            for (String badTok : new String[] { "\"B125\"", "-21.5", "021.5", "21." }) {
                String badEnv = "{\"schema\":\"chronos.cloud.model_unlock_envelope.v1\",\"contract_version\":" + badTok + "}";
                String urc = nativeApplyModelUnlockP256(
                    hB, badEnv, "[]", "prj_androida60123456789a", "live",
                    "dev_androidp250123456789", "grt_androida60123456789a", "rls_androida60123456789a",
                    "AtomGradient/Qwen3.5-0.8B-Chronos-4bit",
                    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                    devA[3], 1795000200L, null
                );
                if (!urc.startsWith("ERROR:-")) {
                    throw new RuntimeException("Expected ERROR:- for " + badTok + ", got: " + urc);
                }
            }
            nativeDestroy(hB);
        }

        // 4. LeaseStore registration (`android`), Ed25519 signed lease, Wave 4.08 lockless unlock (-95), concurrent close, & 3-class counterexamples
        String envFx = System.getenv("CHRONOS_V9_TEST_ED25519_FIXTURE_PATH");
        Path fxPath;
        if (envFx != null && !envFx.isEmpty()) {
            fxPath = Paths.get(envFx);
        } else {
            Path probe = Paths.get("").toAbsolutePath();
            Path found = null;
            for (int up = 0; up < 6 && probe != null; up++, probe = probe.getParent()) {
                Path cand1 = probe.resolve("core/tests/fixtures/slice_a6_ed25519_lease_vectors.json");
                Path cand2 = probe.resolve("tests/fixtures/slice_a6_ed25519_lease_vectors.json");
                if (Files.isRegularFile(cand1)) { found = cand1; break; }
                if (Files.isRegularFile(cand2)) { found = cand2; break; }
            }
            if (found == null) {
                throw new RuntimeException("slice_a6_ed25519_lease_vectors.json not found");
            }
            fxPath = found;
        }
        String bundleJson = Files.readString(fxPath, StandardCharsets.UTF_8);
        String fxKid = extractJsonStr(bundleJson, "kid");
        String fxPrj = extractJsonStr(bundleJson, "project_id");
        String fxEnv = extractJsonStr(bundleJson, "environment");
        String fxDev = extractJsonStr(bundleJson, "device_id");
        String fxGrt = extractJsonStr(bundleJson, "grant_id");
        String fxRls = extractJsonStr(bundleJson, "release_id");
        String modelId = extractJsonStr(bundleJson, "model_id");
        String modelSha = extractJsonStr(bundleJson, "model_sha256");
        String fxSeedLabel = extractJsonStr(bundleJson, "device_seed_label");
        byte[] fxSeedDigest = java.security.MessageDigest.getInstance("SHA-256")
            .digest(fxSeedLabel.getBytes(StandardCharsets.UTF_8));
        StringBuilder fxPrivSb = new StringBuilder(64);
        for (byte b : fxSeedDigest) {
            fxPrivSb.append(String.format("%02x", b & 0xff));
        }
        String fxSigPriv = fxPrivSb.toString();
        String fxSigPub = extractJsonStr(bundleJson, "signing_pubkey_b64url");
        String fxKemPriv = fxSigPriv;
        String fxKemPub = extractJsonStr(bundleJson, "kem_pubkey_b64url");
        String grantJson = extractJsonStr(bundleJson, "device_grant_json");
        String unlockEnvJson = extractJsonStr(bundleJson, "model_unlock_envelope_json");
        String activeKrJson = extractJsonStr(bundleJson, "platform_keyring_json");
        String revokedKrJson = extractJsonStr(bundleJson, "revoked_keyring_json");

        String leaseDir = root.resolve("lease_store").toString();
        String leaseCfg = "{\"project_id\":\"" + fxPrj + "\",\"environment\":\"" + fxEnv + "\","
            + "\"device_id\":\"" + fxDev + "\",\"signing_suite\":\"Ed25519\","
            + "\"signing_pubkey_b64url\":\"" + fxSigPub + "\",\"kem_suite\":\"DHKEM-X25519-HKDF-SHA256\","
            + "\"kem_pubkey_b64url\":\"" + fxKemPub + "\",\"renewal_lead_seconds\":86400}";
        int[] lsRc = new int[1];
        long ls = nativeLeaseOpenJson(leaseDir, leaseCfg, lsRc);
        if (ls == 0L || lsRc[0] != 0 || ls >= 0L) {
            throw new RuntimeException("nativeLeaseOpenJson failed or missing TBI sign tag: " + ls + " rc=" + lsRc[0]);
        }
        String regJson = nativeLeaseBuildRegistrationJson(
            ls, "0.1.0", "android", "com.atomgradient.android.test",
            "chl_androida60123456789a", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            fxRls, modelId, modelSha,
            "idem_android_a6_registration_0001", null, 1795000200L, fxSigPriv
        );
        if (!regJson.contains("\"chronos.cloud.device_registration.v1\"")) {
            throw new RuntimeException("Bad registration json: " + regJson);
        }

        int saveRc = nativeLeaseSaveArtifactsWithKeyring(ls, grantJson, unlockEnvJson, activeKrJson, 1795000150L);
        if (saveRc != 0) {
            throw new RuntimeException("nativeLeaseSaveArtifactsWithKeyring failed: " + saveRc);
        }
        nativeLeaseClose(ls);

        long lsRead = nativeLeaseOpenJson(leaseDir, leaseCfg, lsRc);
        if (lsRead == 0L || lsRc[0] != 0) {
            throw new RuntimeException("nativeLeaseOpenJson reopen failed: " + lsRc[0]);
        }
        String[] chk = nativeLeaseCheckOfflineJson(lsRead, fxRls, modelId, modelSha, 1795000200L);
        if (chk.length < 3 || !"OK".equals(chk[0]) || !chk[1].contains("\"lease_valid_offline\":true")) {
            throw new RuntimeException("nativeLeaseCheckOfflineJson failed: " + (chk.length > 0 ? chk[0] : "empty"));
        }

        long hUnlock = nativeCreate(1024, 256, "proj-android-ul", "sketch-android-ul", ownerKeyHex);
        if (hUnlock == 0L || nativeGetSovereignHasFaUnlockKernel(hUnlock) != 0) {
            throw new RuntimeException("Expected initial has_fa_unlock_kernel == 0");
        }
        String ulMeta = nativeApplyModelUnlockP256(
            hUnlock, chk[2], activeKrJson, fxPrj, fxEnv,
            fxDev, fxGrt, fxRls,
            modelId, modelSha, fxKemPriv, 1795000200L, "0_8b"
        );
        if (!"ERROR:-95".equals(ulMeta) || nativeGetSovereignHasFaUnlockKernel(hUnlock) != 0) {
            throw new RuntimeException("Expected Wave 4.08 lockless ERROR:-95 and has_fa_unlock_kernel == 0, got meta=" + ulMeta);
        }
        String ulRevoked = nativeApplyModelUnlockP256(
            hUnlock, chk[2], revokedKrJson, fxPrj, fxEnv,
            fxDev, fxGrt, fxRls,
            modelId, modelSha, fxKemPriv, 1795000200L, "0_8b"
        );
        if (!"ERROR:-403".equals(ulRevoked)) {
            throw new RuntimeException("Expected ERROR:-403 on revoked keyring, got: " + ulRevoked);
        }
        nativeDestroy(hUnlock);

        if (nativeLeaseRecordRevocation(lsRead, fxKid, null, null) != 0) {
            throw new RuntimeException("nativeLeaseRecordRevocation failed");
        }
        String[] chkRev = nativeLeaseCheckOfflineJson(lsRead, fxRls, modelId, modelSha, 1795000210L);
        if (chkRev.length < 1 || !"ERROR:-403".equals(chkRev[0])) {
            throw new RuntimeException("Expected ERROR:-403 after revocation, got: " + (chkRev.length > 0 ? chkRev[0] : "empty"));
        }
        nativeLeaseClose(lsRead);

        // Concurrent JNI status vs close stress (verifies JniSyncHolder safe lifetime drain)
        String syncRaceCfg = "{\"space_id\":\"spc_androida60123456789a\",\"lineage_id\":\"chronos-v9-lineage-v1\","
            + "\"device_id\":\"dev_androida6a0123456789\",\"device_signing_pubkey_sha256\":\"" + devASha + "\","
            + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
        for (int iter = 0; iter < 6; iter++) {
            final long scRace = nativeSyncOpenJson(root.resolve("sync_race_" + iter).toString(), syncRaceCfg, lsRc);
            if (scRace == 0L) throw new RuntimeException("scRace open failed");
            Thread reader = new Thread(() -> {
                for (int j = 0; j < 150; j++) {
                    String s = nativeSyncStatusJson(scRace);
                    if (s.startsWith("ERROR:")) break;
                }
            });
            reader.start();
            Thread.sleep(1L);
            nativeSyncClose(scRace);
            reader.join();
        }

        for (String badNum : new String[] { "B125", "-21.5", "021.5", "21." }) {
            String badCfg = "{\"project_id\":\"prj_androida60123456789a\",\"environment\":\"live\","
                + "\"signing_pubkey_b64url\":\"" + fxSigPub + "\",\"kem_pubkey_b64url\":\"" + fxKemPub
                + "\",\"renewal_lead_seconds\":" + badNum + "}";
            int[] badRc = new int[1];
            long badLs = nativeLeaseOpenJson(root.resolve("bad_lease").toString(), badCfg, badRc);
            if (badLs != 0L || badRc[0] != -3) {
                throw new RuntimeException("Expected 0L / -3 for " + badNum + ", got h=" + badLs + " rc=" + badRc[0]);
            }
            int[] badScRc = new int[1];
            long badSc = nativeSyncOpenJson(root.resolve("bad_sync").toString(), badCfg, badScRc);
            if (badSc != 0L || badScRc[0] != -3) {
                throw new RuntimeException("Expected 0L / -3 on sync for " + badNum + ", got h=" + badSc + " rc=" + badScRc[0]);
            }
        }

        deleteDirRecursive(root);
        System.out.println("ANDROID_JNI_SLICE_A6_ALL_PASSED");
    }

    private static void runE2eNativeLoop(String outDir, String modelPath) {
        new java.io.File(outDir).mkdirs();
        String derivedKey;
        try {
            derivedKey = nativeDeriveStrongBoxKey("com.atomgradient.chronos.v9.owner_master_key");
        } catch (SecurityException ignoredOnNonAndroidHost) {
            String osRaw = nativeGetOrCreateOsOwnerKeyHex(
                "com.atomgradient.chronos.v9",
                "e2e_loop_owner",
                outDir + "/e2e_owner.v9ks"
            );
            if (osRaw == null || osRaw.startsWith("ERROR:")) {
                throw new RuntimeException("nativeGetOrCreateOsOwnerKeyHex failed: " + osRaw);
            }
            int sep = osRaw.indexOf('|');
            derivedKey = (sep > 0) ? osRaw.substring(0, sep) : osRaw;
        }
        String providerName = nativeKeyProviderName();
        long h1 = nativeCreate(
            4096,
            256,
            "chronos-v9-sovereign-projection-v1",
            "chronos-v9-sovereign-sketch-v1",
            derivedKey
        );
        if (h1 == 0L) {
            throw new RuntimeException("nativeCreate h1 returned 0");
        }

        String ing1 = nativeIngestEvent(
            h1,
            "owner",
            "2026-11-01T08:00:00+08:00",
            "morning_beverage",
            "工作日早晨通勤习惯：固定喝热桂花乌龙拿铁68度无糖。"
        );
        String ing2 = nativeIngestEvent(
            h1,
            "tool_protocol",
            "2026-11-01T09:00:00+08:00",
            "parking_protocol",
            "车载充电与空调习惯：去张江高科地库B2层C08超充桩，车内空调设23.5度。"
        );
        if (!ing1.startsWith("OK:") || !ing2.startsWith("OK:")) {
            nativeDestroy(h1);
            throw new RuntimeException("nativeIngestEvent failed: " + ing1 + " / " + ing2);
        }

        String bundlePath = outDir + "/jni_e2e_state.safetensors";
        String saveRes = nativeSaveStateBundle(h1, bundlePath, derivedKey);
        nativeDestroy(h1);
        if (!saveRes.contains(":") || saveRes.startsWith("ERROR:")) {
            throw new RuntimeException("nativeSaveStateBundle failed: " + saveRes);
        }
        String[] saveParts = saveRes.split(":");
        String savedHash = saveParts[0];
        long savedBytes = Long.parseLong(saveParts[1]);

        long h2 = nativeCreate(
            4096,
            256,
            "chronos-v9-sovereign-projection-v1",
            "chronos-v9-sovereign-sketch-v1",
            derivedKey
        );
        String wrongLoad = nativeLoadStateBundle(h2, bundlePath, "wrong-jni-attacker-key");
        boolean wrongRejected = wrongLoad != null && wrongLoad.startsWith("ERROR:-403");

        String loadRes = nativeLoadStateBundle(h2, bundlePath, derivedKey);
        if (loadRes == null || loadRes.startsWith("ERROR:")) {
            nativeDestroy(h2);
            throw new RuntimeException("nativeLoadStateBundle failed: " + loadRes);
        }
        String[] loadParts = loadRes.split(":");
        String loadedHash = loadParts[0];
        int restoredSlots = Integer.parseInt(loadParts[1]);

        String nowIso = java.time.Instant.now().truncatedTo(java.time.temporal.ChronoUnit.SECONDS).toString();
        String query1 = "我平时早上通勤喝什么饮品、几度？请简短回答。";
        String ans1Raw = nativeRuntimeQueryAnswer(h2, modelPath, query1, 0, nowIso, nowIso, 40);
        if (ans1Raw.startsWith("ERROR:")) {
            nativeDestroy(h2);
            throw new RuntimeException("nativeRuntimeQueryAnswer 1 failed: " + ans1Raw);
        }
        String[] ans1Parts = ans1Raw.split(":", 4);

        // In-place continuation learning after restore (REPLACE temperature 68 -> 85)
        String ing3 = nativeIngestEvent(
            h2,
            "owner",
            "2026-11-05T08:00:00+08:00",
            "morning_beverage",
            "工作日早晨通勤习惯：改喝热桂花乌龙拿铁85度无糖。"
        );
        String ans2Raw = nativeRuntimeQueryAnswer(h2, modelPath, query1, 0, nowIso, nowIso, 40);
        nativeDestroy(h2);
        if (ans2Raw.startsWith("ERROR:")) {
            throw new RuntimeException("nativeRuntimeQueryAnswer 2 failed: " + ans2Raw);
        }
        String[] ans2Parts = ans2Raw.split(":", 4);

        System.out.printf(
            "{\"sdk\":\"ChronosV9AndroidJNI\",\"mode\":\"e2e_native_loop\",\"core_version\":\"%s\","
            + "\"key_provider\":\"%s\",\"saved_hash\":\"%s\",\"loaded_hash\":\"%s\","
            + "\"tensor_bytes\":%d,\"restored_slots\":%d,\"wrong_owner_key_rejected\":%s,"
            + "\"continuation_ingest\":\"%s\",\"finish_1\":\"%s\",\"tokens_1\":%s,\"answer_1\":\"%s\","
            + "\"finish_2\":\"%s\",\"tokens_2\":%s,\"answer_2\":\"%s\"}%n",
            escapeJson(nativeVersion()),
            escapeJson(providerName),
            escapeJson(savedHash),
            escapeJson(loadedHash),
            savedBytes,
            restoredSlots,
            wrongRejected ? "true" : "false",
            escapeJson(ing3),
            escapeJson(ans1Parts[0]),
            ans1Parts[1],
            escapeJson(ans1Parts[3]),
            escapeJson(ans2Parts[0]),
            ans2Parts[1],
            escapeJson(ans2Parts[3])
        );
    }

    private static void runRelayBatch(
        String inBundle,
        String outBundle,
        String ownerKey,
        String tsvPath,
        String query,
        String modelPath
    ) throws Exception {
        int dRaw = 1024;
        String envD = System.getenv("CHRONOS_V9_D_RAW");
        if (envD != null && !envD.isEmpty()) {
            dRaw = Integer.parseInt(envD);
        }
        long h1 = nativeCreate(
            dRaw,
            256,
            "chronos-v9-sovereign-projection-v1",
            "chronos-v9-sovereign-sketch-v1",
            ownerKey
        );
        if (h1 == 0L) {
            throw new RuntimeException("nativeCreate h1 returned 0");
        }

        String wrongRes = nativeLoadStateBundle(h1, inBundle, "wrong-relay-attacker-key");
        boolean wrongRejected = wrongRes != null && wrongRes.startsWith("ERROR:-403");

        String loadRes = nativeLoadStateBundle(h1, inBundle, ownerKey);
        if (loadRes == null || loadRes.startsWith("ERROR:")) {
            nativeDestroy(h1);
            throw new RuntimeException("nativeLoadStateBundle failed: " + loadRes);
        }
        String loadedHash = loadRes.split(":")[0];
        int stepBefore = nativeGetStepCounter(h1);
        int supBefore = nativeGetSupersessionCount(h1);

        java.util.List<String> lines = java.nio.file.Files.readAllLines(
            java.nio.file.Paths.get(tsvPath),
            java.nio.charset.StandardCharsets.UTF_8
        );
        int ingestedCount = 0;
        int supersedeCount = 0;
        int lineNo = 0;
        for (String rawLine : lines) {
            lineNo++;
            if (rawLine.isEmpty()) continue;
            String[] cols = rawLine.split("\t", -1);
            if (cols.length != 4
                || cols[0].trim().isEmpty()
                || cols[1].trim().isEmpty()
                || cols[2].trim().isEmpty()
                || cols[3].trim().isEmpty()) {
                nativeDestroy(h1);
                throw new RuntimeException("Malformed TSV record at line " + lineNo);
            }
            String ing = nativeIngestEvent(h1, cols[0], cols[1], cols[2], cols[3]);
            if (ing == null || !ing.startsWith("OK:")) {
                nativeDestroy(h1);
                throw new RuntimeException("nativeIngestEvent failed at line " + lineNo + ": " + ing);
            }
            String[] ingParts = ing.split(":");
            int rel = Integer.parseInt(ingParts[1]);
            ingestedCount++;
            if (rel == 4) supersedeCount++;
        }

        int stepAfter = nativeGetStepCounter(h1);
        int supAfter = nativeGetSupersessionCount(h1);
        String saveRes = nativeSaveStateBundle(h1, outBundle, ownerKey);
        nativeDestroy(h1);
        if (saveRes == null || saveRes.startsWith("ERROR:")) {
            throw new RuntimeException("nativeSaveStateBundle failed: " + saveRes);
        }
        String[] saveParts = saveRes.split(":");
        String savedHash = saveParts[0];
        long savedBytes = Long.parseLong(saveParts[1]);

        // Hard Lock #3: Fresh Handle 2 reload verification
        long h2 = nativeCreate(
            dRaw,
            256,
            "chronos-v9-sovereign-projection-v1",
            "chronos-v9-sovereign-sketch-v1",
            ownerKey
        );
        if (h2 == 0L) {
            throw new RuntimeException("nativeCreate h2 returned 0");
        }
        String reloadRes = nativeLoadStateBundle(h2, outBundle, ownerKey);
        if (reloadRes == null || reloadRes.startsWith("ERROR:")) {
            nativeDestroy(h2);
            throw new RuntimeException("Fresh handle reload failed: " + reloadRes);
        }
        String[] reloadParts = reloadRes.split(":");
        String reloadedHash = reloadParts[0];
        int activeSlotsAfter = Integer.parseInt(reloadParts[1]);
        int reloadStep = nativeGetStepCounter(h2);
        int reloadSup = nativeGetSupersessionCount(h2);

        String routedCap = "";
        String ansText = "";
        int genTokens = 0;
        String finReason = "";
        if (query != null && !query.isEmpty() && !"NONE".equals(query)) {
            routedCap = nativeRouteQueryCapsule(h2, query, 0, "NOW", "NOW");
            if (modelPath != null && !modelPath.isEmpty() && !"NONE".equals(modelPath)) {
                String ansRaw = nativeRuntimeQueryAnswer(h2, modelPath, query, 0, "NOW", "NOW", 48);
                if (ansRaw == null || ansRaw.startsWith("ERROR:")) {
                    nativeDestroy(h2);
                    throw new RuntimeException("nativeRuntimeQueryAnswer failed: " + ansRaw);
                }
                String[] ansParts = ansRaw.split(":", 4);
                finReason = ansParts[0];
                genTokens = Integer.parseInt(ansParts[1]);
                ansText = ansParts[3];
            }
        }
        nativeDestroy(h2);

        StringBuilder sb = new StringBuilder();
        sb.append("{")
          .append("\"endpoint\":\"android_jni_sdk\",")
          .append("\"mode\":\"relay_batch\",")
          .append("\"sdk\":\"ChronosV9AndroidJNI\",")
          .append("\"core_version\":\"").append(escapeJson(nativeVersion())).append("\",")
          .append("\"key_provider\":\"").append(escapeJson(nativeKeyProviderName())).append("\",")
          .append("\"d_raw\":").append(dRaw).append(",")
          .append("\"wrong_owner_key_rejected\":").append(wrongRejected ? "true" : "false").append(",")
          .append("\"loaded_persisted_state_hash\":\"").append(escapeJson(loadedHash)).append("\",")
          .append("\"saved_persisted_state_hash\":\"").append(escapeJson(savedHash)).append("\",")
          .append("\"reloaded_persisted_state_hash\":\"").append(escapeJson(reloadedHash)).append("\",")
          .append("\"fresh_handle_reload_hash_match\":").append(savedHash.equals(reloadedHash) ? "true" : "false").append(",")
          .append("\"tensor_bytes\":").append(savedBytes).append(",")
          .append("\"step_counter_before\":").append(stepBefore).append(",")
          .append("\"step_counter_after\":").append(stepAfter).append(",")
          .append("\"reloaded_step_counter\":").append(reloadStep).append(",")
          .append("\"ingested_count\":").append(ingestedCount).append(",")
          .append("\"supersede_count\":").append(supersedeCount).append(",")
          .append("\"supersession_count_before\":").append(supBefore).append(",")
          .append("\"supersession_count_after\":").append(supAfter).append(",")
          .append("\"reloaded_supersession_count\":").append(reloadSup).append(",")
          .append("\"active_slots_after\":").append(activeSlotsAfter);
        if (query != null && !query.isEmpty() && !"NONE".equals(query)) {
            sb.append(",\"routed_capsule\":\"").append(escapeJson(routedCap)).append("\"");
            if (modelPath != null && !modelPath.isEmpty() && !"NONE".equals(modelPath)) {
                sb.append(",\"answer\":\"").append(escapeJson(ansText)).append("\"")
                  .append(",\"generated_tokens\":").append(genTokens)
                  .append(",\"finish_reason\":\"").append(escapeJson(finReason)).append("\"");
            }
        }
        sb.append("}");
        System.out.println(sb.toString());
    }

    private static String replaceManifestField(String manifestJson, String key, String rawValue) {
        String pat = "\"" + key + "\":";
        int idx = manifestJson.indexOf(pat);
        if (idx < 0) return manifestJson;
        int vbeg = idx + pat.length();
        while (vbeg < manifestJson.length() && manifestJson.charAt(vbeg) == ' ') vbeg++;
        int vend = vbeg;
        while (vend < manifestJson.length() && manifestJson.charAt(vend) != ',' && manifestJson.charAt(vend) != '}') {
            vend++;
        }
        return manifestJson.substring(0, vbeg) + rawValue + manifestJson.substring(vend);
    }

    private static void runSovereignCheck(String workDir, String modelPath) {
        int dRaw = 1024;
        String envD = System.getenv("CHRONOS_V9_D_RAW");
        if (envD != null && !envD.isEmpty()) {
            dRaw = Integer.parseInt(envD);
        }
        new java.io.File(workDir).mkdirs();
        String manifest = nativeVersionManifestJson();
        int validRc = nativeValidateVersionManifestJson(manifest);
        int rejB125 = nativeValidateVersionManifestJson(replaceManifestField(manifest, "hot_bundle_max_bytes", "B125"));
        int rejNeg = nativeValidateVersionManifestJson(replaceManifestField(manifest, "hot_bundle_max_bytes", "-21.5"));
        int rejLead0 = nativeValidateVersionManifestJson(replaceManifestField(manifest, "cold_page_bytes", "016384"));
        int rejDot = nativeValidateVersionManifestJson(replaceManifestField(manifest, "cold_page_bytes", "21."));
        int rejVer = nativeValidateVersionManifestJson(replaceManifestField(manifest, "contract_version", "2"));
        boolean counterexamplesOk = (validRc == 0 && rejB125 == -3 && rejNeg == -3 && rejLead0 == -3 && rejDot == -3 && rejVer == -426);

        String genDir = workDir + "/jni_gen_state";
        new java.io.File(genDir).mkdirs();
        String ownerV1 = "jni-sovereign-key-v1";
        String ownerV2 = "jni-sovereign-key-v2";

        long w = nativeCreate(dRaw, 256, "chronos-v9-sovereign-projection-v1", "chronos-v9-sovereign-sketch-v1", ownerV1);
        nativeIngestEvent(w, "owner", "2026-11-10T08:00:00+08:00", "morning_beverage", "工作日早晨通勤习惯：固定喝热桂花乌龙拿铁85度无糖。");
        String commitRes = nativeCommitGenerationalState(w, genDir, 1, 0);
        nativeDestroy(w);
        if (commitRes == null || !commitRes.startsWith("OK:")) {
            throw new RuntimeException("nativeCommitGenerationalState failed: " + commitRes);
        }
        String[] cParts = commitRes.split(":");

        long bad = nativeCreate(dRaw, 256, "chronos-v9-sovereign-projection-v1", "chronos-v9-sovereign-sketch-v1", "wrong-jni-attacker");
        String badLoad = nativeLoadGenerationalState(bad, genDir);
        nativeDestroy(bad);
        boolean wrongGenRejected = badLoad != null && badLoad.startsWith("ERROR:-403");

        long r = nativeCreate(dRaw, 256, "chronos-v9-sovereign-projection-v1", "chronos-v9-sovereign-sketch-v1", ownerV1);
        String okLoad = nativeLoadGenerationalState(r, genDir);
        boolean genReloadOk = false;
        if (okLoad != null && okLoad.startsWith("OK:")) {
            String[] lParts = okLoad.split(":");
            genReloadOk = "1".equals(lParts[1]) && "0".equals(lParts[2]) && cParts[1].equals(lParts[3]) && cParts[2].equals(lParts[4]);
        }
        int badRot = nativeRotateOwnerCredentials(r, "wrong-current-key", "chronos-v9-lineage-v2", ownerV2);
        int okRot = nativeRotateOwnerCredentials(r, ownerV1, "chronos-v9-lineage-v2", ownerV2);
        boolean rotateOk = (badRot == -403 && okRot == 0);

        boolean modelChecksOk = true;
        int mismatchBindRc = 0;
        boolean emCacheHitSecond = false;
        int prefixTokens = 0;
        int genTokens = 0;
        String finReason = "";
        String answerText = "";
        if (modelPath != null && !modelPath.isEmpty() && !"NONE".equals(modelPath)) {
            String fakeFp = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
            nativeConfigureSovereignPolicy(r, 1, 1, 0, "chronos-v9-lineage-v2", fakeFp);
            mismatchBindRc = nativeBindModelPath(r, modelPath);

            String actualFp = nativeComputeModelFingerprint(modelPath);
            int polRc = nativeConfigureSovereignPolicy(r, 1, 1, 0, "chronos-v9-lineage-v2", actualFp);
            String emDir = workDir + "/jni_em_cache";
            new java.io.File(emDir).mkdirs();
            nativeConfigureEmPrefixCache(r, emDir, 4, 2, 384);

            String q = "我平时早上通勤喝什么饮品、几度？请简短回答。";
            String raw1 = nativeRuntimeQueryWithPrefixCache(r, modelPath, q, 0, "NOW", "NOW", 40, 1);
            String raw2 = nativeRuntimeQueryWithPrefixCache(r, modelPath, q, 0, "NOW", "NOW", 40, 1);
            if (raw1 != null && !raw1.startsWith("ERROR:") && raw2 != null && !raw2.startsWith("ERROR:")) {
                String[] p1 = raw1.split(":", 6);
                String[] p2 = raw2.split(":", 6);
                finReason = p2[0];
                genTokens = Integer.parseInt(p2[1]);
                emCacheHitSecond = "1".equals(p2[2]);
                prefixTokens = Integer.parseInt(p2[3]);
                answerText = p2[5];
                modelChecksOk = (mismatchBindRc == -409 && polRc == 0 && "0".equals(p1[2]) && emCacheHitSecond && p1[5].equals(p2[5]) && genTokens > 0);
            } else {
                modelChecksOk = false;
            }
        }
        nativeDestroy(r);

        boolean allOk = counterexamplesOk && wrongGenRejected && genReloadOk && rotateOk && modelChecksOk;
        StringBuilder sb = new StringBuilder();
        sb.append("{\"endpoint\":\"android_jni_sdk\",\"mode\":\"sovereign_check\",")
          .append("\"d_raw\":").append(dRaw).append(",")
          .append("\"passed\":").append(allOk ? "true" : "false").append(",")
          .append("\"manifest_counterexamples_ok\":").append(counterexamplesOk ? "true" : "false").append(",")
          .append("\"wrong_gen_rejected\":").append(wrongGenRejected ? "true" : "false").append(",")
          .append("\"gen_reload_ok\":").append(genReloadOk ? "true" : "false").append(",")
          .append("\"credential_rotate_ok\":").append(rotateOk ? "true" : "false");
        if (modelPath != null && !modelPath.isEmpty() && !"NONE".equals(modelPath)) {
            sb.append(",\"mismatch_bind_rc\":").append(mismatchBindRc)
              .append(",\"em_cache_hit_second\":").append(emCacheHitSecond ? "true" : "false")
              .append(",\"prefix_token_count\":").append(prefixTokens)
              .append(",\"generated_tokens\":").append(genTokens)
              .append(",\"finish_reason\":\"").append(escapeJson(finReason)).append("\"")
              .append(",\"answer\":\"").append(escapeJson(answerText)).append("\"");
        }
        sb.append("}");
        System.out.println(sb.toString());
        if (!allOk) {
            System.exit(1);
        }
    }

    private static void runSliceA17Verification(String workDir) throws Exception {
        java.nio.file.Path root = java.nio.file.Paths.get(workDir);
        java.nio.file.Files.createDirectories(root);

        String spaceId = "spc_androida170123456789ab";
        String devAId = "dev_androida17a0123456789";

        int[][] dims = new int[][] { {1024, 256}, {512, 128} };
        for (int idx = 0; idx < dims.length; idx++) {
            int dRaw = dims[idx][0];
            int dModel = dims[idx][1];
            String tag = dRaw + "x" + dModel;
            String lineage = "chronos-android-a17-" + tag;
            String projKey = "proj-android-a17-" + tag;
            String sketchKey = "sketch-android-a17-" + tag;
            String ownerKeyHex = dRaw == 1024
                ? "11223344556677889900aabbccddeeff11223344556677889900aabbccddeeff"
                : "ffeeddccbbaa00998877665544332211ffeeddccbbaa00998877665544332211";

            String[] devA = nativeGenerateDeviceIdentityJson("Ed25519", "DHKEM-X25519-HKDF-SHA256");
            if (!"OK".equals(devA[0])) throw new RuntimeException("devA keygen failed");
            String devASha = extractJsonStr(devA[1], "signing_pubkey_sha256");

            java.nio.file.Path sub = root.resolve("a17_" + tag);
            String stateA = sub.resolve("state_a").toString();
            String syncADir = sub.resolve("sync_a").toString();

            long h1 = nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
            if (h1 == 0L) throw new RuntimeException("nativeCreate h1 failed");
            if (nativeOpenOrRecoverStateDir(h1, stateA, 0).startsWith("ERROR:")) {
                throw new RuntimeException("openA h1 failed");
            }
            if (nativeTransactLearnEvent(h1, stateA, "owner", "2026-11-19T18:00:00Z", "gate", "Android " + tag + " A1.", 4, 0).startsWith("ERROR:")) {
                throw new RuntimeException("learn1 failed");
            }
            nativeDestroy(h1);

            String syncCfg = "{\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"device_id\":\"" + devAId + "\",\"device_signing_pubkey_sha256\":\"" + devASha + "\","
                + "\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}";
            int[] rcOut = new int[1];
            long sc = nativeSyncOpenJson(syncADir, syncCfg, rcOut);
            if (sc == 0L || rcOut[0] != 0) throw new RuntimeException("syncOpen failed: " + rcOut[0]);

            String[] st1 = nativeSyncStageLocal(sc, stateA, dRaw, dModel, projKey, sketchKey, ownerKeyHex, 1795230010L, devA[2]);
            if (!"OK".equals(st1[0])) throw new RuntimeException("stage1 failed: " + st1[0]);
            String v1Id = extractJsonStr(st1[1], "version_id");
            String s1Idem = extractJsonStr(st1[1], "idempotency_key");
            String s1Sha = extractJsonStr(st1[1], "intent_sha256");
            long s1Bytes = extractJsonLong(st1[1], "hot_bytes") + extractJsonLong(st1[1], "cold_bytes");
            String rcp1 = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,"
                + "\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"version_id\":\"" + v1Id + "\",\"receipt_id\":\"" + (dRaw == 1024 ? "rcp_anda17v1102401234567" : "rcp_anda17v1051201234567") + "\","
                + "\"transaction_id\":\"" + (dRaw == 1024 ? "txn_anda17v1102401234567" : "txn_anda17v1051201234567") + "\",\"idempotency_key\":\"" + s1Idem + "\","
                + "\"intent_sha256\":\"" + s1Sha + "\",\"disposition\":\"advanced_head\","
                + "\"head_version_id\":\"" + v1Id + "\",\"used_ciphertext_bytes\":" + s1Bytes + ",\"committed_at\":1795230015}";
            if (nativeSyncApplyReceiptJson(sc, rcp1, dRaw, dModel, projKey, sketchKey, ownerKeyHex).startsWith("ERROR:")) {
                throw new RuntimeException("applyReceipt 1 failed");
            }

            long h2 = nativeCreate(dRaw, dModel, projKey, sketchKey, ownerKeyHex);
            nativeOpenOrRecoverStateDir(h2, stateA, 0);
            nativeTransactLearnEvent(h2, stateA, "owner", "2026-11-19T18:05:00Z", "gate2", "Android " + tag + " A2.", 4, 0);
            nativeDestroy(h2);

            String[] st2 = nativeSyncStageLocal(sc, stateA, dRaw, dModel, projKey, sketchKey, ownerKeyHex, 1795230020L, devA[2]);
            if (!"OK".equals(st2[0])) throw new RuntimeException("stage2 failed: " + st2[0]);
            String v2Id = extractJsonStr(st2[1], "version_id");
            String s2Idem = extractJsonStr(st2[1], "idempotency_key");
            String s2Sha = extractJsonStr(st2[1], "intent_sha256");
            long targetQuota = extractJsonLong(st2[1], "hot_bytes") + extractJsonLong(st2[1], "cold_bytes");
            String rcp2 = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,"
                + "\"space_id\":\"" + spaceId + "\",\"lineage_id\":\"" + lineage + "\","
                + "\"version_id\":\"" + v2Id + "\",\"receipt_id\":\"" + (dRaw == 1024 ? "rcp_anda17v2102401234567" : "rcp_anda17v2051201234567") + "\","
                + "\"transaction_id\":\"" + (dRaw == 1024 ? "txn_anda17v2102401234567" : "txn_anda17v2051201234567") + "\",\"idempotency_key\":\"" + s2Idem + "\","
                + "\"intent_sha256\":\"" + s2Sha + "\",\"disposition\":\"advanced_head\","
                + "\"head_version_id\":\"" + v2Id + "\",\"used_ciphertext_bytes\":" + (s1Bytes + targetQuota) + ",\"committed_at\":1795230025}";
            if (nativeSyncApplyReceiptJson(sc, rcp2, dRaw, dModel, projKey, sketchKey, ownerKeyHex).startsWith("ERROR:")) {
                throw new RuntimeException("applyReceipt 2 failed");
            }

            String del1 = nativeSyncStageDeleteJson(sc, v1Id);
            if (del1.startsWith("ERROR:") || !del1.contains("\"replayed_from_outbox\":false")) {
                throw new RuntimeException("stageDeleteJson 1 unexpected: " + del1);
            }
            String delIdem = extractJsonStr(del1, "idempotency_key");
            String delSha = extractJsonStr(del1, "intent_sha256");
            nativeSyncClose(sc);

            long sc2 = nativeSyncOpenJson(syncADir, syncCfg, rcOut);
            String delRep = nativeSyncStageDeleteJson(sc2, v1Id);
            if (!delRep.contains("\"replayed_from_outbox\":true")
                || !delIdem.equals(extractJsonStr(delRep, "idempotency_key"))
                || !delSha.equals(extractJsonStr(delRep, "intent_sha256"))) {
                throw new RuntimeException("stageDeleteJson replay mismatch: " + delRep);
            }

            for (String bad : new String[] { "B125", "-21.5", "021.5", "21." }) {
                if (!"ERROR:-3".equals(nativeSyncStageDeleteJson(sc2, bad))) {
                    throw new RuntimeException("Expected ERROR:-3 for stageDeleteJson(" + bad + ")");
                }
                if (nativeSyncApplyDeleteAck(sc2, v1Id, bad, 1024L) != -409) {
                    throw new RuntimeException("Expected -409 for applyDeleteAck bad idem " + bad);
                }
            }
            if (nativeSyncApplyDeleteAck(sc2, v1Id, delIdem, -1L) != -3
                || nativeSyncApplyDeleteAck(sc2, v1Id, delIdem, 9007199254740992L) != -3
                || nativeSyncApplyDeleteAck(sc2, v1Id, delIdem, Long.MAX_VALUE) != -3) {
                throw new RuntimeException("Expected -3 for out-of-range updatedUsedCiphertextBytes");
            }
            long expectedQuota = dRaw == 1024 ? targetQuota : 9007199254740991L;
            if (nativeSyncApplyDeleteAck(sc2, v1Id, delIdem, expectedQuota) != 0) {
                throw new RuntimeException("applyDeleteAck failed");
            }
            if (nativeSyncApplyDeleteAck(sc2, v1Id, delIdem, 999999999L) != 0) {
                throw new RuntimeException("idempotent applyDeleteAck replay failed");
            }
            String postAck = nativeSyncStageDeleteJson(sc2, v1Id);
            if (!postAck.contains("\"replayed_from_outbox\":true") || !delIdem.equals(extractJsonStr(postAck, "idempotency_key"))) {
                throw new RuntimeException("Expected idempotent replay after delete ack, got: " + postAck);
            }
            if (nativeSyncApplyDeleteAck(sc2, "ver_unseen0123456789abcdef", delIdem, 0L) != -404) {
                throw new RuntimeException("Expected -404 for unseen delete version");
            }
            nativeSyncClose(sc2);

            String syncDisk = java.nio.file.Files.readString(
                sub.resolve("sync_a").resolve("sync_state.v1.json"),
                java.nio.charset.StandardCharsets.UTF_8
            );
            if (!v2Id.equals(extractJsonStr(syncDisk, "head_version_id"))
                || extractJsonLong(syncDisk, "used_ciphertext_bytes") != expectedQuota) {
                throw new RuntimeException("sync_state.v1.json corrupted after delete ack replay: " + syncDisk);
            }
        }

        String envFx = System.getenv("CHRONOS_V9_TEST_B1_FIXTURE_PATH");
        if (envFx == null || envFx.isEmpty()) {
            throw new RuntimeException("CHRONOS_V9_TEST_B1_FIXTURE_PATH required");
        }
        String bundleJson = java.nio.file.Files.readString(
            java.nio.file.Paths.get(envFx),
            java.nio.charset.StandardCharsets.UTF_8
        );
        String fxPrj = extractJsonStr(bundleJson, "project_id");
        String fxEnv = extractJsonStr(bundleJson, "environment");
        String fxDev = extractJsonStr(bundleJson, "device_id");
        String fxGrt = extractJsonStr(bundleJson, "grant_id");
        String fxLss = extractJsonStr(bundleJson, "lease_id");
        String fxRenLss = extractJsonStr(bundleJson, "renewed_lease_id");
        long fxRenExp = extractJsonLong(bundleJson, "renewed_exp");
        String fxRls = extractJsonStr(bundleJson, "release_id");
        String modelId = extractJsonStr(bundleJson, "model_id");
        String modelSha = extractJsonStr(bundleJson, "model_sha256");
        String fxSigPriv = extractJsonStr(bundleJson, "signing_priv_hex");
        String fxSigPub = extractJsonStr(bundleJson, "signing_pubkey_b64url");
        String fxKemPub = extractJsonStr(bundleJson, "kem_pubkey_b64url");
        String grantJson = extractJsonStr(bundleJson, "device_grant_json");
        String unlockEnvJson = extractJsonStr(bundleJson, "model_unlock_envelope_json");
        String renUnlockEnvJson = extractJsonStr(bundleJson, "renewed_model_unlock_envelope_json");
        String activeKrJson = extractJsonStr(bundleJson, "platform_keyring_json");

        String leaseDir = root.resolve("lease_a17").toString();
        String leaseCfg = "{\"project_id\":\"" + fxPrj + "\",\"environment\":\"" + fxEnv + "\","
            + "\"device_id\":\"" + fxDev + "\",\"signing_suite\":\"ECDSA-P256-SHA256\","
            + "\"signing_pubkey_b64url\":\"" + fxSigPub + "\",\"kem_suite\":\"DHKEM-P256-HKDF-SHA256\","
            + "\"kem_pubkey_b64url\":\"" + fxKemPub + "\",\"renewal_lead_seconds\":86400}";
        int[] lsRc = new int[1];
        long ls = nativeLeaseOpenJson(leaseDir, leaseCfg, lsRc);
        if (!"ERROR:-404".equals(nativeLeaseGetGrantBindingJson(ls, modelId))) {
            throw new RuntimeException("Expected ERROR:-404 before grant save");
        }
        if (nativeLeaseSaveArtifactsWithKeyring(ls, grantJson, unlockEnvJson, activeKrJson, 1795000150L) != 0) {
            throw new RuntimeException("save initial lease failed");
        }
        nativeLeaseClose(ls);

        ls = nativeLeaseOpenJson(leaseDir, leaseCfg, lsRc);
        String bind1 = nativeLeaseGetGrantBindingJson(ls, modelId);
        if (!fxLss.equals(extractJsonStr(bind1, "prior_lease_id"))) {
            throw new RuntimeException("Unexpected bind1: " + bind1);
        }
        for (String bad : new String[] { "B125", "-21.5", "021.5", "21." }) {
            String badRen = nativeLeaseBuildRenewalJson(
                ls, bad, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                fxRls, modelId, modelSha, "idem_android_a17_bad_0001", 1795400005L, fxSigPriv
            );
            if (!"ERROR:-3".equals(badRen)) {
                throw new RuntimeException("Expected ERROR:-3 for bad renewal challengeId " + bad + ", got " + badRen);
            }
        }
        String renReq = nativeLeaseBuildRenewalJson(
            ls, "chl_androida17ren01234567", "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
            fxRls, modelId, modelSha, "idem_android_a17_good_0001", 1795400005L, fxSigPriv
        );
        if (!renReq.contains("\"chronos.cloud.model_unlock_request.v1\"")
            || !fxGrt.equals(extractJsonStr(renReq, "grant_id"))) {
            throw new RuntimeException("Bad renReq: " + renReq);
        }
        if (nativeLeaseSaveArtifactsWithKeyring(ls, null, renUnlockEnvJson, activeKrJson, 1795400010L) != 0) {
            throw new RuntimeException("save renewed envelope failed");
        }
        if (nativeLeaseSaveArtifactsWithKeyring(ls, null, unlockEnvJson, activeKrJson, 1795400020L) != 0) {
            throw new RuntimeException("replay older envelope failed");
        }
        nativeLeaseClose(ls);

        ls = nativeLeaseOpenJson(leaseDir, leaseCfg, lsRc);
        String bind2 = nativeLeaseGetGrantBindingJson(ls, modelId);
        if (!fxRenLss.equals(extractJsonStr(bind2, "prior_lease_id"))) {
            throw new RuntimeException("Expected renewed prior_lease_id after older replay, got: " + bind2);
        }
        String[] chk2 = nativeLeaseCheckOfflineJson(ls, fxRls, modelId, modelSha, 1795400030L);
        if (chk2.length < 2 || !"OK".equals(chk2[0]) || extractJsonLong(chk2[1], "expires_at_unix") != fxRenExp) {
            throw new RuntimeException("Expected renewed expires_at_unix, got: " + (chk2.length > 1 ? chk2[1] : "empty"));
        }
        if (nativeLeaseRecordRevocation(ls, null, fxGrt, null) != 0) {
            throw new RuntimeException("recordRevocation failed");
        }
        if (!"ERROR:-403".equals(nativeLeaseGetGrantBindingJson(ls, modelId))) {
            throw new RuntimeException("Expected ERROR:-403 after grant revocation");
        }
        nativeLeaseClose(ls);
        System.out.println("ANDROID_JNI_SLICE_A17_ALL_PASSED");
    }

    private static void runLifecycleCheck(String workDir) {
        int dRaw = 1024;
        String envD = System.getenv("CHRONOS_V9_D_RAW");
        if (envD != null && !envD.isEmpty()) {
            dRaw = Integer.parseInt(envD);
        }
        new java.io.File(workDir).mkdirs();
        String ownerKey = "jni-t01-lifecycle-key-v1";
        String stateDir = workDir + "/t01_state";
        new java.io.File(stateDir).mkdirs();

        long rt = nativeCreate(dRaw, 256, "chronos-v9-sovereign-projection-v1", "chronos-v9-sovereign-sketch-v1", ownerKey);
        if (rt == 0L) {
            throw new RuntimeException("nativeCreate returned 0");
        }
        String bootOpen = nativeOpenOrRecoverStateDir(rt, stateDir, 1);
        boolean bootstrapOk = bootOpen != null && bootOpen.contains("\"current_generation_id\":0") && bootOpen.contains("\"lifecycle_health\":0");

        String[] emptyTopics = new String[0];
        String[] emptyTexts = new String[0];
        String emptyDig = nativeComputeToolCatalogDigests(emptyTopics, emptyTexts);
        String[] emptyParts = emptyDig.split(":");
        String recEmpty1 = nativeReconcileToolCatalog(rt, stateDir, "2026-11-15T00:00:00Z", emptyParts[1], emptyParts[2], emptyTopics, emptyTexts, 1, 1, 4, 0);
        String recEmpty2 = nativeReconcileToolCatalog(rt, stateDir, "2026-11-15T00:00:00Z", emptyParts[1], emptyParts[2], emptyTopics, emptyTexts, 1, 1, 4, 0);
        boolean emptyNoopOk = recEmpty1 != null && recEmpty1.contains("\"fast_path_noop\":0") && recEmpty1.contains("\"generation_id\":1")
            && recEmpty2 != null && recEmpty2.contains("\"fast_path_noop\":1");

        // Legacy tool slot migration via ingest("tool", ...) -> commit -> external receipt -> reconcile identical catalog MUST NOT noop
        nativeIngestEvent(rt, "owner", "2026-11-15T08:00:00Z", "drink_pref", "早晨固定喝热桂花乌龙拿铁68度无糖。");
        nativeIngestEvent(rt, "tool", "2026-11-15T08:01:00Z", "nav.route_v1", "工具协议：车载离线路径规划 v1");
        nativeCommitGenerationalState(rt, stateDir, 2, 0);
        nativeDestroy(rt);

        long rt2 = nativeCreate(dRaw, 256, "chronos-v9-sovereign-projection-v1", "chronos-v9-sovereign-sketch-v1", ownerKey);
        String openLegacy = nativeOpenOrRecoverStateDir(rt2, stateDir, 1);
        String[] tTopics = new String[] { "nav.route_v1" };
        String[] tTexts = new String[] { "工具协议：车载离线路径规划 v1" };
        String tDig = nativeComputeToolCatalogDigests(tTopics, tTexts);
        String[] tParts = tDig.split(":");
        int adoptRc = nativeAdoptExternalToolReceipt(rt2, 2, tParts[1], tParts[2], 1);
        String migRes = nativeReconcileToolCatalog(rt2, stateDir, "2026-11-15T08:05:00Z", tParts[1], tParts[2], tTopics, tTexts, 1, 1, 4, 0);
        String noopAfterMig = nativeReconcileToolCatalog(rt2, stateDir, "2026-11-15T08:06:00Z", tParts[1], tParts[2], tTopics, tTexts, 1, 1, 4, 0);
        boolean legacyMigOk = openLegacy != null && openLegacy.contains("\"legacy_tool_slot_count\":1")
            && adoptRc == 0
            && migRes != null && migRes.contains("\"fast_path_noop\":0") && migRes.contains("\"migrated_legacy_tools\":1") && migRes.contains("\"legacy_tool_slot_count\":0")
            && noopAfterMig != null && noopAfterMig.contains("\"fast_path_noop\":1");

        // Fault injection during transactLearnEvent -> RAM rolled back & fenced (-410) -> openOrRecoverStateDir(allowRollback=0 -> -412, allowRollback=1 -> heals)
        String faultTx = nativeTransactLearnEvent(rt2, stateDir, "owner", "2026-11-15T09:00:00Z", "temp_topic", "故障事务不应可见", 4, 4);
        String fencedIng = nativeIngestEvent(rt2, "owner", "2026-11-15T09:01:00Z", "blocked", "fenced");
        String denyRollback = nativeOpenOrRecoverStateDir(rt2, stateDir, 0);
        String healRollback = nativeOpenOrRecoverStateDir(rt2, stateDir, 1);
        String healedCap = nativeRouteQueryCapsule(rt2, "桂花乌龙拿铁", 0, "NOW", "NOW");
        nativeDestroy(rt2);
        boolean faultRecoveryOk = faultTx != null && faultTx.startsWith("ERROR:-504")
            && "ERROR:-410".equals(fencedIng)
            && "ERROR:-412".equals(denyRollback)
            && healRollback != null && healRollback.contains("\"last_load_rolled_back\":1") && healRollback.contains("\"lifecycle_health\":0")
            && healedCap != null && healedCap.contains("桂花乌龙") && !healedCap.contains("故障事务不应可见");

        boolean allOk = bootstrapOk && emptyNoopOk && legacyMigOk && faultRecoveryOk;
        System.out.printf(
            "{\"endpoint\":\"android_jni_sdk\",\"mode\":\"t01_lifecycle_check\",\"d_raw\":%d,\"passed\":%s,"
            + "\"bootstrap_ok\":%s,\"empty_noop_ok\":%s,\"legacy_mig_ok\":%s,\"fault_recovery_ok\":%s}%n",
            dRaw,
            allOk ? "true" : "false",
            bootstrapOk ? "true" : "false",
            emptyNoopOk ? "true" : "false",
            legacyMigOk ? "true" : "false",
            faultRecoveryOk ? "true" : "false"
        );
        if (!allOk) {
            System.exit(1);
        }
    }

    public static void main(String[] args) {
        if (args.length >= 2 && "--lifecycle-check".equals(args[0])) {
            runLifecycleCheck(args[1]);
            return;
        }
        if (args.length >= 2 && "--sovereign-check".equals(args[0])) {
            String mp = args.length >= 3 ? args[2] : null;
            runSovereignCheck(args[1], mp);
            return;
        }
        if (args.length >= 3 && "--e2e-loop".equals(args[0])) {
            runE2eNativeLoop(args[1], args[2]);
            return;
        }
        if (args.length == 2 && "--test-slice-a6".equals(args[0])) {
            try {
                runSliceA6Verification(args[1]);
            } catch (Exception e) {
                e.printStackTrace(System.err);
                System.exit(1);
            }
            return;
        }
        if (args.length == 2 && "--test-slice-a11".equals(args[0])) {
            try {
                runSliceA11C04Verification(args[1]);
            } catch (Exception e) {
                e.printStackTrace(System.err);
                System.exit(1);
            }
            return;
        }
        if (args.length == 2 && "--test-slice-a17".equals(args[0])) {
            try {
                runSliceA17Verification(args[1]);
            } catch (Exception e) {
                e.printStackTrace(System.err);
                System.exit(1);
            }
            return;
        }
        if (args.length >= 5 && "--relay-batch".equals(args[0])) {
            try {
                String q = args.length >= 6 ? args[5] : null;
                String mp = args.length >= 7 ? args[6] : null;
                runRelayBatch(args[1], args[2], args[3], args[4], q, mp);
            } catch (Exception e) {
                System.err.println("Error in --relay-batch: " + e.getMessage());
                System.exit(1);
            }
            return;
        }
        if (args.length < 2) {
            System.err.println("Usage: ChronosV9JniRunner <bundle.safetensors> <owner_key> [migrated_out.safetensors] | --e2e-loop <out_dir> <model.safetensors>");
            System.exit(2);
        }
        String bundlePath = args[0];
        String ownerKey = args[1];
        String migratedPath = args.length >= 3 ? args[2] : null;

        long handle = nativeCreate(
            4096,
            256,
            "chronos-v9-sovereign-projection-v1",
            "chronos-v9-sovereign-sketch-v1",
            ownerKey
        );
        if (handle == 0L) {
            System.err.println("nativeCreate returned 0");
            System.exit(1);
        }

        // 1. Verify that wrong owner_key is strictly rejected (-403)
        String wrongRes = nativeVerifyAndMigrateBundle(bundlePath, "wrong-android-attacker-key", null);
        boolean wrongRejected = wrongRes != null && wrongRes.startsWith("ERROR:");

        // 2. Verify and migrate with authentic owner_key
        String okRes = nativeVerifyAndMigrateBundle(bundlePath, ownerKey, migratedPath);
        if (okRes == null || okRes.startsWith("ERROR:")) {
            nativeDestroy(handle);
            System.err.println("nativeVerifyAndMigrateBundle failed: " + okRes);
            System.exit(1);
        }
        String[] parts = okRes.split(":");
        String persistedHash = parts[0];
        long tensorBytes = Long.parseLong(parts[1]);

        // 3. Verify 4xK Sinkhorn routing operator via JNI
        float[] scores = new float[] {
            1.4f, 0.2f, -0.5f, 0.1f,
            0.1f, 1.2f,  0.3f, -0.2f,
            -0.3f, 0.4f, 1.5f, 0.0f,
            0.2f, -0.1f, 0.2f, 1.1f
        };
        float[] plan = nativeSinkhorn4xK(scores, 4, 8, 0.35f);
        float row0Sum = plan[0] + plan[1] + plan[2] + plan[3];

        String providerName = nativeKeyProviderName();
        nativeDestroy(handle);

        System.out.printf(
            "{\"sdk\":\"ChronosV9AndroidJNI\",\"core_version\":\"%s\",\"backends\":[\"qualcomm-qnn-htp-v75\",\"mediatek-neuropilot-apu-7\",\"vulkan-1.3-subgroup-f16\",\"opencl-3.0-adreno\"],\"key_provider\":\"%s\",\"persisted_state_hash\":\"%s\",\"tensor_bytes\":%d,\"wrong_owner_key_rejected\":%s,\"sinkhorn_row0_sum\":%.6f}%n",
            nativeVersion(),
            providerName,
            persistedHash,
            tensorBytes,
            wrongRejected ? "true" : "false",
            row0Sum
        );
    }
}
