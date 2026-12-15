// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#cgo CFLAGS: -I${SRCDIR}/../../client/include
#cgo darwin LDFLAGS: -framework Security
#include "chronos_v9_client.h"
#include "chronos_v9_sdk_bridge.h"
*/
import "C"

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/url"
	"os"
	"strings"
	"sync"
	"time"
	"unsafe"
)

// SyncConfig identifies a single authorized space device. The caller provisions
// the enrolled device's credential and local signing key independently.
type SyncConfig struct {
	SpaceID              string `json:"space_id"`
	LineageID            string `json:"lineage_id"`
	DeviceID             string `json:"device_id"`
	SigningKeySHA256     string `json:"device_signing_pubkey_sha256"`
	SignatureSuite       string `json:"signature_suite"`
	InitialKeyGeneration int32  `json:"initial_key_generation,omitempty"`
	Credential           string `json:"-"`
	SigningPrivateHex    string `json:"-"`
}

// StateAccess supplies local-only credentials and dimensions for H/C transfer.
type StateAccess struct {
	Directory                          string
	RawDimension, ModelDimension       int32
	ProjectionKey, SketchKey, OwnerKey string
}

// IssuerKey is obtained from the user's trusted device roster.
type IssuerKey struct {
	SHA256    string
	PublicKey string // canonical base64url
}

type spaceState struct {
	mu     sync.Mutex
	ptr    *C.ChronosV9SyncClient
	cloud  *Cloud
	config SyncConfig
}

// SpaceSync owns one native sync store. Copies share ownership. The caller
// provides exclusive process ownership of the store directory.
type SpaceSync struct{ state *spaceState }

func privateDir(dir string) error {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return &NativeError{"open cloud store directory", -2}
	}
	st, err := os.Lstat(dir)
	if err != nil || !st.IsDir() || st.Mode().Perm()&0077 != 0 {
		return &NativeError{"cloud store directory permissions", -403}
	}
	return nil
}

func validID(prefix, value string) bool {
	return strings.HasPrefix(value, prefix+"_") && opaqueID.MatchString(value)
}

func checkWire(data []byte) error {
	p, free, err := text(string(data), false)
	if err != nil {
		return err
	}
	defer free()
	return nativeError("cloud JSON", C.chronos_v9_client_verify_outbound_wire_json(p))
}

// OpenSpaceSync opens the native outbox without making any network requests.
func OpenSpaceSync(cloud *Cloud, directory string, cfg SyncConfig) (*SpaceSync, error) {
	if cloud == nil || cloud.client == nil || !validID("spc", cfg.SpaceID) || !validID("dev", cfg.DeviceID) ||
		!lineageID.MatchString(cfg.LineageID) || !tokenValue.MatchString(cfg.Credential) ||
		!hexDigest.MatchString(cfg.SigningPrivateHex) {
		return nil, &NativeError{"space sync configuration", -22}
	}
	p, freeDir, err := text(directory, false)
	if err != nil {
		return nil, err
	}
	defer freeDir()
	body, err := json.Marshal(cfg)
	if err != nil {
		return nil, &NativeError{"space sync configuration", -22}
	}
	cfgJSON, freeJSON, err := text(string(body), false)
	if err != nil {
		return nil, err
	}
	defer freeJSON()
	if err := privateDir(directory); err != nil {
		return nil, err
	}
	state := &spaceState{cloud: cloud, config: cfg}
	err = nativeError("open space sync store", C.chronos_v9_sdk_sync_open_json(p, cfgJSON, &state.ptr))
	if err != nil {
		return nil, err
	}
	return &SpaceSync{state}, nil
}

func (s *SpaceSync) Close() {
	if s == nil || s.state == nil {
		return
	}
	state := s.state
	state.mu.Lock()
	defer state.mu.Unlock()
	if state.ptr != nil {
		C.chronos_v9_sdk_sync_close(state.ptr)
		state.ptr = nil
		state.config = SyncConfig{}
	}
}

func (s *SpaceSync) use(fn func(*spaceState) error) error {
	if s == nil || s.state == nil {
		return ErrClosed
	}
	state := s.state
	state.mu.Lock()
	defer state.mu.Unlock()
	if state.ptr == nil {
		return ErrClosed
	}
	return fn(state)
}

func (s *spaceState) path() string { return "/v1/spaces/" + s.config.SpaceID }

func (s *spaceState) headers() http.Header {
	h := make(http.Header)
	h.Set("Chronos-Space-Authorization", s.config.Credential)
	return h
}

type stagedUpload struct {
	HotPath     string `json:"staged_hot_path"`
	ColdPath    string `json:"staged_cold_path"`
	HotSHA256   string `json:"hot_ciphertext_sha256"`
	ColdSHA256  string `json:"cold_ciphertext_sha256"`
	HotBytes    int64  `json:"hot_bytes"`
	ColdBytes   int64  `json:"cold_bytes"`
	Idempotency string `json:"idempotency_key"`
}

// SyncCommit reports the native receipt outcome, including retained branches.
type SyncCommit struct {
	VersionID           string `json:"version_id"`
	HeadVersionID       string `json:"head_version_id"`
	AdvancedHead        bool   `json:"advanced_head"`
	RetainedBranch      bool   `json:"retained_branch"`
	UsedCiphertextBytes uint64 `json:"used_ciphertext_bytes"`
}

func (s *spaceState) uploadObject(ctx context.Context, localPath, digest string, size int64) error {
	f, err := os.Open(localPath)
	if err != nil {
		return &NativeError{"open staged ciphertext", -2}
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Size() != size {
		return &NativeError{"staged ciphertext length", -403}
	}
	hash := sha256.New()
	if length, err := io.Copy(hash, io.LimitReader(f, size+1)); err != nil || length != size ||
		hex.EncodeToString(hash.Sum(nil)) != digest {
		return &NativeError{"staged ciphertext digest", -403}
	}
	if _, err := f.Seek(0, io.SeekStart); err != nil {
		return &NativeError{"reopen staged ciphertext stream", -2}
	}
	h := s.headers()
	h.Set("Content-Type", "application/octet-stream")
	_, err = s.cloud.request(ctx, http.MethodPut, s.path()+"/objects/"+digest, h, f, size, controlLimit)
	return err
}

// Push uploads an immutable native H/C snapshot and applies its commit receipt.
// Retrying the same generation uses the native durable outbox.
func (s *SpaceSync) Push(ctx context.Context, local StateAccess, now time.Time) (out SyncCommit, err error) {
	err = s.use(func(s *spaceState) error {
		if err := ctx.Err(); err != nil {
			return err
		}
		args, free, err := texts(local.Directory, local.ProjectionKey, local.SketchKey, local.OwnerKey, s.config.SigningPrivateHex)
		if err != nil {
			return err
		}
		defer free()
		var summary, manifest [8192]C.char
		rc := C.chronos_v9_sdk_sync_stage_local(s.ptr, args[0], C.int32_t(local.RawDimension), C.int32_t(local.ModelDimension),
			args[1], args[2], args[3], C.int64_t(now.Unix()), args[4], &summary[0], C.size_t(len(summary)), &manifest[0], C.size_t(len(manifest)))
		if err := nativeError("stage H/C sync", rc); err != nil {
			return err
		}
		var staged stagedUpload
		if err := json.Unmarshal([]byte(C.GoString(&summary[0])), &staged); err != nil ||
			!hexDigest.MatchString(staged.HotSHA256) || !hexDigest.MatchString(staged.ColdSHA256) ||
			staged.HotBytes < C.CHRONOS_V9_CLIENT_HOT_PAGE_BYTES || staged.HotBytes > C.CHRONOS_V9_CLIENT_MAX_HOT_BUNDLE_BYTES ||
			(staged.HotBytes != C.CHRONOS_V9_CLIENT_LEGACY_V1_D256_HOT_BYTES && staged.HotBytes%C.CHRONOS_V9_CLIENT_HOT_PAGE_BYTES != 0) ||
			staged.ColdBytes <= 0 || staged.ColdBytes > spaceLimit-staged.HotBytes ||
			!tokenValue.MatchString(staged.Idempotency) {
			return &NativeError{"staged sync metadata", -3}
		}
		if err := s.uploadObject(ctx, staged.HotPath, staged.HotSHA256, staged.HotBytes); err != nil {
			return err
		}
		if err := s.uploadObject(ctx, staged.ColdPath, staged.ColdSHA256, staged.ColdBytes); err != nil {
			return err
		}
		h := s.headers()
		h.Set("Idempotency-Key", staged.Idempotency)
		receipt, err := s.cloud.json(ctx, http.MethodPost, s.path()+"/versions", h, []byte(C.GoString(&manifest[0])))
		if err != nil {
			return err
		}
		p, freeReceipt, err := text(string(receipt), false)
		if err != nil {
			return err
		}
		defer freeReceipt()
		var result [4096]C.char
		rc = C.chronos_v9_sdk_sync_apply_receipt_json(s.ptr, p, C.int32_t(local.RawDimension), C.int32_t(local.ModelDimension),
			args[1], args[2], args[3], &result[0], C.size_t(len(result)))
		if err := nativeError("apply H/C commit receipt", rc); err != nil {
			return err
		}
		return json.Unmarshal([]byte(C.GoString(&result[0])), &out)
	})
	return
}

type cipherObject struct {
	SHA256 string `json:"sha256"`
	Bytes  int64  `json:"bytes"`
}

// SyncRestore reports a native verified restore. Local branch paths are private.
type SyncRestore struct {
	VersionID      string `json:"restored_version_id"`
	Generation     int32  `json:"restored_generation_id"`
	PreservedLocal bool   `json:"preserved_diverged_local_branch"`
	HotHash        string `json:"hot_persisted_hash"`
	ColdHash       string `json:"cold_persisted_hash"`
}

func (s *spaceState) fetchObject(ctx context.Context, object cipherObject) ([]byte, error) {
	data, err := s.cloud.request(ctx, http.MethodGet, s.path()+"/objects/"+object.SHA256, s.headers(), nil, 0, object.Bytes)
	if err != nil {
		return nil, err
	}
	if int64(len(data)) != object.Bytes {
		return nil, &NativeError{"downloaded ciphertext length", -403}
	}
	return data, nil
}

func (s *spaceState) head(ctx context.Context) (string, error) {
	query := url.Values{"lineage_id": {s.config.LineageID}, "limit": {"1"}}
	body, err := s.cloud.json(ctx, http.MethodGet, s.path()+"/versions?"+query.Encode(), s.headers(), nil)
	if err != nil {
		return "", err
	}
	if err := checkWire(body); err != nil {
		return "", err
	}
	var page struct {
		Lineages []struct {
			ID   string `json:"lineage_id"`
			Head string `json:"head_version_id"`
		} `json:"lineage_heads"`
	}
	if err := json.Unmarshal(body, &page); err != nil {
		return "", &NativeError{"space version list", -3}
	}
	for _, lineage := range page.Lineages {
		if lineage.ID == s.config.LineageID && validID("ver", lineage.Head) {
			return lineage.Head, nil
		}
	}
	return "", &NativeError{"space lineage head", -404}
}

// Pull restores a specific version, or the trusted lineage's current head when
// versionID is empty. The native verifier authenticates the issuer and both
// objects before promotion. Reload any live Runtime before using that state.
func (s *SpaceSync) Pull(ctx context.Context, local StateAccess, versionID string, issuer IssuerKey) (out SyncRestore, err error) {
	err = s.use(func(s *spaceState) error {
		if !hexDigest.MatchString(issuer.SHA256) || issuer.PublicKey == "" {
			return &NativeError{"trusted sync issuer", -22}
		}
		if versionID == "" {
			var err error
			versionID, err = s.head(ctx)
			if err != nil {
				return err
			}
		}
		if !validID("ver", versionID) {
			return &NativeError{"space version ID", -22}
		}
		manifest, err := s.cloud.json(ctx, http.MethodGet, s.path()+"/versions/"+versionID, s.headers(), nil)
		if err != nil {
			return err
		}
		if err := checkWire(manifest); err != nil {
			return err
		}
		var meta struct {
			SpaceID          string                           `json:"space_id"`
			LineageID        string                           `json:"lineage_id"`
			VersionID        string                           `json:"version_id"`
			SigningKeySHA256 string                           `json:"issuer_signing_pubkey_sha256"`
			Objects          struct{ Hot, Cold cipherObject } `json:"objects"`
		}
		if err := json.Unmarshal(manifest, &meta); err != nil || meta.SpaceID != s.config.SpaceID ||
			meta.LineageID != s.config.LineageID || meta.VersionID != versionID || meta.SigningKeySHA256 != issuer.SHA256 {
			return &NativeError{"sync manifest scope", -403}
		}
		hotObject, coldObject := meta.Objects.Hot, meta.Objects.Cold
		if !hexDigest.MatchString(hotObject.SHA256) || !hexDigest.MatchString(coldObject.SHA256) ||
			hotObject.Bytes < C.CHRONOS_V9_CLIENT_HOT_PAGE_BYTES || hotObject.Bytes > C.CHRONOS_V9_CLIENT_MAX_HOT_BUNDLE_BYTES ||
			(hotObject.Bytes != C.CHRONOS_V9_CLIENT_LEGACY_V1_D256_HOT_BYTES && hotObject.Bytes%C.CHRONOS_V9_CLIENT_HOT_PAGE_BYTES != 0) ||
			coldObject.Bytes <= 0 || coldObject.Bytes > spaceLimit-hotObject.Bytes {
			return &NativeError{"sync manifest object lengths", -3}
		}
		args, free, err := texts(string(manifest), local.ProjectionKey, local.SketchKey, local.OwnerKey, local.Directory, issuer.SHA256, issuer.PublicKey)
		if err != nil {
			return err
		}
		defer free()
		hot, err := s.fetchObject(ctx, hotObject)
		if err != nil {
			return err
		}
		cold, err := s.fetchObject(ctx, coldObject)
		if err != nil {
			return err
		}
		var result [4096]C.char
		rc := C.chronos_v9_sdk_sync_restore(s.ptr, args[0], (*C.uint8_t)(unsafe.Pointer(&hot[0])), C.size_t(len(hot)),
			(*C.uint8_t)(unsafe.Pointer(&cold[0])), C.size_t(len(cold)), C.int32_t(local.RawDimension), C.int32_t(local.ModelDimension),
			args[1], args[2], args[3], args[4], args[5], args[6], &result[0], C.size_t(len(result)))
		if err := nativeError("restore remote H/C", rc); err != nil {
			return err
		}
		return json.Unmarshal([]byte(C.GoString(&result[0])), &out)
	})
	return
}

// SyncDeletion is a scoped usage receipt for idempotent ciphertext reclamation.
type SyncDeletion struct {
	Schema          string `json:"schema"`
	ContractVersion int    `json:"contract_version"`
	Kind            string `json:"kind"`
	FactID          string `json:"fact_id"`
	TransactionID   string `json:"transaction_id"`
	RecordedAt      int64  `json:"recorded_at"`
	Scope           struct {
		SpaceID string `json:"space_id"`
	} `json:"scope"`
	VersionID string  `json:"version_id"`
	UsedBytes *uint64 `json:"used_ciphertext_bytes"`
}

// Delete reuses the native delete outbox and acknowledges only a receipt for
// the requested space and version.
func (s *SpaceSync) Delete(ctx context.Context, versionID string) (out SyncDeletion, err error) {
	err = s.use(func(s *spaceState) error {
		if !validID("ver", versionID) {
			return &NativeError{"space version ID", -22}
		}
		version, freeVersion, err := text(versionID, false)
		if err != nil {
			return err
		}
		defer freeVersion()
		var stage [2048]C.char
		rc := C.chronos_v9_sdk_sync_stage_delete_json(s.ptr, version, &stage[0], C.size_t(len(stage)))
		if err := nativeError("stage space version deletion", rc); err != nil {
			return err
		}
		var pending struct {
			Key string `json:"idempotency_key"`
		}
		if err := json.Unmarshal([]byte(C.GoString(&stage[0])), &pending); err != nil || !tokenValue.MatchString(pending.Key) {
			return &NativeError{"staged deletion metadata", -3}
		}
		h := s.headers()
		h.Set("Idempotency-Key", pending.Key)
		fact, err := s.cloud.json(ctx, http.MethodDelete, s.path()+"/versions/"+versionID, h, nil)
		if err != nil {
			return err
		}
		if err := checkWire(fact); err != nil {
			return err
		}
		decoder := json.NewDecoder(strings.NewReader(string(fact)))
		decoder.DisallowUnknownFields()
		if decoder.Decode(&out) != nil || out.Schema != "chronos.cloud.usage_fact.v1" || out.ContractVersion != 1 ||
			out.Kind != "ciphertext_version_deleted" || out.Scope.SpaceID != s.config.SpaceID || out.VersionID != versionID ||
			!validID("fac", out.FactID) || !validID("txn", out.TransactionID) || out.RecordedAt < 1700000000 ||
			out.RecordedAt > 4102444800 || out.UsedBytes == nil || *out.UsedBytes > 9007199254740991 {
			return &NativeError{"space deletion receipt", -3}
		}
		key, freeKey, err := text(pending.Key, false)
		if err != nil {
			return err
		}
		defer freeKey()
		rc = C.chronos_v9_sdk_sync_apply_delete_ack_json(s.ptr, version, key, C.uint64_t(*out.UsedBytes))
		return nativeError("acknowledge space version deletion", rc)
	})
	return
}

// SyncBranchMergeOutcome reports the client-side zero-knowledge cognitive merge of a retained_branch.
type SyncBranchMergeOutcome struct {
	MergedLocalGenerationID  int32
	ActiveSlotCount          int32
	ColdRecordCount          int32
	DedupedEventCount        int32
	TombstoneSuppressedCount int32
	StagedForUpload          bool
	MergedHotBytes           uint64
	MergedColdBytes          uint64
	ParentHeadVersionID      string
	MergedHotPersistedSHA256 string
	MergedColdPersistedSHA256 string
	MergedHotCognitiveDigest string
	MergedColdRecordsDigest  string
}

// MergeRetainedBranch executes client-side zero-knowledge commutative cognitive merge of an
// offline retained_branch (`branches/<version_id>/` or `branches/local_diverged_*/`) into
// `local.Directory` via `chronos_v9_sync_merge_retained_branch`.
func (s *SpaceSync) MergeRetainedBranch(local StateAccess, branchNameOrDir string, now time.Time) (out SyncBranchMergeOutcome, err error) {
	err = s.use(func(s *spaceState) error {
		args, free, err := texts(local.Directory, local.ProjectionKey, local.SketchKey, local.OwnerKey)
		if err != nil {
			return err
		}
		defer free()
		var cBranch *C.char
		if branchNameOrDir != "" {
			var freeBranch func()
			cBranch, freeBranch, err = text(branchNameOrDir, false)
			if err != nil {
				return err
			}
			defer freeBranch()
		}
		var raw C.ChronosV9BranchMergeOutcome
		raw.struct_size = C.uint32_t(unsafe.Sizeof(raw))
		raw.contract_version = C.CHRONOS_V9_CLIENT_CONTRACT_VERSION
		rc := C.chronos_v9_sync_merge_retained_branch(
			s.ptr,
			args[0],
			cBranch,
			C.int32_t(local.RawDimension),
			C.int32_t(local.ModelDimension),
			args[1],
			args[2],
			args[3],
			C.int64_t(now.Unix()),
			nil,
			nil,
			&raw,
			nil,
			nil,
			0,
		)
		if err := nativeError("merge retained branch", rc); err != nil {
			return err
		}
		out = SyncBranchMergeOutcome{
			MergedLocalGenerationID:   int32(raw.merged_local_generation_id),
			ActiveSlotCount:           int32(raw.active_slot_count),
			ColdRecordCount:           int32(raw.cold_record_count),
			DedupedEventCount:         int32(raw.deduped_event_count),
			TombstoneSuppressedCount:  int32(raw.tombstone_suppressed_count),
			StagedForUpload:           raw.staged_for_upload != 0,
			MergedHotBytes:            uint64(raw.merged_hot_bytes),
			MergedColdBytes:           uint64(raw.merged_cold_bytes),
			ParentHeadVersionID:       C.GoString(&raw.parent_head_version_id[0]),
			MergedHotPersistedSHA256:  C.GoString(&raw.merged_hot_persisted_sha256[0]),
			MergedColdPersistedSHA256: C.GoString(&raw.merged_cold_persisted_sha256[0]),
			MergedHotCognitiveDigest:  C.GoString(&raw.merged_hot_cognitive_digest[0]),
			MergedColdRecordsDigest:   C.GoString(&raw.merged_cold_records_digest[0]),
		}
		return nil
	})
	return
}
