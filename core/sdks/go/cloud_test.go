// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import (
	"bytes"
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sync/atomic"
	"testing"
)

func TestCloudConfinesScopedCredentials(t *testing.T) {
	var redirected atomic.Bool
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		redirected.Store(true)
		w.WriteHeader(http.StatusNoContent)
	}))
	defer receiver.Close()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Chronos-Space-Authorization") == "" || r.Header.Get("Authorization") != "" {
			t.Error("space request lost its credential scope")
		}
		http.Redirect(w, r, receiver.URL, http.StatusTemporaryRedirect)
	}))
	defer server.Close()
	for _, origin := range []string{"http://example.test", server.URL + "/space", server.URL + "?x=1", "http://user@127.0.0.1"} {
		if _, err := NewCloud(origin); err == nil {
			t.Fatal("invalid credential origin was accepted")
		}
	}
	client, err := NewCloud(server.URL)
	if err != nil {
		t.Fatal(err)
	}
	config := SyncConfig{SpaceID: "spc_aaaaaaaaaaaaaaaaaaaa", Credential: "synthetic_space_credential"}
	s := &spaceState{cloud: client, config: config}
	_, err = client.json(context.Background(), http.MethodGet, s.path()+"/entitlement", s.headers(), nil)
	var response *CloudError
	if !errors.As(err, &response) || response.Status != http.StatusTemporaryRedirect || redirected.Load() {
		t.Fatal("cloud request must stop at the configured origin")
	}
}

func TestPendingProofPreservesExactBytes(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "proof.json")
	input := &pendingProof{Intent: digest([]byte("bound policy")), Body: []byte(`{ "iat": 1795199999, "proof": "fixture" }`)}
	if err := writePendingProof(path, input); err != nil {
		t.Fatal(err)
	}
	out, err := readPendingProof(path)
	if err != nil || out == nil || out.Intent != input.Intent || !bytes.Equal(out.Body, input.Body) {
		t.Fatal("lease proof was not preserved exactly across reopen")
	}
	if err := os.Chmod(path, 0644); err != nil {
		t.Fatal(err)
	}
	_, err = readPendingProof(path)
	code(t, err, -403)
	if err := removePendingProof(path); err != nil {
		t.Fatal(err)
	}
	if out, err := readPendingProof(path); err != nil || out != nil {
		t.Fatal("completed proof must disappear from the journal")
	}
}

func TestLeaseExchangeKeepsOnlyUnresolvedProofs(t *testing.T) {
	cases := []struct {
		name    string
		failure error
		pending bool
	}{
		{"invalid request", &CloudError{Status: http.StatusBadRequest}, false},
		{"policy rejection", &CloudError{Status: http.StatusForbidden}, false},
		{"idempotency conflict", &CloudError{Status: http.StatusConflict}, false},
		{"rate limit", &CloudError{Status: http.StatusTooManyRequests}, false},
		{"unavailable service", &CloudError{Status: http.StatusServiceUnavailable}, true},
		{"interrupted transport", ErrCloudUnavailable, true},
		{"canceled operation", context.Canceled, true},
	}
	proof := &pendingProof{Intent: digest([]byte("lease request")), Body: []byte(`{"proof":"fixture"}`)}
	state := &leaseState{}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "proof.json")
			if err := writePendingProof(path, proof); err != nil {
				t.Fatal(err)
			}
			if err := state.exchangeError(path, "", tc.failure); err != tc.failure {
				t.Fatalf("expected original failure, got %v", err)
			}
			got, err := readPendingProof(path)
			if err != nil || (got != nil) != tc.pending {
				t.Fatalf("pending proof state differs from request outcome: %v", err)
			}
			if got != nil && !bytes.Equal(got.Body, proof.Body) {
				t.Fatal("unresolved proof bytes changed")
			}
		})
	}
}
