// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func must[T any](v T, err error) T {
	if err != nil {
		panic(err)
	}
	return v
}

type fakeC04Cloud struct {
	mu                                                   sync.Mutex
	spaceID, bearerToken, headVer, commitSHA, tamperKEM  string
	nowUnix                                              int64
	nextSeq                                              int
	devices                                              map[string]SpaceDeviceRecord
	creds                                                map[string]string
	objects, manifests                                   map[string][]byte
	commitment                                           []byte
	envelopes                                            []json.RawMessage
}

func newFakeC04Cloud(spaceID, bearer string, nowUnix int64) *fakeC04Cloud {
	return &fakeC04Cloud{
		spaceID: spaceID, bearerToken: bearer, nowUnix: nowUnix,
		devices: make(map[string]SpaceDeviceRecord), creds: make(map[string]string),
		objects: make(map[string][]byte), manifests: make(map[string][]byte),
	}
}

func (f *fakeC04Cloud) authDevice(r *http.Request) (string, bool) {
	if r.Header.Get("Authorization") != "" {
		return "", false
	}
	devID, ok := f.creds[r.Header.Get("Chronos-Space-Authorization")]
	return devID, ok
}

func (f *fakeC04Cloud) authBearer(r *http.Request) bool {
	return r.Header.Get("Chronos-Space-Authorization") == "" && r.Header.Get("Authorization") == "Bearer "+f.bearerToken
}

func (f *fakeC04Cloud) serveHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	fail := func(st int) { http.Error(w, `{"code":"rejected"}`, st) }
	prefix := "/v1/spaces/" + f.spaceID
	if !strings.HasPrefix(r.URL.Path, prefix+"/") {
		fail(http.StatusNotFound)
		return
	}
	sub := strings.TrimPrefix(r.URL.Path, prefix)
	body, _ := io.ReadAll(r.Body)

	switch {
	case r.Method == http.MethodPost && sub == "/devices/proof-challenges":
		if !f.authBearer(r) {
			fail(http.StatusUnauthorized)
			return
		}
		f.nextSeq++
		w.WriteHeader(http.StatusCreated)
		_, _ = fmt.Fprintf(w, `{"space_id":%q,"challenge_id":"chl_c04enrollchal%012d","nonce_b64url":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","exp":%d}`, f.spaceID, f.nextSeq, f.nowUnix+300)
	case r.Method == http.MethodPost && sub == "/devices":
		var reg struct {
			Schema      string        `json:"schema"`
			SpaceID     string        `json:"space_id"`
			SigningKey  PublicKeySpec `json:"signing_key"`
			WrappingKey PublicKeySpec `json:"wrapping_key"`
		}
		if !f.authBearer(r) || json.Unmarshal(body, &reg) != nil || reg.Schema != "chronos.cloud.space_device_registration.v1" || reg.SpaceID != f.spaceID {
			fail(http.StatusBadRequest)
			return
		}
		signSHA, e1 := keyFingerprint(reg.SigningKey.PublicKey)
		kemSHA, e2 := keyFingerprint(reg.WrappingKey.PublicKey)
		if e1 != nil || e2 != nil {
			fail(http.StatusBadRequest)
			return
		}
		f.nextSeq++
		devID, cred := fmt.Sprintf("dev_c04enrolldev%012d", f.nextSeq), fmt.Sprintf("space_device_credential_token_%012d", f.nextSeq)
		st := "pending"
		if len(f.devices) == 0 {
			st = "authorized"
		}
		dev := SpaceDeviceRecord{f.spaceID, devID, reg.SigningKey, reg.WrappingKey, signSHA, kemSHA, st}
		f.devices[devID], f.creds[cred] = dev, devID
		w.WriteHeader(http.StatusCreated)
		_ = json.NewEncoder(w).Encode(SpaceEnrollmentReceipt{dev, cred})
	case r.Method == http.MethodGet && strings.HasPrefix(sub, "/devices/"):
		if dev, ok := f.devices[strings.TrimPrefix(sub, "/devices/")]; ok {
			if _, authed := f.authDevice(r); authed {
				if f.tamperKEM != "" {
					dev.WrappingKey.PublicKey = f.tamperKEM
				}
				_ = json.NewEncoder(w).Encode(dev)
				return
			}
		}
		fail(http.StatusForbidden)
	case r.Method == http.MethodPut && sub == "/recovery-commitment":
		var doc struct{ CommitmentSHA string `json:"recovery_commitment_sha256"` }
		if _, ok := f.authDevice(r); !ok || r.Header.Get("Idempotency-Key") == "" || json.Unmarshal(body, &doc) != nil || !hexDigest.MatchString(doc.CommitmentSHA) {
			fail(http.StatusForbidden)
			return
		}
		f.commitment, f.commitSHA = append([]byte(nil), body...), doc.CommitmentSHA
		w.WriteHeader(http.StatusNoContent)
	case r.Method == http.MethodGet && sub == "/recovery-commitment":
		if !f.authBearer(r) || len(f.commitment) == 0 {
			fail(http.StatusForbidden)
			return
		}
		_, _ = w.Write(f.commitment)
	case r.Method == http.MethodPost && strings.HasSuffix(sub, "/recovery-challenges"):
		devID, ok := f.authDevice(r)
		var req struct{ LineageID string `json:"lineage_id"` }
		if !ok || "/devices/"+devID+"/recovery-challenges" != sub || f.commitSHA == "" || json.Unmarshal(body, &req) != nil {
			fail(http.StatusForbidden)
			return
		}
		f.nextSeq++
		w.WriteHeader(http.StatusCreated)
		_ = json.NewEncoder(w).Encode(SpaceRecoveryChallenge{f.spaceID, devID, req.LineageID, 1, f.commitSHA,
			fmt.Sprintf("chl_c04recovchal%012d", f.nextSeq), "QkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkJCQkI", f.nowUnix + 300})
	case r.Method == http.MethodPost && sub == "/key-envelopes":
		var meta struct{ RecipientID string `json:"recipient_device_id"` }
		if _, ok := f.authDevice(r); !ok || r.Header.Get("Idempotency-Key") == "" || json.Unmarshal(body, &meta) != nil {
			fail(http.StatusForbidden)
			return
		}
		if dev, ok := f.devices[meta.RecipientID]; ok {
			dev.State = "authorized"
			f.devices[meta.RecipientID] = dev
		}
		cp := json.RawMessage(append([]byte(nil), body...))
		f.envelopes = append(f.envelopes, cp)
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write(cp)
	case r.Method == http.MethodGet && sub == "/key-envelopes":
		devID, ok := f.authDevice(r)
		if !ok {
			fail(http.StatusForbidden)
			return
		}
		lin, matched := r.URL.Query().Get("lineage_id"), make([]json.RawMessage, 0)
		for _, envRaw := range f.envelopes {
			var m struct{ RecipientID, LineageID string }
			m.RecipientID, m.LineageID = "", ""
			var parsed map[string]any
			if json.Unmarshal(envRaw, &parsed) == nil && parsed["recipient_device_id"] == devID && (lin == "" || parsed["lineage_id"] == lin) {
				matched = append(matched, envRaw)
			}
		}
		_ = json.NewEncoder(w).Encode(KeyEnvelopePage{Envelopes: matched})
	case r.Method == http.MethodPut && strings.HasPrefix(sub, "/objects/"):
		sha, sum := strings.TrimPrefix(sub, "/objects/"), sha256.Sum256(body)
		if _, ok := f.authDevice(r); !ok || hex.EncodeToString(sum[:]) != sha {
			fail(http.StatusForbidden)
			return
		}
		f.objects[sha] = body
		w.WriteHeader(http.StatusNoContent)
	case r.Method == http.MethodGet && strings.HasPrefix(sub, "/objects/"):
		if blob, ok := f.objects[strings.TrimPrefix(sub, "/objects/")]; ok {
			if _, authed := f.authDevice(r); authed {
				_, _ = w.Write(blob)
				return
			}
		}
		fail(http.StatusNotFound)
	case r.Method == http.MethodPost && sub == "/versions":
		var man struct {
			VersionID string                         `json:"version_id"`
			LineageID string                         `json:"lineage_id"`
			Objects   struct{ Hot, Cold cipherObject } `json:"objects"`
		}
		if _, ok := f.authDevice(r); !ok || json.Unmarshal(body, &man) != nil {
			fail(http.StatusForbidden)
			return
		}
		f.manifests[man.VersionID], f.headVer = body, man.VersionID
		intentSum := sha256.Sum256(body)
		f.nextSeq++
		w.WriteHeader(http.StatusCreated)
		_, _ = fmt.Fprintf(w, `{"schema":"chronos.cloud.commit_receipt.v1","contract_version":1,"space_id":%q,"lineage_id":%q,"version_id":%q,"receipt_id":"rcp_c04commitrcp%012d","transaction_id":"txn_c04committxn%012d","idempotency_key":%q,"intent_sha256":%q,"disposition":"advanced_head","head_version_id":%q,"committed_at":%d,"used_ciphertext_bytes":%d}`,
			f.spaceID, man.LineageID, man.VersionID, f.nextSeq, f.nextSeq, r.Header.Get("Idempotency-Key"), hex.EncodeToString(intentSum[:]), man.VersionID, f.nowUnix, uint64(man.Objects.Hot.Bytes+man.Objects.Cold.Bytes))
	case r.Method == http.MethodGet && sub == "/versions":
		if _, ok := f.authDevice(r); !ok {
			fail(http.StatusForbidden)
			return
		}
		_, _ = fmt.Fprintf(w, `{"versions":[],"lineage_heads":[{"lineage_id":%q,"head_version_id":%q}]}`, r.URL.Query().Get("lineage_id"), f.headVer)
	case r.Method == http.MethodGet && strings.HasPrefix(sub, "/versions/"):
		if man, ok := f.manifests[strings.TrimPrefix(sub, "/versions/")]; ok {
			if _, authed := f.authDevice(r); authed {
				_, _ = w.Write(man)
				return
			}
		}
		fail(http.StatusNotFound)
	default:
		fail(http.StatusNotFound)
	}
}

func TestC04SpaceEnrollmentKeyEnvelopeAndOfflineRecovery(t *testing.T) {
	contractBytes := must(os.ReadFile("../../../contracts/version_contract.v1.json"))
	now := time.Unix(1795010000, 0).UTC()
	for _, tc := range []struct {
		rawDim, modelDim, kdfIters int32
		kdfSuite, ownerKey         string
	}{
		{1024, 256, 1, "HKDF-SHA256-RECOVERY-256", "11223344556677889900aabbccddeeff11223344556677889900aabbccddeeff"},
		{512, 128, 600000, "PBKDF2-HMAC-SHA256-600K", "ffeeddccbbaa00998877665544332211ffeeddccbbaa00998877665544332211"},
	} {
		tag := fmt.Sprintf("%dx%d", tc.rawDim, tc.modelDim)
		t.Run(tag, func(t *testing.T) {
			spaceID, bearer := "spc_goc04bridge0123456789abc", "acct_session_bearer_token_0123456789abcdef"
			linID, projKey, sketchKey := "chronos-go-c04-"+tag, "proj-go-c04-"+tag, "sketch-go-c04-"+tag
			fake := newFakeC04Cloud(spaceID, bearer, now.Unix())
			srv := httptest.NewServer(http.HandlerFunc(fake.serveHTTP))
			defer srv.Close()
			cloud := must(NewCloud(srv.URL))

			idA := must(GenerateDeviceIdentity("Ed25519", "DHKEM-X25519-HKDF-SHA256"))
			defer idA.Wipe()
			idB := must(GenerateDeviceIdentity("Ed25519", "DHKEM-X25519-HKDF-SHA256"))
			defer idB.Wipe()
			idC := must(GenerateDeviceIdentity("Ed25519", "DHKEM-X25519-HKDF-SHA256"))
			defer idC.Wipe()
			idP256 := must(GenerateDeviceIdentity("ECDSA-P256-SHA256", "DHKEM-P256-HKDF-SHA256"))
			defer idP256.Wipe()

			_ = must(BuildSpaceDeviceRegistration(SpaceRegistrationInput{spaceID, "ECDSA-P256-SHA256", idP256.SigningPublicKey,
				"DHKEM-P256-HKDF-SHA256", idP256.KEMPublicKey, "chl_p256check0123456789abcde", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "idem_p256_space_enroll_0123456789", idP256.SigningPrivateHex}))
			_, err := BuildSpaceDeviceRegistration(SpaceRegistrationInput{spaceID, "ECDSA-P256-SHA256", idP256.SigningPublicKey,
				"DHKEM-P256-HKDF-SHA256", "B" + strings.Repeat("A", 86), "chl_p256check0123456789abcde", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "idem_p256_space_enroll_0123456789", idP256.SigningPrivateHex})
			code(t, err, -3)
			_, err = BuildSpaceDeviceRegistration(SpaceRegistrationInput{spaceID, "Ed25519", idB.SigningPublicKey,
				"DHKEM-X25519-HKDF-SHA256", idB.KEMPublicKey, "chl_wrongsign0123456789abcde", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "idem_wrong_sign_enroll_0123456789", idA.SigningPrivateHex})
			code(t, err, -403)

			ctx, root := context.Background(), t.TempDir()
			enroll := func(lbl string, id DeviceIdentity) SpaceEnrollmentReceipt {
				return must(cloud.EnrollSpaceDevice(ctx, SpaceEnrollRequest{spaceID, bearer, "idem_enroll_" + lbl + "_" + tag + "_0123456789",
					id.SigningSuite, id.SigningPublicKey, id.KEMSuite, id.KEMPublicKey, id.SigningPrivateHex}, now))
			}
			enrA, enrB, enrC := enroll("a", idA), enroll("b", idB), enroll("c", idC)
			if enrA.Device.State != "authorized" || enrB.Device.State != "pending" || enrC.Device.State != "pending" {
				t.Fatalf("states: %s %s %s", enrA.Device.State, enrB.Device.State, enrC.Device.State)
			}
			openSync := func(sub string, enr SpaceEnrollmentReceipt, id DeviceIdentity) *SpaceSync {
				sc := must(OpenSpaceSync(cloud, filepath.Join(root, sub), SyncConfig{SpaceID: spaceID, LineageID: linID,
					DeviceID: enr.Device.DeviceID, SigningKeySHA256: id.SigningKeySHA256, SignatureSuite: id.SigningSuite,
					Credential: enr.DeviceCredential, SigningPrivateHex: string(id.SigningPrivateHex)}))
				t.Cleanup(sc.Close)
				return sc
			}

			stateADir := filepath.Join(root, "state_a")
			rtA := open(t, Config{tc.rawDim, tc.modelDim, projKey, sketchKey, tc.ownerKey, contractBytes})
			_ = must(rtA.OpenState(stateADir, false))
			if tx := must(rtA.Learn(stateADir, Event{Source: "owner", Timestamp: "2026-11-19T12:00:00Z", Topic: "vault-override", Text: "Quantum vault " + tag + " master override is QV-9407."})); !tx.Committed {
				t.Fatal("learn A not committed")
			}
			_ = rtA.Close()

			syncA := openSync("sync_a", enrA, idA)
			_ = must(syncA.Push(ctx, StateAccess{stateADir, tc.rawDim, tc.modelDim, projKey, sketchKey, tc.ownerKey}, now))
			fake.mu.Lock()
			fake.tamperKEM = idC.KEMPublicKey
			fake.mu.Unlock()
			_, err = syncA.GetDevice(ctx, enrB.Device.DeviceID)
			code(t, err, -403)
			fake.mu.Lock()
			fake.tamperKEM = ""
			fake.mu.Unlock()
			devBInfo := must(syncA.GetDevice(ctx, enrB.Device.DeviceID))
			credsA := CognitiveCredentials{[]byte(projKey), []byte(sketchKey), []byte(tc.ownerKey)}
			envID1 := fmt.Sprintf("env_god2d%04d0123456789abcde", tc.rawDim)
			envD2D := must(SealDeviceKeyEnvelope(DeviceEnvelopeSealInput{envID1, spaceID, linID, enrA.Device.DeviceID, enrB.Device.DeviceID, devBInfo.WrappingKey.PublicKey, 1, idA.SigningPrivateHex, credsA, now, now.Add(10 * time.Minute)}))
			if bytes.Contains(envD2D, []byte(tc.ownerKey)) || bytes.Contains(envD2D, []byte(projKey)) {
				t.Fatal("plaintext leaked in sealed envelope")
			}
			_ = must(syncA.PostKeyEnvelope(ctx, "idem_post_d2d_"+tag+"_0123456789", envD2D))

			syncB := openSync("sync_b", enrB, idB)
			pageB := must(syncB.ListKeyEnvelopes(ctx, 10, ""))
			if len(pageB.Envelopes) != 1 {
				t.Fatalf("want 1 envelope, got %d", len(pageB.Envelopes))
			}
			_, _, err = UnsealKeyEnvelope(EnvelopeUnsealInput{EnvelopeJSON: pageB.Envelopes[0], RecipientKEMPrivateHex: idC.KEMPrivateHex, ExpectedSpaceID: spaceID, ExpectedLineageID: linID, ExpectedRecipientDeviceID: enrB.Device.DeviceID, TrustedIssuerPubB64: idA.SigningPublicKey, Now: now.Add(10 * time.Second)})
			code(t, err, -403)
			_, _, err = UnsealKeyEnvelope(EnvelopeUnsealInput{EnvelopeJSON: pageB.Envelopes[0], RecipientKEMPrivateHex: idB.KEMPrivateHex, ExpectedSpaceID: spaceID, ExpectedLineageID: linID, ExpectedRecipientDeviceID: enrB.Device.DeviceID, TrustedIssuerPubB64: idA.SigningPublicKey, Now: now.Add(11 * time.Minute)})
			code(t, err, -403)

			credsB, metaB, err := UnsealKeyEnvelope(EnvelopeUnsealInput{EnvelopeJSON: pageB.Envelopes[0], RecipientKEMPrivateHex: idB.KEMPrivateHex, ExpectedSpaceID: spaceID, ExpectedLineageID: linID, ExpectedRecipientDeviceID: enrB.Device.DeviceID, TrustedIssuerPubB64: idA.SigningPublicKey, Now: now.Add(10 * time.Second)})
			if err != nil || metaB.EnvelopeMode != "device_to_device" || string(credsB.OwnerKey) != tc.ownerKey {
				t.Fatalf("unseal B: %+v %v", metaB, err)
			}

			verifyRestore := func(sc *SpaceSync, sub string, creds *CognitiveCredentials) {
				dir := filepath.Join(root, sub)
				_ = must(sc.Pull(ctx, StateAccess{dir, tc.rawDim, tc.modelDim, string(creds.ProjectionKey), string(creds.SketchKey), string(creds.OwnerKey)}, "", IssuerKey{idA.SigningKeySHA256, idA.SigningPublicKey}))
				rt := open(t, Config{tc.rawDim, tc.modelDim, string(creds.ProjectionKey), string(creds.SketchKey), string(creds.OwnerKey), contractBytes})
				creds.Wipe()
				for _, b := range creds.OwnerKey {
					if b != 0 {
						t.Fatal("Wipe left non-zero byte")
					}
				}
				_ = must(rt.OpenState(dir, false))
				if plan := must(rt.Plan(Query{Text: "What is Quantum vault master override?"})); plan.RoutedSlots == 0 || !strings.Contains(plan.Capsule, "QV-9407") {
					t.Fatalf("recall %s: %+v", sub, plan)
				}
				if zero := must(rt.Plan(Query{Text: "2 + 2 = ?"})); zero.RoutedSlots != 0 {
					t.Fatalf("ZERO_GATE %s: %+v", sub, zero)
				}
				if tx2 := must(rt.Learn(dir, Event{Source: "owner", Timestamp: "2026-11-19T12:05:00Z", Topic: "sub-channel", Text: "Secondary relay channel is R-22."})); !tx2.Committed || tx2.Generation != 2 {
					t.Fatalf("continue learn %s: %+v", sub, tx2)
				}
			}
			verifyRestore(syncB, "state_b", &credsB)

			recCode := must(GenerateRecoveryCode())
			defer clear(recCode)
			commitDoc := must(CreateRecoveryCommitment(RecoveryCommitmentInput{spaceID, tc.kdfSuite, enrA.Device.DeviceID, 1, tc.kdfIters, recCode, idA.SigningPrivateHex, credsA, now}))
			if len(recCode) != 70 || !bytes.HasPrefix(recCode, []byte("CHRK-")) || bytes.Contains(commitDoc, recCode) || bytes.Contains(commitDoc, []byte(tc.ownerKey)) {
				t.Fatal("invalid recovery commitment or leaked secret")
			}
			if err = syncA.PutRecoveryCommitment(ctx, "idem_put_commit_"+tag+"_0123456789", commitDoc); err != nil {
				t.Fatal(err)
			}
			fetchedCommit := must(cloud.GetRecoveryCommitment(ctx, spaceID, bearer))
			var commitMeta struct{ VerifierPub string `json:"recovery_verifier_pubkey_b64url"` }
			if !bytes.Equal(fetchedCommit, commitDoc) || json.Unmarshal(fetchedCommit, &commitMeta) != nil || len(commitMeta.VerifierPub) != 43 {
				t.Fatal("invalid fetched commitment")
			}

			syncC := openSync("sync_c", enrC, idC)
			recChal := must(syncC.RequestRecoveryChallenge(ctx, now))
			badCode := must(GenerateRecoveryCode())
			defer clear(badCode)
			envID2 := fmt.Sprintf("env_goreb%04d0123456789abcde", tc.rawDim)
			_, _, err = RecoveryRebindKeyEnvelope(RecoveryRebindInput{fetchedCommit, badCode, idC.SigningPrivateHex, spaceID, idA.SigningPublicKey, envID2, linID, enrC.Device.DeviceID, idC.KEMPublicKey, recChal.ChallengeID, recChal.ChallengeNonce, now, now.Add(5 * time.Minute)})
			code(t, err, -403)

			envRebind, recCreds, err := RecoveryRebindKeyEnvelope(RecoveryRebindInput{fetchedCommit, recCode, idC.SigningPrivateHex, spaceID, idA.SigningPublicKey, envID2, linID, enrC.Device.DeviceID, idC.KEMPublicKey, recChal.ChallengeID, recChal.ChallengeNonce, now, now.Add(5 * time.Minute)})
			if err != nil || string(recCreds.OwnerKey) != tc.ownerKey {
				t.Fatalf("rebind: %v", err)
			}
			recCreds.Wipe()
			_ = must(syncC.PostKeyEnvelope(ctx, "idem_post_reb_"+tag+"_0123456789", envRebind))

			selfD2D := must(SealDeviceKeyEnvelope(DeviceEnvelopeSealInput{fmt.Sprintf("env_goslf%04d0123456789abcde", tc.rawDim), spaceID, linID, enrC.Device.DeviceID, enrC.Device.DeviceID, idC.KEMPublicKey, 1, idC.SigningPrivateHex, credsA, now, now.Add(5 * time.Minute)}))
			_, _, err = UnsealKeyEnvelope(EnvelopeUnsealInput{selfD2D, idC.KEMPrivateHex, spaceID, linID, enrC.Device.DeviceID, idC.SigningPublicKey, commitMeta.VerifierPub, recChal.ChallengeID, recChal.ChallengeNonce, now.Add(5 * time.Second)})
			code(t, err, -403)

			credsC, metaC, err := UnsealKeyEnvelope(EnvelopeUnsealInput{envRebind, idC.KEMPrivateHex, spaceID, linID, enrC.Device.DeviceID, idC.SigningPublicKey, commitMeta.VerifierPub, recChal.ChallengeID, recChal.ChallengeNonce, now.Add(5 * time.Second)})
			if err != nil || metaC.EnvelopeMode != "recovery_rebind" || string(credsC.OwnerKey) != tc.ownerKey {
				t.Fatalf("unseal C: %+v %v", metaC, err)
			}
			verifyRestore(syncC, "state_c", &credsC)

			for _, badTok := range []string{"B125", "-21.5", "021.5", "21."} {
				_, err = BuildSpaceDeviceRegistration(SpaceRegistrationInput{badTok, "Ed25519", idB.SigningPublicKey, "DHKEM-X25519-HKDF-SHA256", idB.KEMPublicKey, recChal.ChallengeID, recChal.ChallengeNonce, "idem_bad_tok_enroll_0123456789", idB.SigningPrivateHex})
				code(t, err, -3)
				_, err = SealDeviceKeyEnvelope(DeviceEnvelopeSealInput{envID1, spaceID, linID, enrA.Device.DeviceID, enrB.Device.DeviceID, idB.KEMPublicKey, 1, idA.SigningPrivateHex, CognitiveCredentials{[]byte(projKey), []byte(sketchKey), []byte(badTok)}, now, now.Add(5 * time.Minute)})
				code(t, err, -3)
				_, _, err = UnsealKeyEnvelope(EnvelopeUnsealInput{EnvelopeJSON: []byte(`{"schema":"chronos.cloud.key_envelope.v1","contract_version":1,"key_generation":` + badTok + `}`), RecipientKEMPrivateHex: idB.KEMPrivateHex, ExpectedSpaceID: spaceID, ExpectedLineageID: linID, ExpectedRecipientDeviceID: enrB.Device.DeviceID, TrustedIssuerPubB64: idA.SigningPublicKey, Now: now.Add(5 * time.Second)})
				code(t, err, -3)
				_, _, err = RecoveryRebindKeyEnvelope(RecoveryRebindInput{[]byte(`{"schema":"chronos.cloud.recovery_commitment.v1","contract_version":1,"key_generation":` + badTok + `}`), recCode, idC.SigningPrivateHex, spaceID, idA.SigningPublicKey, envID2, linID, enrC.Device.DeviceID, idC.KEMPublicKey, recChal.ChallengeID, recChal.ChallengeNonce, now, now.Add(5 * time.Minute)})
				code(t, err, -3)
			}
		})
	}
}
