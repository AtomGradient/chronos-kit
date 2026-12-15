// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

/*
#include <stdlib.h>
#include <string.h>
#include "chronos_v9_sdk_bridge.h"
#include "v9_sovereign_contract.h"
*/
import "C"

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
	"unsafe"
)

var (
	spaceCredPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{16,512}$`)
	idemKeyPattern   = regexp.MustCompile(`^[A-Za-z0-9_-]{24,96}$`)
)

func secretByteList(values ...[]byte) ([]*C.char, func(), error) {
	ptrs, lens := make([]*C.char, 0, len(values)), make([]int, 0, len(values))
	clean := func() {
		for i := len(ptrs) - 1; i >= 0; i-- {
			C.v9_sovereign_secure_zeroize(unsafe.Pointer(ptrs[i]), C.size_t(lens[i]))
			C.free(unsafe.Pointer(ptrs[i]))
		}
	}
	for _, v := range values {
		if len(v) == 0 || !utf8.Valid(v) || bytes.IndexByte(v, 0) >= 0 {
			clean()
			return nil, nil, &NativeError{"UTF-8 argument", -22}
		}
		raw := C.malloc(C.size_t(len(v) + 1))
		if raw == nil {
			clean()
			return nil, nil, &NativeError{"allocate C secret buffer", -2}
		}
		dst := unsafe.Slice((*byte)(raw), len(v)+1)
		copy(dst, v)
		dst[len(v)] = 0
		ptrs, lens = append(ptrs, (*C.char)(raw)), append(lens, len(v))
	}
	return ptrs, clean, nil
}

func copyWipeChars(buf []C.char) []byte {
	out := C.GoBytes(unsafe.Pointer(&buf[0]), C.int(C.strnlen(&buf[0], C.size_t(len(buf)))))
	C.v9_sovereign_secure_zeroize(unsafe.Pointer(&buf[0]), C.size_t(len(buf)))
	return out
}

func callBridgeJSON(op string, fn func(*C.char, C.size_t) C.int32_t) ([]byte, error) {
	var outBuf [8192]C.char
	if err := nativeError(op, fn(&outBuf[0], C.size_t(len(outBuf)))); err != nil {
		return nil, err
	}
	doc := []byte(C.GoString(&outBuf[0]))
	return doc, checkWire(doc)
}

func decodeWire(raw []byte, out any, op string, failCode int32) error {
	if err := checkWire(raw); err != nil {
		return err
	}
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if dec.Decode(out) != nil {
		return &NativeError{op, failCode}
	}
	return nil
}

type PublicKeySpec struct {
	Suite     string `json:"suite"`
	PublicKey string `json:"public_key_b64url"`
}

type DevicePublicIdentity struct {
	SigningSuite     string `json:"signing_suite"`
	SigningPublicKey string `json:"signing_pubkey_b64url"`
	SigningKeySHA256 string `json:"signing_pubkey_sha256"`
	KEMSuite         string `json:"kem_suite"`
	KEMPublicKey     string `json:"kem_pubkey_b64url"`
	KEMKeySHA256     string `json:"kem_pubkey_sha256"`
}

type DeviceIdentity struct {
	DevicePublicIdentity
	SigningPrivateHex, KEMPrivateHex []byte `json:"-"`
}

func (d *DeviceIdentity) Wipe() {
	if d != nil {
		clear(d.SigningPrivateHex)
		clear(d.KEMPrivateHex)
	}
}

func GenerateDeviceIdentity(signingSuite, kemSuite string) (out DeviceIdentity, err error) {
	args, freeArgs, err := texts(signingSuite, kemSuite)
	if err != nil {
		return out, err
	}
	defer freeArgs()
	var pubBuf [2048]C.char
	var signPriv, kemPriv [65]C.char
	defer C.v9_sovereign_secure_zeroize(unsafe.Pointer(&signPriv[0]), C.size_t(len(signPriv)))
	defer C.v9_sovereign_secure_zeroize(unsafe.Pointer(&kemPriv[0]), C.size_t(len(kemPriv)))
	if err = nativeError("generate device identity", C.chronos_v9_sdk_generate_device_identity_json(
		args[0], args[1], &pubBuf[0], C.size_t(len(pubBuf)), &signPriv[0], &kemPriv[0])); err != nil {
		return out, err
	}
	if json.Unmarshal([]byte(C.GoString(&pubBuf[0])), &out.DevicePublicIdentity) != nil {
		return DeviceIdentity{}, &NativeError{"parse device identity", -3}
	}
	out.SigningPrivateHex, out.KEMPrivateHex = copyWipeChars(signPriv[:]), copyWipeChars(kemPriv[:])
	return out, nil
}

type SpaceRegistrationInput struct {
	SpaceID, SigningSuite, SigningPublicKey, KEMSuite, KEMPublicKey string
	ChallengeID, ChallengeNonce, IdempotencyKey                     string
	SigningPrivate                                                  []byte
}

func BuildSpaceDeviceRegistration(in SpaceRegistrationInput) ([]byte, error) {
	args, freeArgs, err := texts(in.SpaceID, in.SigningSuite, in.SigningPublicKey,
		in.KEMSuite, in.KEMPublicKey, in.ChallengeID, in.ChallengeNonce, in.IdempotencyKey)
	if err != nil {
		return nil, err
	}
	defer freeArgs()
	sec, freeSec, err := secretByteList(in.SigningPrivate)
	if err != nil {
		return nil, err
	}
	defer freeSec()
	return callBridgeJSON("build space device registration", func(out *C.char, cap C.size_t) C.int32_t {
		return C.chronos_v9_sdk_space_build_device_registration_json(
			args[0], args[1], args[2], args[3], args[4], args[5], args[6], args[7], sec[0], out, cap)
	})
}

type CognitiveCredentials struct{ ProjectionKey, SketchKey, OwnerKey []byte }

func (c *CognitiveCredentials) Wipe() {
	if c != nil {
		clear(c.ProjectionKey)
		clear(c.SketchKey)
		clear(c.OwnerKey)
	}
}

func parseSecretCredentials(buf []C.char) (CognitiveCredentials, error) {
	raw := copyWipeChars(buf)
	defer clear(raw)
	var p struct {
		OwnerKey      string `json:"owner_key"`
		ProjectionKey string `json:"projection_key"`
		SketchKey     string `json:"sketch_key"`
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if dec.Decode(&p) != nil || p.OwnerKey == "" || p.ProjectionKey == "" || p.SketchKey == "" {
		return CognitiveCredentials{}, &NativeError{"unsealed credential bundle", -3}
	}
	return CognitiveCredentials{[]byte(p.ProjectionKey), []byte(p.SketchKey), []byte(p.OwnerKey)}, nil
}

func GenerateRecoveryCode() ([]byte, error) {
	var codeBuf [80]C.char
	defer C.v9_sovereign_secure_zeroize(unsafe.Pointer(&codeBuf[0]), C.size_t(len(codeBuf)))
	if err := nativeError("generate recovery code", C.chronos_v9_sdk_recovery_generate_code(&codeBuf[0], C.size_t(len(codeBuf)))); err != nil {
		return nil, err
	}
	return copyWipeChars(codeBuf[:]), nil
}

type RecoveryCommitmentInput struct {
	SpaceID, KDFSuite, CreatedByDeviceID string
	KeyGeneration, KDFIterations         int32
	RecoveryCode, CreatorSigningHex      []byte
	Credentials                          CognitiveCredentials
	CreatedAt                            time.Time
}

func CreateRecoveryCommitment(in RecoveryCommitmentInput) ([]byte, error) {
	args, freeArgs, err := texts(in.SpaceID, in.KDFSuite, in.CreatedByDeviceID)
	if err != nil {
		return nil, err
	}
	defer freeArgs()
	sec, freeSec, err := secretByteList(in.RecoveryCode, in.Credentials.ProjectionKey,
		in.Credentials.SketchKey, in.Credentials.OwnerKey, in.CreatorSigningHex)
	if err != nil {
		return nil, err
	}
	defer freeSec()
	return callBridgeJSON("create recovery commitment", func(out *C.char, cap C.size_t) C.int32_t {
		return C.chronos_v9_sdk_recovery_create_commitment_json(
			args[0], C.int32_t(in.KeyGeneration), args[1], C.int32_t(in.KDFIterations),
			sec[0], sec[1], sec[2], sec[3], args[2], sec[4], C.int64_t(in.CreatedAt.Unix()), out, cap)
	})
}

type DeviceEnvelopeSealInput struct {
	EnvelopeID, SpaceID, LineageID, IssuerDeviceID string
	RecipientDeviceID, RecipientKEMPubB64          string
	KeyGeneration                                  int32
	IssuerSigningHex                               []byte
	Credentials                                    CognitiveCredentials
	IssuedAt, ExpiresAt                            time.Time
}

func SealDeviceKeyEnvelope(in DeviceEnvelopeSealInput) ([]byte, error) {
	args, freeArgs, err := texts(in.EnvelopeID, in.SpaceID, in.LineageID,
		in.IssuerDeviceID, in.RecipientDeviceID, in.RecipientKEMPubB64)
	if err != nil {
		return nil, err
	}
	defer freeArgs()
	sec, freeSec, err := secretByteList(in.IssuerSigningHex,
		in.Credentials.ProjectionKey, in.Credentials.SketchKey, in.Credentials.OwnerKey)
	if err != nil {
		return nil, err
	}
	defer freeSec()
	return callBridgeJSON("seal device key envelope", func(out *C.char, cap C.size_t) C.int32_t {
		return C.chronos_v9_sdk_key_envelope_seal_device_to_device_json(
			args[0], args[1], args[2], C.int32_t(in.KeyGeneration), args[3], sec[0], args[4], args[5],
			sec[1], sec[2], sec[3], C.int64_t(in.IssuedAt.Unix()), C.int64_t(in.ExpiresAt.Unix()), out, cap)
	})
}

type RecoveryRebindInput struct {
	CommitmentJSON, RecoveryCode, NewDeviceSigningHex            []byte
	ExpectedSpaceID, TrustedCreatorPubB64, EnvelopeID, LineageID string
	NewDeviceID, NewDeviceKEMPubB64                              string
	RecoveryChallengeID, RecoveryChallengeNonce                  string
	IssuedAt, ExpiresAt                                          time.Time
}

func RecoveryRebindKeyEnvelope(in RecoveryRebindInput) ([]byte, CognitiveCredentials, error) {
	args, freeArgs, err := texts(string(in.CommitmentJSON), in.ExpectedSpaceID, in.EnvelopeID,
		in.LineageID, in.NewDeviceID, in.NewDeviceKEMPubB64, in.RecoveryChallengeID, in.RecoveryChallengeNonce)
	if err != nil {
		return nil, CognitiveCredentials{}, err
	}
	defer freeArgs()
	creatorPub, freeCreator, err := optionalText(in.TrustedCreatorPubB64)
	if err != nil {
		return nil, CognitiveCredentials{}, err
	}
	defer freeCreator()
	sec, freeSec, err := secretByteList(in.RecoveryCode, in.NewDeviceSigningHex)
	if err != nil {
		return nil, CognitiveCredentials{}, err
	}
	defer freeSec()
	var credsBuf [4096]C.char
	defer C.v9_sovereign_secure_zeroize(unsafe.Pointer(&credsBuf[0]), C.size_t(len(credsBuf)))
	envDoc, err := callBridgeJSON("recovery rebind key envelope", func(out *C.char, cap C.size_t) C.int32_t {
		return C.chronos_v9_sdk_recovery_rebind_and_seal_envelope_json(
			args[0], sec[0], args[1], creatorPub, args[2], args[3], args[4], sec[1], args[5],
			args[6], args[7], C.int64_t(in.IssuedAt.Unix()), C.int64_t(in.ExpiresAt.Unix()),
			out, cap, &credsBuf[0], C.size_t(len(credsBuf)))
	})
	if err != nil {
		return nil, CognitiveCredentials{}, err
	}
	creds, err := parseSecretCredentials(credsBuf[:])
	return envDoc, creds, err
}

type EnvelopeMeta struct {
	AADSHA256         string `json:"aad_sha256"`
	EnvelopeID        string `json:"envelope_id"`
	EnvelopeMode      string `json:"envelope_mode"`
	ExpiresAt         int64  `json:"exp"`
	IssuedAt          int64  `json:"iat"`
	IssuerDeviceID    string `json:"issuer_device_id"`
	KeyGeneration     int32  `json:"key_generation"`
	LineageID         string `json:"lineage_id"`
	RecipientDeviceID string `json:"recipient_device_id"`
	SpaceID           string `json:"space_id"`
}

type EnvelopeUnsealInput struct {
	EnvelopeJSON, RecipientKEMPrivateHex                          []byte
	ExpectedSpaceID, ExpectedLineageID, ExpectedRecipientDeviceID string
	TrustedIssuerPubB64, ExpectedRecoveryVerifierPubB64           string
	ExpectedRecoveryChallengeID, ExpectedRecoveryChallengeNonce   string
	Now                                                           time.Time
}

func UnsealKeyEnvelope(in EnvelopeUnsealInput) (CognitiveCredentials, EnvelopeMeta, error) {
	args, freeArgs, err := texts(string(in.EnvelopeJSON), in.ExpectedSpaceID,
		in.ExpectedRecipientDeviceID, in.TrustedIssuerPubB64)
	if err != nil {
		return CognitiveCredentials{}, EnvelopeMeta{}, err
	}
	defer freeArgs()
	var optPtrs [4]*C.char
	for i, val := range [4]string{in.ExpectedLineageID, in.ExpectedRecoveryVerifierPubB64,
		in.ExpectedRecoveryChallengeID, in.ExpectedRecoveryChallengeNonce} {
		p, freeFn, oerr := optionalText(val)
		if oerr != nil {
			return CognitiveCredentials{}, EnvelopeMeta{}, oerr
		}
		defer freeFn()
		optPtrs[i] = p
	}
	sec, freeSec, err := secretByteList(in.RecipientKEMPrivateHex)
	if err != nil {
		return CognitiveCredentials{}, EnvelopeMeta{}, err
	}
	defer freeSec()
	var credsBuf [4097]C.char
	var metaBuf [2048]C.char
	defer C.v9_sovereign_secure_zeroize(unsafe.Pointer(&credsBuf[0]), C.size_t(len(credsBuf)))
	if err = nativeError("unseal key envelope", C.chronos_v9_sdk_key_envelope_unseal_credentials_json(
		args[0], args[1], optPtrs[0], args[2], args[3], sec[0], optPtrs[1], optPtrs[2], optPtrs[3],
		C.int64_t(in.Now.Unix()), &credsBuf[0], C.size_t(len(credsBuf)), &metaBuf[0], C.size_t(len(metaBuf)))); err != nil {
		return CognitiveCredentials{}, EnvelopeMeta{}, err
	}
	creds, err := parseSecretCredentials(credsBuf[:])
	if err != nil {
		return CognitiveCredentials{}, EnvelopeMeta{}, err
	}
	var meta EnvelopeMeta
	if json.Unmarshal([]byte(C.GoString(&metaBuf[0])), &meta) != nil {
		creds.Wipe()
		return CognitiveCredentials{}, EnvelopeMeta{}, &NativeError{"parse key envelope metadata", -3}
	}
	return creds, meta, nil
}

type SpaceDeviceRecord struct {
	SpaceID          string        `json:"space_id"`
	DeviceID         string        `json:"device_id"`
	SigningKey       PublicKeySpec `json:"signing_key"`
	WrappingKey      PublicKeySpec `json:"wrapping_key"`
	SigningKeySHA256 string        `json:"signing_pubkey_sha256"`
	KEMKeySHA256     string        `json:"kem_pubkey_sha256"`
	State            string        `json:"state"`
}

type SpaceEnrollmentReceipt struct {
	Device           SpaceDeviceRecord `json:"device"`
	DeviceCredential string            `json:"device_credential"`
}

type SpaceEnrollRequest struct {
	SpaceID, AccountBearerToken, IdempotencyKey            string
	SigningSuite, SigningPublicKey, KEMSuite, KEMPublicKey string
	SigningPrivate                                         []byte
}

func validNonce32(b64 string) bool {
	raw, err := base64.RawURLEncoding.Strict().DecodeString(b64)
	return err == nil && len(raw) == 32 && len(b64) == 43
}

func (c *Cloud) EnrollSpaceDevice(ctx context.Context, in SpaceEnrollRequest, now time.Time) (out SpaceEnrollmentReceipt, err error) {
	if c == nil || c.client == nil || !validID("spc", in.SpaceID) ||
		!spaceCredPattern.MatchString(in.AccountBearerToken) || !idemKeyPattern.MatchString(in.IdempotencyKey) {
		return out, &NativeError{"space enrollment request", -22}
	}
	signSHA, err := keyFingerprint(in.SigningPublicKey)
	if err != nil {
		return out, err
	}
	kemSHA, err := keyFingerprint(in.KEMPublicKey)
	if err != nil {
		return out, err
	}
	chalReqBody, _ := json.Marshal(struct {
		SpaceID     string        `json:"space_id"`
		SigningKey  PublicKeySpec `json:"signing_key"`
		WrappingKey PublicKeySpec `json:"wrapping_key"`
	}{in.SpaceID, PublicKeySpec{in.SigningSuite, in.SigningPublicKey}, PublicKeySpec{in.KEMSuite, in.KEMPublicKey}})
	if err = checkWire(chalReqBody); err != nil {
		return out, err
	}
	basePath := "/v1/spaces/" + in.SpaceID
	chalRaw, err := c.json(ctx, http.MethodPost, basePath+"/devices/proof-challenges",
		http.Header{"Authorization": {"Bearer " + in.AccountBearerToken}}, chalReqBody)
	if err != nil {
		return out, err
	}
	var chal struct {
		SpaceID string `json:"space_id"`
		ID      string `json:"challenge_id"`
		Nonce   string `json:"nonce_b64url"`
		Expires int64  `json:"exp"`
	}
	if err = decodeWire(chalRaw, &chal, "space enrollment challenge", -403); err != nil {
		return out, err
	}
	if chal.SpaceID != in.SpaceID || !validID("chl", chal.ID) || chal.Expires <= now.Unix() {
		return out, &NativeError{"space enrollment challenge", -403}
	}
	if !validNonce32(chal.Nonce) {
		return out, &NativeError{"space challenge nonce", -3}
	}
	regDoc, err := BuildSpaceDeviceRegistration(SpaceRegistrationInput{
		in.SpaceID, in.SigningSuite, in.SigningPublicKey, in.KEMSuite, in.KEMPublicKey,
		chal.ID, chal.Nonce, in.IdempotencyKey, in.SigningPrivate,
	})
	if err != nil {
		return out, err
	}
	receiptRaw, err := c.json(ctx, http.MethodPost, basePath+"/devices",
		http.Header{"Authorization": {"Bearer " + in.AccountBearerToken}}, regDoc)
	if err != nil {
		return out, err
	}
	if err = decodeWire(receiptRaw, &out, "space enrollment receipt", -403); err != nil {
		return SpaceEnrollmentReceipt{}, err
	}
	if out.Device.SpaceID != in.SpaceID || !validID("dev", out.Device.DeviceID) ||
		out.Device.SigningKey != (PublicKeySpec{in.SigningSuite, in.SigningPublicKey}) ||
		out.Device.WrappingKey != (PublicKeySpec{in.KEMSuite, in.KEMPublicKey}) ||
		out.Device.SigningKeySHA256 != signSHA || out.Device.KEMKeySHA256 != kemSHA ||
		(out.Device.State != "pending" && out.Device.State != "authorized") ||
		!spaceCredPattern.MatchString(out.DeviceCredential) {
		return SpaceEnrollmentReceipt{}, &NativeError{"space enrollment receipt", -403}
	}
	return out, nil
}

func (c *Cloud) GetRecoveryCommitment(ctx context.Context, spaceID, accountBearerToken string) (json.RawMessage, error) {
	if c == nil || c.client == nil || !validID("spc", spaceID) || !spaceCredPattern.MatchString(accountBearerToken) {
		return nil, &NativeError{"recovery commitment request", -22}
	}
	raw, err := c.json(ctx, http.MethodGet, "/v1/spaces/"+spaceID+"/recovery-commitment",
		http.Header{"Authorization": {"Bearer " + accountBearerToken}}, nil)
	if err != nil {
		return nil, err
	}
	if err = checkWire(raw); err != nil {
		return nil, err
	}
	var head struct {
		Schema          string `json:"schema"`
		ContractVersion int    `json:"contract_version"`
		SpaceID         string `json:"space_id"`
	}
	if json.Unmarshal(raw, &head) != nil || head.Schema != "chronos.cloud.recovery_commitment.v1" ||
		head.ContractVersion != 1 || head.SpaceID != spaceID {
		return nil, &NativeError{"recovery commitment scope", -403}
	}
	return json.RawMessage(raw), nil
}

type SpaceRecoveryChallenge struct {
	SpaceID                  string `json:"space_id"`
	RecipientDeviceID        string `json:"recipient_device_id"`
	LineageID                string `json:"lineage_id"`
	KeyGeneration            int32  `json:"key_generation"`
	RecoveryCommitmentSHA256 string `json:"recovery_commitment_sha256"`
	ChallengeID              string `json:"recovery_challenge_id"`
	ChallengeNonce           string `json:"recovery_challenge_nonce_b64url"`
	Expires                  int64  `json:"exp"`
}

type KeyEnvelopePage struct {
	Envelopes  []json.RawMessage `json:"envelopes"`
	NextCursor *string           `json:"next_cursor"`
}

func (s *SpaceSync) GetDevice(ctx context.Context, deviceID string) (out SpaceDeviceRecord, err error) {
	err = s.use(func(st *spaceState) error {
		if !validID("dev", deviceID) {
			return &NativeError{"space device ID", -22}
		}
		raw, err := st.cloud.json(ctx, http.MethodGet, st.path()+"/devices/"+deviceID, st.headers(), nil)
		if err != nil {
			return err
		}
		if err = decodeWire(raw, &out, "space device record", -403); err != nil {
			return err
		}
		signSHA, e1 := keyFingerprint(out.SigningKey.PublicKey)
		kemSHA, e2 := keyFingerprint(out.WrappingKey.PublicKey)
		if e1 != nil || e2 != nil || signSHA == kemSHA || out.SpaceID != st.config.SpaceID || out.DeviceID != deviceID ||
			out.SigningKeySHA256 != signSHA || out.KEMKeySHA256 != kemSHA {
			out = SpaceDeviceRecord{}
			return &NativeError{"space device record", -403}
		}
		return nil
	})
	return
}

func (s *SpaceSync) PutRecoveryCommitment(ctx context.Context, idempotencyKey string, commitmentJSON []byte) error {
	return s.use(func(st *spaceState) error {
		if !idemKeyPattern.MatchString(idempotencyKey) || len(commitmentJSON) == 0 {
			return &NativeError{"recovery commitment upload", -22}
		}
		if err := checkWire(commitmentJSON); err != nil {
			return err
		}
		h := st.headers()
		h.Set("Idempotency-Key", idempotencyKey)
		_, err := st.cloud.json(ctx, http.MethodPut, st.path()+"/recovery-commitment", h, commitmentJSON)
		return err
	})
}

func (s *SpaceSync) RequestRecoveryChallenge(ctx context.Context, now time.Time) (out SpaceRecoveryChallenge, err error) {
	err = s.use(func(st *spaceState) error {
		reqBody, _ := json.Marshal(struct {
			LineageID string `json:"lineage_id"`
		}{st.config.LineageID})
		raw, err := st.cloud.json(ctx, http.MethodPost, st.path()+"/devices/"+st.config.DeviceID+"/recovery-challenges", st.headers(), reqBody)
		if err != nil {
			return err
		}
		if err = decodeWire(raw, &out, "recovery challenge binding", -403); err != nil {
			return err
		}
		if out.SpaceID != st.config.SpaceID || out.RecipientDeviceID != st.config.DeviceID ||
			out.LineageID != st.config.LineageID || !hexDigest.MatchString(out.RecoveryCommitmentSHA256) ||
			!validID("chl", out.ChallengeID) || out.Expires <= now.Unix() {
			return &NativeError{"recovery challenge binding", -403}
		}
		if !validNonce32(out.ChallengeNonce) {
			return &NativeError{"recovery challenge nonce", -3}
		}
		return nil
	})
	return
}

func (s *SpaceSync) PostKeyEnvelope(ctx context.Context, idempotencyKey string, envelopeJSON []byte) (out json.RawMessage, err error) {
	err = s.use(func(st *spaceState) error {
		if !idemKeyPattern.MatchString(idempotencyKey) || len(envelopeJSON) == 0 {
			return &NativeError{"key envelope upload", -22}
		}
		if err := checkWire(envelopeJSON); err != nil {
			return err
		}
		h := st.headers()
		h.Set("Idempotency-Key", idempotencyKey)
		raw, err := st.cloud.json(ctx, http.MethodPost, st.path()+"/key-envelopes", h, envelopeJSON)
		if err != nil {
			return err
		}
		out = json.RawMessage(raw)
		return checkWire(raw)
	})
	return
}

func (s *SpaceSync) ListKeyEnvelopes(ctx context.Context, limit int, cursor string) (out KeyEnvelopePage, err error) {
	err = s.use(func(st *spaceState) error {
		if limit < 0 || limit > 100 || (cursor != "" && !spaceCredPattern.MatchString(cursor)) {
			return &NativeError{"key envelope query", -22}
		}
		q := url.Values{"lineage_id": {st.config.LineageID}}
		if limit > 0 {
			q.Set("limit", strconv.Itoa(limit))
		}
		if cursor != "" {
			q.Set("cursor", cursor)
		}
		raw, err := st.cloud.json(ctx, http.MethodGet, st.path()+"/key-envelopes?"+q.Encode(), st.headers(), nil)
		if err != nil {
			return err
		}
		return decodeWire(raw, &out, "key envelope page", -3)
	})
	return
}
