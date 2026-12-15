// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.
//
// EdgeScaffold Desktop Reference Consumer (`macos-arm64`, `windows-x86_64`,
// `linux-x86_64`, `linux-arm64`). Primary first-run host alongside `chronos-cli`,
// supporting `--learn-only` standalone CPU cognition, OS keystore `K_owner` sealing,
// cross-device `(H, C)` sync, 30-day offline `LeaseStore`, in-RAM B1 unlock, and
// opaque Agent Public Integration Plane handle minting.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_CHRONOS_ROOT = path.resolve(SCRIPT_DIR, '../../../..');

function resolveDesktopPlatform() {
  if (process.platform === 'darwin') return 'macos';
  if (process.platform === 'win32') return 'windows';
  return 'linux';
}

function prepareCallerBaseDir(rawDir) {
  const resolved = path.resolve(rawDir);
  if (fs.existsSync(resolved)) {
    const lst = fs.lstatSync(resolved);
    if (lst.isSymbolicLink() || !lst.isDirectory()) {
      throw new Error(`Refusing non-directory or symlink --work-dir: ${resolved}`);
    }
  } else {
    fs.mkdirSync(resolved, { recursive: true });
  }
  return fs.mkdtempSync(path.join(resolved, 'chronos-run-'));
}

async function main() {
  const args = process.argv.slice(2);
  let chronosRoot = DEFAULT_CHRONOS_ROOT;
  let contractPath = '';
  let callerWorkDir = '';
  let outputJson = '';
  let learnOnly = false;

  for (let i = 0; i < args.length; i += 1) {
    const a = args[i];
    if (a === '--learn-only') {
      learnOnly = true;
    } else if ((a === '--chronos' || a === '--ni2') && i + 1 < args.length) {
      chronosRoot = args[++i];
    } else if (a === '--contract' && i + 1 < args.length) {
      contractPath = args[++i];
    } else if (a === '--work-dir' && i + 1 < args.length) {
      callerWorkDir = args[++i];
    } else if (a === '--output' && i + 1 < args.length) {
      outputJson = args[++i];
    }
  }

  if (!contractPath) {
    contractPath = path.resolve(chronosRoot, 'contracts', 'version_contract.v1.json');
  }
  let autoWorkBase = '';
  if (!callerWorkDir) {
    autoWorkBase = fs.mkdtempSync(path.join(os.tmpdir(), 'chronos-desktop-smoke-'));
    callerWorkDir = autoWorkBase;
  }

  const runDir = prepareCallerBaseDir(callerWorkDir);
  try {
    const sdkEntry = path.resolve(chronosRoot, 'core', 'sdks', 'node', 'index.mjs');
    const sdk = await import(pathToFileURL(sdkEntry).href);
    const {
      ChronosNativeError,
      Runtime,
      SyncClient,
      LeaseStore,
      getOrCreateOsOwnerKeyHex,
      generateDeviceIdentityJson,
      generateRecoveryKeyCode,
      createRecoveryCommitmentJson,
      sealDeviceToDeviceKeyEnvelopeJson,
      recoveryRebindAndSealKeyEnvelopeJson,
      unsealKeyEnvelopeCredentialsJson,
      buildSpaceDeviceRegistrationJson,
    } = sdk;

    const contractBytes = fs.readFileSync(contractPath);
    const checks = [];

    // 1. OS Credential Store owner-key sealing + unsafe-label & permission fences
    const ksFile = path.join(runDir, 'keystore', 'desktop_owner.v9ks');
    const k1 = getOrCreateOsOwnerKeyHex(
      'com.atomgradient.edgescaffold.desktop',
      'desktop_default_owner',
      ksFile
    );
    assert.equal(k1.ownerKeyHex.length, 64);
    const k2 = getOrCreateOsOwnerKeyHex(
      'com.atomgradient.edgescaffold.desktop',
      'desktop_default_owner',
      ksFile
    );
    assert.equal(k1.ownerKeyHex, k2.ownerKeyHex);
    if (process.platform !== 'win32') {
      fs.chmodSync(ksFile, 0o644);
      assert.throws(
        () =>
          getOrCreateOsOwnerKeyHex(
            'com.atomgradient.edgescaffold.desktop',
            'desktop_default_owner',
            ksFile
          ),
        (err) => err instanceof ChronosNativeError && err.code === -403
      );
      fs.chmodSync(ksFile, 0o600);
    }
    assert.throws(
      () => getOrCreateOsOwnerKeyHex('../bad', 'desktop_default_owner', ksFile),
      (err) => err instanceof ChronosNativeError && err.code === -1
    );
    checks.push('os_keystore_0600_and_label_fence');

    const devA = generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devAPub = JSON.parse(devA.publicIdentityJson);
    const devB = generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devBPub = JSON.parse(devB.publicIdentityJson);
    const p256Id = generateDeviceIdentityJson('ECDSA-P256-SHA256', 'DHKEM-P256-HKDF-SHA256');
    const p256Pub = JSON.parse(p256Id.publicIdentityJson);

    // 2. Standalone `--learn-only` + SyncClient stage -> receipt -> cross-instance restore -> continuation
    for (const [dRaw, dModel] of [
      [0, 0],
      [512, 128],
    ]) {
      const tag = `${dRaw}x${dModel}`;
      const stateA = path.join(runDir, `state_a_${tag}`);
      const stateB = path.join(runDir, `state_b_${tag}`);
      const syncADir = path.join(runDir, `sync_a_${tag}`);
      const syncBDir = path.join(runDir, `sync_b_${tag}`);

      const rtA = new Runtime({
        rawDimension: dRaw,
        modelDimension: dModel,
        projectionKey: 'scaffold-desktop-proj-v1',
        sketchKey: 'scaffold-desktop-sketch-v1',
        ownerKey: k1.ownerKeyHex,
        versionContract: contractBytes,
      });
      try {
        rtA.openState(stateA, false);
        const txA = rtA.learn(stateA, {
          source: 'owner',
          timestamp: '2026-11-19T06:00:00Z',
          topic: 'flight_gate',
          text: 'Flight NH108 boarding gate is C38.',
        });
        assert.equal(txA.committed, true);
        const zeroPlan = rtA.plan({ text: '2 + 2 = ?' });
        assert.equal(zeroPlan.routedSlots, 0);
      } finally {
        rtA.close();
      }

      let staged;
      let sum;
      let hotCt;
      let coldCt;
      const syncA = new SyncClient(syncADir, {
        space_id: 'spc_desk0123456789abcdef',
        lineage_id: 'chronos-v9-lineage-v1',
        device_id: 'dev_deska0123456789abcde',
        device_signing_pubkey_sha256: devAPub.signing_pubkey_sha256,
        signature_suite: 'Ed25519',
        initial_key_generation: 1,
        space_quota_bytes: 536870912,
      });
      try {
        staged = syncA.stageLocal({
          activeStateDir: stateA,
          rawDimension: dRaw,
          modelDimension: dModel,
          projectionKey: 'scaffold-desktop-proj-v1',
          sketchKey: 'scaffold-desktop-sketch-v1',
          ownerKey: k1.ownerKeyHex,
          issuedAtUnixSec: 1795002000,
          deviceSigningPrivHex: devA.signingPrivHex,
        });
        sum = JSON.parse(staged.stagedSummaryJson);
        hotCt = fs.readFileSync(sum.staged_hot_path);
        coldCt = fs.readFileSync(sum.staged_cold_path);

        const receipt = JSON.stringify({
          schema: 'chronos.cloud.commit_receipt.v1',
          contract_version: 1,
          space_id: 'spc_desk0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          version_id: sum.version_id,
          receipt_id: 'rcp_desk0123456789abcdef',
          transaction_id: 'txn_desk0123456789abcdef',
          idempotency_key: sum.idempotency_key,
          intent_sha256: sum.intent_sha256,
          disposition: 'advanced_head',
          head_version_id: sum.version_id,
          used_ciphertext_bytes: sum.hot_bytes + sum.cold_bytes,
          committed_at: 1795002005,
        });
        const commitOut = JSON.parse(
          syncA.applyReceiptJson({
            commitReceiptJson: receipt,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-desktop-proj-v1',
            sketchKey: 'scaffold-desktop-sketch-v1',
            ownerKey: k1.ownerKeyHex,
          })
        );
        assert.equal(commitOut.advanced_head, true);
      } finally {
        syncA.close();
      }

      const syncB = new SyncClient(syncBDir, {
        space_id: 'spc_desk0123456789abcdef',
        lineage_id: 'chronos-v9-lineage-v1',
        device_id: 'dev_deskb0123456789abcde',
        device_signing_pubkey_sha256: devBPub.signing_pubkey_sha256,
        signature_suite: 'Ed25519',
        initial_key_generation: 1,
        space_quota_bytes: 536870912,
      });
      try {
        const restoreOut = JSON.parse(
          syncB.restoreRemote({
            generationManifestJson: staged.signedManifestJson,
            hotCiphertext: hotCt,
            coldCiphertext: coldCt,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-desktop-proj-v1',
            sketchKey: 'scaffold-desktop-sketch-v1',
            ownerKey: k1.ownerKeyHex,
            targetStateDir: stateB,
            trustedIssuerPubkeySha256: devAPub.signing_pubkey_sha256,
            trustedIssuerPubkeyB64url: devAPub.signing_pubkey_b64url,
          })
        );
        assert.equal(restoreOut.restored_version_id, sum.version_id);
      } finally {
        syncB.close();
      }

      const rtB = new Runtime({
        rawDimension: dRaw,
        modelDimension: dModel,
        projectionKey: 'scaffold-desktop-proj-v1',
        sketchKey: 'scaffold-desktop-sketch-v1',
        ownerKey: k1.ownerKeyHex,
        versionContract: contractBytes,
      });
      try {
        rtB.openState(stateB, false);
        const p1 = rtB.plan({ text: 'What is Flight NH108 boarding gate?' });
        assert.ok(p1.routedSlots >= 1 && p1.capsule.includes('C38'));

        const txB = rtB.learn(stateB, {
          source: 'owner',
          timestamp: '2026-11-19T06:10:00Z',
          topic: 'hotel_room',
          text: 'Hotel check-in suite is 1904.',
        });
        assert.equal(txB.committed, true);
        const p2 = rtB.plan({ text: 'What is Hotel check-in suite?' });
        assert.ok(p2.routedSlots >= 1 && p2.capsule.includes('1904'));

        const handleStr = rtB.mintPublicAgentHandle(
          'chronos-v9-lineage-v1',
          txB.generation,
          'desktop_agent_task_01'
        );
        const handleDoc = JSON.parse(handleStr);
        assert.equal(handleDoc.schema, 'chronos.v9.agent_public_handle.v1');
        assert.equal(handleDoc.private_cognition_exposed, false);
        assert.ok(!handleStr.includes(k1.ownerKeyHex) && !handleStr.includes('C38'));

        for (const badTok of ['"B125"', '-21.5', '021.5', '21.']) {
          const badEnv = `{"schema":"chronos.cloud.model_unlock_envelope.v1","contract_version":${badTok}}`;
          assert.throws(
            () =>
              rtB.applyModelUnlockEnvelopeP256({
                envelopeJson: badEnv,
                platformKeyringJson: '[]',
                expectedProjectId: 'prj_desk0123456789abcdef',
                expectedEnvironment: 'live',
                expectedDeviceId: 'dev_deskp2560123456789ab',
                expectedGrantId: 'grt_desk0123456789abcdef',
                expectedReleaseId: 'rls_desk0123456789abcdef',
                expectedModelId: 'AtomGradient/Qwen3.5-0.8B-Chronos-4bit',
                expectedModelSha256:
                  '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
                deviceP256KemPrivHex: p256Id.kemPrivHex,
                nowUnixSec: 1795002100,
              }),
            (err) => err instanceof ChronosNativeError && err.code < 0
          );
        }
      } finally {
        rtB.close();
      }

      // C-03 historical version delete staging + cross-instance outbox replay + quota watermark ack
      const syncCfgA = {
        space_id: 'spc_desk0123456789abcdef',
        lineage_id: 'chronos-v9-lineage-v1',
        device_id: 'dev_deska0123456789abcde',
        device_signing_pubkey_sha256: devAPub.signing_pubkey_sha256,
        signature_suite: 'Ed25519',
        initial_key_generation: 1,
        space_quota_bytes: 536870912,
      };
      let sumV2;
      let delStaged;
      const syncA2 = new SyncClient(syncADir, syncCfgA);
      try {
        const staged2 = syncA2.stageLocal({
          activeStateDir: stateB,
          rawDimension: dRaw,
          modelDimension: dModel,
          projectionKey: 'scaffold-desktop-proj-v1',
          sketchKey: 'scaffold-desktop-sketch-v1',
          ownerKey: k1.ownerKeyHex,
          issuedAtUnixSec: 1795002020,
          deviceSigningPrivHex: devA.signingPrivHex,
        });
        sumV2 = JSON.parse(staged2.stagedSummaryJson);
        const receipt2 = JSON.stringify({
          schema: 'chronos.cloud.commit_receipt.v1',
          contract_version: 1,
          space_id: 'spc_desk0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          version_id: sumV2.version_id,
          receipt_id: 'rcp_desk20123456789abcde',
          transaction_id: 'txn_desk20123456789abcde',
          idempotency_key: sumV2.idempotency_key,
          intent_sha256: sumV2.intent_sha256,
          disposition: 'advanced_head',
          head_version_id: sumV2.version_id,
          used_ciphertext_bytes: sum.hot_bytes + sum.cold_bytes + sumV2.hot_bytes + sumV2.cold_bytes,
          committed_at: 1795002025,
        });
        const commitOut2 = JSON.parse(
          syncA2.applyReceiptJson({
            commitReceiptJson: receipt2,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-desktop-proj-v1',
            sketchKey: 'scaffold-desktop-sketch-v1',
            ownerKey: k1.ownerKeyHex,
          })
        );
        assert.equal(commitOut2.advanced_head, true);

        delStaged = JSON.parse(syncA2.stageDeleteJson(sum.version_id));
        assert.equal(delStaged.version_id, sum.version_id);
        assert.equal(delStaged.replayed_from_outbox, false);
        assert.equal(delStaged.idempotency_key.startsWith('idem_del_'), true);
      } finally {
        syncA2.close();
      }

      const v2QuotaBytes = sumV2.hot_bytes + sumV2.cold_bytes;
      const syncA3 = new SyncClient(syncADir, syncCfgA);
      try {
        const delReplay = JSON.parse(syncA3.stageDeleteJson(sum.version_id));
        assert.equal(delReplay.replayed_from_outbox, true);
        assert.equal(delReplay.idempotency_key, delStaged.idempotency_key);
        assert.equal(delReplay.intent_sha256, delStaged.intent_sha256);

        for (const bad of ['B125', '-21.5', '021.5', '21.']) {
          assert.throws(
            () => syncA3.stageDeleteJson(bad),
            (err) => err instanceof ChronosNativeError && err.code === -3
          );
          assert.throws(
            () => syncA3.applyDeleteAck(sum.version_id, bad, v2QuotaBytes),
            (err) => err instanceof ChronosNativeError && err.code === -409
          );
          assert.throws(
            () => syncA3.applyDeleteAck(sum.version_id, delStaged.idempotency_key, bad),
            (err) => err instanceof ChronosNativeError && err.code === -22
          );
        }
        assert.throws(
          () => syncA3.applyDeleteAck(sum.version_id, delStaged.idempotency_key, 9007199254740992n),
          (err) => err instanceof ChronosNativeError && err.code === -22
        );

        syncA3.applyDeleteAck(sum.version_id, delStaged.idempotency_key, v2QuotaBytes);
        syncA3.applyDeleteAck(sum.version_id, delStaged.idempotency_key, 999999999);
      } finally {
        syncA3.close();
      }

      const syncA4 = new SyncClient(syncADir, syncCfgA);
      try {
        const postDelStatus = JSON.parse(syncA4.statusJson());
        assert.equal(postDelStatus.head_version_id, sumV2.version_id);
        assert.equal(postDelStatus.used_ciphertext_bytes, v2QuotaBytes);
      } finally {
        syncA4.close();
      }
      checks.push(`sync_restore_continue_delete_ack_agent_handle_${tag}`);
    }

    // 3. LeaseStore P-256 registration, positive signed B1 lease/unlock, & 3-class counterexamples
    const plat = resolveDesktopPlatform();
    const fx = JSON.parse(
      fs.readFileSync(
        path.resolve(chronosRoot, 'core', 'tests', 'fixtures', 'slice_a6_b1_lease_vectors.json'),
        'utf8'
      )
    );
    const leaseDir = path.join(runDir, 'lease_store');
    const leaseCfg = {
      project_id: fx.project_id,
      environment: fx.environment,
      device_id: fx.device_id,
      signing_suite: 'ECDSA-P256-SHA256',
      signing_pubkey_b64url: fx.signing_pubkey_b64url,
      kem_suite: 'DHKEM-P256-HKDF-SHA256',
      kem_pubkey_b64url: fx.kem_pubkey_b64url,
      renewal_lead_seconds: 86400,
    };
    const leaseStore = new LeaseStore(leaseDir, leaseCfg);
    try {
      assert.throws(
        () => leaseStore.getGrantBindingJson(fx.model_id),
        (err) => err instanceof ChronosNativeError && err.code === -404
      );

      const regDoc = JSON.parse(
        leaseStore.buildRegistrationJson({
          sdkVersion: '0.1.0',
          platform: plat,
          appId: 'com.atomgradient.edgescaffold.desktop',
          challengeId: 'chl_desk0123456789abcdef',
          challengeNonceB64url: 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_desktop_consumer_reg_0001',
          nowUnixSec: 1795000120,
          deviceSigningPrivHex: fx.signing_priv_hex,
        })
      );
      assert.equal(regDoc.schema, 'chronos.cloud.device_registration.v1');
      assert.equal(regDoc.platform, plat);

      leaseStore.saveArtifactsWithKeyring(
        fx.device_grant_json,
        null,
        fx.platform_keyring_json,
        1795000130
      );
      const grantOnlyBind = JSON.parse(leaseStore.getGrantBindingJson(fx.model_id));
      assert.equal(grantOnlyBind.device_id, fx.device_id);
      assert.equal(grantOnlyBind.grant_id, fx.grant_id);
      assert.equal(grantOnlyBind.prior_lease_id, '');

      for (const bad of ['B125', '-21.5', '021.5', '21.']) {
        assert.throws(
          () =>
            leaseStore.buildRenewalJson({
              challengeId: bad,
              challengeNonceB64url: 'EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE',
              releaseId: fx.release_id,
              modelId: fx.model_id,
              modelSha256: fx.model_sha256,
              idempotencyKey: 'idem_desktop_consumer_ren_bad0',
              nowUnixSec: 1795000140,
              deviceSigningPrivHex: fx.signing_priv_hex,
            }),
          (err) => err instanceof ChronosNativeError && err.code === -3
        );
      }

      const initUnlockReq = JSON.parse(
        leaseStore.buildRenewalJson({
          challengeId: 'chl_deskren0123456789abc',
          challengeNonceB64url: 'EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_desktop_consumer_ren_0001',
          nowUnixSec: 1795000140,
          deviceSigningPrivHex: fx.signing_priv_hex,
        })
      );
      assert.equal(initUnlockReq.schema, 'chronos.cloud.model_unlock_request.v1');
      assert.equal(initUnlockReq.device_id, fx.device_id);
      assert.equal(initUnlockReq.grant_id, fx.grant_id);
      assert.equal(initUnlockReq.proof.signature_suite, 'ECDSA-P256-SHA256');

      leaseStore.saveArtifactsWithKeyring(
        null,
        fx.model_unlock_envelope_json,
        fx.platform_keyring_json,
        1795000150
      );
    } finally {
      leaseStore.close();
    }

    const lsRead = new LeaseStore(leaseDir, leaseCfg);
    try {
      const reopenedBind = JSON.parse(lsRead.getGrantBindingJson(fx.model_id));
      assert.equal(reopenedBind.prior_lease_id, fx.lease_id);
      const offlineChk = lsRead.checkOfflineJson(fx.release_id, fx.model_id, fx.model_sha256, 1795000200);
      assert.equal(JSON.parse(offlineChk.checkJson).lease_valid_offline, true);
      const renewDoc = JSON.parse(
        lsRead.buildRenewalJson({
          challengeId: 'chl_deskren20123456789ab',
          challengeNonceB64url: 'IIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIII',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_desktop_consumer_ren_0002',
          nowUnixSec: 1795000205,
          deviceSigningPrivHex: fx.signing_priv_hex,
        })
      );
      assert.equal(renewDoc.schema, 'chronos.cloud.model_unlock_request.v1');
      const rtUnlock = new Runtime({
        rawDimension: 1024,
        modelDimension: 256,
        projectionKey: 'scaffold-desktop-ul-p',
        sketchKey: 'scaffold-desktop-ul-s',
        ownerKey: k1.ownerKeyHex,
        versionContract: contractBytes,
      });
      try {
        assert.equal(rtUnlock.sovereignStatus().hasFaUnlockKernel, false);
        rtUnlock.applyModelUnlockEnvelopeP256({
          envelopeJson: offlineChk.cachedEnvelopeJson,
          platformKeyringJson: fx.platform_keyring_json,
          expectedProjectId: fx.project_id,
          expectedEnvironment: fx.environment,
          expectedDeviceId: fx.device_id,
          expectedGrantId: fx.grant_id,
          expectedReleaseId: fx.release_id,
          expectedModelId: fx.model_id,
          expectedModelSha256: fx.model_sha256,
          deviceP256KemPrivHex: fx.kem_priv_hex,
          nowUnixSec: 1795000200,
          archTag: '0_8b',
        });
        assert.equal(rtUnlock.sovereignStatus().hasFaUnlockKernel, true);
      } finally {
        rtUnlock.close();
      }
      lsRead.recordRevocation(fx.kid, null, null);
      assert.throws(
        () => lsRead.checkOfflineJson(fx.release_id, fx.model_id, fx.model_sha256, 1795000210),
        (err) => err instanceof ChronosNativeError && err.code === -403
      );
      assert.throws(
        () => lsRead.getGrantBindingJson(fx.model_id),
        (err) => err instanceof ChronosNativeError && err.code === -403
      );
      assert.throws(
        () =>
          lsRead.buildRenewalJson({
            challengeId: 'chl_deskren30123456789ab',
            challengeNonceB64url: 'MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM',
            releaseId: fx.release_id,
            modelId: fx.model_id,
            modelSha256: fx.model_sha256,
            idempotencyKey: 'idem_desktop_consumer_ren_0003',
            nowUnixSec: 1795000215,
            deviceSigningPrivHex: fx.signing_priv_hex,
          }),
        (err) => err instanceof ChronosNativeError && err.code === -403
      );
    } finally {
      lsRead.close();
    }

    for (const badNum of ['B125', '-21.5', '021.5', '21.']) {
      const badJson = `{"project_id":"prj_desk0123456789abcdef","environment":"live","signing_pubkey_b64url":"${p256Pub.signing_pubkey_b64url}","kem_pubkey_b64url":"${p256Pub.kem_pubkey_b64url}","renewal_lead_seconds":${badNum}}`;
      assert.throws(
        () => new LeaseStore(path.join(runDir, 'bad_lease'), badJson),
        (err) => err instanceof ChronosNativeError && err.code === -3
      );
      assert.throws(
        () => new SyncClient(path.join(runDir, 'bad_sync'), badJson),
        (err) => err instanceof ChronosNativeError && err.code === -3
      );
    }
    checks.push('lease_store_and_3class_counterexamples');

    // 4. C-04 KeyEnvelope v1 (`device_to_device` + `recovery_rebind`), offline RecoveryKey, anti-downgrade (-403), & 3-class counterexamples
    const devC = generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devCPub = JSON.parse(devC.publicIdentityJson);
    const recCode = generateRecoveryKeyCode();
    assert.ok(recCode.startsWith('CHRK-') && recCode.length >= 50);
    const commitmentStr = createRecoveryCommitmentJson({
      spaceId: 'spc_desk0123456789abcdef',
      keyGeneration: 1,
      kdfSuite: 'HKDF-SHA256-RECOVERY-256',
      kdfIterations: 1,
      recoveryCode: recCode,
      projectionKey: 'scaffold-desktop-proj-v1',
      sketchKey: 'scaffold-desktop-sketch-v1',
      ownerKey: k1.ownerKeyHex,
      createdByDeviceId: 'dev_deska0123456789abcde',
      creatorEd25519PrivHex: devA.signingPrivHex,
      createdAtUnixSec: 1795002200,
    });
    const commitmentDoc = JSON.parse(commitmentStr);
    assert.equal(commitmentDoc.schema, 'chronos.cloud.recovery_commitment.v1');

    const d2dEnvelopeStr = sealDeviceToDeviceKeyEnvelopeJson({
      envelopeId: 'env_deskd2d0123456789abcde',
      spaceId: 'spc_desk0123456789abcdef',
      lineageId: 'chronos-v9-lineage-v1',
      keyGeneration: 1,
      issuerDeviceId: 'dev_deska0123456789abcde',
      issuerEd25519PrivHex: devA.signingPrivHex,
      recipientDeviceId: 'dev_deskb0123456789abcde',
      recipientX25519PubkeyB64url: devBPub.kem_pubkey_b64url,
      projectionKey: 'scaffold-desktop-proj-v1',
      sketchKey: 'scaffold-desktop-sketch-v1',
      ownerKey: k1.ownerKeyHex,
      iatUnixSec: 1795002210,
      expUnixSec: 1795002810,
    });
    const d2dUnsealed = unsealKeyEnvelopeCredentialsJson({
      envelopeJson: d2dEnvelopeStr,
      expectedSpaceId: 'spc_desk0123456789abcdef',
      expectedLineageId: 'chronos-v9-lineage-v1',
      expectedRecipientDeviceId: 'dev_deskb0123456789abcde',
      trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
      recipientX25519PrivHex: devB.kemPrivHex,
      nowUnixSec: 1795002220,
    });
    assert.equal(JSON.parse(d2dUnsealed.credentialsJson).owner_key, k1.ownerKeyHex);

    const chalId = 'chl_deskrec0123456789abcde';
    const chalNonce = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
    const rebound = recoveryRebindAndSealKeyEnvelopeJson({
      commitmentJson: commitmentStr,
      recoveryCode: recCode,
      expectedSpaceId: 'spc_desk0123456789abcdef',
      trustedCreatorEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
      envelopeId: 'env_deskrec0123456789abcde',
      lineageId: 'chronos-v9-lineage-v1',
      newDeviceId: 'dev_deskc0123456789abcde',
      newDeviceEd25519PrivHex: devC.signingPrivHex,
      newDeviceX25519PubkeyB64url: devCPub.kem_pubkey_b64url,
      recoveryChallengeId: chalId,
      recoveryChallengeNonceB64url: chalNonce,
      iatUnixSec: 1795002230,
      expUnixSec: 1795002530,
    });
    assert.equal(JSON.parse(rebound.recoveredCredentialsJson).owner_key, k1.ownerKeyHex);

    // Anti-downgrade: `device_to_device` envelope rejected (-403) when recovery binding is expected
    assert.throws(
      () =>
        unsealKeyEnvelopeCredentialsJson({
          envelopeJson: d2dEnvelopeStr,
          expectedSpaceId: 'spc_desk0123456789abcdef',
          expectedLineageId: 'chronos-v9-lineage-v1',
          expectedRecipientDeviceId: 'dev_deskb0123456789abcde',
          trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
          recipientX25519PrivHex: devB.kemPrivHex,
          expectedRecoveryVerifierPubkeyB64url: commitmentDoc.recovery_verifier_pubkey_b64url,
          expectedRecoveryChallengeId: chalId,
          expectedRecoveryChallengeNonceB64url: chalNonce,
          nowUnixSec: 1795002240,
        }),
      (err) => err instanceof ChronosNativeError && err.code === -403
    );

    const recUnsealed = unsealKeyEnvelopeCredentialsJson({
      envelopeJson: rebound.envelopeJson,
      expectedSpaceId: 'spc_desk0123456789abcdef',
      expectedLineageId: 'chronos-v9-lineage-v1',
      expectedRecipientDeviceId: 'dev_deskc0123456789abcde',
      trustedIssuerEd25519PubkeyB64url: devCPub.signing_pubkey_b64url,
      recipientX25519PrivHex: devC.kemPrivHex,
      expectedRecoveryVerifierPubkeyB64url: commitmentDoc.recovery_verifier_pubkey_b64url,
      expectedRecoveryChallengeId: chalId,
      expectedRecoveryChallengeNonceB64url: chalNonce,
      nowUnixSec: 1795002240,
    });
    assert.equal(JSON.parse(recUnsealed.credentialsJson).owner_key, k1.ownerKeyHex);

    for (const badKg of ['"B125"', '-21.5', '021.5', '21.']) {
      const badKeyEnv = d2dEnvelopeStr.replace('"key_generation":1', `"key_generation":${badKg}`);
      assert.throws(
        () =>
          unsealKeyEnvelopeCredentialsJson({
            envelopeJson: badKeyEnv,
            expectedSpaceId: 'spc_desk0123456789abcdef',
            expectedLineageId: 'chronos-v9-lineage-v1',
            expectedRecipientDeviceId: 'dev_deskb0123456789abcde',
            trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
            recipientX25519PrivHex: devB.kemPrivHex,
            nowUnixSec: 1795002220,
          }),
        (err) => err instanceof ChronosNativeError && err.code === -3
      );
    }
    checks.push('c04_key_envelope_recovery_and_anti_downgrade');

    // 5. C-04 Personal-space online device enrollment registration (`buildSpaceDeviceRegistrationJson`) + wrong-key (-403) & 3-class (-3)
    const spaceRegDoc = JSON.parse(
      buildSpaceDeviceRegistrationJson({
        spaceId: 'spc_desk0123456789abcdef',
        signingSuite: 'Ed25519',
        signingPubkeyB64url: devBPub.signing_pubkey_b64url,
        kemSuite: 'DHKEM-X25519-HKDF-SHA256',
        kemPubkeyB64url: devBPub.kem_pubkey_b64url,
        challengeId: chalId,
        challengeNonceB64url: chalNonce,
        idempotencyKey: 'idem_desk_space_enroll_000100',
        deviceSigningPrivHex: devB.signingPrivHex,
      })
    );
    assert.equal(spaceRegDoc.schema, 'chronos.cloud.space_device_registration.v1');
    assert.throws(
      () =>
        buildSpaceDeviceRegistrationJson({
          spaceId: 'spc_desk0123456789abcdef',
          signingSuite: 'Ed25519',
          signingPubkeyB64url: devBPub.signing_pubkey_b64url,
          kemSuite: 'DHKEM-X25519-HKDF-SHA256',
          kemPubkeyB64url: devBPub.kem_pubkey_b64url,
          challengeId: chalId,
          challengeNonceB64url: chalNonce,
          idempotencyKey: 'idem_desk_space_enroll_000100',
          deviceSigningPrivHex: devA.signingPrivHex,
        }),
      (err) => err instanceof ChronosNativeError && err.code === -403
    );
    for (const badTok of ['B125', '-21.5', '021.5', '21.']) {
      assert.throws(
        () =>
          buildSpaceDeviceRegistrationJson({
            spaceId: badTok,
            signingSuite: 'Ed25519',
            signingPubkeyB64url: devBPub.signing_pubkey_b64url,
            kemSuite: 'DHKEM-X25519-HKDF-SHA256',
            kemPubkeyB64url: devBPub.kem_pubkey_b64url,
            challengeId: chalId,
            challengeNonceB64url: chalNonce,
            idempotencyKey: 'idem_desk_space_enroll_000100',
            deviceSigningPrivHex: devB.signingPrivHex,
          }),
        (err) => err instanceof ChronosNativeError && err.code === -3
      );
    }
    checks.push('c04_space_device_online_enrollment_registration');

    const report = {
      schema: 'edgestudio.desktop.consumer-smoke.v1',
      consumer: 'edge-scaffold/desktop',
      release_tier: 'ga',
      learn_only: learnOnly,
      passed: true,
      checks,
    };
    if (outputJson) {
      fs.mkdirSync(path.dirname(outputJson), { recursive: true });
      fs.writeFileSync(outputJson, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
    }
    process.stdout.write(`${JSON.stringify(report)}\n`);
  } finally {
    fs.rmSync(runDir, { recursive: true, force: true });
    if (autoWorkBase) {
      fs.rmSync(autoWorkBase, { recursive: true, force: true });
    }
  }
}

main().catch((err) => {
  process.stderr.write(`${err && err.stack ? err.stack : err}\n`);
  process.exit(1);
});
