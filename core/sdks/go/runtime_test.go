// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.
package chronos

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
)

func config(t *testing.T, dimension int32) Config {
	t.Helper()
	manifest, err := os.ReadFile("../../../contracts/version_contract.v1.json")
	if err != nil {
		t.Fatal(err)
	}
	return Config{RawDimension: dimension, ProjectionKey: "go-synthetic-projection",
		SketchKey: "go-synthetic-sketch", OwnerKey: "go-synthetic-owner", VersionContract: manifest}
}
func open(t *testing.T, cfg Config) *Runtime {
	t.Helper()
	r, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { r.Close() })
	return r
}
func event() Event {
	return Event{Source: "owner", Timestamp: "2026-11-16T10:00:00Z", Topic: "architecture-review",
		Text: "星海七号架构评审在B座402室举行。"}
}
func question() Query {
	return Query{Text: "星海七号架构评审在哪个房间举行？", ValidAt: "2026-11-16T12:00:00Z", KnownAt: "2026-11-16T12:00:00Z"}
}
func code(t *testing.T, err error, expected int32) {
	t.Helper()
	var native *NativeError
	if !errors.As(err, &native) || native.Code != expected {
		t.Fatalf("want code %d, got %v", expected, err)
	}
}

func TestLearningPersistsAndRestoresNativeReadout(t *testing.T) {
	for _, dimension := range []int32{1024, 4096} {
		t.Run(strconv.Itoa(int(dimension)), func(t *testing.T) {
			cfg := config(t, dimension)
			r := open(t, cfg)
			dir := filepath.Join(t.TempDir(), "state")
			before, err := r.OpenState(dir, false)
			if err != nil || before.Generation != 0 {
				t.Fatalf("bootstrap: %+v %v", before, err)
			}
			txn, err := r.Learn(dir, event())
			if err != nil || !txn.Committed || txn.Generation != 1 {
				t.Fatalf("learn: %+v %v", txn, err)
			}
			after, err := r.Status()
			if err != nil || after.HotDigest == before.HotDigest || after.Generation != 1 {
				t.Fatalf("state did not change: %v", err)
			}
			plan, err := r.Plan(question())
			if err != nil || plan.RoutedSlots == 0 || !strings.Contains(plan.Capsule, "402") {
				t.Fatalf("native readout: %+v %v", plan, err)
			}
			digest := sha256.Sum256([]byte(plan.Capsule))
			if hex.EncodeToString(digest[:]) != plan.CapsuleHash {
				t.Fatal("capsule bytes/hash disagree")
			}
			if err := r.Close(); err != nil {
				t.Fatal(err)
			}
			restored := open(t, cfg)
			status, err := restored.OpenState(dir, false)
			if err != nil || status.CommittedHotHash != txn.HotHash || status.CommittedColdHash != txn.ColdHash {
				t.Fatalf("durable hashes: %+v %v", status, err)
			}
			fresh, err := restored.Plan(question())
			if err != nil || fresh.Capsule != plan.Capsule || fresh.CapsuleHash != plan.CapsuleHash {
				t.Fatalf("fresh readout differs: %v", err)
			}
			short := question()
			short.MaxCapsuleBytes = 1
			_, err = restored.Plan(short)
			code(t, err, -28)
			again, err := restored.Plan(question())
			if err != nil || again.Capsule != fresh.Capsule {
				t.Fatal("short buffer changed subsequent readout")
			}
			zeroQuery := question()
			zeroQuery.Text = "2 + 2 = ?"
			zero, err := restored.Plan(zeroQuery)
			if err != nil || zero.RoutedSlots != 0 {
				t.Fatalf("ZERO_GATE: %+v %v", zero, err)
			}
			clue := event()
			clue.Timestamp = "2026-11-16T11:00:00Z"
			clue.Text = "新的会议记录补充说明：星海七号架构评审在B座402室举行。"
			replay, err := restored.Reinterpret(dir, clue)
			if err != nil || !replay.Committed || replay.Generation != 2 {
				t.Fatalf("reinterpret: %+v %v", replay, err)
			}
		})
	}
}

func TestSourceIdentityIsPassedThrough(t *testing.T) {
	r := open(t, config(t, 1024))
	dir := filepath.Join(t.TempDir(), "state")
	if _, err := r.OpenState(dir, false); err != nil {
		t.Fatal(err)
	}
	observation := event()
	observation.Source = "synthetic-observation"
	if _, err := r.Learn(dir, observation); err != nil {
		t.Fatal(err)
	}
	s, err := r.Status()
	if err != nil || s.HotSlots != 0 || s.ColdRecords == 0 {
		t.Fatalf("non-owner evidence must retain native corroboration semantics: %+v %v", s, err)
	}
}

func TestExactContractAndCStringRejection(t *testing.T) {
	cfg := config(t, 1024)
	for _, invalid := range []string{"B125", "-21.5", "021.5", "21."} {
		bad := cfg
		bad.VersionContract = []byte(strings.Replace(string(cfg.VersionContract), `"contract_version":1`, `"contract_version":`+invalid, 1))
		if r, err := New(bad); err == nil {
			r.Close()
			t.Fatalf("accepted invalid native number %q", invalid)
		}
	}
	bad := cfg
	bad.VersionContract = []byte(strings.Replace(string(cfg.VersionContract), "9.3.0-native-ca", "9.3.0-unknown", 1))
	_, err := New(bad)
	code(t, err, -426)
	for _, key := range []string{"", "prefix\x00suffix", string([]byte{0xff})} {
		bad = cfg
		bad.OwnerKey = key
		if r, err := New(bad); err == nil {
			r.Close()
			t.Fatal("accepted invalid key")
		}
	}
	r := open(t, cfg)
	dir := filepath.Join(t.TempDir(), "state")
	before, err := r.OpenState(dir, false)
	if err != nil {
		t.Fatal(err)
	}
	for _, value := range []string{"valid\x00hidden", string([]byte{0xff})} {
		badEvent := event()
		badEvent.Text = value
		_, err := r.Learn(dir, badEvent)
		code(t, err, -22)
	}
	after, err := r.Status()
	if err != nil || before != after {
		t.Fatal("invalid text mutated native state")
	}
}

func TestNativeRecoveryAuthorizationAndDirectoryIsolation(t *testing.T) {
	cfg := config(t, 1024)
	dir := filepath.Join(t.TempDir(), "state")
	r := open(t, cfg)
	if _, err := r.OpenState(dir, false); err != nil {
		t.Fatal(err)
	}
	first, err := r.Learn(dir, event())
	if err != nil {
		t.Fatal(err)
	}
	next := event()
	next.Topic = "second-experience"
	next.Text = "晨星小组的实验记录保存在蓝色文件夹中。"
	if _, err := r.Learn(dir, next); err != nil {
		t.Fatal(err)
	}
	badCfg := cfg
	badCfg.OwnerKey = "different-synthetic-owner"
	wrongOwner := open(t, badCfg)
	_, err = wrongOwner.OpenState(dir, false)
	code(t, err, -403)
	foreign := filepath.Join(t.TempDir(), "foreign")
	if err := os.Mkdir(foreign, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(foreign, "keep.txt"), []byte("unrelated"), 0600); err != nil {
		t.Fatal(err)
	}
	before, _ := r.Status()
	if _, err := r.Learn(foreign, next); err == nil {
		t.Fatal("overwrote occupied state directory")
	}
	after, _ := r.Status()
	if before != after {
		t.Fatal("foreign directory rejection mutated state")
	}
	r.Close()
	manifest := filepath.Join(dir, "generation_manifest.json")
	if err := os.WriteFile(manifest, []byte("torn"), 0600); err != nil {
		t.Fatal(err)
	}
	recovering := open(t, cfg)
	_, err = recovering.OpenState(dir, false)
	code(t, err, -412)
	unchanged, _ := os.ReadFile(manifest)
	if string(unchanged) != "torn" {
		t.Fatal("implicit rollback rewrote manifest")
	}
	s, err := recovering.OpenState(dir, true)
	if err != nil || !s.RolledBack || s.Generation != first.Generation || s.CommittedHotHash != first.HotHash {
		t.Fatalf("explicit recovery: %+v %v", s, err)
	}
	plan, err := recovering.Plan(question())
	if err != nil || plan.RoutedSlots == 0 || !strings.Contains(plan.Capsule, "402") {
		t.Fatal("recovery lost committed cognition")
	}
}

func TestConcurrentCloseAndCopiedHandle(t *testing.T) {
	r := open(t, config(t, 1024))
	copy := *r
	var wg sync.WaitGroup
	for i := 0; i < 48; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			if i%7 == 0 {
				copy.Close()
				return
			}
			_, err := r.Status()
			if err != nil && !errors.Is(err, ErrClosed) {
				t.Errorf("concurrent status: %v", err)
			}
		}(i)
	}
	wg.Wait()
	if _, err := copy.Status(); !errors.Is(err, ErrClosed) {
		t.Fatalf("copied handle survived close: %v", err)
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	var empty Runtime
	if _, err := empty.Status(); !errors.Is(err, ErrClosed) {
		t.Fatal("zero value handle was usable")
	}
}
