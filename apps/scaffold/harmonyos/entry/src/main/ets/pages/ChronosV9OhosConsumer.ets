// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.
//
// HarmonyOS NEXT (`Preview` Tier) ArkTS Static-Subset Reference Consumer.
// Strictly static types and portable `Uint8Array` / `ArrayBuffer` byte views only.

import {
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
  LearningEventInput,
  LearnSession,
  LeaseRenewalOptions,
  ReadPlan,
  OsOwnerKeyResult,
  GeneratedDeviceIdentity,
  SyncStageLocalResult,
  RecoveryCreateCommitmentOptions,
  KeyEnvelopeSealDeviceToDeviceOptions,
  RecoveryRebindOptions,
  RecoveryRebindResult,
  KeyEnvelopeUnsealOptions,
  KeyEnvelopeUnsealResult,
  SpaceDeviceRegistrationOptions,
} from '@atomgradient/chronos-v9-ohos';

export class ChronosV9OhosPreviewCoordinator {
  private readonly projectionKey: string = 'scaffold-ohos-proj-v1';
  private readonly sketchKey: string = 'scaffold-ohos-sketch-v1';
  private readonly lineageId: string = 'chronos-v9-lineage-v1';

  obtainOwnerKey(keystorePath: string | null): OsOwnerKeyResult {
    return getOrCreateOsOwnerKeyHex(
      'com.atomgradient.edgescaffold.ohos',
      'ohos_preview_owner',
      keystorePath
    );
  }

  createSyncIdentity(): GeneratedDeviceIdentity {
    return generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
  }

  createLeaseIdentity(): GeneratedDeviceIdentity {
    return generateDeviceIdentityJson('Ed25519', 'DHKEM-X25519-HKDF-SHA256');
  }

  async learnStandaloneAndMintHandle(
    stateDir: string,
    ownerKeyHex: string,
    versionContract: Uint8Array,
    event: LearningEventInput,
    taskNonce: string
  ): Promise<string> {
    const rt: Runtime = new Runtime({
      rawDimension: 0,
      modelDimension: 0,
      projectionKey: this.projectionKey,
      sketchKey: this.sketchKey,
      ownerKey: ownerKeyHex,
      versionContract: versionContract,
    });
    try {
      if (event.featureRows !== undefined && event.featureRows !== 0) {
        throw new Error('Standalone learning requires a text observation');
      }
      const previous = await rt.openStateAsync(stateDir, false);
      const learn: LearnSession = new LearnSession({
        projectionKey: this.projectionKey,
        sketchKey: this.sketchKey,
        ownerKey: ownerKeyHex,
        stateDir: stateDir,
      });
      try {
        learn.ingestExperienceV2({
          source: event.source,
          observedAtUtc: event.timestamp,
          topic: event.topic,
          text: event.text,
        });
        learn.saveGeneration(stateDir, previous.generation + 1);
      } finally {
        learn.close();
      }
      const current = await rt.openStateAsync(stateDir, false);
      if (current.generation !== previous.generation + 1) {
        throw new Error('Unexpected generation after saving the observation');
      }
      return rt.mintPublicAgentHandle(this.lineageId, current.generation, taskNonce);
    } finally {
      await rt.closeAsync();
    }
  }

  stageGenerationForCloud(
    syncStoreDir: string,
    syncConfigJson: string,
    activeStateDir: string,
    ownerKeyHex: string,
    issuedAtUnixSec: number,
    deviceSigningPrivHex: string
  ): SyncStageLocalResult {
    const sync: SyncClient = new SyncClient(syncStoreDir, syncConfigJson);
    try {
      return sync.stageLocal({
        activeStateDir: activeStateDir,
        rawDimension: 0,
        modelDimension: 0,
        projectionKey: this.projectionKey,
        sketchKey: this.sketchKey,
        ownerKey: ownerKeyHex,
        issuedAtUnixSec: issuedAtUnixSec,
        deviceSigningPrivHex: deviceSigningPrivHex,
      });
    } finally {
      sync.close();
    }
  }

  buildHarmonyOsRegistration(
    leaseStoreDir: string,
    leaseConfigJson: string,
    challengeId: string,
    challengeNonceB64url: string,
    releaseId: string,
    modelId: string,
    modelSha256: string,
    idempotencyKey: string,
    nowUnixSec: number,
    deviceSigningPrivHex: string
  ): string {
    const store: LeaseStore = new LeaseStore(leaseStoreDir, leaseConfigJson);
    try {
      return store.buildRegistrationJson({
        sdkVersion: '0.1.0',
        platform: 'harmonyos_next',
        appId: 'com.atomgradient.edgescaffold.ohos',
        challengeId: challengeId,
        challengeNonceB64url: challengeNonceB64url,
        releaseId: releaseId,
        modelId: modelId,
        modelSha256: modelSha256,
        idempotencyKey: idempotencyKey,
        nowUnixSec: nowUnixSec,
        deviceSigningPrivHex: deviceSigningPrivHex,
      });
    } finally {
      store.close();
    }
  }

  async queryRestoredState(
    stateDir: string,
    ownerKeyHex: string,
    versionContract: Uint8Array,
    questionText: string
  ): Promise<ReadPlan> {
    const rt: Runtime = new Runtime({
      rawDimension: 0,
      modelDimension: 0,
      projectionKey: this.projectionKey,
      sketchKey: this.sketchKey,
      ownerKey: ownerKeyHex,
      versionContract: versionContract,
    });
    try {
      await rt.openStateAsync(stateDir, false);
      return await rt.planAsync({ text: questionText });
    } finally {
      await rt.closeAsync();
    }
  }

  mintRecoveryKeyCode(): string {
    return generateRecoveryKeyCode();
  }

  createOfflineRecoveryCommitment(options: RecoveryCreateCommitmentOptions): string {
    return createRecoveryCommitmentJson(options);
  }

  sealDeviceToDeviceEnvelope(options: KeyEnvelopeSealDeviceToDeviceOptions): string {
    return sealDeviceToDeviceKeyEnvelopeJson(options);
  }

  recoverAndRebindEnvelope(options: RecoveryRebindOptions): RecoveryRebindResult {
    return recoveryRebindAndSealKeyEnvelopeJson(options);
  }

  unsealEnvelopeCredentials(options: KeyEnvelopeUnsealOptions): KeyEnvelopeUnsealResult {
    return unsealKeyEnvelopeCredentialsJson(options);
  }

  stageVersionDelete(
    syncStoreDir: string,
    syncConfigJson: string,
    versionId: string
  ): string {
    const sync: SyncClient = new SyncClient(syncStoreDir, syncConfigJson);
    try {
      return sync.stageDeleteJson(versionId);
    } finally {
      sync.close();
    }
  }

  applyVersionDeleteAck(
    syncStoreDir: string,
    syncConfigJson: string,
    versionId: string,
    idempotencyKey: string,
    updatedUsedCiphertextBytes: number
  ): void {
    const sync: SyncClient = new SyncClient(syncStoreDir, syncConfigJson);
    try {
      sync.applyDeleteAck(versionId, idempotencyKey, updatedUsedCiphertextBytes);
    } finally {
      sync.close();
    }
  }

  getModelGrantBinding(
    leaseStoreDir: string,
    leaseConfigJson: string,
    modelId: string | null
  ): string {
    const store: LeaseStore = new LeaseStore(leaseStoreDir, leaseConfigJson);
    try {
      return store.getGrantBindingJson(modelId);
    } finally {
      store.close();
    }
  }

  buildHarmonyOsLeaseRenewal(
    leaseStoreDir: string,
    leaseConfigJson: string,
    options: LeaseRenewalOptions
  ): string {
    const store: LeaseStore = new LeaseStore(leaseStoreDir, leaseConfigJson);
    try {
      return store.buildRenewalJson(options);
    } finally {
      store.close();
    }
  }

  buildPersonalSpaceDeviceRegistration(options: SpaceDeviceRegistrationOptions): string {
    return buildSpaceDeviceRegistrationJson(options);
  }
}
