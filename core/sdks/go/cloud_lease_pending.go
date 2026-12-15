// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import (
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
)

// The request body is kept byte-for-byte for service idempotency. It may
// contain a one-time enrollment ticket, so this journal is owner-private.
type pendingProof struct {
	Intent string `json:"intent_sha256"`
	Body   []byte `json:"proof"`
}

func readPendingProof(path string) (*pendingProof, error) {
	st, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil || !st.Mode().IsRegular() || st.Mode().Perm()&0077 != 0 || st.Size() > controlLimit {
		return nil, &NativeError{"private lease proof journal", -403}
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, &NativeError{"read lease proof journal", -2}
	}
	defer f.Close()
	body, err := io.ReadAll(io.LimitReader(f, controlLimit+1))
	if err != nil || len(body) > controlLimit {
		return nil, &NativeError{"read lease proof journal", -2}
	}
	defer clear(body)
	var out pendingProof
	if json.Unmarshal(body, &out) != nil || !hexDigest.MatchString(out.Intent) || len(out.Body) == 0 {
		return nil, &NativeError{"invalid lease proof journal", -3}
	}
	if err := checkWire(out.Body); err != nil {
		return nil, err
	}
	return &out, nil
}

func writePendingProof(path string, pending *pendingProof) error {
	body, err := json.Marshal(pending)
	if err != nil || len(body) > controlLimit {
		return &NativeError{"encode lease proof journal", -22}
	}
	defer clear(body)
	directory := filepath.Dir(path)
	tmp, err := os.CreateTemp(directory, ".lease-proof-")
	if err != nil {
		return &NativeError{"create lease proof journal", -2}
	}
	defer os.Remove(tmp.Name())
	_, writeErr := tmp.Write(body)
	syncErr := tmp.Sync()
	closeErr := tmp.Close()
	if writeErr != nil || syncErr != nil || closeErr != nil || os.Rename(tmp.Name(), path) != nil {
		return &NativeError{"persist lease proof journal", -2}
	}
	return syncProofDirectory(directory)
}

func removePendingProof(path string) error {
	err := os.Remove(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return &NativeError{"clear lease proof journal", -2}
	}
	return syncProofDirectory(filepath.Dir(path))
}

func syncProofDirectory(path string) error {
	dir, err := os.Open(path)
	if err != nil {
		return &NativeError{"open lease proof directory", -2}
	}
	defer dir.Close()
	if dir.Sync() != nil {
		return &NativeError{"sync lease proof directory", -2}
	}
	return nil
}
