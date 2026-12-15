// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

// Package chronos binds the native V9 learning runtime and its cloud client.
// Persistence, recovery, routing and learning execute in the native runtime.
package chronos

/*
#cgo CFLAGS: -I${SRCDIR}/../../native/runtime/include -I${SRCDIR}/../../native/chronos_v9_core/include -I${SRCDIR}/../../native/inference/include
#cgo LDFLAGS: -lv9_native_runtime
#cgo darwin LDFLAGS: -lc++ -framework Accelerate -framework CoreFoundation -framework CoreGraphics -framework Foundation -framework ImageIO -framework Metal -framework QuartzCore -framework Security
#cgo linux LDFLAGS: -lstdc++ -lm -ldl -lpthread
#cgo windows LDFLAGS: -lstdc++ -lpsapi -lcrypt32 -lbcrypt
#include <stdlib.h>
#include "v9_native_runtime.h"
#include "v9_sovereign_contract.h"
*/
import "C"

import (
	"encoding/json"
	"errors"
	"fmt"
	"reflect"
	"strings"
	"sync"
	"unicode/utf8"
	"unsafe"
)

var ErrClosed = errors.New("V9 runtime is closed")

// NativeError preserves the native failure code without including input data.
type NativeError struct {
	Operation string
	Code      int32
}

func (e *NativeError) Error() string { return fmt.Sprintf("V9 %s failed (%d)", e.Operation, e.Code) }
func nativeError(op string, rc C.int32_t) error {
	if rc == 0 {
		return nil
	}
	return &NativeError{op, int32(rc)}
}

// Config requires explicit owner credentials and an exact export/runtime contract.
// Zero dimensions select the native SDK defaults (1024 raw, 256 model features).
type Config struct {
	RawDimension, ModelDimension       int32
	ProjectionKey, SketchKey, OwnerKey string
	VersionContract                    []byte
}

type runtimeState struct {
	mu  sync.Mutex
	ptr *C.V9NativeRuntime
}

// Runtime owns one native handle. Copies share ownership; Close is idempotent
// and waits for admitted synchronous operations. Call Close explicitly.
type Runtime struct{ state *runtimeState }

// text allocates only native memory; the native call never retains Go pointers.
func text(value string, allowEmpty bool) (*C.char, func(), error) {
	if (!allowEmpty && value == "") || !utf8.ValidString(value) || strings.ContainsRune(value, 0) {
		return nil, nil, &NativeError{"UTF-8 argument", -22}
	}
	p := C.CString(value)
	return p, func() { C.free(unsafe.Pointer(p)) }, nil
}

func texts(values ...string) ([]*C.char, func(), error) {
	ptrs := make([]*C.char, 0, len(values))
	clean := func() {
		for i, p := range ptrs {
			C.v9_sovereign_secure_zeroize(unsafe.Pointer(p), C.size_t(len(values[i])))
			C.free(unsafe.Pointer(p))
		}
	}
	for _, value := range values {
		p, _, err := text(value, false)
		if err != nil {
			clean()
			return nil, nil, err
		}
		ptrs = append(ptrs, p)
	}
	return ptrs, clean, nil
}

// New creates a standalone learning runtime with no model or accelerator asset.
func New(cfg Config) (*Runtime, error) {
	contract, freeContract, err := text(string(cfg.VersionContract), false)
	if err != nil {
		return nil, err
	}
	defer freeContract()
	if err = nativeError("version contract", C.v9_sovereign_validate_version_manifest_json(contract, nil)); err != nil {
		return nil, err
	}
	var actual [2048]C.char
	if err = nativeError("runtime version", C.v9_sovereign_format_version_manifest_json(&actual[0], C.size_t(len(actual)))); err != nil {
		return nil, err
	}
	var expectedJSON, actualJSON any
	if json.Unmarshal(cfg.VersionContract, &expectedJSON) != nil || json.Unmarshal([]byte(C.GoString(&actual[0])), &actualJSON) != nil || !reflect.DeepEqual(expectedJSON, actualJSON) {
		return nil, &NativeError{"exact version contract", -426}
	}
	keys, freeKeys, err := texts(cfg.ProjectionKey, cfg.SketchKey, cfg.OwnerKey)
	if err != nil {
		return nil, err
	}
	defer freeKeys()
	if cfg.RawDimension == 0 {
		cfg.RawDimension = 1024
	}
	if cfg.ModelDimension == 0 {
		cfg.ModelDimension = 256
	}
	p := C.v9_runtime_create(nil, C.int32_t(cfg.RawDimension), C.int32_t(cfg.ModelDimension), 512, 0, keys[0], keys[1], keys[2])
	if p == nil {
		return nil, &NativeError{"create learning runtime", -2}
	}
	return &Runtime{&runtimeState{ptr: p}}, nil
}

func (r *Runtime) withHandle(fn func(*C.V9NativeRuntime) error) error {
	if r == nil || r.state == nil {
		return ErrClosed
	}
	r.state.mu.Lock()
	defer r.state.mu.Unlock()
	if r.state.ptr == nil {
		return ErrClosed
	}
	return fn(r.state.ptr)
}

func (r *Runtime) Close() error {
	if r == nil || r.state == nil {
		return nil
	}
	r.state.mu.Lock()
	defer r.state.mu.Unlock()
	if r.state.ptr != nil {
		C.v9_runtime_destroy(r.state.ptr)
		r.state.ptr = nil
	}
	return nil
}

// Status describes native cognition and durable lifecycle, not model quality.
type Status struct {
	Health, Migration, Generation, HotSlots, ColdRecords, Step int32
	StateVersion, CognitionEpoch                               uint64
	RolledBack                                                 bool
	HotDigest, ColdDigest, CommittedHotHash, CommittedColdHash string
}

func lifecycleStatus(s *C.V9StateLifecycleStatus) Status {
	return Status{
		Health: int32(s.lifecycle_health), Migration: int32(s.migration_status), Generation: int32(s.current_generation_id),
		HotSlots: int32(s.active_hot_slots), ColdRecords: int32(s.cold_record_count), Step: int32(s.step_counter),
		StateVersion: uint64(s.state_step_version), CognitionEpoch: uint64(s.cognition_epoch), RolledBack: s.last_load_rolled_back != 0,
		HotDigest: C.GoString(&s.hot_cognitive_digest_sha256[0]), ColdDigest: C.GoString(&s.cold_records_digest_sha256[0]),
		CommittedHotHash: C.GoString(&s.last_committed_hot_sha256[0]), CommittedColdHash: C.GoString(&s.last_committed_cold_sha256[0]),
	}
}

func (r *Runtime) Status() (out Status, err error) {
	err = r.withHandle(func(p *C.V9NativeRuntime) error {
		s := C.V9StateLifecycleStatus{struct_size: C.sizeof_V9StateLifecycleStatus, contract_version: 1}
		if e := nativeError("lifecycle status", C.v9_runtime_get_lifecycle_status(p, &s)); e != nil {
			return e
		}
		out = lifecycleStatus(&s)
		return nil
	})
	return
}

// OpenState delegates bootstrap, validation, migration status and rollback to
// T-01's native state machine. Recovery from the previous generation is opt-in.
func (r *Runtime) OpenState(directory string, allowRollback bool) (out Status, err error) {
	dir, free, err := text(directory, false)
	if err != nil {
		return out, err
	}
	defer free()
	err = r.withHandle(func(p *C.V9NativeRuntime) error {
		s := C.V9StateLifecycleStatus{struct_size: C.sizeof_V9StateLifecycleStatus, contract_version: 1}
		var rollback C.int32_t
		if allowRollback {
			rollback = 1
		}
		if e := nativeError("open state", C.v9_runtime_open_or_recover_state_dir(p, dir, rollback, &s)); e != nil {
			return e
		}
		out = lifecycleStatus(&s)
		return nil
	})
	return
}

type Event struct {
	Source, Timestamp, Topic, Text string
	FeatureRows                    int32 // 0 uses 4; otherwise 1..64, matching the existing thin SDK.
}
type Transaction struct {
	Committed                                                             bool
	Generation, Relation, Reinterpreted, IndependentSupport, TotalReplays int32
	StateVersion                                                          uint64
	HotHash, ColdHash                                                     string
}

// Learn applies an event and durably saves the next H/C generation atomically.
func (r *Runtime) Learn(directory string, event Event) (Transaction, error) {
	return r.transact(directory, event, false)
}

// Reinterpret applies a new clue to old experiences and atomically saves H/C.
func (r *Runtime) Reinterpret(directory string, clue Event) (Transaction, error) {
	return r.transact(directory, clue, true)
}

func (r *Runtime) transact(directory string, event Event, reinterpret bool) (out Transaction, err error) {
	if event.FeatureRows == 0 {
		event.FeatureRows = 4
	}
	if event.FeatureRows < 1 || event.FeatureRows > 64 {
		return out, &NativeError{"feature rows", -22}
	}
	args, free, err := texts(directory, event.Source, event.Timestamp, event.Topic, event.Text)
	if err != nil {
		return out, err
	}
	defer free()
	err = r.withHandle(func(p *C.V9NativeRuntime) error {
		t := C.V9LearningTransactionResult{struct_size: C.sizeof_V9LearningTransactionResult, contract_version: 1}
		var rc C.int32_t
		if reinterpret {
			rc = C.v9_runtime_transact_reinterpret_clue(p, args[0], args[1], args[2], args[3], args[4], C.int32_t(event.FeatureRows), 0, &t)
		} else {
			rc = C.v9_runtime_transact_learn_event(p, args[0], args[1], args[2], args[3], args[4], C.int32_t(event.FeatureRows), 0, &t)
		}
		if e := nativeError("learning transaction", rc); e != nil {
			return e
		}
		out = Transaction{Committed: t.committed != 0, Generation: int32(t.generation_id), Relation: int32(t.relation_code),
			Reinterpreted: int32(t.reinterpreted_count), IndependentSupport: int32(t.independent_support_count), TotalReplays: int32(t.total_replay_count),
			StateVersion: uint64(t.state_step_version), HotHash: C.GoString(&t.committed_hot_sha256[0]), ColdHash: C.GoString(&t.committed_cold_sha256[0])}
		return nil
	})
	return
}

type Query struct {
	Text, ValidAt, KnownAt string // Empty times use the native NOW convention.
	RouteMode              int32  // Native modes 0..2; no Go-side routing rules.
	MaxCapsuleBytes        uint32 // 0 uses 256 KiB; explicit budgets allow 1 byte through 16 MiB.
}
type ReadPlan struct {
	StateVersion                                uint64
	Generation, RoutedSlots                     int32
	Capsule, CapsuleHash, HotDigest, ColdDigest string
}

// Plan returns actual native memory routing, not a model-generated answer.
// Insufficient output budget returns native -28; the capsule is never truncated.
func (r *Runtime) Plan(q Query) (out ReadPlan, err error) {
	if q.RouteMode < 0 || q.RouteMode > 2 {
		return out, &NativeError{"route mode", -22}
	}
	if q.MaxCapsuleBytes == 0 {
		q.MaxCapsuleBytes = 256 << 10
	}
	if q.MaxCapsuleBytes > 16<<20 {
		return out, &NativeError{"capsule budget", -22}
	}
	if q.ValidAt == "" {
		q.ValidAt = "NOW"
	}
	if q.KnownAt == "" {
		q.KnownAt = "NOW"
	}
	args, free, err := texts(q.Text, q.ValidAt, q.KnownAt)
	if err != nil {
		return out, err
	}
	defer free()
	err = r.withHandle(func(p *C.V9NativeRuntime) error {
		var plan C.V9ReadPlan
		buf := make([]C.char, int(q.MaxCapsuleBytes))
		if e := nativeError("read plan", C.v9_runtime_build_read_plan_with_buffer(p, args[0], C.int32_t(q.RouteMode), args[1], args[2], &plan, &buf[0], C.size_t(len(buf)))); e != nil {
			return e
		}
		out = ReadPlan{StateVersion: uint64(plan.state_step_version), Generation: int32(plan.generation_id), RoutedSlots: int32(plan.routed_slot_count),
			Capsule: C.GoString(&buf[0]), CapsuleHash: C.GoString(&plan.capsule_sha256[0]), HotDigest: C.GoString(&plan.hot_cognitive_digest[0]), ColdDigest: C.GoString(&plan.cold_records_digest[0])}
		return nil
	})
	return
}
