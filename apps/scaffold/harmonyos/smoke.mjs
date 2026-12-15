// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const HARMONY_DIR = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_CHRONOS_ROOT = path.resolve(HARMONY_DIR, '../../..');

function hasNewerSourceThanAddon(addonMtimeMs, watchedPaths) {
  for (const candidate of watchedPaths) {
    if (!fs.existsSync(candidate)) {
      continue;
    }
    const st = fs.statSync(candidate);
    if (st.isDirectory()) {
      const children = fs.readdirSync(candidate).map((name) => path.join(candidate, name));
      if (hasNewerSourceThanAddon(addonMtimeMs, children)) {
        return true;
      }
    } else if (st.mtimeMs > addonMtimeMs) {
      return true;
    }
  }
  return false;
}

function ensureDefaultOhosAddon(chronosRoot) {
  if (process.env.CHRONOS_V9_OHOS_ADDON && fs.existsSync(process.env.CHRONOS_V9_OHOS_ADDON)) {
    return path.resolve(process.env.CHRONOS_V9_OHOS_ADDON);
  }
  const buildDir = path.join(chronosRoot, '.local', 'build', 'apps', 'scaffold-harmonyos', 'release');
  const addon = path.join(buildDir, 'chronos_v9_ohos_napi.node');
  const cppSrc = path.join(chronosRoot, 'core', 'sdks', 'arkts', 'src', 'main', 'cpp');
  const watchedInputs = [
    path.join(cppSrc, 'chronos_v9_ohos_napi.cpp'),
    path.join(cppSrc, 'CMakeLists.txt'),
    path.join(chronosRoot, 'core', 'native', 'runtime', 'src', 'v9_native_runtime.cpp'),
    path.join(chronosRoot, 'core', 'native', 'runtime', 'include'),
    path.join(chronosRoot, 'core', 'native', 'chronos_v9_core', 'include'),
    path.join(chronosRoot, 'core', 'native', 'chronos_v9_core', 'src'),
    path.join(chronosRoot, 'core', 'client', 'include'),
    path.join(chronosRoot, 'core', 'client', 'src'),
    path.join(chronosRoot, 'contracts', 'version_contract.v1.json'),
  ];
  const cmakeCachePath = path.join(buildDir, 'CMakeCache.txt');
  const cacheText = fs.existsSync(cmakeCachePath) ? fs.readFileSync(cmakeCachePath, 'utf8') : '';
  const cppSrcReal = fs.existsSync(cppSrc) ? fs.realpathSync(cppSrc) : cppSrc;
  const cacheHomeMatches =
    cacheText.includes(`CMAKE_HOME_DIRECTORY:INTERNAL=${cppSrc}`) ||
    cacheText.includes(`CMAKE_HOME_DIRECTORY:INTERNAL=${cppSrcReal}`);
  if (fs.existsSync(addon) && cacheHomeMatches) {
    const addonMtimeMs = fs.statSync(addon).mtimeMs;
    if (!hasNewerSourceThanAddon(addonMtimeMs, watchedInputs)) {
      return addon;
    }
  }
  if (!cacheHomeMatches && fs.existsSync(cmakeCachePath)) {
    fs.rmSync(buildDir, { recursive: true, force: true });
  } else if (fs.existsSync(addon)) {
    fs.rmSync(addon, { force: true });
  }
  fs.mkdirSync(buildDir, { recursive: true });
  const nodeInc = path.join(path.dirname(path.dirname(fs.realpathSync(process.execPath))), 'include', 'node');
  execFileSync(
    'cmake',
    ['-S', cppSrc, '-B', buildDir, '-DCMAKE_BUILD_TYPE=Release', '-DV9_SANITIZE=OFF', `-DV9_NAPI_INCLUDE_DIR=${nodeInc}`],
    { stdio: 'inherit' }
  );
  execFileSync('cmake', ['--build', buildDir, '-j8'], { stdio: 'inherit' });
  if (!fs.existsSync(addon)) {
    throw new Error(`chronos_v9_ohos_napi.node missing after CMake build at ${addon}`);
  }
  return addon;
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

function auditArkTsStaticSubset(etsSource, sdkIndexSource) {
  const codeOnly = etsSource.replace(/\/\/[^\n]*/g, '').replace(/\/\*[\s\S]*?\*\//g, '');
  const forbidden = [
    /\bany\b/,
    /\bunknown\b/,
    /\bBuffer\b/,
    /\beval\s*\(/,
    /\bnew\s+Function\b/,
    /\bvar\s+/,
  ];
  for (const pat of forbidden) {
    assert.equal(pat.test(codeOnly), false, `Forbidden ArkTS token matched ${pat}`);
  }
  const importMatch = codeOnly.match(/import\s*\{([\s\S]*?)\}\s*from\s*['"]@atomgradient\/chronos-v9-ohos['"]/);
  assert.ok(importMatch, 'Expected package import from @atomgradient/chronos-v9-ohos');
  const importedSymbols = importMatch[1]
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
  assert.ok(importedSymbols.length > 0, 'Expected non-empty symbol imports');
  for (const sym of importedSymbols) {
    assert.equal(
      new RegExp(`\\b${sym}\\b`).test(sdkIndexSource),
      true,
      `Imported symbol ${sym} missing from core/sdks/arkts/Index.ets`
    );
  }
}

async function main() {
  const args = process.argv.slice(2);
  let addonPath = '';
  let contractPath = '';
  let etsPath = '';
  let sdkIndexPath = '';
  let callerWorkDir = '';
  let outputPath = '';

  let chronosRoot = DEFAULT_CHRONOS_ROOT;
  for (let i = 0; i < args.length; i += 1) {
    const a = args[i];
    if (a === '--addon') addonPath = args[++i];
    else if (a === '--chronos' || a === '--ni2') chronosRoot = path.resolve(args[++i]);
    else if (a === '--contract') contractPath = args[++i];
    else if (a === '--ets') etsPath = args[++i];
    else if (a === '--sdk-index') sdkIndexPath = args[++i];
    else if (a === '--work-dir') callerWorkDir = args[++i];
    else if (a === '--output') outputPath = args[++i];
  }

  if (!contractPath) {
    contractPath = path.join(chronosRoot, 'contracts', 'version_contract.v1.json');
  }
  if (!etsPath) {
    etsPath = path.join(HARMONY_DIR, 'entry/src/main/ets/pages/ChronosV9OhosConsumer.ets');
  }
  if (!sdkIndexPath) {
    sdkIndexPath = path.join(chronosRoot, 'core', 'sdks', 'arkts', 'Index.ets');
  }
  if (!process.env.CHRONOS_V9_TEST_B1_FIXTURE_PATH) {
    process.env.CHRONOS_V9_TEST_B1_FIXTURE_PATH = path.join(
      chronosRoot,
      'core/tests/fixtures/slice_a6_b1_lease_vectors.json'
    );
  }
  if (!addonPath) {
    addonPath = ensureDefaultOhosAddon(chronosRoot);
  }
  let autoWorkBase = '';
  if (!callerWorkDir) {
    autoWorkBase = fs.mkdtempSync(path.join(os.tmpdir(), 'chronos-ohos-smoke-'));
    callerWorkDir = autoWorkBase;
  }

  const runDir = prepareCallerBaseDir(callerWorkDir);
  try {
    auditArkTsStaticSubset(fs.readFileSync(etsPath, 'utf8'), fs.readFileSync(sdkIndexPath, 'utf8'));
    // The host smoke uses its own ephemeral wrapping key, never the host keychain.
    process.env.CHRONOS_V9_KEYSTORE_WRAP_KEY_HEX = randomBytes(32).toString('hex');
    const addon = require(path.resolve(addonPath));
    const rawContract = fs.readFileSync(contractPath);
    const contractUint8 = new Uint8Array(rawContract.buffer, rawContract.byteOffset, rawContract.byteLength);

    const ksFile = path.join(runDir, 'ks', 'ohos_owner.v9ks');
    const k1 = addon.getOrCreateOsOwnerKeyHex(
      'com.atomgradient.edgescaffold.ohos',
      'ohos_preview_owner',
      ksFile
    );
    assert.equal(k1.ownerKeyHex.length, 64);
    const k2 = addon.getOrCreateOsOwnerKeyHex(
      'com.atomgradient.edgescaffold.ohos',
      'ohos_preview_owner',
      ksFile
    );
    assert.equal(k1.ownerKeyHex, k2.ownerKeyHex);
    if (process.platform !== 'win32') {
      fs.chmodSync(ksFile, 0o644);
      assert.throws(
        () =>
          addon.getOrCreateOsOwnerKeyHex(
            'com.atomgradient.edgescaffold.ohos',
            'ohos_preview_owner',
            ksFile
          ),
        (err) => err && err.v9Code === -403
      );
      fs.chmodSync(ksFile, 0o600);
    }
    assert.throws(
      () => addon.getOrCreateOsOwnerKeyHex('../bad', 'ohos_preview_owner', ksFile),
      (err) => err && err.v9Code === -1
    );

    const devA = addon.generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devAPub = JSON.parse(devA.publicIdentityJson);
    const devB = addon.generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devBPub = JSON.parse(devB.publicIdentityJson);
    const p256 = JSON.parse(fs.readFileSync(process.env.CHRONOS_V9_TEST_B1_FIXTURE_PATH, 'utf8'));
    // P-256 and 512-dimensional raw inputs are outside the active native contracts.
    assert.throws(
      () => addon.learnCreate({ dRaw: 512, dModel: 128, ownerKey: k1.ownerKeyHex }),
      (err) => err && err.v9Code === -22
    );
    assert.throws(
      () => addon.generateDeviceIdentityJson('ECDSA-P256-SHA256', 'DHKEM-P256-HKDF-SHA256'),
      (err) => err && err.v9Code === -403
    );

    for (const [dRaw, dModel] of [
      [0, 0],
      [1024, 128],
    ]) {
      const tag = `${dRaw}x${dModel}`;
      const stateA = path.join(runDir, `state_a_${tag}`);
      const stateB = path.join(runDir, `state_b_${tag}`);
      const syncADir = path.join(runDir, `sync_a_${tag}`);
      const syncBDir = path.join(runDir, `sync_b_${tag}`);
      fs.mkdirSync(stateA, { recursive: true, mode: 0o700 });
      fs.mkdirSync(stateB, { recursive: true, mode: 0o700 });

      const learnA = addon.learnCreate({
        dRaw,
        dModel,
        projectionKey: 'scaffold-ohos-proj-v1',
        sketchKey: 'scaffold-ohos-sketch-v1',
        ownerKey: k1.ownerKeyHex,
        stateDir: stateA,
      });
      try {
        const txA = addon.learnIngestExperienceV2(learnA, {
          source: 'owner',
          observedAtUtc: '2026-11-19T06:00:00Z',
          topic: 'flight_gate',
          text: 'Flight NH108 boarding gate is C38.',
        });
        assert.ok(txA.originEventId);
        assert.equal(txA.coldRecordCount, 1);
        const saveA = addon.learnSaveGeneration(learnA, stateA, 1);
        assert.equal(saveA.generationId, 1);
        const zeroPlan = addon.learnRouteReadoutV2(learnA, '2 + 2 = ?', {});
        assert.equal(zeroPlan.routedSlotCount, 0);
      } finally {
        addon.learnClose(learnA);
      }

      let staged;
      let sum;
      let hotU8;
      let coldU8;
      const scA = addon.syncOpenJson(
        syncADir,
        JSON.stringify({
          space_id: 'spc_ohos0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          device_id: 'dev_ohosa0123456789abcde',
          device_signing_pubkey_sha256: devAPub.signing_pubkey_sha256,
          signature_suite: 'Ed25519',
          initial_key_generation: 1,
          space_quota_bytes: 536870912,
        })
      );
      try {
        staged = addon.syncStageLocal(scA, {
          activeStateDir: stateA,
          rawDimension: dRaw,
          modelDimension: dModel,
          projectionKey: 'scaffold-ohos-proj-v1',
          sketchKey: 'scaffold-ohos-sketch-v1',
          ownerKey: k1.ownerKeyHex,
          issuedAtUnixSec: 1795002000,
          deviceSigningPrivHex: devA.signingPrivHex,
        });
        sum = JSON.parse(staged.stagedSummaryJson);
        const hotRaw = fs.readFileSync(sum.staged_hot_path);
        const coldRaw = fs.readFileSync(sum.staged_cold_path);
        hotU8 = new Uint8Array(hotRaw.buffer, hotRaw.byteOffset, hotRaw.byteLength);
        coldU8 = new Uint8Array(coldRaw.buffer, coldRaw.byteOffset, coldRaw.byteLength);

        const receipt = JSON.stringify({
          schema: 'chronos.cloud.commit_receipt.v1',
          contract_version: 1,
          space_id: 'spc_ohos0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          version_id: sum.version_id,
          receipt_id: 'rcp_ohos0123456789abcdef',
          transaction_id: 'txn_ohos0123456789abcdef',
          idempotency_key: sum.idempotency_key,
          intent_sha256: sum.intent_sha256,
          disposition: 'advanced_head',
          head_version_id: sum.version_id,
          used_ciphertext_bytes: sum.hot_bytes + sum.cold_bytes,
          committed_at: 1795002005,
        });
        const commitOut = JSON.parse(
          addon.syncApplyReceiptJson(scA, {
            commitReceiptJson: receipt,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-ohos-proj-v1',
            sketchKey: 'scaffold-ohos-sketch-v1',
            ownerKey: k1.ownerKeyHex,
          })
        );
        assert.equal(commitOut.advanced_head, true);
      } finally {
        addon.syncClose(scA);
      }

      const scB = addon.syncOpenJson(
        syncBDir,
        JSON.stringify({
          space_id: 'spc_ohos0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          device_id: 'dev_ohosb0123456789abcde',
          device_signing_pubkey_sha256: devBPub.signing_pubkey_sha256,
          signature_suite: 'Ed25519',
          initial_key_generation: 1,
          space_quota_bytes: 536870912,
        })
      );
      try {
        const restoreOut = JSON.parse(
          addon.syncRestore(scB, {
            generationManifestJson: staged.signedManifestJson,
            hotCiphertext: hotU8,
            coldCiphertext: coldU8,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-ohos-proj-v1',
            sketchKey: 'scaffold-ohos-sketch-v1',
            ownerKey: k1.ownerKeyHex,
            targetStateDir: stateB,
            trustedIssuerPubkeySha256: devAPub.signing_pubkey_sha256,
            trustedIssuerPubkeyB64url: devAPub.signing_pubkey_b64url,
          })
        );
        assert.equal(restoreOut.restored_version_id, sum.version_id);
      } finally {
        addon.syncClose(scB);
      }

      const learnB = addon.learnCreate({
        dRaw,
        dModel,
        projectionKey: 'scaffold-ohos-proj-v1',
        sketchKey: 'scaffold-ohos-sketch-v1',
        ownerKey: k1.ownerKeyHex,
        stateDir: stateB,
      });
      let genB;
      try {
        assert.equal(addon.learnInfo(learnB).currentGenerationId, 1);
        const p1 = addon.learnRouteReadoutV2(learnB, 'What is Flight NH108 boarding gate?', {});
        assert.ok(p1.routedSlotCount >= 1 && p1.capsule.includes('C38'));
        const txB = addon.learnIngestExperienceV2(learnB, {
          source: 'owner',
          observedAtUtc: '2026-11-19T06:10:00Z',
          topic: 'hotel_room',
          text: 'Hotel check-in suite is 1904.',
        });
        assert.ok(txB.originEventId);
        assert.equal(txB.coldRecordCount, 2);
        const saveB = addon.learnSaveGeneration(learnB, stateB, 2);
        genB = saveB.generationId;
        assert.equal(genB, 2);
        const p2 = addon.learnRouteReadoutV2(learnB, 'What is Hotel check-in suite?', {});
        assert.ok(p2.routedSlotCount >= 1 && p2.capsule.includes('1904'));
      } finally {
        addon.learnClose(learnB);
      }

      const hB = addon.createRuntime({
        rawDimension: dRaw,
        modelDimension: dModel,
        projectionKey: 'scaffold-ohos-proj-v1',
        sketchKey: 'scaffold-ohos-sketch-v1',
        ownerKey: k1.ownerKeyHex,
        versionContract: contractUint8,
      });
      try {
        const reopened = await addon.openStateAsync(hB, stateB, false);
        assert.equal(reopened.generation, genB);
        for (const [text, value] of [
          ['What is Flight NH108 boarding gate?', 'C38'],
          ['What is Hotel check-in suite?', '1904'],
        ]) {
          const plan = await addon.planAsync(hB, { text });
          assert.ok(plan.routedSlots >= 1 && plan.capsule.includes(value));
        }
        const handleStr = addon.runtimeMintPublicAgentHandle(
          hB,
          'chronos-v9-lineage-v1',
          genB,
          'ohos_agent_task_01'
        );
        const handleDoc = JSON.parse(handleStr);
        assert.equal(handleDoc.schema, 'chronos.v9.agent_public_handle.v1');
        assert.equal(handleDoc.generation_id, genB);
        assert.equal(handleDoc.cold_record_count, 2);
        assert.ok(!handleStr.includes(k1.ownerKeyHex) && !handleStr.includes('C38'));

        for (const badTok of ['"B125"', '-21.5', '021.5', '21.']) {
          const badEnv = `{"schema":"chronos.cloud.model_unlock_envelope.v1","contract_version":${badTok}}`;
          assert.throws(
            () =>
              addon.runtimeApplyModelUnlockP256(hB, {
                envelopeJson: badEnv,
                platformKeyringJson: '[]',
                expectedProjectId: 'prj_ohos0123456789abcdef',
                expectedEnvironment: 'live',
                expectedDeviceId: 'dev_ohosp2560123456789ab',
                expectedGrantId: 'grt_ohos0123456789abcdef',
                expectedReleaseId: 'rls_ohos0123456789abcdef',
                expectedModelId: 'AtomGradient/Qwen3.5-0.8B-Chronos-4bit',
                expectedModelSha256:
                  '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
                deviceP256KemPrivHex: p256.kem_priv_hex,
                nowUnixSec: 1795002100,
                archTag: '0_8b',
              }),
            (err) => err && typeof err.v9Code === 'number' && err.v9Code < 0
          );
        }
      } finally {
        await addon.closeRuntimeAsync(hB);
      }

      // C-03 historical version delete staging + cross-instance outbox replay + quota watermark ack
      const syncACfg = JSON.stringify({
        space_id: 'spc_ohos0123456789abcdef',
        lineage_id: 'chronos-v9-lineage-v1',
        device_id: 'dev_ohosa0123456789abcde',
        device_signing_pubkey_sha256: devAPub.signing_pubkey_sha256,
        signature_suite: 'Ed25519',
        initial_key_generation: 1,
        space_quota_bytes: 536870912,
      });
      let sumV2;
      let delStaged;
      const scA2 = addon.syncOpenJson(syncADir, syncACfg);
      try {
        const staged2 = addon.syncStageLocal(scA2, {
          activeStateDir: stateB,
          rawDimension: dRaw,
          modelDimension: dModel,
          projectionKey: 'scaffold-ohos-proj-v1',
          sketchKey: 'scaffold-ohos-sketch-v1',
          ownerKey: k1.ownerKeyHex,
          issuedAtUnixSec: 1795002020,
          deviceSigningPrivHex: devA.signingPrivHex,
        });
        sumV2 = JSON.parse(staged2.stagedSummaryJson);
        const receipt2 = JSON.stringify({
          schema: 'chronos.cloud.commit_receipt.v1',
          contract_version: 1,
          space_id: 'spc_ohos0123456789abcdef',
          lineage_id: 'chronos-v9-lineage-v1',
          version_id: sumV2.version_id,
          receipt_id: 'rcp_ohos20123456789abcde',
          transaction_id: 'txn_ohos20123456789abcde',
          idempotency_key: sumV2.idempotency_key,
          intent_sha256: sumV2.intent_sha256,
          disposition: 'advanced_head',
          head_version_id: sumV2.version_id,
          used_ciphertext_bytes: sum.hot_bytes + sum.cold_bytes + sumV2.hot_bytes + sumV2.cold_bytes,
          committed_at: 1795002025,
        });
        const commitOut2 = JSON.parse(
          addon.syncApplyReceiptJson(scA2, {
            commitReceiptJson: receipt2,
            rawDimension: dRaw,
            modelDimension: dModel,
            projectionKey: 'scaffold-ohos-proj-v1',
            sketchKey: 'scaffold-ohos-sketch-v1',
            ownerKey: k1.ownerKeyHex,
          })
        );
        assert.equal(commitOut2.advanced_head, true);

        delStaged = JSON.parse(addon.syncStageDeleteJson(scA2, sum.version_id));
        assert.equal(delStaged.version_id, sum.version_id);
        assert.equal(delStaged.replayed_from_outbox, false);
        assert.equal(delStaged.idempotency_key.startsWith('idem_del_'), true);
      } finally {
        addon.syncClose(scA2);
      }

      const v2QuotaBytes = sumV2.hot_bytes + sumV2.cold_bytes;
      const scA3 = addon.syncOpenJson(syncADir, syncACfg);
      try {
        const delReplay = JSON.parse(addon.syncStageDeleteJson(scA3, sum.version_id));
        assert.equal(delReplay.replayed_from_outbox, true);
        assert.equal(delReplay.idempotency_key, delStaged.idempotency_key);
        assert.equal(delReplay.intent_sha256, delStaged.intent_sha256);

        for (const bad of ['B125', '-21.5', '021.5', '21.']) {
          assert.throws(
            () => addon.syncStageDeleteJson(scA3, bad),
            (err) => err && err.v9Code === -3
          );
          assert.throws(
            () => addon.syncApplyDeleteAck(scA3, sum.version_id, bad, v2QuotaBytes),
            (err) => err && err.v9Code === -409
          );
          assert.throws(
            () => addon.syncApplyDeleteAck(scA3, sum.version_id, delStaged.idempotency_key, bad),
            (err) => err && err.v9Code === -22
          );
        }
        assert.throws(
          () => addon.syncApplyDeleteAck(scA3, sum.version_id, delStaged.idempotency_key, 9007199254740992n),
          (err) => err && err.v9Code === -22
        );

        addon.syncApplyDeleteAck(scA3, sum.version_id, delStaged.idempotency_key, v2QuotaBytes);
        addon.syncApplyDeleteAck(scA3, sum.version_id, delStaged.idempotency_key, 999999999);
      } finally {
        addon.syncClose(scA3);
      }

      const scA4 = addon.syncOpenJson(syncADir, syncACfg);
      try {
        const stDoc = JSON.parse(addon.syncStatusJson(scA4));
        assert.equal(stDoc.head_version_id, sumV2.version_id);
        assert.equal(stDoc.used_ciphertext_bytes, v2QuotaBytes);
      } finally {
        addon.syncClose(scA4);
      }
    }

    const fxPath = path.join(DEFAULT_CHRONOS_ROOT, 'core/tests/fixtures/slice_a6_ed25519_lease_vectors.json');
    const fx = JSON.parse(fs.readFileSync(fxPath, 'utf8'));
    const testSigningKey = createHash('sha256').update(fx.device_seed_label).digest('hex');
    const leaseDir = path.join(runDir, 'lease_store');
    const leaseCfg = JSON.stringify({
      project_id: fx.project_id,
      environment: fx.environment,
      device_id: fx.device_id,
      signing_suite: fx.signing_suite,
      signing_pubkey_b64url: fx.signing_pubkey_b64url,
      kem_suite: fx.kem_suite,
      kem_pubkey_b64url: fx.kem_pubkey_b64url,
      renewal_lead_seconds: 86400,
    });
    const ls = addon.leaseOpenJson(leaseDir, leaseCfg);
    try {
      assert.throws(
        () => addon.leaseGetGrantBindingJson(ls, fx.model_id),
        (err) => err && err.v9Code === -404
      );
      const reg = JSON.parse(
        addon.leaseBuildRegistrationJson(ls, {
          sdkVersion: '0.1.0',
          platform: 'harmonyos_next',
          appId: 'com.atomgradient.edgescaffold.ohos',
          challengeId: 'chl_ohos0123456789abcdef',
          challengeNonceB64url: 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_ohos_consumer_reg_000100',
          nowUnixSec: 1795000120,
          deviceSigningPrivHex: testSigningKey,
        })
      );
      assert.equal(reg.platform, 'harmonyos_next');
      assert.equal(reg.signing_key.suite, 'Ed25519');
      assert.equal(reg.wrapping_key.suite, 'DHKEM-X25519-HKDF-SHA256');
      assert.throws(
        () => addon.leaseSaveArtifactsWithKeyring(ls, fx.device_grant_json, null, fx.revoked_keyring_json, 1795000130),
        (err) => err && err.v9Code === -403
      );

      addon.leaseSaveArtifactsWithKeyring(
        ls,
        fx.device_grant_json,
        null,
        fx.platform_keyring_json,
        1795000130
      );
      const bindInit = JSON.parse(addon.leaseGetGrantBindingJson(ls, fx.model_id));
      assert.equal(bindInit.device_id, fx.device_id);
      assert.equal(bindInit.grant_id, fx.grant_id);
      assert.equal(bindInit.prior_lease_id, '');

      for (const bad of ['B125', '-21.5', '021.5', '21.']) {
        assert.throws(
          () =>
            addon.leaseBuildRenewalJson(ls, {
              challengeId: bad,
              challengeNonceB64url: 'EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE',
              releaseId: fx.release_id,
              modelId: fx.model_id,
              modelSha256: fx.model_sha256,
              idempotencyKey: 'idem_ohos_consumer_ren_bad001',
              nowUnixSec: 1795000140,
              deviceSigningPrivHex: testSigningKey,
            }),
          (err) => err && err.v9Code === -3
        );
      }

      const initRen = JSON.parse(
        addon.leaseBuildRenewalJson(ls, {
          challengeId: 'chl_ohosren0123456789abc',
          challengeNonceB64url: 'EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_ohos_consumer_ren_000100',
          nowUnixSec: 1795000140,
          deviceSigningPrivHex: testSigningKey,
        })
      );
      assert.equal(initRen.schema, 'chronos.cloud.model_unlock_request.v1');
      assert.equal(initRen.grant_id, fx.grant_id);

      // Exercise version parsing with a valid keyring on the supported lease path.
      for (const [token, code] of [['"B125"', -426], ['-21.5', -3], ['021.5', -3], ['21.', -3]]) {
        const malformed = fx.model_unlock_envelope_json.replace('"contract_version":1', `"contract_version":${token}`);
        assert.throws(
          () => addon.leaseSaveArtifactsWithKeyring(ls, null, malformed, fx.platform_keyring_json, 1795000150),
          (err) => err && err.v9Code === code
        );
      }

      addon.leaseSaveArtifactsWithKeyring(
        ls,
        null,
        fx.model_unlock_envelope_json,
        fx.platform_keyring_json,
        1795000150
      );
    } finally {
      addon.leaseClose(ls);
    }

    const lsRead = addon.leaseOpenJson(leaseDir, leaseCfg);
    try {
      const bindReopen = JSON.parse(addon.leaseGetGrantBindingJson(lsRead, fx.model_id));
      assert.equal(bindReopen.prior_lease_id, fx.lease_id);
      const chk = addon.leaseCheckOfflineJson(lsRead, fx.release_id, fx.model_id, fx.model_sha256, 1795000200);
      assert.equal(JSON.parse(chk.checkJson).lease_valid_offline, true);
      assert.deepEqual(JSON.parse(chk.cachedEnvelopeJson), JSON.parse(fx.model_unlock_envelope_json));
      const ren2 = JSON.parse(
        addon.leaseBuildRenewalJson(lsRead, {
          challengeId: 'chl_ohosren20123456789ab',
          challengeNonceB64url: 'IIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIII',
          releaseId: fx.release_id,
          modelId: fx.model_id,
          modelSha256: fx.model_sha256,
          idempotencyKey: 'idem_ohos_consumer_ren_000200',
          nowUnixSec: 1795000205,
          deviceSigningPrivHex: testSigningKey,
        })
      );
      assert.equal(ren2.schema, 'chronos.cloud.model_unlock_request.v1');
      const hUl = addon.createRuntime({
        rawDimension: 1024,
        modelDimension: 256,
        projectionKey: 'scaffold-ohos-ul-p',
        sketchKey: 'scaffold-ohos-ul-s',
        ownerKey: k1.ownerKeyHex,
        versionContract: contractUint8,
      });
      try {
        assert.equal(addon.sovereignStatus(hUl).hasFaUnlockKernel, false);
        // The retired B1 entry point must reject even the original P-256 vector.
        assert.throws(
          () => addon.runtimeApplyModelUnlockP256(hUl, {
            envelopeJson: p256.model_unlock_envelope_json,
            platformKeyringJson: p256.platform_keyring_json,
            expectedProjectId: p256.project_id,
            expectedEnvironment: p256.environment,
            expectedDeviceId: p256.device_id,
            expectedGrantId: p256.grant_id,
            expectedReleaseId: p256.release_id,
            expectedModelId: p256.model_id,
            expectedModelSha256: p256.model_sha256,
            deviceP256KemPrivHex: p256.kem_priv_hex,
            nowUnixSec: 1795000200,
            archTag: '0_8b',
          }),
          (err) => err && err.v9Code === -95
        );
        assert.equal(addon.sovereignStatus(hUl).hasFaUnlockKernel, false);
      } finally {
        await addon.closeRuntimeAsync(hUl);
      }
      addon.leaseRecordRevocation(lsRead, fx.kid, null, null);
      assert.throws(
        () => addon.leaseCheckOfflineJson(lsRead, fx.release_id, fx.model_id, fx.model_sha256, 1795000210),
        (err) => err && err.v9Code === -403
      );
      assert.throws(
        () => addon.leaseGetGrantBindingJson(lsRead, fx.model_id),
        (err) => err && err.v9Code === -403
      );
      assert.throws(
        () =>
          addon.leaseBuildRenewalJson(lsRead, {
            challengeId: 'chl_ohosren30123456789ab',
            challengeNonceB64url: 'MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM',
            releaseId: fx.release_id,
            modelId: fx.model_id,
            modelSha256: fx.model_sha256,
            idempotencyKey: 'idem_ohos_consumer_ren_000300',
            nowUnixSec: 1795000215,
            deviceSigningPrivHex: testSigningKey,
          }),
        (err) => err && err.v9Code === -403
      );
    } finally {
      addon.leaseClose(lsRead);
    }

    for (const badNum of ['B125', '-21.5', '021.5', '21.']) {
      const badCfg = `{"project_id":"prj_ohos0123456789abcdef","environment":"live","signing_pubkey_b64url":"${p256.signing_pubkey_b64url}","kem_pubkey_b64url":"${p256.kem_pubkey_b64url}","renewal_lead_seconds":${badNum}}`;
      assert.throws(
        () => addon.leaseOpenJson(path.join(runDir, 'bad_ls'), badCfg),
        (err) => err && err.v9Code === -3
      );
      assert.throws(
        () => addon.syncOpenJson(path.join(runDir, 'bad_sc'), badCfg),
        (err) => err && err.v9Code === -3
      );
    }

    // C-04 KeyEnvelope v1 (`device_to_device` + `recovery_rebind`), offline RecoveryKey, anti-downgrade (-403), & 3-class counterexamples
    const devC = addon.generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
    const devCPub = JSON.parse(devC.publicIdentityJson);
    const recCode = addon.recoveryGenerateCode();
    assert.ok(recCode.startsWith('CHRK-') && recCode.length >= 50);
    const comStr = addon.recoveryCreateCommitmentJson({
      spaceId: 'spc_ohos0123456789abcdef',
      keyGeneration: 1,
      kdfSuite: 'HKDF-SHA256-RECOVERY-256',
      kdfIterations: 1,
      recoveryCode: recCode,
      projectionKey: 'scaffold-ohos-proj-v1',
      sketchKey: 'scaffold-ohos-sketch-v1',
      ownerKey: k1.ownerKeyHex,
      createdByDeviceId: 'dev_ohosa0123456789abcde',
      creatorEd25519PrivHex: devA.signingPrivHex,
      createdAtUnixSec: 1795002200,
    });
    const comDoc = JSON.parse(comStr);
    const d2dEnv = addon.keyEnvelopeSealDeviceToDeviceJson({
      envelopeId: 'env_ohosd2d0123456789abcde',
      spaceId: 'spc_ohos0123456789abcdef',
      lineageId: 'chronos-v9-lineage-v1',
      keyGeneration: 1,
      issuerDeviceId: 'dev_ohosa0123456789abcde',
      issuerEd25519PrivHex: devA.signingPrivHex,
      recipientDeviceId: 'dev_ohosb0123456789abcde',
      recipientX25519PubkeyB64url: devBPub.kem_pubkey_b64url,
      projectionKey: 'scaffold-ohos-proj-v1',
      sketchKey: 'scaffold-ohos-sketch-v1',
      ownerKey: k1.ownerKeyHex,
      iatUnixSec: 1795002210,
      expUnixSec: 1795002810,
    });
    const d2dUnsealed = addon.keyEnvelopeUnsealCredentialsJson({
      envelopeJson: d2dEnv,
      expectedSpaceId: 'spc_ohos0123456789abcdef',
      expectedLineageId: 'chronos-v9-lineage-v1',
      expectedRecipientDeviceId: 'dev_ohosb0123456789abcde',
      trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
      recipientX25519PrivHex: devB.kemPrivHex,
      nowUnixSec: 1795002220,
    });
    assert.equal(JSON.parse(d2dUnsealed.credentialsJson).owner_key, k1.ownerKeyHex);

    const chalId = 'chl_ohosrec0123456789abcde';
    const chalNonce = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
    const rebound = addon.recoveryRebindAndSealEnvelopeJson({
      commitmentJson: comStr,
      recoveryCode: recCode,
      expectedSpaceId: 'spc_ohos0123456789abcdef',
      trustedCreatorEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
      envelopeId: 'env_ohosrec0123456789abcde',
      lineageId: 'chronos-v9-lineage-v1',
      newDeviceId: 'dev_ohosc0123456789abcde',
      newDeviceEd25519PrivHex: devC.signingPrivHex,
      newDeviceX25519PubkeyB64url: devCPub.kem_pubkey_b64url,
      recoveryChallengeId: chalId,
      recoveryChallengeNonceB64url: chalNonce,
      iatUnixSec: 1795002230,
      expUnixSec: 1795002530,
    });
    assert.equal(JSON.parse(rebound.recoveredCredentialsJson).owner_key, k1.ownerKeyHex);

    assert.throws(
      () =>
        addon.keyEnvelopeUnsealCredentialsJson({
          envelopeJson: d2dEnv,
          expectedSpaceId: 'spc_ohos0123456789abcdef',
          expectedLineageId: 'chronos-v9-lineage-v1',
          expectedRecipientDeviceId: 'dev_ohosb0123456789abcde',
          trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
          recipientX25519PrivHex: devB.kemPrivHex,
          expectedRecoveryVerifierPubkeyB64url: comDoc.recovery_verifier_pubkey_b64url,
          expectedRecoveryChallengeId: chalId,
          expectedRecoveryChallengeNonceB64url: chalNonce,
          nowUnixSec: 1795002240,
        }),
      (err) => err && err.v9Code === -403
    );

    const recUnsealed = addon.keyEnvelopeUnsealCredentialsJson({
      envelopeJson: rebound.envelopeJson,
      expectedSpaceId: 'spc_ohos0123456789abcdef',
      expectedLineageId: 'chronos-v9-lineage-v1',
      expectedRecipientDeviceId: 'dev_ohosc0123456789abcde',
      trustedIssuerEd25519PubkeyB64url: devCPub.signing_pubkey_b64url,
      recipientX25519PrivHex: devC.kemPrivHex,
      expectedRecoveryVerifierPubkeyB64url: comDoc.recovery_verifier_pubkey_b64url,
      expectedRecoveryChallengeId: chalId,
      expectedRecoveryChallengeNonceB64url: chalNonce,
      nowUnixSec: 1795002240,
    });
    assert.equal(JSON.parse(recUnsealed.credentialsJson).owner_key, k1.ownerKeyHex);

    for (const badKg of ['"B125"', '-21.5', '021.5', '21.']) {
      const badEnv = d2dEnv.replace('"key_generation":1', `"key_generation":${badKg}`);
      assert.throws(
        () =>
          addon.keyEnvelopeUnsealCredentialsJson({
            envelopeJson: badEnv,
            expectedSpaceId: 'spc_ohos0123456789abcdef',
            expectedLineageId: 'chronos-v9-lineage-v1',
            expectedRecipientDeviceId: 'dev_ohosb0123456789abcde',
            trustedIssuerEd25519PubkeyB64url: devAPub.signing_pubkey_b64url,
            recipientX25519PrivHex: devB.kemPrivHex,
            nowUnixSec: 1795002220,
          }),
        (err) => err && err.v9Code === -3
      );
    }

    const spcReg = JSON.parse(
      addon.spaceBuildDeviceRegistrationJson({
        spaceId: 'spc_ohos0123456789abcdef',
        signingSuite: 'Ed25519',
        signingPubkeyB64url: devBPub.signing_pubkey_b64url,
        kemSuite: 'DHKEM-X25519-HKDF-SHA256',
        kemPubkeyB64url: devBPub.kem_pubkey_b64url,
        challengeId: chalId,
        challengeNonceB64url: chalNonce,
        idempotencyKey: 'idem_ohos_space_enroll_000100',
        deviceSigningPrivHex: devB.signingPrivHex,
      })
    );
    assert.equal(spcReg.schema, 'chronos.cloud.space_device_registration.v1');
    assert.throws(
      () =>
        addon.spaceBuildDeviceRegistrationJson({
          spaceId: 'spc_ohos0123456789abcdef',
          signingSuite: 'Ed25519',
          signingPubkeyB64url: devBPub.signing_pubkey_b64url,
          kemSuite: 'DHKEM-X25519-HKDF-SHA256',
          kemPubkeyB64url: devBPub.kem_pubkey_b64url,
          challengeId: chalId,
          challengeNonceB64url: chalNonce,
          idempotencyKey: 'idem_ohos_space_enroll_000100',
          deviceSigningPrivHex: devA.signingPrivHex,
        }),
      (err) => err && err.v9Code === -403
    );
    for (const badTok of ['B125', '-21.5', '021.5', '21.']) {
      assert.throws(
        () =>
          addon.spaceBuildDeviceRegistrationJson({
            spaceId: badTok,
            signingSuite: 'Ed25519',
            signingPubkeyB64url: devBPub.signing_pubkey_b64url,
            kemSuite: 'DHKEM-X25519-HKDF-SHA256',
            kemPubkeyB64url: devBPub.kem_pubkey_b64url,
            challengeId: chalId,
            challengeNonceB64url: chalNonce,
            idempotencyKey: 'idem_ohos_space_enroll_000100',
            deviceSigningPrivHex: devB.signingPrivHex,
          }),
        (err) => err && err.v9Code === -3
      );
    }

    const report = {
      schema: 'edgestudio.harmonyos.consumer-smoke.v1',
      consumer: 'edge-scaffold/harmonyos',
      release_tier: 'preview',
      c03_delete_and_c04_lease_renewal_verified: true,
      c04_space_device_enrollment_verified: true,
      p256_model_unlock_supported: false,
      physical_huks_tee_acceptance: 'OPEN',
      passed: true,
    };
    if (outputPath) {
      fs.mkdirSync(path.dirname(outputPath), { recursive: true });
      fs.writeFileSync(outputPath, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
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
