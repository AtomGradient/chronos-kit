// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#include "chronos_v9_sdk_bridge.h"
*/
import "C"

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type ProjectScope struct {
	ProjectID   string `json:"project_id"`
	Environment string `json:"environment"`
}

// LeaseConfig identifies a separate project device and its pinned signing
// keyring. It never supplies the authority to read a personal space.
type LeaseConfig struct {
	ProjectScope
	SigningSuite       string `json:"signing_suite"`
	SigningPublicKey   string `json:"signing_pubkey_b64url"`
	KEMSuite           string `json:"kem_suite"`
	KEMPublicKey       string `json:"kem_pubkey_b64url"`
	RenewalLeadSeconds int64  `json:"renewal_lead_seconds,omitempty"`
	SigningPrivateHex  string `json:"-"`
	PlatformKeyring    []byte `json:"-"`
}

// ModelArtifact binds a lease operation to the consuming release and file.
type ModelArtifact struct {
	ReleaseID string `json:"release_id"`
	ModelID   string `json:"model_id"`
	SHA256    string `json:"model_sha256"`
}

// Admission supplies the existing project public credential or an enrollment
// ticket, plus the identity of the application making the registration request.
type Admission struct {
	ProjectCredential string
	EnrollmentTicket  json.RawMessage
	SDKVersion        string
	Platform          string
	AppID             string
}

type leaseState struct {
	mu          sync.Mutex
	ptr         *C.ChronosV9LeaseStore
	cloud       *Cloud
	directory   string
	config      LeaseConfig
	signingSHA  string
	wrappingSHA string
}

// ModelLease owns a native lease store. Copies share ownership. The caller
// provides exclusive process ownership of the store directory.
type ModelLease struct{ state *leaseState }

func keyFingerprint(value string) (string, error) {
	data, err := base64.RawURLEncoding.Strict().DecodeString(value)
	if err != nil || (len(data) != 32 && len(data) != 65) {
		return "", &NativeError{"device public key", -22}
	}
	return digest(data), nil
}

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

// OpenModelLease opens the local project lease store without a network call.
func OpenModelLease(cloud *Cloud, directory string, cfg LeaseConfig) (*ModelLease, error) {
	if cloud == nil || cloud.client == nil || !validID("prj", cfg.ProjectID) ||
		(cfg.Environment != "test" && cfg.Environment != "live") ||
		!hexDigest.MatchString(cfg.SigningPrivateHex) || len(cfg.PlatformKeyring) == 0 || len(cfg.PlatformKeyring) > controlLimit {
		return nil, &NativeError{"project lease configuration", -22}
	}
	if err := checkWire(cfg.PlatformKeyring); err != nil {
		return nil, err
	}
	if cfg.SigningSuite == "" {
		cfg.SigningSuite = "ECDSA-P256-SHA256"
	}
	if cfg.KEMSuite == "" {
		cfg.KEMSuite = "DHKEM-P256-HKDF-SHA256"
	}
	signingSHA, err := keyFingerprint(cfg.SigningPublicKey)
	if err != nil {
		return nil, err
	}
	wrappingSHA, err := keyFingerprint(cfg.KEMPublicKey)
	if err != nil {
		return nil, err
	}
	body, err := json.Marshal(cfg)
	if err != nil {
		return nil, &NativeError{"project lease configuration", -22}
	}
	args, free, err := texts(directory, string(body))
	if err != nil {
		return nil, err
	}
	defer free()
	if err := privateDir(directory); err != nil {
		return nil, err
	}
	cfg.PlatformKeyring = append([]byte(nil), cfg.PlatformKeyring...)
	state := &leaseState{cloud: cloud, config: cfg, directory: directory, signingSHA: signingSHA, wrappingSHA: wrappingSHA}
	rc := C.chronos_v9_sdk_lease_open_json(args[0], args[1], &state.ptr)
	if err := nativeError("open project lease store", rc); err != nil {
		return nil, err
	}
	return &ModelLease{state}, nil
}

func (l *ModelLease) Close() {
	if l == nil || l.state == nil {
		return
	}
	s := l.state
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ptr != nil {
		C.chronos_v9_sdk_lease_close(s.ptr)
		s.ptr = nil
		s.config = LeaseConfig{}
	}
}

func (l *ModelLease) use(model ModelArtifact, fn func(*leaseState) error) error {
	if l == nil || l.state == nil {
		return ErrClosed
	}
	s := l.state
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ptr == nil {
		return ErrClosed
	}
	if !validID("rls", model.ReleaseID) || model.ModelID == "" || len(model.ModelID) > 195 || !hexDigest.MatchString(model.SHA256) {
		return &NativeError{"model release binding", -22}
	}
	return fn(s)
}

// LeaseStatus reports native offline authorization including the renewal window.
type LeaseStatus struct {
	GrantID      string `json:"grant_id"`
	LeaseID      string `json:"lease_id"`
	ReleaseID    string `json:"release_id"`
	ModelID      string `json:"model_id"`
	ModelSHA256  string `json:"model_sha256"`
	IssuedAt     int64  `json:"issued_at_unix"`
	ExpiresAt    int64  `json:"expires_at_unix"`
	ValidOffline bool   `json:"lease_valid_offline"`
	RenewalDue   bool   `json:"should_renew_online"`
}

func (s *leaseState) offline(model ModelArtifact, now time.Time) (out LeaseStatus, err error) {
	args, free, err := texts(model.ReleaseID, model.ModelID, model.SHA256)
	if err != nil {
		return out, err
	}
	defer free()
	var buffer [4096]C.char
	rc := C.chronos_v9_sdk_lease_check_offline_json(s.ptr, args[0], args[1], args[2], C.int64_t(now.Unix()),
		&buffer[0], C.size_t(len(buffer)), nil, 0)
	if err = nativeError("check offline model lease", rc); err != nil {
		return out, err
	}
	err = json.Unmarshal([]byte(C.GoString(&buffer[0])), &out)
	return out, err
}

// Check validates the cached lease without network access.
func (l *ModelLease) Check(model ModelArtifact, now time.Time) (out LeaseStatus, err error) {
	err = l.use(model, func(s *leaseState) error {
		out, err = s.offline(model, now)
		return err
	})
	return
}

type grantBinding struct {
	DeviceID string `json:"device_id"`
	GrantID  string `json:"grant_id"`
	LeaseID  string `json:"prior_lease_id"`
}

func (s *leaseState) binding(model ModelArtifact) (out grantBinding, err error) {
	p, free, err := text(model.ModelID, false)
	if err != nil {
		return out, err
	}
	defer free()
	var buffer [2048]C.char
	rc := C.chronos_v9_sdk_lease_get_grant_binding_json(s.ptr, p, &buffer[0], C.size_t(len(buffer)))
	if err = nativeError("get model grant binding", rc); err != nil {
		return out, err
	}
	err = json.Unmarshal([]byte(C.GoString(&buffer[0])), &out)
	return out, err
}

type leaseChallengeRequest struct {
	Scope            ProjectScope    `json:"scope"`
	Purpose          string          `json:"purpose"`
	GrantID          string          `json:"grant_id,omitempty"`
	SigningKeySHA256 string          `json:"signing_pubkey_sha256,omitempty"`
	KEMKeySHA256     string          `json:"kem_pubkey_sha256,omitempty"`
	SigningSuite     string          `json:"device_signing_suite,omitempty"`
	KEMSuite         string          `json:"device_kem_suite,omitempty"`
	EnrollmentTicket json.RawMessage `json:"enrollment_ticket,omitempty"`
}

type leaseChallenge struct {
	Scope   ProjectScope `json:"scope"`
	Purpose string       `json:"purpose"`
	ID      string       `json:"challenge_id"`
	Nonce   string       `json:"nonce_b64url"`
	Expires int64        `json:"exp"`
}

func (s *leaseState) requestChallenge(ctx context.Context, req leaseChallengeRequest, headers http.Header, now time.Time) (leaseChallenge, error) {
	var out leaseChallenge
	body, err := json.Marshal(req)
	if err != nil {
		return out, &NativeError{"project challenge request", -22}
	}
	if err := checkWire(body); err != nil {
		return out, err
	}
	raw, err := s.cloud.json(ctx, http.MethodPost, s.path()+"/proof-challenges", headers, body)
	if err != nil {
		return out, err
	}
	if err := checkWire(raw); err != nil {
		return out, err
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&out) != nil || out.Scope != req.Scope || out.Purpose != req.Purpose ||
		!validID("chl", out.ID) || out.Expires <= now.Unix() {
		return out, &NativeError{"project challenge binding", -403}
	}
	nonce, err := base64.RawURLEncoding.Strict().DecodeString(out.Nonce)
	if err != nil || len(nonce) != 32 || len(out.Nonce) != 43 {
		return out, &NativeError{"project challenge nonce", -3}
	}
	return out, nil
}

func (s *leaseState) path() string { return "/v1/projects/" + s.config.ProjectID }

func optionalText(value string) (*C.char, func(), error) {
	if value == "" {
		return nil, func() {}, nil
	}
	args, free, err := texts(value)
	if err != nil {
		return nil, nil, err
	}
	return args[0], free, nil
}

func (s *leaseState) registration(model ModelArtifact, a Admission, ch leaseChallenge, key string, now time.Time) ([]byte, error) {
	args, free, err := texts(a.SDKVersion, a.Platform, ch.ID, ch.Nonce, model.ReleaseID, model.ModelID, model.SHA256, key, s.config.SigningPrivateHex)
	if err != nil {
		return nil, err
	}
	defer free()
	appID, freeApp, err := optionalText(a.AppID)
	if err != nil {
		return nil, err
	}
	defer freeApp()
	ticket, freeTicket, err := optionalText(string(a.EnrollmentTicket))
	if err != nil {
		return nil, err
	}
	defer freeTicket()
	var output [32768]C.char
	rc := C.chronos_v9_sdk_lease_build_registration_json(s.ptr, args[0], args[1], appID,
		args[2], args[3], args[4], args[5], args[6], args[7], ticket, C.int64_t(now.Unix()), args[8], &output[0], C.size_t(len(output)))
	if err := nativeError("build registration proof", rc); err != nil {
		return nil, err
	}
	return []byte(C.GoString(&output[0])), nil
}

func (s *leaseState) renewal(model ModelArtifact, ch leaseChallenge, key string, now time.Time) ([]byte, error) {
	args, free, err := texts(ch.ID, ch.Nonce, model.ReleaseID, model.ModelID, model.SHA256, key, s.config.SigningPrivateHex)
	if err != nil {
		return nil, err
	}
	defer free()
	var output [8192]C.char
	rc := C.chronos_v9_sdk_lease_build_renewal_json(s.ptr, args[0], args[1],
		args[2], args[3], args[4], args[5], C.int64_t(now.Unix()), args[6], &output[0], C.size_t(len(output)))
	if err := nativeError("build renewal proof", rc); err != nil {
		return nil, err
	}
	return []byte(C.GoString(&output[0])), nil
}

func (s *leaseState) save(model ModelArtifact, bind grantBinding, raw []byte, initial bool, now time.Time) error {
	if err := checkWire(raw); err != nil {
		return err
	}
	envelope := raw
	var grant json.RawMessage
	if initial {
		var activation struct {
			Grant    json.RawMessage `json:"device_grant"`
			Envelope json.RawMessage `json:"model_unlock_envelope"`
		}
		decoder := json.NewDecoder(strings.NewReader(string(raw)))
		decoder.DisallowUnknownFields()
		if decoder.Decode(&activation) != nil || len(activation.Grant) == 0 || len(activation.Envelope) == 0 {
			return &NativeError{"project activation receipt", -3}
		}
		grant, envelope = activation.Grant, activation.Envelope
	}
	var meta struct {
		ModelArtifact
		Scope    ProjectScope `json:"scope"`
		DeviceID string       `json:"device_id"`
		GrantID  string       `json:"grant_id"`
	}
	if err := json.Unmarshal(envelope, &meta); err != nil || meta.ModelArtifact != model || meta.Scope != s.config.ProjectScope ||
		(!initial && (meta.DeviceID != bind.DeviceID || meta.GrantID != bind.GrantID)) {
		return &NativeError{"project lease receipt binding", -403}
	}
	args, free, err := texts(string(envelope), string(s.config.PlatformKeyring))
	if err != nil {
		return err
	}
	defer free()
	p, freeGrant, err := optionalText(string(grant))
	if err != nil {
		return err
	}
	defer freeGrant()
	rc := C.chronos_v9_sdk_lease_save_artifacts_with_keyring(s.ptr, p, args[0], args[1], C.int64_t(now.Unix()))
	return nativeError("save signed model lease", rc)
}

func (s *leaseState) revoke(grantID string) error {
	p, free, err := text(grantID, false)
	if err != nil {
		return err
	}
	defer free()
	return nativeError("persist model grant revocation", C.chronos_v9_sdk_lease_record_revocation(s.ptr, nil, p, nil))
}

// Activate completes existing open or ticket-only admission and verifies the
// first lease against the configured keyring. A repeated activation of the
// same installed model returns its cached authorization.
func (l *ModelLease) Activate(ctx context.Context, model ModelArtifact, a Admission, now time.Time) (out LeaseStatus, err error) {
	err = l.use(model, func(s *leaseState) error {
		hasTicket := len(a.EnrollmentTicket) != 0
		if hasTicket == (a.ProjectCredential != "") || (!hasTicket && !tokenValue.MatchString(a.ProjectCredential)) ||
			a.SDKVersion == "" || a.Platform == "" {
			return &NativeError{"project admission", -22}
		}
		if hasTicket {
			if err := checkWire(a.EnrollmentTicket); err != nil {
				return err
			}
		}
		h := make(http.Header)
		if !hasTicket {
			h.Set("Authorization", "Bearer "+a.ProjectCredential)
		}
		req := leaseChallengeRequest{
			Scope: s.config.ProjectScope, Purpose: "register", SigningKeySHA256: s.signingSHA, KEMKeySHA256: s.wrappingSHA,
			SigningSuite: s.config.SigningSuite, KEMSuite: s.config.KEMSuite, EnrollmentTicket: a.EnrollmentTicket,
		}
		contextKey := []string{a.SDKVersion, a.Platform, a.AppID, digest(a.EnrollmentTicket)}
		pending, err := readPendingProof(filepath.Join(s.directory, req.Purpose+".pending.json"))
		if err != nil {
			return err
		}
		if pending == nil {
			if cached, err := s.offline(model, now); err == nil && cached.ValidOffline {
				out = cached
				return nil
			}
		}
		_, bindingErr := s.binding(model)
		var native *NativeError
		if bindingErr != nil && (!errors.As(bindingErr, &native) || native.Code != -404) {
			return bindingErr
		}
		if bindingErr == nil && pending == nil {
			return &NativeError{"existing device grant requires renewal", -409}
		}
		return s.exchange(ctx, model, grantBinding{}, req, contextKey, h, s.path()+"/devices", now,
			func(ch leaseChallenge, key string) ([]byte, error) {
				return s.registration(model, a, ch, key, now)
			}, &out)
	})
	return
}

// Renew exchanges a fresh challenge or replays the unacknowledged native proof
// after an interrupted request. An explicit service revocation invalidates
// subsequent offline authorization for this grant.
func (l *ModelLease) Renew(ctx context.Context, model ModelArtifact, now time.Time) (out LeaseStatus, err error) {
	err = l.use(model, func(s *leaseState) error {
		bind, err := s.binding(model)
		if err != nil {
			return err
		}
		if !validID("dev", bind.DeviceID) || !validID("grt", bind.GrantID) {
			return &NativeError{"model grant binding", -403}
		}
		req := leaseChallengeRequest{Scope: s.config.ProjectScope, Purpose: "model_unlock", GrantID: bind.GrantID}
		h := make(http.Header)
		h.Set("Chronos-Device-Grant", bind.GrantID)
		return s.exchange(ctx, model, bind, req, nil, h, s.path()+"/devices/"+bind.DeviceID+"/model-unlock", now,
			func(ch leaseChallenge, key string) ([]byte, error) {
				return s.renewal(model, ch, key, now)
			}, &out)
	})
	return
}

func (s *leaseState) exchange(ctx context.Context, model ModelArtifact, bind grantBinding, req leaseChallengeRequest,
	contextKey []string, headers http.Header, path string, now time.Time, build func(leaseChallenge, string) ([]byte, error), out *LeaseStatus) error {
	initial := req.Purpose == "register"
	intent, err := json.Marshal(struct {
		Origin  string
		Model   ModelArtifact
		Request leaseChallengeRequest
		Device  string
		Signing string
		KEM     string
		Context []string
	}{s.cloud.origin, model, req, bind.DeviceID, s.signingSHA, s.wrappingSHA, contextKey})
	if err != nil {
		return &NativeError{"lease proof binding", -22}
	}
	fingerprint := digest(intent)
	pendingPath := filepath.Join(s.directory, req.Purpose+".pending.json")
	pending, err := readPendingProof(pendingPath)
	if err != nil {
		return err
	}
	if pending != nil && pending.Intent != fingerprint {
		return &NativeError{"pending lease proof belongs to a different request", -409}
	}
	if pending == nil {
		ch, err := s.requestChallenge(ctx, req, headers.Clone(), now)
		if err != nil {
			return s.exchangeError(pendingPath, bind.GrantID, err)
		}
		var key [24]byte
		if _, err := rand.Read(key[:]); err != nil {
			return &NativeError{"generate lease request identity", -2}
		}
		proof, err := build(ch, base64.RawURLEncoding.EncodeToString(key[:]))
		if err != nil {
			return err
		}
		if err := checkWire(proof); err != nil {
			return err
		}
		pending = &pendingProof{Intent: fingerprint, Body: proof}
		if err := writePendingProof(pendingPath, pending); err != nil {
			return err
		}
	}
	raw, err := s.cloud.json(ctx, http.MethodPost, path, headers, pending.Body)
	if err != nil {
		return s.exchangeError(pendingPath, bind.GrantID, err)
	}
	if err := s.save(model, bind, raw, initial, now); err != nil {
		return err
	}
	status, err := s.offline(model, now)
	if err != nil {
		return err
	}
	if err := removePendingProof(pendingPath); err != nil {
		return err
	}
	*out = status
	return nil
}

func (s *leaseState) exchangeError(pendingPath, grantID string, err error) error {
	var denied *CloudError
	if !errors.As(err, &denied) {
		return err
	}
	if denied.Revoked && grantID != "" {
		if recordErr := s.revoke(grantID); recordErr != nil {
			return recordErr
		}
	}
	// A definitive rejection cannot be replayed into a successful receipt.
	// Keep the proof for transport failures and server errors with unknown outcomes.
	if denied.Status >= http.StatusBadRequest && denied.Status < http.StatusInternalServerError {
		if clearErr := removePendingProof(pendingPath); clearErr != nil {
			return clearErr
		}
	}
	return err
}
