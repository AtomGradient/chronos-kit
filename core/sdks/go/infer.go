// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#include <stdlib.h>
#include "chronos_infer.h"
*/
import "C"

import (
	"sync"
	"unsafe"
)

const (
	InferBackendAuto       int32 = 0
	InferBackendAppleMetal int32 = 1
	InferBackendCpuSimd    int32 = 2
	InferBackendOpenVino   int32 = 3

	InferColockCompat   int32 = 0
	InferColockRequired int32 = 1
)

// InferConfig configures a standalone Chronos Infer SDK session (default unlocked COMPAT=0).
type InferConfig struct {
	ModelPath               string
	V9rkPath                string
	MaxSeqTokens            int32
	MaxRehydrateMemoEntries int32
	BackendPreference       int32
	ColockEnforcementMode   int32
}

// InferSamplingConfig configures autoregressive sampling on InferSession.
type InferSamplingConfig struct {
	Temperature     float32
	TopP            float32
	TopK            int32
	RepeatPenalty   float32
	HasSeed         bool
	Seed            uint64
	DisableThinking *bool // nil selects backend and environment defaults
}

// InferSessionInfo describes hardware family, backend, and model geometry of an open InferSession.
type InferSessionInfo struct {
	HardwareFamily         int32
	ActiveBackend          int32
	ColockEnforcementMode  int32
	ModelFamily            int32
	HiddenSize             int32
	NumLayers              int32
	VocabSize              int32
	MaxSeqTokens           int32
	HasV9rkBridge          bool
	GpuBackendActive       bool
	V9rkBytes              uint64
	PeakRssBytes           uint64
	BackendName            string
	DeviceName             string
	ModelFingerprintSHA256 string
}

// InferOutput captures generated UTF-8 text and latency/throughput telemetry.
type InferOutput struct {
	Text               string
	PromptTokens       int32
	GeneratedTokens    int32
	MemoHit            bool
	PrefillMs          float64
	DecodeMs           float64
	TotalMs            float64
	DecodeTokensPerSec float64
	PeakRssBytes       uint64
	FinishReason       string
	BackendName        string
	DeviceName         string
}

type inferState struct {
	mu  sync.Mutex
	ptr *C.ChronosInferSession
}

// InferSession binds one standalone native ChronosInferSession.
type InferSession struct {
	state *inferState
}

func InferABIVersion() uint32 {
	return uint32(C.chronos_infer_abi_version())
}

func InferDefaultColockMode() int32 {
	return int32(C.chronos_infer_default_colock_mode())
}

func InferHardwareFamily() string {
	code := C.chronos_infer_detect_hardware_family()
	p := C.chronos_infer_hardware_family_name(code)
	if p == nil {
		return "unknown"
	}
	return C.GoString(p)
}

func NewInferSession(cfg InferConfig) (*InferSession, error) {
	cModel, freeModel, err := text(cfg.ModelPath, false)
	if err != nil {
		return nil, err
	}
	defer freeModel()

	var cV9rk *C.char
	if cfg.V9rkPath != "" {
		var freeV9rk func()
		cV9rk, freeV9rk, err = text(cfg.V9rkPath, false)
		if err != nil {
			return nil, err
		}
		defer freeV9rk()
	}

	var rawCfg C.ChronosInferConfig
	C.chronos_infer_config_init_default(&rawCfg)
	rawCfg.model_path_utf8 = cModel
	rawCfg.v9rk_path_optional_utf8 = cV9rk
	if cfg.MaxSeqTokens > 0 {
		rawCfg.max_seq_tokens = C.int32_t(cfg.MaxSeqTokens)
	}
	if cfg.MaxRehydrateMemoEntries > 0 {
		rawCfg.max_rehydrate_memo_entries = C.int32_t(cfg.MaxRehydrateMemoEntries)
	}
	rawCfg.backend_preference = C.int32_t(cfg.BackendPreference)
	rawCfg.colock_enforcement_mode = C.int32_t(cfg.ColockEnforcementMode)

	var rawPtr *C.ChronosInferSession
	rc := C.chronos_infer_session_create(&rawCfg, &rawPtr)
	if err := nativeError("chronos_infer_session_create", rc); err != nil {
		return nil, err
	}
	if rawPtr == nil {
		return nil, &NativeError{"chronos_infer_session_create", -2}
	}
	return &InferSession{state: &inferState{ptr: rawPtr}}, nil
}

func (s *InferSession) Close() error {
	if s == nil || s.state == nil {
		return nil
	}
	s.Cancel()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr != nil {
		C.chronos_infer_session_destroy(s.state.ptr)
		s.state.ptr = nil
	}
	return nil
}

func (s *InferSession) Cancel() {
	if s == nil || s.state == nil {
		return
	}
	s.state.mu.Lock()
	p := s.state.ptr
	s.state.mu.Unlock()
	if p != nil {
		C.chronos_infer_session_request_cancel(p)
	}
}

func (s *InferSession) Reset(clearMemo bool) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	flag := C.int32_t(0)
	if clearMemo {
		flag = 1
	}
	return nativeError("chronos_infer_session_reset", C.chronos_infer_session_reset(s.state.ptr, flag))
}

func (s *InferSession) AttachV9rk(v9rkPath string) (int32, int32, error) {
	if s == nil || s.state == nil {
		return 0, 0, ErrClosed
	}
	cPath, freePath, err := text(v9rkPath, false)
	if err != nil {
		return 0, 0, err
	}
	defer freePath()
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return 0, 0, ErrClosed
	}
	var dEm, dModel C.int32_t
	rc := C.chronos_infer_session_attach_v9rk(s.state.ptr, cPath, &dEm, &dModel)
	if err := nativeError("chronos_infer_session_attach_v9rk", rc); err != nil {
		return 0, 0, err
	}
	return int32(dEm), int32(dModel), nil
}

func (s *InferSession) ConfigureSampling(cfg InferSamplingConfig) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return ErrClosed
	}
	var raw C.ChronosInferSamplingConfig
	C.chronos_infer_sampling_init_default(&raw)
	raw.temperature = C.float(cfg.Temperature)
	raw.top_p = C.float(cfg.TopP)
	raw.top_k = C.int32_t(cfg.TopK)
	raw.repeat_penalty = C.float(cfg.RepeatPenalty)
	if cfg.DisableThinking != nil {
		if *cfg.DisableThinking {
			raw.disable_thinking = C.CHRONOS_INFER_THINKING_DISABLED
		} else {
			raw.disable_thinking = C.CHRONOS_INFER_THINKING_ENABLED
		}
	}
	if cfg.HasSeed {
		raw.has_seed = 1
		raw.seed = C.uint64_t(cfg.Seed)
	}
	return nativeError("chronos_infer_session_configure_sampling", C.chronos_infer_session_configure_sampling(s.state.ptr, &raw))
}

func (s *InferSession) Info() (InferSessionInfo, error) {
	var out InferSessionInfo
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	s.state.mu.Lock()
	defer s.state.mu.Unlock()
	if s.state.ptr == nil {
		return out, ErrClosed
	}
	var raw C.ChronosInferSessionInfo
	raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
	raw.contract_version = C.CHRONOS_INFER_ABI_VERSION
	if err := nativeError("chronos_infer_session_get_info", C.chronos_infer_session_get_info(s.state.ptr, &raw)); err != nil {
		return out, err
	}
	out = InferSessionInfo{
		HardwareFamily:         int32(raw.hardware_family),
		ActiveBackend:          int32(raw.active_backend),
		ColockEnforcementMode:  int32(raw.colock_enforcement_mode),
		ModelFamily:            int32(raw.model_family),
		HiddenSize:             int32(raw.hidden_size),
		NumLayers:              int32(raw.num_layers),
		VocabSize:              int32(raw.vocab_size),
		MaxSeqTokens:           int32(raw.max_seq_tokens),
		HasV9rkBridge:          raw.has_v9rk_bridge != 0,
		GpuBackendActive:       raw.gpu_backend_active != 0,
		V9rkBytes:              uint64(raw.v9rk_bytes),
		PeakRssBytes:           uint64(raw.peak_rss_bytes),
		BackendName:            C.GoString(&raw.backend_name[0]),
		DeviceName:             C.GoString(&raw.device_name[0]),
		ModelFingerprintSHA256: C.GoString(&raw.model_fingerprint_sha256[0]),
	}
	return out, nil
}

func (s *InferSession) Generate(prompt string, maxNewTokens int32) (InferOutput, error) {
	var out InferOutput
	if s == nil || s.state == nil {
		return out, ErrClosed
	}
	cPrompt, freePrompt, err := text(prompt, false)
	if err != nil {
		return out, err
	}
	defer freePrompt()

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

	var res C.ChronosInferResult
	res.struct_size = C.uint32_t(unsafe.Sizeof(res))
	res.contract_version = C.CHRONOS_INFER_ABI_VERSION
	rc := C.chronos_infer_session_generate(
		s.state.ptr,
		cPrompt,
		C.int32_t(maxNewTokens),
		nil,
		nil,
		buf,
		C.size_t(bufCap),
		&res,
	)
	if err := nativeError("chronos_infer_session_generate", rc); err != nil {
		return out, err
	}
	return InferOutput{
		Text:               C.GoString(buf),
		PromptTokens:       int32(res.prompt_tokens),
		GeneratedTokens:    int32(res.generated_tokens),
		MemoHit:            res.memo_hit != 0,
		PrefillMs:          float64(res.prefill_ms),
		DecodeMs:           float64(res.decode_ms),
		TotalMs:            float64(res.total_ms),
		DecodeTokensPerSec: float64(res.decode_tokens_per_sec),
		PeakRssBytes:       uint64(res.peak_rss_bytes),
		FinishReason:       C.GoString(&res.finish_reason[0]),
		BackendName:        C.GoString(&res.backend_name[0]),
		DeviceName:         C.GoString(&res.device_name[0]),
	}, nil
}
