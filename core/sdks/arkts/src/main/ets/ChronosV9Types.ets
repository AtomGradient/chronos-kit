// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

export interface NativeRuntimeHandle {
  readonly __brand: string;
}

export class NativeAddonError extends Error {
  v9Closed?: boolean;
  v9Code?: number;
  v9Operation?: string;
  v9Detail?: string;
}

export class ChronosClosedError extends Error {
  readonly closed: boolean = true;

  constructor() {
    super('V9 runtime is closed');
    this.name = 'ChronosClosedError';
  }
}

export class ChronosNativeError extends Error {
  readonly operation: string;
  readonly code: number;

  constructor(operation: string, code: number, detail: string = '') {
    super(
      detail.length > 0
        ? `V9 ${operation} failed (${code}): ${detail}`
        : `V9 ${operation} failed (${code})`
    );
    this.name = 'ChronosNativeError';
    this.operation = operation;
    this.code = code;
  }
}

export interface RuntimeConfig {
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
  versionContract: string | Uint8Array | ArrayBuffer;
  rawDimension?: number;
  modelDimension?: number;
  maxSeqTokens?: number;
  maxRehydrateMemoEntries?: number;
}

export interface StateLifecycleStatus {
  health: number;
  migrationStatus: number;
  stateFormatVersion: number;
  manifestSchemaVersion: number;
  generation: number;
  rolledBack: boolean;
  hasCommittedToolReceipt: boolean;
  committedToolCount: number;
  activeToolCount: number;
  legacyToolSlotCount: number;
  unmigratedGhostToolCount: number;
  hotSlots: number;
  coldRecords: number;
  step: number;
  stateVersion: bigint;
  cognitionEpoch: bigint;
  emInvalidationEpoch: bigint;
  hotDigest: string;
  coldDigest: string;
  committedHotHash: string;
  committedColdHash: string;
  committedToolCatalogHash: string;
  committedToolMaterialHash: string;
}

export interface StateDirInspection {
  hasAnyGeneration: boolean;
  requiresRollback: boolean;
  manifestSchemaVersion: number;
  stateFormatVersion: number;
  generation: number;
  hasToolReceipt: boolean;
  committedToolCount: number;
  hotBytes: bigint;
  coldBytes: bigint;
  hotHash: string;
  coldHash: string;
  toolCatalogHash: string;
  toolMaterialHash: string;
}

export interface LearningEventInput {
  source: string;
  timestamp: string;
  topic: string;
  text: string;
  featureRows?: number;
}

export interface LearningReceipt {
  committed: boolean;
  generation: number;
  relation: number;
  reinterpreted: number;
  independentSupport: number;
  totalReplays: number;
  stateVersion: bigint;
  hotHash: string;
  coldHash: string;
}

export interface ToolSpecInput {
  topic: string;
  text: string;
}

export interface ToolCatalogDigests {
  catalogSha256: string;
  materialSha256: string;
}

export interface ToolSyncInput {
  stateDir?: string;
  timestampIso?: string;
  tools: ToolSpecInput[];
  pruneMissing?: boolean;
  allowMaterialMigration?: boolean;
  featureRows?: number;
}

export interface ToolReconcileReport {
  fastPathNoop: boolean;
  migratedLegacyTools: number;
  committedToDisk: boolean;
  generation: number;
  addedCount: number;
  updatedCount: number;
  unchangedCount: number;
  removedCount: number;
  activeToolCount: number;
  legacyToolSlotCount: number;
  committedHotHash: string;
  committedColdHash: string;
  committedToolCatalogHash: string;
  committedToolMaterialHash: string;
}

export interface ReadQueryInput {
  text: string;
  routeMode?: number;
  validAt?: string;
  knownAt?: string;
  maxCapsuleBytes?: number;
}

export interface ReadPlan {
  stateVersion: bigint | number;
  generation: number;
  routeMode: number;
  routedSlots: number;
  validAt: string;
  knownAt: string;
  capsule: string;
  capsuleHash: string;
  hotDigest: string;
  coldDigest: string;
}

export interface RekeyOptions {
  srcStateDir: string;
  dstStateDir: string;
  projectionKey: string;
  sketchKey: string;
  srcOwnerKey: string;
  dstOwnerKey: string;
  versionContract: string | Uint8Array | ArrayBuffer;
  rawDimension?: number;
  modelDimension?: number;
}

export interface RekeyReceipt {
  migratedGeneration: number;
  dstHotHash: string;
  dstColdHash: string;
}

export interface SovereignPolicy {
  emProtectionMode?: number;
  requireSealedEmCache?: boolean;
  colockEnforcementMode?: number;
  enableOnlinePiiAbliteration?: boolean;
  onlinePiiAbliterationScale?: number;
  lineageId?: string;
  ropePhaseDomain?: string;
  expectedModelFingerprintSha256?: string;
}

export interface SovereignRuntimeStatus {
  emProtectionMode: number;
  requireSealedEmCache: boolean;
  colockEnforcementMode: number;
  hasColockBridge: boolean;
  hasFaUnlockKernel: boolean;
  hasRopePhaseLock: boolean;
  hasPiiOrthoDirs: boolean;
  modelIsColocked: boolean;
  backendSupportsFaUnlock: boolean;
  faUnlockTriggerCount: bigint;
  piiAbliterationTriggerCount: bigint;
  emSealedSaveCount: bigint;
  emUnsealedRestoreCount: bigint;
  emAuthRejectedCount: bigint;
  emModelMismatchCount: bigint;
  lineageId: string;
  ownerKeyCommitmentSha256: string;
  boundModelFingerprintSha256: string;
  colockPhaseTag: string;
}

export interface StreamAnswerRequest {
  question: string;
  maxNewTokens: number;
  maxAnswerBytes?: number;
  allowMemoReuse?: boolean;
}

export interface TokenStreamChunk {
  stepIndex: number;
  tokenId: number;
  text: string;
}

export interface StreamAnswerResult {
  answer: string;
  generatedTokens: number;
  finishReason: string;
  prefillMs: number;
  decodeMs: number;
  memoHit: boolean;
}

export type TokenChunkCallback = (chunk: TokenStreamChunk) => boolean | void;

export type NativeSyncHandle = Object;
export type NativeLeaseHandle = Object;
export type NativeInferHandle = Object;

export interface InferHardwareFamilyInfo {
  id: number;
  name: string;
}

export interface InferConfig {
  modelPath: string;
  v9rkPath?: string | null;
  maxSeqTokens?: number;
  maxRehydrateMemoEntries?: number;
  backendPreference?: number;
  colockEnforcementMode?: number;
}

export interface InferSamplingConfig {
  temperature?: number;
  topP?: number;
  topK?: number;
  repeatPenalty?: number;
  disableThinking?: boolean;
  seed?: number | bigint | null;
}

export interface InferSessionInfo {
  hardwareFamily: number;
  activeBackend: number;
  colockEnforcementMode: number;
  modelFamily: number;
  hiddenSize: number;
  numLayers: number;
  vocabSize: number;
  maxSeqTokens: number;
  hasV9rkBridge: boolean;
  gpuBackendActive: boolean;
  v9rkBytes: bigint;
  peakRssBytes: bigint;
  backendName: string;
  deviceName: string;
  modelFingerprintSha256: string;
}

export interface InferAttachV9rkResult {
  dEm: number;
  dModel: number;
}

export interface InferGenerateRequest {
  prompt: string;
  maxNewTokens?: number;
  maxOutputBytes?: number;
}

export interface InferOutput {
  text: string;
  promptTokens: number;
  generatedTokens: number;
  memoHit: boolean;
  activeBackend: number;
  prefillMs: number;
  decodeMs: number;
  totalMs: number;
  decodeTokensPerSec: number;
  peakRssBytes: bigint;
  finishReason: string;
  backendName: string;
  deviceName: string;
}

export interface OsOwnerKeyResult {
  ownerKeyHex: string;
  provider: string;
}

export interface GeneratedDeviceIdentity {
  publicIdentityJson: string;
  signingPrivHex: string;
  kemPrivHex: string;
}

export interface SyncStageLocalOptions {
  activeStateDir: string;
  rawDimension?: number;
  modelDimension?: number;
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
  issuedAtUnixSec: number | bigint;
  deviceSigningPrivHex: string;
}

export interface SyncStageLocalResult {
  stagedSummaryJson: string;
  signedManifestJson: string;
}

export interface SyncApplyReceiptOptions {
  commitReceiptJson: string;
  rawDimension?: number;
  modelDimension?: number;
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
}

export interface SyncRestoreOptions {
  generationManifestJson: string;
  hotCiphertext: Uint8Array | ArrayBuffer;
  coldCiphertext: Uint8Array | ArrayBuffer;
  rawDimension?: number;
  modelDimension?: number;
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
  targetStateDir: string;
  trustedIssuerPubkeySha256: string;
  trustedIssuerPubkeyB64url: string;
}

export interface LeaseRegistrationOptions {
  sdkVersion: string;
  platform: string;
  appId?: string | null;
  challengeId: string;
  challengeNonceB64url: string;
  releaseId: string;
  modelId: string;
  modelSha256: string;
  idempotencyKey: string;
  enrollmentTicketJson?: string | null;
  nowUnixSec: number | bigint;
  deviceSigningPrivHex: string;
}

export interface LeaseRenewalOptions {
  challengeId: string;
  challengeNonceB64url: string;
  releaseId: string;
  modelId: string;
  modelSha256: string;
  idempotencyKey: string;
  nowUnixSec: number | bigint;
  deviceSigningPrivHex: string;
}

export interface LeaseOfflineCheckResult {
  checkJson: string;
  cachedEnvelopeJson: string;
}

export interface ModelUnlockP256Options {
  envelopeJson: string;
  platformKeyringJson: string;
  expectedProjectId: string;
  expectedEnvironment: string;
  expectedDeviceId: string;
  expectedGrantId: string;
  expectedReleaseId: string;
  expectedModelId: string;
  expectedModelSha256: string;
  deviceP256KemPrivHex: string;
  nowUnixSec: number | bigint;
  archTag?: string | null;
}

export interface RecoveryCreateCommitmentOptions {
  spaceId: string;
  keyGeneration: number | bigint;
  kdfSuite: string;
  kdfIterations: number | bigint;
  recoveryCode: string;
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
  createdByDeviceId: string;
  creatorEd25519PrivHex: string;
  createdAtUnixSec: number | bigint;
}

export interface KeyEnvelopeSealDeviceToDeviceOptions {
  envelopeId: string;
  spaceId: string;
  lineageId: string;
  keyGeneration: number | bigint;
  issuerDeviceId: string;
  issuerEd25519PrivHex: string;
  recipientDeviceId: string;
  recipientX25519PubkeyB64url: string;
  projectionKey: string;
  sketchKey: string;
  ownerKey: string;
  iatUnixSec: number | bigint;
  expUnixSec: number | bigint;
}

export interface RecoveryRebindOptions {
  commitmentJson: string;
  recoveryCode: string;
  expectedSpaceId: string;
  trustedCreatorEd25519PubkeyB64url?: string | null;
  envelopeId: string;
  lineageId: string;
  newDeviceId: string;
  newDeviceEd25519PrivHex: string;
  newDeviceX25519PubkeyB64url: string;
  recoveryChallengeId: string;
  recoveryChallengeNonceB64url: string;
  iatUnixSec: number | bigint;
  expUnixSec: number | bigint;
}

export interface RecoveryRebindResult {
  envelopeJson: string;
  recoveredCredentialsJson: string;
}

export interface KeyEnvelopeUnsealOptions {
  envelopeJson: string;
  expectedSpaceId: string;
  expectedLineageId?: string | null;
  expectedRecipientDeviceId: string;
  trustedIssuerEd25519PubkeyB64url: string;
  recipientX25519PrivHex: string;
  expectedRecoveryVerifierPubkeyB64url?: string | null;
  expectedRecoveryChallengeId?: string | null;
  expectedRecoveryChallengeNonceB64url?: string | null;
  nowUnixSec: number | bigint;
}

export interface KeyEnvelopeUnsealResult {
  credentialsJson: string;
  envelopeMetaJson: string;
}

export interface SpaceDeviceRegistrationOptions {
  spaceId: string;
  signingSuite: string;
  signingPubkeyB64url: string;
  kemSuite: string;
  kemPubkeyB64url: string;
  challengeId: string;
  challengeNonceB64url: string;
  idempotencyKey: string;
  deviceSigningPrivHex: string;
}

export interface ChronosV9NativeAddon {
  createRuntime(config: RuntimeConfig): NativeRuntimeHandle;
  cloneRuntime(handle: NativeRuntimeHandle): NativeRuntimeHandle;
  closeRuntime(handle: NativeRuntimeHandle): void;
  closeRuntimeAsync(handle: NativeRuntimeHandle): Promise<void>;
  requestCancel(handle: NativeRuntimeHandle): void;
  isClosed(handle: NativeRuntimeHandle): boolean;
  status(handle: NativeRuntimeHandle): StateLifecycleStatus;
  openState(
    handle: NativeRuntimeHandle,
    directory: string,
    allowRollback: boolean
  ): StateLifecycleStatus;
  openStateAsync(
    handle: NativeRuntimeHandle,
    directory: string,
    allowRollback: boolean
  ): Promise<StateLifecycleStatus>;
  inspectStateDir(directory: string): StateDirInspection;
  learn(
    handle: NativeRuntimeHandle,
    directory: string,
    event: LearningEventInput
  ): LearningReceipt;
  learnAsync(
    handle: NativeRuntimeHandle,
    directory: string,
    event: LearningEventInput
  ): Promise<LearningReceipt>;
  reinterpret(
    handle: NativeRuntimeHandle,
    directory: string,
    clue: LearningEventInput
  ): LearningReceipt;
  reinterpretAsync(
    handle: NativeRuntimeHandle,
    directory: string,
    clue: LearningEventInput
  ): Promise<LearningReceipt>;
  computeToolCatalogDigests(tools: ToolSpecInput[]): ToolCatalogDigests;
  reconcileTools(handle: NativeRuntimeHandle, sync: ToolSyncInput): ToolReconcileReport;
  reconcileToolsAsync(
    handle: NativeRuntimeHandle,
    sync: ToolSyncInput
  ): Promise<ToolReconcileReport>;
  plan(handle: NativeRuntimeHandle, query: ReadQueryInput): ReadPlan;
  planAsync(handle: NativeRuntimeHandle, query: ReadQueryInput): Promise<ReadPlan>;
  rotateOwnerCredentials(
    handle: NativeRuntimeHandle,
    currentOwnerKey: string,
    newLineageId: string,
    newOwnerKey: string
  ): void;
  rekeyStateDir(options: RekeyOptions): RekeyReceipt;
  bindModelPath(
    handle: NativeRuntimeHandle,
    safetensorsPath: string,
    maxSeqTokens: number,
    maxRehydrateMemoEntries: number
  ): void;
  bindModelPathAsync(
    handle: NativeRuntimeHandle,
    safetensorsPath: string,
    maxSeqTokens: number,
    maxRehydrateMemoEntries: number
  ): Promise<void>;
  closeModelSession(handle: NativeRuntimeHandle): void;
  defaultSovereignPolicy(): SovereignPolicy;
  configureSovereignPolicy(handle: NativeRuntimeHandle, policy: SovereignPolicy): void;
  sovereignStatus(handle: NativeRuntimeHandle): SovereignRuntimeStatus;
  loadColockSafetensors(
    handle: NativeRuntimeHandle,
    safetensorsPath: string,
    archTag: string
  ): void;
  executeReadPlanStreaming(
    handle: NativeRuntimeHandle,
    plan: ReadPlan,
    request: StreamAnswerRequest,
    onChunk?: TokenChunkCallback
  ): StreamAnswerResult;
  executeReadPlanAsync(
    handle: NativeRuntimeHandle,
    plan: ReadPlan,
    request: StreamAnswerRequest,
    onChunk?: TokenChunkCallback
  ): Promise<StreamAnswerResult>;
  validateUtf8Text(text: string, allowEmpty?: boolean): string;
  getOrCreateOsOwnerKeyHex(
    serviceDomain: string,
    accountAlias: string,
    fallbackKeystoreFile?: string | null
  ): OsOwnerKeyResult;
  generateDeviceIdentityJson(signingSuite: string, kemSuite: string): GeneratedDeviceIdentity;
  syncOpenJson(syncStoreDir: string, configJson: string): NativeSyncHandle;
  syncClose(handle: NativeSyncHandle): void;
  syncStatusJson(handle: NativeSyncHandle): string;
  syncStageLocal(handle: NativeSyncHandle, options: SyncStageLocalOptions): SyncStageLocalResult;
  syncApplyReceiptJson(handle: NativeSyncHandle, options: SyncApplyReceiptOptions): string;
  syncRestore(handle: NativeSyncHandle, options: SyncRestoreOptions): string;
  syncStageDeleteJson(handle: NativeSyncHandle, versionId: string): string;
  syncApplyDeleteAck(
    handle: NativeSyncHandle,
    versionId: string,
    idempotencyKey: string,
    updatedUsedCiphertextBytes: number | bigint
  ): void;
  leaseOpenJson(leaseStoreDir: string, configJson: string): NativeLeaseHandle;
  leaseClose(handle: NativeLeaseHandle): void;
  leaseBuildRegistrationJson(
    handle: NativeLeaseHandle,
    options: LeaseRegistrationOptions
  ): string;
  leaseGetGrantBindingJson(handle: NativeLeaseHandle, modelId?: string | null): string;
  leaseBuildRenewalJson(handle: NativeLeaseHandle, options: LeaseRenewalOptions): string;
  leaseSaveArtifactsWithKeyring(
    handle: NativeLeaseHandle,
    deviceGrantJson: string | null,
    modelUnlockEnvelopeJson: string | null,
    platformKeyringJson: string,
    nowUnixSec: number | bigint
  ): void;
  leaseCheckOfflineJson(
    handle: NativeLeaseHandle,
    expectedReleaseId: string | null,
    modelId: string,
    expectedModelSha256: string,
    nowUnixSec: number | bigint
  ): LeaseOfflineCheckResult;
  leaseRecordRevocation(
    handle: NativeLeaseHandle,
    revokedKid: string | null,
    revokedGrantId: string | null,
    revokedLeaseId: string | null
  ): void;
  runtimeApplyModelUnlockP256(
    handle: NativeRuntimeHandle,
    options: ModelUnlockP256Options
  ): string;
  runtimeMintPublicAgentHandle(
    handle: NativeRuntimeHandle,
    lineageId: string,
    generationId: number,
    taskNonce: string
  ): string;
  recoveryGenerateCode(): string;
  recoveryCreateCommitmentJson(options: RecoveryCreateCommitmentOptions): string;
  keyEnvelopeSealDeviceToDeviceJson(options: KeyEnvelopeSealDeviceToDeviceOptions): string;
  recoveryRebindAndSealEnvelopeJson(options: RecoveryRebindOptions): RecoveryRebindResult;
  keyEnvelopeUnsealCredentialsJson(options: KeyEnvelopeUnsealOptions): KeyEnvelopeUnsealResult;
  spaceBuildDeviceRegistrationJson(options: SpaceDeviceRegistrationOptions): string;
  inferAbiVersion(): number;
  inferDefaultColockMode(): number;
  inferHardwareFamily(): InferHardwareFamilyInfo;
  inferCreate(config: InferConfig): NativeInferHandle;
  inferClose(handle: NativeInferHandle): void;
  inferInfo(handle: NativeInferHandle): InferSessionInfo;
  inferAttachV9rk(handle: NativeInferHandle, v9rkPath: string): InferAttachV9rkResult;
  inferConfigureSampling(handle: NativeInferHandle, sampling: InferSamplingConfig): void;
  inferCancel(handle: NativeInferHandle): void;
  inferReset(handle: NativeInferHandle, clearMemo?: boolean): void;
  inferGenerate(
    handle: NativeInferHandle,
    request: InferGenerateRequest,
    onChunk?: TokenChunkCallback
  ): InferOutput;
  learnAbiVersion(): number;
  learnLastError(): string;
  learnResolveTierProfile(tierKind?: number): LearnTierProfile;
  learnCreate(config?: LearnConfig): NativeLearnHandle;
  learnClose(handle: NativeLearnHandle): void;
  learnInfo(handle: NativeLearnHandle): LearnSessionInfo;
  learnLoadV9rkBridge(handle: NativeLearnHandle, v9rkPath: string): void;
  learnSaveV9rkBridge(handle: NativeLearnHandle, v9rkPath: string): void;
  learnIngest(handle: NativeLearnHandle, event: LearnObservationInput): LearnIngestReceipt;
  learnIntrospect(handle: NativeLearnHandle, includeCold?: boolean, limit?: number, offset?: number): string;
  learnReplay(handle: NativeLearnHandle, nowUtcIso: string, clue?: string | null, phaseLevel?: number): LearnReplayReceipt;
  learnSaveGeneration(handle: NativeLearnHandle, stateDir: string, generationId: number): LearnPersistenceReceipt;
  learnLoadGeneration(handle: NativeLearnHandle, stateDir: string, allowRollback?: boolean): LearnPersistenceReceipt;
  learnSetCapsuleFormat(handle: NativeLearnHandle, capsuleFormat?: number): void;
  learnConfigureColdPaging(handle: NativeLearnHandle, enablePagedV2?: boolean, maxLruPages?: number, resetCounters?: boolean): void;
  learnGetColdPagingStats(handle: NativeLearnHandle): LearnColdPagingStatsV2;
  learnIngestExperienceV2(handle: NativeLearnHandle, experience: LearnExperienceV2Input): LearnIngestReceipt;
  learnRouteReadoutV2(handle: NativeLearnHandle, query: string, options?: LearnRouteOptionsV2): LearnReadoutV2Output;
  learnRouteFederated(handle: NativeLearnHandle, selfHandle: NativeLearnHandle | null, query: string, options?: LearnRouteOptionsV2): LearnFederatedReadoutV2;
  learnPurgeRecords(handle: NativeLearnHandle, request: LearnPurgeRequestV2): LearnPurgeReceiptV2;
  learnReplayReembed(handle: NativeLearnHandle, options?: LearnReembedOptionsV2): LearnReembedReceiptV2;
  learnMergeRetainedBranch(handle: NativeLearnHandle, headStateDir: string, branchStateDir: string, targetMergedStateDir: string): LearnMergeReceiptV2;
  learnDevicePublicKey(keystoreDir?: string | null): string;
  learnExportPortableBundle(
    handle: NativeLearnHandle,
    stateDir: string | null,
    bundleOutPath: string,
    passphrase?: string | null,
    recipientDevicePubkey?: string | null
  ): void;
  learnImportPortableBundle(
    bundlePath: string,
    targetStateDir: string,
    passphrase?: string | null,
    keystoreDir?: string | null
  ): LearnPersistenceReceipt;
}

export type NativeLearnHandle = Object;

export interface LearnTierProfile {
  tierKind: number;
  dModel: number;
  dRaw: number;
  maxHotSlots: number;
  defaultColdMaxRecords: number;
  binarySchemaCoupled: boolean;
  hotBundleMaxBytes: bigint;
  defaultColdMaxBytes: bigint;
  tierName: string;
  profileTag: string;
}

export interface LearnConfig {
  ownerKey?: string | null;
  tierKind?: number;
  dRaw?: number;
  dModel?: number;
  maxHotSlots?: number;
  projectionKey?: string | null;
  sketchKey?: string | null;
  stateDir?: string | null;
  v9rkPath?: string | null;
}

export interface LearnExportBundleOptions {
  stateDir?: string | null;
  passphrase?: string | null;
  peerPubkey?: string | null;
  recipientDevicePubkey?: string | null;
}

export interface LearnImportBundleOptions {
  passphrase?: string | null;
  keystoreDir?: string | null;
}

export interface LearnSessionInfo {
  dRaw: number;
  dModel: number;
  maxHotSlots: number;
  activeSlotCount: number;
  coldRecordCount: number;
  coldNeuralTraceCount: number;
  hindsightCapsuleCount: number;
  hasV9rkBridge: boolean;
  v9rkDEm: number;
  currentGenerationId: number;
  hotBundleSchemaVersion: number;
  hotBundleMaxBytes: bigint;
  maxColdBytes: bigint;
  hotCognitiveDigest: string;
  coldRecordsDigest: string;
}

export interface LearnObservationInput {
  source: string;
  sourceKind?: number;
  timestamp: string;
  topic: string;
  text: string;
}

export interface LearnIngestReceipt {
  relationToPrior: number;
  activeSlotCount: number;
  coldRecordCount: number;
  originEventId: string;
}

export interface LearnReplayReceipt {
  reinterpretedColdCount: number;
  consolidatedSlotCount: number;
  phaseLevel: number;
}

export interface LearnPersistenceReceipt {
  generationId: number;
  hotSchemaVersion: number;
  rolledBack: boolean;
  hotBytes: bigint;
  coldBytes: bigint;
  hotSha256: string;
  coldSha256: string;
}

export interface LearnColdPagingStatsV2 {
  pagedEnabled: boolean;
  pagedMounted: boolean;
  totalPages: number;
  residentDirEntries: number;
  lruCachedPages: number;
  maxLruPages: number;
  residentDirRamBytes: bigint;
  lruCacheRamBytes: bigint;
  preadPageDecrypts: bigint;
  lruCacheHits: bigint;
  sublinearPagesSkipped: bigint;
  dirtyPageRewrites: bigint;
  fullColdRecordsUnpacked: bigint;
}

export class LearnOutcomeStatusV2 {
  static readonly Unspecified: number = 0;
  static readonly Succeeded: number = 1;
  static readonly Failed: number = 2;
  static readonly PendingTelemetry: number = 3;
  static readonly Conflicted: number = 4;
  static readonly NoOp: number = 5;
}

export class LearnPurgeScopeV2 {
  static readonly Auto: number = 0;
  static readonly SingleEvent: number = 1;
  static readonly RetractClaim: number = 2;
  static readonly Subject: number = 3;
}

export class LearnRouteModeV2 {
  static readonly HotOnly: number = 0;
  static readonly Auto: number = 1;
  static readonly ColdAllowed: number = 2;
  static readonly EventHistory: number = 3;
}

export interface LearnExperienceV2Input {
  source: string;
  observedAtUtc: string;
  topic: string;
  text: string;
  sourceKind?: number;
  observationKind?: number;
  spatialScope?: number;
  sensitivity?: number;
  validTtlSec?: number;
  outcomeStatus?: number;
  episodeId?: string | null;
  fragmentIdx?: number;
  byteSpanStart?: number;
  byteSpanEnd?: number;
  receiptSource?: string | null;
  stateFingerprint?: string | null;
  archivalPolicy?: number;
  spatialLocus?: string | null;
  modality?: string | null;
  ingestedAtUtc?: string | null;
  eventStartUtc?: string | null;
  eventEndUtc?: string | null;
}

export interface LearnRouteOptionsV2 {
  routeMode?: number;
  maxSlots?: number;
  neighborHops?: number;
  validAtIso?: string | null;
  knownAtIso?: string | null;
}

export interface LearnReadoutV2Output {
  capsule: string;
  cleanChat: string;
  routedSlotCount: number;
  capsuleSha256: string;
  hotCognitiveDigest: string;
  coldRecordsDigest: string;
}

export interface LearnFederatedReadoutV2 {
  capsule: string;
  routedSlotCount: number;
  worldSlotCount: number;
  selfSlotCount: number;
  selfOverrideActive: boolean;
  capsuleSha256: string;
}

export interface LearnPurgeRequestV2 {
  scope?: number;
  originEventId?: string | null;
  topicExact?: string | null;
  sourceExact?: string | null;
  recordTombstones?: boolean;
  pruneUnleasedOldGenerations?: boolean;
  stateDir?: string | null;
}

export interface LearnPurgeReceiptV2 {
  purgedHotSlots: number;
  purgedColdRecords: number;
  purgedOmegaRecords: number;
  tombstonesRecorded: number;
  committedGenerationId: number;
  hotBytes: bigint;
  coldBytes: bigint;
}

export interface LearnReembedOptionsV2 {
  maxReembedRecords?: number;
  callbackDVec?: number;
  reembedFn?: (rawText: string, dVec: number) => Float32Array | number[];
  clue?: string | null;
  nowUtcIso?: string | null;
  idlePhaseLevel?: number;
}

export interface LearnReembedReceiptV2 {
  upgradedHotCount: number;
  upgradedColdCount: number;
  remainingPlaneA1Count: number;
  reinterpretedColdCount: number;
  consolidatedSlotCount: number;
  dirtyColdPagesRewritten: number;
}

export interface LearnMergeReceiptV2 {
  mergedGenerationId: number;
  activeSlotCount: number;
  coldRecordCount: number;
  dedupedEventCount: number;
  tombstoneSuppressedCount: number;
  hotBytes: bigint;
  coldBytes: bigint;
  hotSha256: string;
  coldSha256: string;
  hotCognitiveDigest: string;
  coldRecordsDigest: string;
}
