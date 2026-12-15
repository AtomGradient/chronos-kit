// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

import {
  ChronosClosedError,
  ChronosNativeError,
  NativeAddonError,
} from './ChronosV9Types';
import type {
  ChronosV9NativeAddon,
  GeneratedDeviceIdentity,
  InferAttachV9rkResult,
  InferConfig,
  InferGenerateRequest,
  InferHardwareFamilyInfo,
  InferOutput,
  InferSamplingConfig,
  InferSessionInfo,
  LearnColdPagingStatsV2,
  LearnConfig,
  LearnExperienceV2Input,
  LearnExportBundleOptions,
  LearnFederatedReadoutV2,
  LearnImportBundleOptions,
  LearnIngestReceipt,
  LearnMergeReceiptV2,
  LearnObservationInput,
  LearnPersistenceReceipt,
  LearnPurgeReceiptV2,
  LearnPurgeRequestV2,
  LearnReadoutV2Output,
  LearnReembedOptionsV2,
  LearnReembedReceiptV2,
  LearnReplayReceipt,
  LearnRouteOptionsV2,
  LearnSessionInfo,
  LearnTierProfile,
  KeyEnvelopeSealDeviceToDeviceOptions,
  KeyEnvelopeUnsealOptions,
  KeyEnvelopeUnsealResult,
  LearningEventInput,
  LearningReceipt,
  LeaseOfflineCheckResult,
  LeaseRegistrationOptions,
  LeaseRenewalOptions,
  ModelUnlockP256Options,
  NativeInferHandle,
  NativeLearnHandle,
  NativeLeaseHandle,
  NativeRuntimeHandle,
  NativeSyncHandle,
  OsOwnerKeyResult,
  ReadPlan,
  ReadQueryInput,
  RecoveryCreateCommitmentOptions,
  RecoveryRebindOptions,
  RecoveryRebindResult,
  RekeyOptions,
  RekeyReceipt,
  RuntimeConfig,
  SovereignPolicy,
  SovereignRuntimeStatus,
  SpaceDeviceRegistrationOptions,
  StateDirInspection,
  StateLifecycleStatus,
  StreamAnswerRequest,
  StreamAnswerResult,
  SyncApplyReceiptOptions,
  SyncRestoreOptions,
  SyncStageLocalOptions,
  SyncStageLocalResult,
  TokenChunkCallback,
  ToolCatalogDigests,
  ToolReconcileReport,
  ToolSpecInput,
  ToolSyncInput,
} from './ChronosV9Types';

let boundNativeAddon: ChronosV9NativeAddon | null = null;

export function bindChronosV9NativeModule(addon: ChronosV9NativeAddon): void {
  if (!addon) {
    throw new ChronosNativeError('bind native module', -22);
  }
  boundNativeAddon = addon;
}

function getNative(): ChronosV9NativeAddon {
  if (boundNativeAddon === null) {
    throw new ChronosNativeError('native module not bound', -2);
  }
  return boundNativeAddon;
}

function rethrowMappedError(err: Error | Object | null | undefined): never {
  if (err instanceof Error) {
    const ne: NativeAddonError = err as NativeAddonError;
    if (ne.v9Closed === true) {
      throw new ChronosClosedError();
    }
    if (typeof ne.v9Code === 'number' && typeof ne.v9Operation === 'string') {
      const detail: string = typeof ne.v9Detail === 'string' ? ne.v9Detail : '';
      throw new ChronosNativeError(ne.v9Operation, ne.v9Code, detail);
    }
  }
  throw err;
}

function wrapSync<T>(fn: () => T): T {
  try {
    return fn();
  } catch (err) {
    return rethrowMappedError(err as Error);
  }
}

async function wrapAsync<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (err) {
    return rethrowMappedError(err as Error);
  }
}

export class Runtime {
  private handle: NativeRuntimeHandle | null;

  constructor(config: RuntimeConfig | null, internalHandle?: NativeRuntimeHandle | null) {
    if (internalHandle !== undefined) {
      this.handle = internalHandle;
      return;
    }
    if (config === null || typeof config !== 'object') {
      throw new ChronosNativeError('UTF-8 argument', -22);
    }
    const addon: ChronosV9NativeAddon = getNative();
    this.handle = wrapSync(() => addon.createRuntime(config));
  }

  static closedHandle(): Runtime {
    return new Runtime(null, null);
  }

  private ensureHandle(): NativeRuntimeHandle {
    if (this.handle === null) {
      throw new ChronosClosedError();
    }
    return this.handle;
  }

  clone(): Runtime {
    if (this.handle === null) {
      return Runtime.closedHandle();
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeRuntimeHandle = this.handle;
    return new Runtime(null, wrapSync(() => addon.cloneRuntime(h)));
  }

  close(): void {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeRuntimeHandle = this.handle;
    wrapSync(() => addon.closeRuntime(h));
  }

  async closeAsync(): Promise<void> {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeRuntimeHandle = this.handle;
    await wrapAsync(() => addon.closeRuntimeAsync(h));
  }

  requestCancel(): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.requestCancel(h));
  }

  get closed(): boolean {
    if (this.handle === null) {
      return true;
    }
    const addon: ChronosV9NativeAddon = getNative();
    return addon.isClosed(this.handle) === true;
  }

  status(): StateLifecycleStatus {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.status(h));
  }

  openState(directory: string, allowRollback: boolean = false): StateLifecycleStatus {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.openState(h, directory, allowRollback));
  }

  async openStateAsync(
    directory: string,
    allowRollback: boolean = false
  ): Promise<StateLifecycleStatus> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.openStateAsync(h, directory, allowRollback));
  }

  learn(directory: string, event: LearningEventInput): LearningReceipt {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learn(h, directory, event));
  }

  async learnAsync(directory: string, event: LearningEventInput): Promise<LearningReceipt> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.learnAsync(h, directory, event));
  }

  reinterpret(directory: string, clue: LearningEventInput): LearningReceipt {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.reinterpret(h, directory, clue));
  }

  async reinterpretAsync(directory: string, clue: LearningEventInput): Promise<LearningReceipt> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.reinterpretAsync(h, directory, clue));
  }

  reconcileTools(sync: ToolSyncInput): ToolReconcileReport {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.reconcileTools(h, sync));
  }

  async reconcileToolsAsync(sync: ToolSyncInput): Promise<ToolReconcileReport> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.reconcileToolsAsync(h, sync));
  }

  plan(query: ReadQueryInput): ReadPlan {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.plan(h, query));
  }

  async planAsync(query: ReadQueryInput): Promise<ReadPlan> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.planAsync(h, query));
  }

  rotateOwnerCredentials(
    currentOwnerKey: string,
    newLineageId: string,
    newOwnerKey: string
  ): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() =>
      addon.rotateOwnerCredentials(h, currentOwnerKey, newLineageId, newOwnerKey)
    );
  }

  bindModelPath(
    safetensorsPath: string,
    maxSeqTokens: number = 0,
    maxRehydrateMemoEntries: number = 0
  ): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() =>
      addon.bindModelPath(h, safetensorsPath, maxSeqTokens, maxRehydrateMemoEntries)
    );
  }

  async bindModelPathAsync(
    safetensorsPath: string,
    maxSeqTokens: number = 0,
    maxRehydrateMemoEntries: number = 0
  ): Promise<void> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    await wrapAsync(() =>
      addon.bindModelPathAsync(h, safetensorsPath, maxSeqTokens, maxRehydrateMemoEntries)
    );
  }

  closeModelSession(): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.closeModelSession(h));
  }

  configureSovereignPolicy(policy: SovereignPolicy): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.configureSovereignPolicy(h, policy));
  }

  sovereignStatus(): SovereignRuntimeStatus {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.sovereignStatus(h));
  }

  loadColockSafetensors(safetensorsPath: string, archTag: string): void {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.loadColockSafetensors(h, safetensorsPath, archTag));
  }

  executeReadPlanStreaming(
    plan: ReadPlan,
    request: StreamAnswerRequest,
    onChunk?: TokenChunkCallback
  ): StreamAnswerResult {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.executeReadPlanStreaming(h, plan, request, onChunk));
  }

  async executeReadPlanAsync(
    plan: ReadPlan,
    request: StreamAnswerRequest,
    onChunk?: TokenChunkCallback
  ): Promise<StreamAnswerResult> {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapAsync(() => addon.executeReadPlanAsync(h, plan, request, onChunk));
  }

  applyModelUnlockEnvelopeP256(options: ModelUnlockP256Options): string {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.runtimeApplyModelUnlockP256(h, options));
  }

  mintPublicAgentHandle(lineageId: string, generationId: number, taskNonce: string): string {
    const h: NativeRuntimeHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() =>
      addon.runtimeMintPublicAgentHandle(h, lineageId, generationId, taskNonce)
    );
  }
}

export class SyncClient {
  private handle: NativeSyncHandle | null;

  constructor(syncStoreDir: string, configJson: string) {
    const addon: ChronosV9NativeAddon = getNative();
    this.handle = wrapSync(() => addon.syncOpenJson(syncStoreDir, configJson));
  }

  private ensureHandle(): NativeSyncHandle {
    if (this.handle === null) {
      throw new ChronosClosedError();
    }
    return this.handle;
  }

  close(): void {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeSyncHandle = this.handle;
    this.handle = null;
    wrapSync(() => addon.syncClose(h));
  }

  statusJson(): string {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.syncStatusJson(h));
  }

  stageLocal(options: SyncStageLocalOptions): SyncStageLocalResult {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.syncStageLocal(h, options));
  }

  applyReceiptJson(options: SyncApplyReceiptOptions): string {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.syncApplyReceiptJson(h, options));
  }

  restoreRemote(options: SyncRestoreOptions): string {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.syncRestore(h, options));
  }

  stageDeleteJson(versionId: string): string {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.syncStageDeleteJson(h, versionId));
  }

  applyDeleteAck(
    versionId: string,
    idempotencyKey: string,
    updatedUsedCiphertextBytes: number | bigint
  ): void {
    const h: NativeSyncHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() =>
      addon.syncApplyDeleteAck(h, versionId, idempotencyKey, updatedUsedCiphertextBytes)
    );
  }
}

export class LeaseStore {
  private handle: NativeLeaseHandle | null;

  constructor(leaseStoreDir: string, configJson: string) {
    const addon: ChronosV9NativeAddon = getNative();
    this.handle = wrapSync(() => addon.leaseOpenJson(leaseStoreDir, configJson));
  }

  private ensureHandle(): NativeLeaseHandle {
    if (this.handle === null) {
      throw new ChronosClosedError();
    }
    return this.handle;
  }

  close(): void {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeLeaseHandle = this.handle;
    this.handle = null;
    wrapSync(() => addon.leaseClose(h));
  }

  buildRegistrationJson(options: LeaseRegistrationOptions): string {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.leaseBuildRegistrationJson(h, options));
  }

  getGrantBindingJson(modelId: string | null = null): string {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.leaseGetGrantBindingJson(h, modelId));
  }

  buildRenewalJson(options: LeaseRenewalOptions): string {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.leaseBuildRenewalJson(h, options));
  }

  saveArtifactsWithKeyring(
    deviceGrantJson: string | null,
    modelUnlockEnvelopeJson: string | null,
    platformKeyringJson: string,
    nowUnixSec: number | bigint
  ): void {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() =>
      addon.leaseSaveArtifactsWithKeyring(
        h,
        deviceGrantJson,
        modelUnlockEnvelopeJson,
        platformKeyringJson,
        nowUnixSec
      )
    );
  }

  checkOfflineJson(
    expectedReleaseId: string | null,
    modelId: string,
    expectedModelSha256: string,
    nowUnixSec: number | bigint
  ): LeaseOfflineCheckResult {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() =>
      addon.leaseCheckOfflineJson(h, expectedReleaseId, modelId, expectedModelSha256, nowUnixSec)
    );
  }

  recordRevocation(
    revokedKid: string | null,
    revokedGrantId: string | null,
    revokedLeaseId: string | null
  ): void {
    const h: NativeLeaseHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.leaseRecordRevocation(h, revokedKid, revokedGrantId, revokedLeaseId));
  }
}

export function getOrCreateOsOwnerKeyHex(
  serviceDomain: string,
  accountAlias: string,
  fallbackKeystoreFile: string | null = null
): OsOwnerKeyResult {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() =>
    addon.getOrCreateOsOwnerKeyHex(serviceDomain, accountAlias, fallbackKeystoreFile)
  );
}

export function generateDeviceIdentityJson(
  signingSuite: string,
  kemSuite: string
): GeneratedDeviceIdentity {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.generateDeviceIdentityJson(signingSuite, kemSuite));
}

export function inspectStateDir(directory: string): StateDirInspection {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.inspectStateDir(directory));
}

export function computeToolCatalogDigests(tools: ToolSpecInput[]): ToolCatalogDigests {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.computeToolCatalogDigests(tools));
}

export function rekeyStateDir(options: RekeyOptions): RekeyReceipt {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.rekeyStateDir(options));
}

export function defaultSovereignPolicy(): SovereignPolicy {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.defaultSovereignPolicy());
}

export function validateUtf8Text(text: string, allowEmpty: boolean = false): string {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.validateUtf8Text(text, allowEmpty));
}

export function generateRecoveryKeyCode(): string {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.recoveryGenerateCode());
}

export function createRecoveryCommitmentJson(options: RecoveryCreateCommitmentOptions): string {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.recoveryCreateCommitmentJson(options));
}

export function sealDeviceToDeviceKeyEnvelopeJson(
  options: KeyEnvelopeSealDeviceToDeviceOptions
): string {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.keyEnvelopeSealDeviceToDeviceJson(options));
}

export function recoveryRebindAndSealKeyEnvelopeJson(
  options: RecoveryRebindOptions
): RecoveryRebindResult {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.recoveryRebindAndSealEnvelopeJson(options));
}

export function unsealKeyEnvelopeCredentialsJson(
  options: KeyEnvelopeUnsealOptions
): KeyEnvelopeUnsealResult {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.keyEnvelopeUnsealCredentialsJson(options));
}

export function buildSpaceDeviceRegistrationJson(
  options: SpaceDeviceRegistrationOptions
): string {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.spaceBuildDeviceRegistrationJson(options));
}

export class InferSession {
  private handle: NativeInferHandle | null;

  constructor(config: InferConfig) {
    if (config === null || typeof config !== 'object') {
      throw new ChronosNativeError('create infer session', -22);
    }
    const addon: ChronosV9NativeAddon = getNative();
    this.handle = wrapSync(() => addon.inferCreate(config));
  }

  private ensureHandle(): NativeInferHandle {
    if (this.handle === null) {
      throw new ChronosClosedError();
    }
    return this.handle;
  }

  get closed(): boolean {
    return this.handle === null;
  }

  close(): void {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeInferHandle = this.handle;
    this.handle = null;
    wrapSync(() => addon.inferClose(h));
  }

  info(): InferSessionInfo {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.inferInfo(h));
  }

  attachV9rk(v9rkPath: string): InferAttachV9rkResult {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.inferAttachV9rk(h, v9rkPath));
  }

  configureSampling(sampling: InferSamplingConfig): void {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.inferConfigureSampling(h, sampling));
  }

  cancel(): void {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.inferCancel(h));
  }

  reset(clearMemo: boolean = false): void {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.inferReset(h, clearMemo));
  }

  generate(request: InferGenerateRequest, onChunk?: TokenChunkCallback): InferOutput {
    const h: NativeInferHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.inferGenerate(h, request, onChunk));
  }
}

export function inferAbiVersion(): number {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.inferAbiVersion());
}

export function inferDefaultColockMode(): number {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.inferDefaultColockMode());
}

export function inferHardwareFamily(): InferHardwareFamilyInfo {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.inferHardwareFamily());
}

export class LearnSession {
  private handle: NativeLearnHandle | null;

  constructor(config?: LearnConfig) {
    const cfg: LearnConfig = config ?? {};
    const addon: ChronosV9NativeAddon = getNative();
    this.handle = wrapSync(() => addon.learnCreate(cfg));
  }

  static lastError(): string {
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnLastError());
  }

  static devicePublicKey(keystoreDir: string | null = null): string {
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnDevicePublicKey(keystoreDir));
  }

  static importBundle(
    bundlePath: string,
    targetStateDir: string,
    options?: LearnImportBundleOptions
  ): LearnPersistenceReceipt {
    const addon: ChronosV9NativeAddon = getNative();
    const pass: string | null = options?.passphrase ?? null;
    const ksDir: string | null = options?.keystoreDir ?? null;
    return wrapSync(() =>
      addon.learnImportPortableBundle(bundlePath, targetStateDir, pass, ksDir)
    );
  }

  private ensureHandle(): NativeLearnHandle {
    if (this.handle === null) {
      throw new ChronosClosedError();
    }
    return this.handle;
  }

  get closed(): boolean {
    return this.handle === null;
  }

  close(): void {
    if (this.handle === null) {
      return;
    }
    const addon: ChronosV9NativeAddon = getNative();
    const h: NativeLearnHandle = this.handle;
    this.handle = null;
    wrapSync(() => addon.learnClose(h));
  }

  info(): LearnSessionInfo {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnInfo(h));
  }

  loadV9rkBridge(v9rkPath: string): void {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.learnLoadV9rkBridge(h, v9rkPath));
  }

  saveV9rkBridge(v9rkPath: string): void {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.learnSaveV9rkBridge(h, v9rkPath));
  }

  ingest(event: LearnObservationInput): LearnIngestReceipt {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnIngest(h, event));
  }

  introspect(includeCold: boolean = true, limit: number = 32, offset: number = 0): string {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnIntrospect(h, includeCold, limit, offset));
  }

  replay(nowUtcIso: string, clue: string | null = null, phaseLevel: number = 1): LearnReplayReceipt {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnReplay(h, nowUtcIso, clue, phaseLevel));
  }

  saveGeneration(stateDir: string, generationId: number): LearnPersistenceReceipt {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnSaveGeneration(h, stateDir, generationId));
  }

  loadGeneration(stateDir: string, allowRollback: boolean = true): LearnPersistenceReceipt {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnLoadGeneration(h, stateDir, allowRollback));
  }

  setCapsuleFormat(capsuleFormat: number = 3): void {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.learnSetCapsuleFormat(h, capsuleFormat));
  }

  configureColdPaging(
    enablePagedV2: boolean = true,
    maxLruPages: number = 32,
    resetCounters: boolean = false
  ): void {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    wrapSync(() => addon.learnConfigureColdPaging(h, enablePagedV2, maxLruPages, resetCounters));
  }

  getColdPagingStats(): LearnColdPagingStatsV2 {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnGetColdPagingStats(h));
  }

  ingestExperienceV2(experience: LearnExperienceV2Input): LearnIngestReceipt {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnIngestExperienceV2(h, experience));
  }

  routeReadoutV2(query: string, options?: LearnRouteOptionsV2): LearnReadoutV2Output {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnRouteReadoutV2(h, query, options));
  }

  routeFederated(
    selfSession: LearnSession | null,
    query: string,
    options?: LearnRouteOptionsV2
  ): LearnFederatedReadoutV2 {
    const h: NativeLearnHandle = this.ensureHandle();
    const selfH: NativeLearnHandle | null = selfSession !== null ? selfSession.ensureHandle() : null;
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnRouteFederated(h, selfH, query, options));
  }

  purgeRecords(request: LearnPurgeRequestV2): LearnPurgeReceiptV2 {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnPurgeRecords(h, request));
  }

  replayReembed(options?: LearnReembedOptionsV2): LearnReembedReceiptV2 {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() => addon.learnReplayReembed(h, options));
  }

  mergeRetainedBranch(
    headStateDir: string,
    branchStateDir: string,
    targetMergedStateDir: string
  ): LearnMergeReceiptV2 {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    return wrapSync(() =>
      addon.learnMergeRetainedBranch(h, headStateDir, branchStateDir, targetMergedStateDir)
    );
  }

  exportBundle(bundleOutPath: string, options?: LearnExportBundleOptions): void {
    const h: NativeLearnHandle = this.ensureHandle();
    const addon: ChronosV9NativeAddon = getNative();
    const stateDir: string | null = options?.stateDir ?? null;
    const pass: string | null = options?.passphrase ?? null;
    const peer: string | null = options?.peerPubkey ?? options?.recipientDevicePubkey ?? null;
    wrapSync(() =>
      addon.learnExportPortableBundle(h, stateDir, bundleOutPath, pass, peer)
    );
  }
}

export function learnAbiVersion(): number {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.learnAbiVersion());
}

export function learnLastError(): string {
  return LearnSession.lastError();
}

export function devicePublicKey(keystoreDir: string | null = null): string {
  return LearnSession.devicePublicKey(keystoreDir);
}

export function resolveLearnTierProfile(tierKind: number = 0): LearnTierProfile {
  const addon: ChronosV9NativeAddon = getNative();
  return wrapSync(() => addon.learnResolveTierProfile(tierKind));
}
