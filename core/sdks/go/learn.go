// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#include <stdlib.h>
#include "chronos_learn.h"

extern int32_t chronosGoReembedCallbackV2(
    void* user_ctx,
    int32_t count,
    const char* const* origin_event_ids_utf8,
    const char* const* sources_utf8,
    const char* const* topics_utf8,
    const char* const* texts_utf8,
    int32_t d_vec,
    float* e0_vecs_out,
    float* hm_vecs_out
);
*/
import "C"

import (
	"runtime"
	"runtime/cgo"
	"sync"
	"unsafe"
)

const (
	LearnTierStandard int32 = 0
	LearnTierPro      int32 = 1
	LearnTierMax      int32 = 2

	LearnSourceOwnerExplicit     int32 = 0
	LearnSourcePassiveObserve    int32 = 1
	LearnSourceExternalUntrusted int32 = 2

	LearnRouteHotOnly      int32 = 0
	LearnRouteAuto         int32 = 1
	LearnRouteColdAllowed  int32 = 2
	LearnRouteEventHistory int32 = 3

	LearnCapsuleCompactXML          int32 = 0
	LearnCapsuleStandardMarkdown    int32 = 1
	LearnCapsuleFlatPlainTopK       int32 = 2
	LearnCapsuleStructuredAntiBleed int32 = 3

	LearnObservationStateHead     int32 = 0
	LearnObservationEpisodicEvent int32 = 1
	LearnObservationBoundedWindow int32 = 2

	LearnSpatialUnspecified int32 = 0
	LearnSpatialLocalFOV    int32 = 1
	LearnSpatialDomainWide  int32 = 2

	LearnOutcomeUnspecified      int32 = 0
	LearnOutcomeSucceeded        int32 = 1
	LearnOutcomeFailed           int32 = 2
	LearnOutcomePendingTelemetry int32 = 3
	LearnOutcomeConflicted       int32 = 4
	LearnOutcomeNoOp             int32 = 5

	LearnPurgeAuto        int32 = 0
	LearnPurgeSingleEvent int32 = 1
	LearnRetractClaim     int32 = 2
	LearnPurgeSubject     int32 = 3
)

// LearnTierProfile describes a decoupled SDK capacity preset (A-Pro-Slots; never serialized into V9HX/V9CX headers).
type LearnTierProfile struct {
	TierKind              int32
	DModel                int32
	DRaw                  int32
	MaxHotSlots           int32
	DefaultColdMaxRecords int32
	BinarySchemaCoupled   bool
	HotBundleMaxBytes     uint64
	DefaultColdMaxBytes   uint64
	TierName              string
	ProfileTag            string
}

// LearnConfig configures a standalone Chronos Learn SDK session.
type LearnConfig struct {
	TierKind            int32
	DRaw                int32
	DModel              int32
	MaxHotSlots         int32
	MaxColdRecords      int32
	MaxColdBytes        uint64
	EnableAwakeMicroSwr bool
	StateDir            string
	V9rkPath            string
	ProjectionKey       string
	SketchKey           string
	OwnerKey            string
}

type LearnSessionInfo struct {
	DRaw                      int32
	DModel                    int32
	MaxHotSlots               int32
	ActiveSlotCount           int32
	ColdRecordCount           int32
	ColdNeuralTraceCount      int32
	HindsightEpisodicCount    int32
	HindsightCapsuleCount     int32
	HasV9rkBridge             bool
	V9rkDEm                   int32
	CurrentGenerationID       int32
	HotBundleSchemaVersion    int32
	ColdBundleSchemaVersion   int32
	AutonomousMicroSwrEnabled bool
	HotBundleMaxBytes         uint64
	MaxColdBytes              uint64
	HindsightMainPathInvokes  uint64
	HindsightMainPathHits     uint64
	HotCognitiveDigest        string
	ColdRecordsDigest         string
}

type LearnIngestReceipt struct {
	RelationToPrior        int32
	ActiveSlotCount        int32
	ColdRecordCount        int32
	AutonomousSwrTriggered bool
	OriginEventID          string
	HotCognitiveDigest     string
	ColdRecordsDigest      string
}

type LearnReadoutOutput struct {
	Capsule                    string
	RoutedSlotCount            int32
	EpistemicSingleObservation bool
	TransientCoexistence       bool
	RehydratedNeuralTraceCount int32
	CapsuleSHA256              string
	HotCognitiveDigest         string
	ColdRecordsDigest          string
}

type LearnPersistenceReceipt struct {
	GenerationID     int32
	HotSchemaVersion int32
	RolledBack       bool
	HotBytes         uint64
	ColdBytes        uint64
	HotSHA256        string
	ColdSHA256       string
}

type LearnReplayReceipt struct {
	ReinterpretedColdCount int32
	ConsolidatedSlotCount  int32
	PhaseLevel             int32
	HotCognitiveDigest     string
	ColdRecordsDigest      string
}

type learnState struct {
	mu  sync.Mutex
	ptr *C.ChronosLearnSession
}

// LearnSession binds one standalone native ChronosLearnSession.
type LearnSession struct {
	state *learnState
}

func LearnABIVersion() uint32 {
	return uint32(C.chronos_learn_abi_version())
}

func LearnLastError() string {
	p := C.chronos_learn_last_error()
	if p == nil {
		return ""
	}
	return C.GoString(p)
}

func ResolveLearnTierProfile(tierKind int32) (LearnTierProfile, error) {
	var raw C.ChronosLearnTierProfile
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_resolve_tier_profile(C.int32_t(tierKind), &raw)
	if err := nativeError("chronos_learn_resolve_tier_profile", rc); err != nil {
		return LearnTierProfile{}, err
	}
	return LearnTierProfile{
		TierKind:              int32(raw.tier_kind),
		DModel:                int32(raw.d_model),
		DRaw:                  int32(raw.d_raw),
		MaxHotSlots:           int32(raw.max_hot_slots),
		DefaultColdMaxRecords: int32(raw.default_cold_max_records),
		BinarySchemaCoupled:   raw.binary_schema_coupled != 0,
		HotBundleMaxBytes:     uint64(raw.hot_bundle_max_bytes),
		DefaultColdMaxBytes:   uint64(raw.default_cold_max_bytes),
		TierName:              C.GoString(&raw.tier_name[0]),
		ProfileTag:            C.GoString(&raw.placeholder_profile[0]),
	}, nil
}

func VerifyLearnOutboundWireJSON(wireJSON string) error {
	cWire, freeWire, err := text(wireJSON, false)
	if err != nil {
		return err
	}
	defer freeWire()
	return nativeError("chronos_learn_zk_verify_outbound_wire_json", C.chronos_learn_zk_verify_outbound_wire_json(cWire))
}

func NewLearnSession(cfg LearnConfig) (*LearnSession, error) {
	var rawCfg C.ChronosLearnConfig
	C.chronos_learn_config_init_default(&rawCfg)
	rawCfg.tier_kind = C.int32_t(cfg.TierKind)
	rawCfg.d_raw = C.int32_t(cfg.DRaw)
	rawCfg.d_model = C.int32_t(cfg.DModel)
	rawCfg.max_hot_slots = C.int32_t(cfg.MaxHotSlots)
	rawCfg.max_cold_records = C.int32_t(cfg.MaxColdRecords)
	rawCfg.max_cold_bytes = C.uint64_t(cfg.MaxColdBytes)
	if cfg.EnableAwakeMicroSwr {
		rawCfg.enable_awake_micro_swr = 1
	} else {
		rawCfg.enable_awake_micro_swr = 0
	}
	if cfg.OwnerKey != "" {
		cOwner, freeOwner, err := text(cfg.OwnerKey, false)
		if err != nil {
			return nil, err
		}
		defer freeOwner()
		rawCfg.owner_key_utf8 = cOwner
	}

	if cfg.ProjectionKey != "" {
		cProj, freeProj, err := text(cfg.ProjectionKey, false)
		if err != nil {
			return nil, err
		}
		defer freeProj()
		rawCfg.projection_key_utf8 = cProj
	}
	if cfg.SketchKey != "" {
		cSketch, freeSketch, err := text(cfg.SketchKey, false)
		if err != nil {
			return nil, err
		}
		defer freeSketch()
		rawCfg.sketch_key_utf8 = cSketch
	}
	if cfg.StateDir != "" {
		cDir, freeDir, err := text(cfg.StateDir, false)
		if err != nil {
			return nil, err
		}
		defer freeDir()
		rawCfg.state_dir_optional_utf8 = cDir
	}
	if cfg.V9rkPath != "" {
		cV9rk, freeV9rk, err := text(cfg.V9rkPath, false)
		if err != nil {
			return nil, err
		}
		defer freeV9rk()
		rawCfg.v9rk_path_optional_utf8 = cV9rk
	}

	var rawPtr *C.ChronosLearnSession
	rc := C.chronos_learn_session_create(&rawCfg, &rawPtr)
	if err := nativeError("chronos_learn_session_create", rc); err != nil {
		return nil, err
	}
	if rawPtr == nil {
		return nil, &NativeError{"chronos_learn_session_create", -2}
	}
	return &LearnSession{state: &learnState{ptr: rawPtr}}, nil
}

func (s *LearnSession) Close() error {
	if s == nil || s.state == nil {
		return nil
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr != nil {
		C.chronos_learn_session_destroy(s.state.ptr)
		s.state.ptr = nil
	}
	return nil
}

func (s *LearnSession) Info() (LearnSessionInfo, error) {
	var out LearnSessionInfo
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosLearnSessionInfo
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	if err := nativeError("chronos_learn_session_get_info", C.chronos_learn_session_get_info(s.state.ptr, &raw)); err != nil {
		return out, err
	}
	return LearnSessionInfo{
		DRaw:                      int32(raw.d_raw),
		DModel:                    int32(raw.d_model),
		MaxHotSlots:               int32(raw.max_hot_slots),
		ActiveSlotCount:           int32(raw.active_slot_count),
		ColdRecordCount:           int32(raw.cold_record_count),
		ColdNeuralTraceCount:      int32(raw.cold_neural_trace_count),
		HindsightEpisodicCount:    int32(raw.hindsight_episodic_count),
		HindsightCapsuleCount:     int32(raw.hindsight_capsule_count),
		HasV9rkBridge:             raw.has_v9rk_bridge != 0,
		V9rkDEm:                   int32(raw.v9rk_d_em),
		CurrentGenerationID:       int32(raw.current_generation_id),
		HotBundleSchemaVersion:    int32(raw.hot_bundle_schema_version),
		ColdBundleSchemaVersion:   int32(raw.cold_bundle_schema_version),
		AutonomousMicroSwrEnabled: raw.autonomous_micro_swr_enabled != 0,
		HotBundleMaxBytes:         uint64(raw.hot_bundle_max_bytes),
		MaxColdBytes:              uint64(raw.max_cold_bytes),
		HindsightMainPathInvokes:  uint64(raw.hindsight_main_path_invocations),
		HindsightMainPathHits:     uint64(raw.hindsight_main_path_hits),
		HotCognitiveDigest:        C.GoString(&raw.hot_cognitive_digest[0]),
		ColdRecordsDigest:         C.GoString(&raw.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) IngestObservation(source string, sourceKind int32, timestampUtcISO, topic, body string) (LearnIngestReceipt, error) {
	var out LearnIngestReceipt
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cSrc, freeSrc, err := text(source, false)
	if err != nil {
		return out, err
	}
	defer freeSrc()
	cTs, freeTs, err := text(timestampUtcISO, false)
	if err != nil {
		return out, err
	}
	defer freeTs()
	cTop, freeTop, err := text(topic, false)
	if err != nil {
		return out, err
	}
	defer freeTop()
	cBody, freeBody, err := text(body, false)
	if err != nil {
		return out, err
	}
	defer freeBody()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosLearnIngestReceipt
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_ingest_observation(s.state.ptr, cSrc, C.int32_t(sourceKind), cTs, cTop, cBody, &raw)
	if err := nativeError("chronos_learn_ingest_observation", rc); err != nil {
		return out, err
	}
	return LearnIngestReceipt{
		RelationToPrior:        int32(raw.relation_to_prior),
		ActiveSlotCount:        int32(raw.active_slot_count),
		ColdRecordCount:        int32(raw.cold_record_count),
		AutonomousSwrTriggered: raw.autonomous_swr_triggered != 0,
		OriginEventID:          C.GoString(&raw.origin_event_id[0]),
		HotCognitiveDigest:     C.GoString(&raw.hot_cognitive_digest[0]),
		ColdRecordsDigest:      C.GoString(&raw.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) RouteReadout(query string, routeMode int32, validAtISO, knownAtISO string, maxSlots int32) (LearnReadoutOutput, error) {
	var out LearnReadoutOutput
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cQuery, freeQuery, err := text(query, false)
	if err != nil {
		return out, err
	}
	defer freeQuery()

	var cValid *C.char
	if validAtISO != "" {
		var freeValid func()
		cValid, freeValid, err = text(validAtISO, false)
		if err != nil {
			return out, err
		}
		defer freeValid()
	}
	var cKnown *C.char
	if knownAtISO != "" {
		var freeKnown func()
		cKnown, freeKnown, err = text(knownAtISO, false)
		if err != nil {
			return out, err
		}
		defer freeKnown()
	}

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	const bufCap = 65536
	buf := (*C.char)(C.calloc(bufCap, 1))
	if buf == nil {
		return out, &NativeError{"calloc", -12}
	}
	defer C.free(unsafe.Pointer(buf))

	var res C.ChronosLearnReadoutResult
	res.struct_size = C.uint32_t(unsafe.Sizeof(res))
	res.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_route_readout(
		s.state.ptr, cQuery, C.int32_t(routeMode), cValid, cKnown, C.int32_t(maxSlots), buf, C.size_t(bufCap), &res,
	)
	if err := nativeError("chronos_learn_route_readout", rc); err != nil {
		return out, err
	}
	return LearnReadoutOutput{
		Capsule:                    C.GoString(buf),
		RoutedSlotCount:            int32(res.routed_slot_count),
		EpistemicSingleObservation: res.epistemic_single_observation != 0,
		TransientCoexistence:       res.transient_coexistence != 0,
		RehydratedNeuralTraceCount: int32(res.rehydrated_neural_trace_count),
		CapsuleSHA256:              C.GoString(&res.capsule_sha256[0]),
		HotCognitiveDigest:         C.GoString(&res.hot_cognitive_digest[0]),
		ColdRecordsDigest:          C.GoString(&res.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) Introspect(sourceFilter string, includeCold bool, limit, offset int32) (string, error) {
	if s == nil || s.state == nil {
		return "", ErrClosed
	}
	var cFilter *C.char
	if sourceFilter != "" {
		var freeFilter func()
		var err error
		cFilter, freeFilter, err = text(sourceFilter, false)
		if err != nil {
			return "", err
		}
		defer freeFilter()
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return "", ErrClosed
	}
	const bufCap = 131072
	buf := (*C.char)(C.calloc(bufCap, 1))
	if buf == nil {
		return "", &NativeError{"calloc", -12}
	}
	defer C.free(unsafe.Pointer(buf))
	inc := C.int32_t(0)
	if includeCold {
		inc = 1
	}
	rc := C.chronos_learn_introspect(s.state.ptr, cFilter, inc, C.int32_t(limit), C.int32_t(offset), buf, C.size_t(bufCap))
	if err := nativeError("chronos_learn_introspect", rc); err != nil {
		return "", err
	}
	return C.GoString(buf), nil
}

func (s *LearnSession) Replay(clue, nowUtcISO string, phaseLevel int32) (LearnReplayReceipt, error) {
	var out LearnReplayReceipt
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cNow, freeNow, err := text(nowUtcISO, false)
	if err != nil {
		return out, err
	}
	defer freeNow()
	var cClue *C.char
	if clue != "" {
		var freeClue func()
		cClue, freeClue, err = text(clue, false)
		if err != nil {
			return out, err
		}
		defer freeClue()
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var rec C.ChronosLearnReplayReceipt
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_replay(s.state.ptr, cClue, cNow, C.int32_t(phaseLevel), &rec)
	if err := nativeError("chronos_learn_replay", rc); err != nil {
		return out, err
	}
	return LearnReplayReceipt{
		ReinterpretedColdCount: int32(rec.reinterpreted_cold_count),
		ConsolidatedSlotCount:  int32(rec.consolidated_slot_count),
		PhaseLevel:             int32(rec.phase_level),
		HotCognitiveDigest:     C.GoString(&rec.hot_cognitive_digest[0]),
		ColdRecordsDigest:      C.GoString(&rec.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) SetSelfInvariant(entityKey, holderKey string, quantity, confidence float32) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	cEnt, freeEnt, err := text(entityKey, false)
	if err != nil {
		return err
	}
	defer freeEnt()
	cHold, freeHold, err := text(holderKey, false)
	if err != nil {
		return err
	}
	defer freeHold()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	return nativeError(
		"chronos_learn_self_set_invariant",
		C.chronos_learn_self_set_invariant(s.state.ptr, cEnt, cHold, C.float(quantity), C.float(confidence)),
	)
}

func (s *LearnSession) QuerySelfInvariant(entityKey string) (string, error) {
	if s == nil || s.state == nil {
		return "", ErrClosed
	}
	cEnt, freeEnt, err := text(entityKey, false)
	if err != nil {
		return "", err
	}
	defer freeEnt()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return "", ErrClosed
	}
	const bufCap = 1024
	buf := (*C.char)(C.calloc(bufCap, 1))
	if buf == nil {
		return "", &NativeError{"calloc", -12}
	}
	defer C.free(unsafe.Pointer(buf))
	rc := C.chronos_learn_self_query_invariant(s.state.ptr, cEnt, buf, C.size_t(bufCap))
	if err := nativeError("chronos_learn_self_query_invariant", rc); err != nil {
		return "", err
	}
	return C.GoString(buf), nil
}

func (s *LearnSession) SaveGeneration(stateDir string, generationID int32) (LearnPersistenceReceipt, error) {
	var out LearnPersistenceReceipt
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cDir, freeDir, err := text(stateDir, false)
	if err != nil {
		return out, err
	}
	defer freeDir()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosLearnPersistenceReceipt
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_save_generation(s.state.ptr, cDir, C.int32_t(generationID), &raw)
	if err := nativeError("chronos_learn_save_generation", rc); err != nil {
		return out, err
	}
	return LearnPersistenceReceipt{
		GenerationID:     int32(raw.generation_id),
		HotSchemaVersion: int32(raw.hot_schema_version),
		RolledBack:       raw.rolled_back != 0,
		HotBytes:         uint64(raw.hot_bytes),
		ColdBytes:        uint64(raw.cold_bytes),
		HotSHA256:        C.GoString(&raw.hot_sha256[0]),
		ColdSHA256:       C.GoString(&raw.cold_sha256[0]),
	}, nil
}

func (s *LearnSession) LoadGeneration(stateDir string, allowRollback bool) (LearnPersistenceReceipt, error) {
	var out LearnPersistenceReceipt
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cDir, freeDir, err := text(stateDir, false)
	if err != nil {
		return out, err
	}
	defer freeDir()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosLearnPersistenceReceipt
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rb := C.int32_t(0)
	if allowRollback {
		rb = 1
	}
	rc := C.chronos_learn_load_generation(s.state.ptr, cDir, rb, &raw)
	if err := nativeError("chronos_learn_load_generation", rc); err != nil {
		return out, err
	}
	return LearnPersistenceReceipt{
		GenerationID:     int32(raw.generation_id),
		HotSchemaVersion: int32(raw.hot_schema_version),
		RolledBack:       raw.rolled_back != 0,
		HotBytes:         uint64(raw.hot_bytes),
		ColdBytes:        uint64(raw.cold_bytes),
		HotSHA256:        C.GoString(&raw.hot_sha256[0]),
		ColdSHA256:       C.GoString(&raw.cold_sha256[0]),
	}, nil
}

// ============================================================================
// Backward-Compatible v2 System Closure Extensions (`chronos_learn.h` v2)
// ============================================================================

type LearnColdPagingStatsV2 struct {
	PagedEnabled            bool
	PagedMounted            bool
	TotalPages              int32
	ResidentDirEntries      int32
	LRUCachedPages          int32
	MaxLRUPages             int32
	ResidentDirRAMBytes     uint64
	LRUCacheRAMBytes        uint64
	PreadPageDecrypts       uint64
	LRUCacheHits            uint64
	SublinearPagesSkipped   uint64
	DirtyPageRewrites       uint64
	FullColdRecordsUnpacked uint64
}

type LearnExperienceV2 struct {
	Source             string
	ObservedAtUTC      string
	Topic              string
	Text               string
	SourceKind         int32
	ObservationKind    int32
	SpatialScope       int32
	Sensitivity        int32
	ValidTTLSec        int32
	OutcomeStatus      int32
	ArchivalPolicy     int32
	DHidden            int32
	NTok               int32
	EpistemicPrecision float32
	IngestedAtUTC      string
	EventStartUTC      string
	EventEndUTC        string
	SpatialLocus       string
	Modality           string
	StateFingerprint   string
	EpisodeID          string
	FragmentIdx        uint32
	ByteSpanStart      uint32
	ByteSpanEnd        uint32
	ReceiptSource      string
	E0Hidden           []float32
	HmHidden           []float32
}

type LearnRoutedSlotV2 struct {
	Score                   float32
	MSlow                   float32
	Step                    int32
	ConfirmCount            int32
	IndependentSupportCount int32
	InterpretationRevision  int32
	FromCold                bool
	IsTransientException    bool
	EpistemicTier           int32
	SourceKind              int32
	ToolKind                int32
	FederatedOrigin         int32
	ObservationKind         int32
	OutcomeStatus           int32
	EventStartUTCMs         int64
	EventEndUTCMs           int64
	OriginEventID           string
	ValidStart              string
	ValidEnd                string
	KnownAt                 string
}

type LearnRouteOptionsV2 struct {
	RouteMode       int32
	MaxSlots        int32
	NeighborHops    int32
	DHidden         int32
	QueryNTok       int32
	ValidAtISO      string
	KnownAtISO      string
	PriorToolCall   string
	ToolObservation string
	QueryE0Hidden   []float32
	QueryHmHidden   []float32
}

type LearnReadoutV2Output struct {
	Capsule                    string
	CleanChat                  string
	RoutedSlotCount            int32
	Slots                      []LearnRoutedSlotV2
	EpistemicSingleObservation bool
	TransientCoexistence       bool
	RehydratedNeuralTraceCount int32
	CapsuleSHA256              string
	HotCognitiveDigest         string
	ColdRecordsDigest          string
}

type LearnFederatedOutputV2 struct {
	Capsule            string
	RoutedSlotCount    int32
	WorldSlotCount     int32
	SelfSlotCount      int32
	SelfOverrideActive bool
	Slots              []LearnRoutedSlotV2
	CapsuleSHA256      string
	WorldHotDigest     string
	WorldColdDigest    string
	SelfHotDigest      string
	SelfColdDigest     string
}

type LearnPurgeRequestV2 struct {
	Scope                       int32
	ObservedStartUTCMs          int64
	ObservedEndUTCMs            int64
	RecordTombstones            bool
	PruneUnleasedOldGenerations bool
	OriginEventID               string
	TopicExact                  string
	SourceExact                 string
	StateDir                    string
}

type LearnPurgeReceiptV2 struct {
	PurgedHotSlots             int32
	PurgedPendingSlots         int32
	PurgedColdRecords          int32
	PurgedHindsightRecords     int32
	PurgedOmegaRecords         int32
	DirtyColdPagesRewritten    int32
	TombstonesRecorded         int32
	CommittedGenerationID      int32
	OldGenerationFilesUnlinked int32
	HotBytes                   uint64
	ColdBytes                  uint64
	HotSHA256                  string
	ColdSHA256                 string
	HotCognitiveDigest         string
	ColdRecordsDigest          string
}

type LearnReembedReceiptV2 struct {
	UpgradedHotCount        int32
	UpgradedColdCount       int32
	RemainingPlaneA1Count   int32
	ReinterpretedColdCount  int32
	ConsolidatedSlotCount   int32
	DirtyColdPagesRewritten int32
	HotCognitiveDigest      string
	ColdRecordsDigest       string
}

type LearnMergeReceiptV2 struct {
	MergedGenerationID       int32
	ActiveSlotCount          int32
	ColdRecordCount          int32
	DedupedEventCount        int32
	TombstoneSuppressedCount int32
	HotBytes                 uint64
	ColdBytes                uint64
	HotSHA256                string
	ColdSHA256               string
	HotCognitiveDigest       string
	ColdRecordsDigest        string
}

func optFloatPtr(pinner *runtime.Pinner, s []float32) *C.float {
	if len(s) == 0 {
		return nil
	}
	pinner.Pin(&s[0])
	return (*C.float)(unsafe.Pointer(&s[0]))
}

func copyRoutedSlotsV2(raw []C.ChronosLearnRoutedSlotV2, n int) []LearnRoutedSlotV2 {
	if n <= 0 {
		return nil
	}
	if n > len(raw) {
		n = len(raw)
	}
	out := make([]LearnRoutedSlotV2, n)
	for i := 0; i < n; i++ {
		r := raw[i]
		out[i] = LearnRoutedSlotV2{
			Score:                   float32(r.score),
			MSlow:                   float32(r.m_slow),
			Step:                    int32(r.step),
			ConfirmCount:            int32(r.confirm_count),
			IndependentSupportCount: int32(r.independent_support_count),
			InterpretationRevision:  int32(r.interpretation_revision),
			FromCold:                r.from_cold != 0,
			IsTransientException:    r.is_transient_exception != 0,
			EpistemicTier:           int32(r.epistemic_tier),
			SourceKind:              int32(r.source_kind),
			ToolKind:                int32(r.tool_kind),
			FederatedOrigin:         int32(r.federated_origin),
			ObservationKind:         int32(r.observation_kind),
			OutcomeStatus:           int32(r.outcome_status),
			EventStartUTCMs:         int64(r.event_start_utc_ms),
			EventEndUTCMs:           int64(r.event_end_utc_ms),
			OriginEventID:           C.GoString(&r.origin_event_id[0]),
			ValidStart:              C.GoString(&r.valid_start[0]),
			ValidEnd:                C.GoString(&r.valid_end[0]),
			KnownAt:                 C.GoString(&r.known_at[0]),
		}
	}
	return out
}

func (s *LearnSession) SetCapsuleFormatV2(capsuleFormat int32) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	return nativeError("chronos_learn_set_capsule_format_v2", C.chronos_learn_set_capsule_format_v2(s.state.ptr, C.int32_t(capsuleFormat)))
}

func (s *LearnSession) ConfigureColdPagingV2(enablePagedV2 bool, maxLRUPages int32, resetCounters bool) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	en := C.int32_t(0)
	if enablePagedV2 {
		en = 1
	}
	rst := C.int32_t(0)
	if resetCounters {
		rst = 1
	}
	return nativeError("chronos_learn_configure_cold_paging_v2", C.chronos_learn_configure_cold_paging_v2(s.state.ptr, en, C.int32_t(maxLRUPages), rst))
}

func (s *LearnSession) ColdPagingStatsV2() (LearnColdPagingStatsV2, error) {
	var out LearnColdPagingStatsV2
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosLearnColdPagingStatsV2
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	if err := nativeError("chronos_learn_get_cold_paging_stats_v2", C.chronos_learn_get_cold_paging_stats_v2(s.state.ptr, &raw)); err != nil {
		return out, err
	}
	return LearnColdPagingStatsV2{
		PagedEnabled:            raw.paged_enabled != 0,
		PagedMounted:            raw.paged_mounted != 0,
		TotalPages:              int32(raw.total_pages),
		ResidentDirEntries:      int32(raw.resident_dir_entries),
		LRUCachedPages:          int32(raw.lru_cached_pages),
		MaxLRUPages:             int32(raw.max_lru_pages),
		ResidentDirRAMBytes:     uint64(raw.resident_dir_ram_bytes),
		LRUCacheRAMBytes:        uint64(raw.lru_cache_ram_bytes),
		PreadPageDecrypts:       uint64(raw.pread_page_decrypts),
		LRUCacheHits:            uint64(raw.lru_cache_hits),
		SublinearPagesSkipped:   uint64(raw.sublinear_pages_skipped),
		DirtyPageRewrites:       uint64(raw.dirty_page_rewrites),
		FullColdRecordsUnpacked: uint64(raw.full_cold_records_unpacked),
	}, nil
}

func (s *LearnSession) LoadV9rkBridge(v9rkPath string) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	cPath, freePath, err := text(v9rkPath, false)
	if err != nil {
		return err
	}
	defer freePath()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	return nativeError("chronos_learn_load_v9rk_bridge", C.chronos_learn_load_v9rk_bridge(s.state.ptr, cPath))
}

func (s *LearnSession) SaveV9rkBridge(v9rkPath string) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	cPath, freePath, err := text(v9rkPath, false)
	if err != nil {
		return err
	}
	defer freePath()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	return nativeError("chronos_learn_save_v9rk_bridge", C.chronos_learn_save_v9rk_bridge(s.state.ptr, cPath))
}

func (s *LearnSession) IngestExperienceV2(exp LearnExperienceV2) (LearnIngestReceipt, error) {
	var out LearnIngestReceipt
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cSrc, freeSrc, err := text(exp.Source, false)
	if err != nil {
		return out, err
	}
	defer freeSrc()
	cObs, freeObs, err := text(exp.ObservedAtUTC, false)
	if err != nil {
		return out, err
	}
	defer freeObs()
	cTop, freeTop, err := text(exp.Topic, true)
	if err != nil {
		return out, err
	}
	defer freeTop()
	cTxt, freeTxt, err := text(exp.Text, false)
	if err != nil {
		return out, err
	}
	defer freeTxt()

	optStr := func(v string) (*C.char, func(), error) {
		if v == "" {
			return nil, func() {}, nil
		}
		return text(v, false)
	}
	cIng, freeIng, err := optStr(exp.IngestedAtUTC)
	if err != nil {
		return out, err
	}
	defer freeIng()
	cEst, freeEst, err := optStr(exp.EventStartUTC)
	if err != nil {
		return out, err
	}
	defer freeEst()
	cEed, freeEed, err := optStr(exp.EventEndUTC)
	if err != nil {
		return out, err
	}
	defer freeEed()
	cLoc, freeLoc, err := optStr(exp.SpatialLocus)
	if err != nil {
		return out, err
	}
	defer freeLoc()
	cMod, freeMod, err := optStr(exp.Modality)
	if err != nil {
		return out, err
	}
	defer freeMod()
	cSfp, freeSfp, err := optStr(exp.StateFingerprint)
	if err != nil {
		return out, err
	}
	defer freeSfp()
	episode, freeEpisode, err := optStr(exp.EpisodeID)
	if err != nil {
		return out, err
	}
	defer freeEpisode()
	reporter, freeReporter, err := optStr(exp.ReceiptSource)
	if err != nil {
		return out, err
	}
	defer freeReporter()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var rawExp C.ChronosLearnExperienceV2
	rawExp.struct_size = C.uint32_t(unsafe.Sizeof(rawExp))
	rawExp.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rawExp.source_kind = C.int32_t(exp.SourceKind)
	rawExp.observation_kind = C.int32_t(exp.ObservationKind)
	rawExp.spatial_scope = C.int32_t(exp.SpatialScope)
	rawExp.sensitivity = C.int32_t(exp.Sensitivity)
	rawExp.valid_ttl_sec = C.int32_t(exp.ValidTTLSec)
	rawExp.outcome_status = C.int32_t(exp.OutcomeStatus)
	rawExp.archival_policy = C.int32_t(exp.ArchivalPolicy)
	rawExp.d_hidden = C.int32_t(exp.DHidden)
	rawExp.n_tok = C.int32_t(exp.NTok)
	rawExp.epistemic_precision = C.float(exp.EpistemicPrecision)
	rawExp.source_utf8 = cSrc
	rawExp.observed_at_utc_utf8 = cObs
	rawExp.ingested_at_utc_optional_utf8 = cIng
	rawExp.event_start_utc_optional_utf8 = cEst
	rawExp.event_end_utc_optional_utf8 = cEed
	rawExp.spatial_locus_optional_utf8 = cLoc
	rawExp.modality_optional_utf8 = cMod
	rawExp.state_fingerprint_optional_utf8 = cSfp
	rawExp.episode_id_optional_utf8 = episode
	rawExp.fragment_idx = C.uint32_t(exp.FragmentIdx)
	rawExp.byte_span_start = C.uint32_t(exp.ByteSpanStart)
	rawExp.byte_span_end = C.uint32_t(exp.ByteSpanEnd)
	rawExp.receipt_source_optional_utf8 = reporter
	var pinner runtime.Pinner
	defer pinner.Unpin()
	rawExp.topic_utf8 = cTop
	rawExp.text_utf8 = cTxt
	rawExp.e0_hidden_optional = optFloatPtr(&pinner, exp.E0Hidden)
	rawExp.hm_hidden_optional = optFloatPtr(&pinner, exp.HmHidden)

	var rec C.ChronosLearnIngestReceipt
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rc := C.chronos_learn_ingest_experience_v2(s.state.ptr, &rawExp, &rec)
	if err := nativeError("chronos_learn_ingest_experience_v2", rc); err != nil {
		return out, err
	}
	return LearnIngestReceipt{
		RelationToPrior:        int32(rec.relation_to_prior),
		ActiveSlotCount:        int32(rec.active_slot_count),
		ColdRecordCount:        int32(rec.cold_record_count),
		AutonomousSwrTriggered: rec.autonomous_swr_triggered != 0,
		OriginEventID:          C.GoString(&rec.origin_event_id[0]),
		HotCognitiveDigest:     C.GoString(&rec.hot_cognitive_digest[0]),
		ColdRecordsDigest:      C.GoString(&rec.cold_records_digest[0]),
	}, nil
}

func optionalLearnRouteText(v string) (*C.char, func(), error) {
	if v == "" {
		return nil, func() {}, nil
	}
	return text(v, false)
}

func (s *LearnSession) RouteReadoutV2(query string, opts LearnRouteOptionsV2) (LearnReadoutV2Output, error) {
	var out LearnReadoutV2Output
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cQuery, freeQuery, err := text(query, false)
	if err != nil {
		return out, err
	}
	defer freeQuery()
	cVal, freeVal, err := optionalLearnRouteText(opts.ValidAtISO)
	if err != nil {
		return out, err
	}
	defer freeVal()
	cKnw, freeKnw, err := optionalLearnRouteText(opts.KnownAtISO)
	if err != nil {
		return out, err
	}
	defer freeKnw()
	cPtc, freePtc, err := optionalLearnRouteText(opts.PriorToolCall)
	if err != nil {
		return out, err
	}
	defer freePtc()
	cTob, freeTob, err := optionalLearnRouteText(opts.ToolObservation)
	if err != nil {
		return out, err
	}
	defer freeTob()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var rawOpts C.ChronosLearnRouteOptionsV2
	rawOpts.struct_size = C.uint32_t(unsafe.Sizeof(rawOpts))
	rawOpts.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rawOpts.route_mode = C.int32_t(opts.RouteMode)
	rawOpts.max_slots = C.int32_t(opts.MaxSlots)
	rawOpts.neighbor_hops = C.int32_t(opts.NeighborHops)
	rawOpts.d_hidden = C.int32_t(opts.DHidden)
	rawOpts.query_n_tok = C.int32_t(opts.QueryNTok)
	rawOpts.valid_at_iso_optional_utf8 = cVal
	rawOpts.known_at_iso_optional_utf8 = cKnw
	rawOpts.prior_tool_call_optional_utf8 = cPtc
	var pinner runtime.Pinner
	defer pinner.Unpin()
	rawOpts.tool_observation_optional_utf8 = cTob
	rawOpts.query_e0_hidden_optional = optFloatPtr(&pinner, opts.QueryE0Hidden)
	rawOpts.query_hm_hidden_optional = optFloatPtr(&pinner, opts.QueryHmHidden)

	const capBytes = 65536
	const chatBytes = 16384
	capBuf := (*C.char)(C.calloc(capBytes, 1))
	chatBuf := (*C.char)(C.calloc(chatBytes, 1))
	if capBuf == nil || chatBuf == nil {
		if capBuf != nil {
			C.free(unsafe.Pointer(capBuf))
		}
		if chatBuf != nil {
			C.free(unsafe.Pointer(chatBuf))
		}
		return out, &NativeError{"calloc", -12}
	}
	defer C.free(unsafe.Pointer(capBuf))
	defer C.free(unsafe.Pointer(chatBuf))

	slotCap := 16
	rawSlots := make([]C.ChronosLearnRoutedSlotV2, slotCap)
	for i := range rawSlots {
		rawSlots[i].struct_size = C.uint32_t(unsafe.Sizeof(rawSlots[i]))
		rawSlots[i].contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	}
	var res C.ChronosLearnReadoutResult
	res.struct_size = C.uint32_t(unsafe.Sizeof(res))
	res.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION

	rc := C.chronos_learn_route_readout_v2(
		s.state.ptr, cQuery, &rawOpts, capBuf, C.size_t(capBytes), chatBuf, C.size_t(chatBytes),
		&rawSlots[0], C.int32_t(slotCap), &res,
	)
	if err := nativeError("chronos_learn_route_readout_v2", rc); err != nil {
		return out, err
	}
	routedN := int(res.routed_slot_count)
	return LearnReadoutV2Output{
		Capsule:                    C.GoString(capBuf),
		CleanChat:                  C.GoString(chatBuf),
		RoutedSlotCount:            int32(res.routed_slot_count),
		Slots:                      copyRoutedSlotsV2(rawSlots, routedN),
		EpistemicSingleObservation: res.epistemic_single_observation != 0,
		TransientCoexistence:       res.transient_coexistence != 0,
		RehydratedNeuralTraceCount: int32(res.rehydrated_neural_trace_count),
		CapsuleSHA256:              C.GoString(&res.capsule_sha256[0]),
		HotCognitiveDigest:         C.GoString(&res.hot_cognitive_digest[0]),
		ColdRecordsDigest:          C.GoString(&res.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) RouteFederatedV2(selfSess *LearnSession, query string, opts LearnRouteOptionsV2) (LearnFederatedOutputV2, error) {
	var out LearnFederatedOutputV2
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cQuery, freeQuery, err := text(query, false)
	if err != nil {
		return out, err
	}
	defer freeQuery()
	cVal, freeVal, err := optionalLearnRouteText(opts.ValidAtISO)
	if err != nil {
		return out, err
	}
	defer freeVal()
	cKnw, freeKnw, err := optionalLearnRouteText(opts.KnownAtISO)
	if err != nil {
		return out, err
	}
	defer freeKnw()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var selfPtr *C.ChronosLearnSession
	if selfSess != nil {
		if selfSess == s {
			selfPtr = s.state.ptr
		} else if selfSess.state == nil {
			return out, ErrClosed
		} else {
			selfSess.state.mu.Lock()
			defer selfSess.state.mu.Unlock()
			if selfSess.state.ptr == nil {
				return out, ErrClosed
			}
			selfPtr = selfSess.state.ptr
		}
	}

	var rawOpts C.ChronosLearnRouteOptionsV2
	rawOpts.struct_size = C.uint32_t(unsafe.Sizeof(rawOpts))
	rawOpts.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rawOpts.route_mode = C.int32_t(opts.RouteMode)
	rawOpts.max_slots = C.int32_t(opts.MaxSlots)
	rawOpts.neighbor_hops = C.int32_t(opts.NeighborHops)
	rawOpts.valid_at_iso_optional_utf8 = cVal
	rawOpts.known_at_iso_optional_utf8 = cKnw

	const capBytes = 65536
	capBuf := (*C.char)(C.calloc(capBytes, 1))
	if capBuf == nil {
		return out, &NativeError{"calloc", -12}
	}
	defer C.free(unsafe.Pointer(capBuf))

	slotCap := 16
	rawSlots := make([]C.ChronosLearnRoutedSlotV2, slotCap)
	for i := range rawSlots {
		rawSlots[i].struct_size = C.uint32_t(unsafe.Sizeof(rawSlots[i]))
		rawSlots[i].contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	}
	var res C.ChronosLearnFederatedResultV2
	res.struct_size = C.uint32_t(unsafe.Sizeof(res))
	res.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION

	rc := C.chronos_learn_route_federated_v2(
		s.state.ptr, selfPtr, cQuery, &rawOpts, capBuf, C.size_t(capBytes), &rawSlots[0], C.int32_t(slotCap), &res,
	)
	if err := nativeError("chronos_learn_route_federated_v2", rc); err != nil {
		return out, err
	}
	return LearnFederatedOutputV2{
		Capsule:            C.GoString(capBuf),
		RoutedSlotCount:    int32(res.routed_slot_count),
		WorldSlotCount:     int32(res.world_slot_count),
		SelfSlotCount:      int32(res.self_slot_count),
		SelfOverrideActive: res.self_override_active != 0,
		Slots:              copyRoutedSlotsV2(rawSlots, int(res.routed_slot_count)),
		CapsuleSHA256:      C.GoString(&res.capsule_sha256[0]),
		WorldHotDigest:     C.GoString(&res.world_hot_digest[0]),
		WorldColdDigest:    C.GoString(&res.world_cold_digest[0]),
		SelfHotDigest:      C.GoString(&res.self_hot_digest[0]),
		SelfColdDigest:     C.GoString(&res.self_cold_digest[0]),
	}, nil
}

func (s *LearnSession) PurgeRecordsV2(req LearnPurgeRequestV2) (LearnPurgeReceiptV2, error) {
	var out LearnPurgeReceiptV2
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	optStr := func(v string) (*C.char, func(), error) {
		if v == "" {
			return nil, func() {}, nil
		}
		return text(v, false)
	}
	cOid, freeOid, err := optStr(req.OriginEventID)
	if err != nil {
		return out, err
	}
	defer freeOid()
	cTop, freeTop, err := optStr(req.TopicExact)
	if err != nil {
		return out, err
	}
	defer freeTop()
	cSrc, freeSrc, err := optStr(req.SourceExact)
	if err != nil {
		return out, err
	}
	defer freeSrc()
	cDir, freeDir, err := optStr(req.StateDir)
	if err != nil {
		return out, err
	}
	defer freeDir()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var rawReq C.ChronosLearnPurgeRequestV2
	rawReq.struct_size = C.uint32_t(unsafe.Sizeof(rawReq))
	rawReq.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rawReq.observed_start_utc_ms = C.int64_t(req.ObservedStartUTCMs)
	rawReq.observed_end_utc_ms = C.int64_t(req.ObservedEndUTCMs)
	if req.RecordTombstones {
		rawReq.record_tombstones = 1
	}
	if req.PruneUnleasedOldGenerations {
		rawReq.prune_unleased_old_generations = 1
	}
	rawReq.origin_event_id_optional_utf8 = cOid
	rawReq.topic_exact_optional_utf8 = cTop
	rawReq.source_exact_optional_utf8 = cSrc
	rawReq.state_dir_optional_utf8 = cDir
	rawReq.scope = C.int32_t(req.Scope)

	var rec C.ChronosLearnPurgeReceiptV2
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rc := C.chronos_learn_purge_records_v2(s.state.ptr, &rawReq, &rec)
	if err := nativeError("chronos_learn_purge_records_v2", rc); err != nil {
		return out, err
	}
	return LearnPurgeReceiptV2{
		PurgedHotSlots:             int32(rec.purged_hot_slots),
		PurgedPendingSlots:         int32(rec.purged_pending_slots),
		PurgedColdRecords:          int32(rec.purged_cold_records),
		PurgedHindsightRecords:     int32(rec.purged_hindsight_records),
		PurgedOmegaRecords:         int32(rec.purged_omega_records),
		DirtyColdPagesRewritten:    int32(rec.dirty_cold_pages_rewritten),
		TombstonesRecorded:         int32(rec.tombstones_recorded),
		CommittedGenerationID:      int32(rec.committed_generation_id),
		OldGenerationFilesUnlinked: int32(rec.old_generation_files_unlinked),
		HotBytes:                   uint64(rec.hot_bytes),
		ColdBytes:                  uint64(rec.cold_bytes),
		HotSHA256:                  C.GoString(&rec.hot_sha256[0]),
		ColdSHA256:                 C.GoString(&rec.cold_sha256[0]),
		HotCognitiveDigest:         C.GoString(&rec.hot_cognitive_digest[0]),
		ColdRecordsDigest:          C.GoString(&rec.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) ReplayReembedV2(
	maxReembedRecords, callbackDVec int32,
	cb LearnReembedCallbackV2,
	clue, nowUtcISO string,
	idlePhaseLevel int32,
) (LearnReembedReceiptV2, error) {
	var out LearnReembedReceiptV2
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	var cClue, cNow *C.char
	if clue != "" {
		var freeClue func()
		var err error
		cClue, freeClue, err = text(clue, false)
		if err != nil {
			return out, err
		}
		defer freeClue()
	}
	if nowUtcISO != "" {
		var freeNow func()
		var err error
		cNow, freeNow, err = text(nowUtcISO, false)
		if err != nil {
			return out, err
		}
		defer freeNow()
	}

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var handlePtr unsafe.Pointer
	var fnPtr C.ChronosLearnReembedCallbackV2Fn
	if cb != nil {
		h := cgo.NewHandle(cb)
		defer h.Delete()
		handlePtr = unsafe.Pointer(&h)
		fnPtr = C.ChronosLearnReembedCallbackV2Fn(C.chronosGoReembedCallbackV2)
	}
	var rec C.ChronosLearnReembedReceiptV2
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rc := C.chronos_learn_replay_reembed_v2(
		s.state.ptr,
		C.int32_t(maxReembedRecords),
		C.int32_t(callbackDVec),
		fnPtr,
		handlePtr,
		cClue,
		cNow,
		C.int32_t(idlePhaseLevel),
		&rec,
	)
	if err := nativeError("chronos_learn_replay_reembed_v2", rc); err != nil {
		return out, err
	}
	return LearnReembedReceiptV2{
		UpgradedHotCount:        int32(rec.upgraded_hot_count),
		UpgradedColdCount:       int32(rec.upgraded_cold_count),
		RemainingPlaneA1Count:   int32(rec.remaining_plane_a1_count),
		ReinterpretedColdCount:  int32(rec.reinterpreted_cold_count),
		ConsolidatedSlotCount:   int32(rec.consolidated_slot_count),
		DirtyColdPagesRewritten: int32(rec.dirty_cold_pages_rewritten),
		HotCognitiveDigest:      C.GoString(&rec.hot_cognitive_digest[0]),
		ColdRecordsDigest:       C.GoString(&rec.cold_records_digest[0]),
	}, nil
}

func (s *LearnSession) MergeRetainedBranchV2(headStateDir, branchStateDir, targetMergedStateDir string) (LearnMergeReceiptV2, error) {
	var out LearnMergeReceiptV2
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cHead, freeHead, err := text(headStateDir, false)
	if err != nil {
		return out, err
	}
	defer freeHead()
	cBranch, freeBranch, err := text(branchStateDir, false)
	if err != nil {
		return out, err
	}
	defer freeBranch()
	cTarget, freeTarget, err := text(targetMergedStateDir, false)
	if err != nil {
		return out, err
	}
	defer freeTarget()

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var rec C.ChronosLearnMergeReceiptV2
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_V2_VERSION
	rc := C.chronos_learn_zk_merge_retained_branch_v2(s.state.ptr, cHead, cBranch, cTarget, &rec)
	if err := nativeError("chronos_learn_zk_merge_retained_branch_v2", rc); err != nil {
		return out, err
	}
	return LearnMergeReceiptV2{
		MergedGenerationID:       int32(rec.merged_generation_id),
		ActiveSlotCount:          int32(rec.active_slot_count),
		ColdRecordCount:          int32(rec.cold_record_count),
		DedupedEventCount:        int32(rec.deduped_event_count),
		TombstoneSuppressedCount: int32(rec.tombstone_suppressed_count),
		HotBytes:                 uint64(rec.hot_bytes),
		ColdBytes:                uint64(rec.cold_bytes),
		HotSHA256:                C.GoString(&rec.hot_sha256[0]),
		ColdSHA256:               C.GoString(&rec.cold_sha256[0]),
		HotCognitiveDigest:       C.GoString(&rec.hot_cognitive_digest[0]),
		ColdRecordsDigest:        C.GoString(&rec.cold_records_digest[0]),
	}, nil
}

func DevicePublicKey(keystoreDir string) (string, error) {
	var cKs *C.char
	if keystoreDir != "" {
		ptr, freeKs, err := text(keystoreDir, false)
		if err != nil {
			return "", err
		}
		defer freeKs()
		cKs = ptr
	}
	var buf [128]C.char
	rc := C.chronos_learn_device_get_or_create_pubkey(cKs, &buf[0], C.size_t(len(buf)))
	if err := nativeError("chronos_learn_device_get_or_create_pubkey", rc); err != nil {
		return "", err
	}
	return C.GoString(&buf[0]), nil
}

func (s *LearnSession) ExportBundle(stateDir, bundleOutPath, passphrase, recipientDevicePubkey string) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	cOut, freeOut, err := text(bundleOutPath, false)
	if err != nil {
		return err
	}
	defer freeOut()

	var cDir *C.char
	if stateDir != "" {
		ptr, freeDir, err := text(stateDir, false)
		if err != nil {
			return err
		}
		defer freeDir()
		cDir = ptr
	}
	var cPass *C.char
	if passphrase != "" {
		ptr, freePass, err := text(passphrase, false)
		if err != nil {
			return err
		}
		defer freePass()
		cPass = ptr
	}
	var cPeer *C.char
	if recipientDevicePubkey != "" {
		ptr, freePeer, err := text(recipientDevicePubkey, false)
		if err != nil {
			return err
		}
		defer freePeer()
		cPeer = ptr
	}

	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	rc := C.chronos_learn_export_portable_bundle(s.state.ptr, cDir, cOut, cPass, cPeer)
	return nativeError("chronos_learn_export_portable_bundle", rc)
}

func ImportBundle(bundlePath, targetStateDir, passphrase, keystoreDir string) (*LearnPersistenceReceipt, error) {
	cBundle, freeBundle, err := text(bundlePath, false)
	if err != nil {
		return nil, err
	}
	defer freeBundle()
	cTarget, freeTarget, err := text(targetStateDir, false)
	if err != nil {
		return nil, err
	}
	defer freeTarget()

	var cPass *C.char
	if passphrase != "" {
		ptr, freePass, err := text(passphrase, false)
		if err != nil {
			return nil, err
		}
		defer freePass()
		cPass = ptr
	}
	var cKs *C.char
	if keystoreDir != "" {
		ptr, freeKs, err := text(keystoreDir, false)
		if err != nil {
			return nil, err
		}
		defer freeKs()
		cKs = ptr
	}

	var rec C.ChronosLearnPersistenceReceipt
	rec.struct_size = C.uint32_t(unsafe.Sizeof(rec))
	rec.contract_version = C.CHRONOS_LEARN_ABI_VERSION
	rc := C.chronos_learn_import_portable_bundle(cBundle, cTarget, cPass, cKs, &rec)
	if err := nativeError("chronos_learn_import_portable_bundle", rc); err != nil {
		return nil, err
	}
	return &LearnPersistenceReceipt{
		GenerationID:     int32(rec.generation_id),
		HotSchemaVersion: int32(rec.hot_schema_version),
		RolledBack:       rec.rolled_back != 0,
		HotBytes:         uint64(rec.hot_bytes),
		ColdBytes:        uint64(rec.cold_bytes),
		HotSHA256:        C.GoString(&rec.hot_sha256[0]),
		ColdSHA256:       C.GoString(&rec.cold_sha256[0]),
	}, nil
}
