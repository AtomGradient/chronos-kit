// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.

package chronos

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func buildSignedV9rkBytesGo(dEm int32) []byte {
	var buf bytes.Buffer
	w32u := func(v uint32) { _ = binary.Write(&buf, binary.LittleEndian, v) }
	w32i := func(v int32) { _ = binary.Write(&buf, binary.LittleEndian, v) }
	wF := func(arr []float32) { _ = binary.Write(&buf, binary.LittleEndian, arr) }
	dem := int(dEm)
	dSem := 192
	dRole := 128
	w32u(0x4B523956)
	w32u(1)
	w32u(1)
	w32i(dEm)
	w32i(256)
	w32i(int32(dRole))
	w32i(int32(dSem))
	w32i(24)
	buf.Write(make([]byte, 32)) // anchor_calibration_sha256
	wF(make([]float32, dem))
	wF(make([]float32, dem))
	wF(make([]float32, dSem*dem))
	wSemHm := make([]float32, dSem*dem)
	for i := 0; i < dSem && i < dem; i++ {
		wSemHm[i*dem+i] = 1.0
	}
	wF(wSemHm)
	wF(make([]float32, dSem))
	wF(make([]float32, dRole*dem))
	wHm := make([]float32, dRole*dem)
	for r := 0; r < dRole && r < dem; r++ {
		wHm[r*dem+r] = 1.0
	}
	wF(wHm)
	onesRole := make([]float32, dRole)
	for r := 0; r < dRole; r++ {
		onesRole[r] = 1.0
	}
	wF(onesRole)
	wF(make([]float32, dRole))
	wF(make([]float32, 66820))
	wF(onesRole)
	wF(make([]float32, 123588))
	wF([]float32{0.85, 0.85, 0.65, 0.0, 0.0, 0.0})
	buf.Write(append([]byte("Shuhong_5201314"), 0))
	sum := sha256.Sum256(buf.Bytes())
	buf.WriteString(hex.EncodeToString(sum[:]))
	return buf.Bytes()
}

func TestLearnABIDecoupledTiersAndIntrospectReplaySelf(t *testing.T) {
	if got := LearnABIVersion(); got != 1 {
		t.Fatalf("LearnABIVersion() = %d, want 1", got)
	}
	stdProf, err := ResolveLearnTierProfile(LearnTierStandard)
	if err != nil || stdProf.MaxHotSlots != 32 || stdProf.DefaultColdMaxRecords != 4096 || stdProf.BinarySchemaCoupled {
		t.Fatalf("Standard tier profile mismatch: %+v err=%v", stdProf, err)
	}
	proProf, err := ResolveLearnTierProfile(LearnTierPro)
	if err != nil || proProf.MaxHotSlots != 64 || proProf.DefaultColdMaxRecords != 16384 || proProf.BinarySchemaCoupled {
		t.Fatalf("Pro tier profile mismatch: %+v err=%v", proProf, err)
	}
	maxProf, err := ResolveLearnTierProfile(LearnTierMax)
	if err != nil || maxProf.MaxHotSlots != 128 || maxProf.DefaultColdMaxRecords != 32768 || maxProf.BinarySchemaCoupled {
		t.Fatalf("Max tier profile mismatch: %+v err=%v", maxProf, err)
	}

	sess, err := NewLearnSession(LearnConfig{
		TierKind:      LearnTierStandard,
		MaxHotSlots:   16,
		ProjectionKey: "go_learn_proj_v1",
		SketchKey:     "go_learn_sketch_v1",
		OwnerKey:      "go_learn_owner_secret_v1",
	})
	if err != nil {
		t.Fatalf("NewLearnSession failed: %v", err)
	}
	defer sess.Close()

	if _, err := sess.IngestObservation("owner", LearnSourceOwnerExplicit, "2026-12-07T08:00:00Z", "gate_pin", "North gate code is 7741."); err != nil {
		t.Fatalf("IngestObservation failed: %v", err)
	}
	if err := sess.SetSelfInvariant("security_token", "pocket_vault", 1.0, 0.99); err != nil {
		t.Fatalf("SetSelfInvariant failed: %v", err)
	}
	inv, err := sess.QuerySelfInvariant("security_token")
	if err != nil || !strings.Contains(inv, "pocket_vault") {
		t.Fatalf("QuerySelfInvariant = %q err=%v", inv, err)
	}
	intro, err := sess.Introspect("", true, 16, 0)
	if err != nil || !strings.Contains(intro, "chronos.learn.introspection.v1") {
		t.Fatalf("Introspect = %q err=%v", intro, err)
	}
	if _, err := sess.Replay("", "2026-12-07T08:30:00Z", 1); err != nil {
		t.Fatalf("Replay failed: %v", err)
	}

	stateDir := t.TempDir()
	srec, err := sess.SaveGeneration(stateDir, 1)
	if err != nil || srec.HotSchemaVersion != 2 || srec.HotBytes > 16*1024*1024 {
		t.Fatalf("SaveGeneration = %+v err=%v", srec, err)
	}

	sess2, err := NewLearnSession(LearnConfig{
		ProjectionKey: "go_learn_proj_v1",
		SketchKey:     "go_learn_sketch_v1",
		OwnerKey:      "go_learn_owner_secret_v1",
	})
	if err != nil {
		t.Fatalf("NewLearnSession reload failed: %v", err)
	}
	defer sess2.Close()
	if _, err := sess2.LoadGeneration(stateDir, false); err != nil {
		t.Fatalf("LoadGeneration failed: %v", err)
	}
	info, err := sess2.Info()
	if err != nil || info.MaxHotSlots != 16 {
		t.Fatalf("16-slot reload capacity = %+v err=%v", info, err)
	}
}

func TestLearnV2ABIFullTenOperationsAndMerge(t *testing.T) {
	world, err := NewLearnSession(LearnConfig{
		TierKind:      LearnTierStandard,
		MaxHotSlots:   16,
		ProjectionKey: "go_v2_proj",
		SketchKey:     "go_v2_sketch",
		OwnerKey:      "go_v2_world_owner",
	})
	if err != nil {
		t.Fatalf("NewLearnSession(world) failed: %v", err)
	}
	defer world.Close()

	if err := world.SetCapsuleFormatV2(LearnCapsuleStructuredAntiBleed); err != nil {
		t.Fatalf("SetCapsuleFormatV2 failed: %v", err)
	}
	if err := world.ConfigureColdPagingV2(true, 16, true); err != nil {
		t.Fatalf("ConfigureColdPagingV2 failed: %v", err)
	}
	pstats, err := world.ColdPagingStatsV2()
	if err != nil || pstats.PreadPageDecrypts != 0 || pstats.FullColdRecordsUnpacked != 0 {
		t.Fatalf("ColdPagingStatsV2 = %+v err=%v", pstats, err)
	}

	const d = 256
	rkPath := filepath.Join(t.TempDir(), "chronos_coupling.v9rk")
	if err := os.WriteFile(rkPath, buildSignedV9rkBytesGo(d), 0o600); err != nil {
		t.Fatalf("WriteFile(v9rk) failed: %v", err)
	}
	if err := world.LoadV9rkBridge(rkPath); err != nil {
		t.Fatalf("LoadV9rkBridge failed: %v", err)
	}
	if rkInfo, err := world.Info(); err != nil || !rkInfo.HasV9rkBridge || rkInfo.V9rkDEm != d {
		t.Fatalf("Info() after LoadV9rkBridge = %+v err=%v", rkInfo, err)
	}

	ing, err := world.IngestExperienceV2(LearnExperienceV2{
		Source:          "owner",
		ObservedAtUTC:   "2026-12-08T12:00:00Z",
		Topic:           "dock_valve",
		Text:            "Main intake valve is at Pier 7.",
		SourceKind:      LearnSourceOwnerExplicit,
		ObservationKind: LearnObservationStateHead,
		SpatialScope:    LearnSpatialDomainWide,
		ValidTTLSec:     86400,
		OutcomeStatus:   LearnOutcomeSucceeded,
	})
	if err != nil || ing.OriginEventID == "" {
		t.Fatalf("IngestExperienceV2 = %+v err=%v", ing, err)
	}

	cut := LearnRouteOptionsV2{
		RouteMode:    LearnRouteAuto,
		MaxSlots:     4,
		NeighborHops: 1,
		ValidAtISO:   "2026-12-08T12:05:00.123Z",
		KnownAtISO:   "2026-12-08T12:05:00.456Z",
	}
	routed, err := world.RouteReadoutV2("Where is the main intake valve?", cut)
	if err != nil || routed.RoutedSlotCount < 1 || !strings.Contains(routed.Capsule, "Pier 7") || !strings.Contains(routed.Capsule, "[RECORD |") {
		t.Fatalf("RouteReadoutV2 = %+v err=%v", routed, err)
	}

	selfSess, err := NewLearnSession(LearnConfig{
		TierKind:      LearnTierStandard,
		MaxHotSlots:   16,
		ProjectionKey: "go_v2_proj",
		SketchKey:     "go_v2_sketch",
		OwnerKey:      "go_v2_self_owner",
	})
	if err != nil {
		t.Fatalf("NewLearnSession(self) failed: %v", err)
	}
	defer selfSess.Close()
	if _, err := selfSess.IngestExperienceV2(LearnExperienceV2{
		Source:        "self",
		ObservedAtUTC: "2026-12-08T12:01:00Z",
		Topic:         "dock_valve",
		Text:          "Self pressure gauge calibrated at Pier 7.",
	}); err != nil {
		t.Fatalf("self IngestExperienceV2 failed: %v", err)
	}
	fed, err := world.RouteFederatedV2(selfSess, "main intake valve Pier 7", cut)
	if err != nil || fed.WorldSlotCount < 1 || !strings.Contains(fed.Capsule, "Pier 7") {
		t.Fatalf("RouteFederatedV2 = %+v err=%v", fed, err)
	}
	expired := cut
	expired.ValidAtISO, expired.KnownAtISO = "2026-12-09T12:00:00Z", "2026-12-09T12:00:00Z"
	if row, err := world.RouteReadoutV2("Where is the main intake valve?", expired); err != nil || row.RoutedSlotCount != 0 {
		t.Fatalf("Expired route = %+v err=%v", row, err)
	}
	if row, err := world.RouteFederatedV2(selfSess, "main intake valve Pier 7", expired); err != nil || row.WorldSlotCount != 0 {
		t.Fatalf("Expired federated world = %+v err=%v", row, err)
	}

	reembed, err := world.ReplayReembedV2(8, d, func(oids, srcs, tops, txts []string, dVec int, e0Out, hmOut []float32) int32 {
		for i := range e0Out {
			e0Out[i] = float32((i%dVec)+1) * 0.001
			hmOut[i] = float32((i%dVec)+2) * 0.001
		}
		return 0
	}, "", "2026-12-08T12:10:00Z", 1)
	if err != nil || reembed.UpgradedHotCount+reembed.UpgradedColdCount < 1 {
		t.Fatalf("ReplayReembedV2 = %+v err=%v", reembed, err)
	}

	secret, err := world.IngestExperienceV2(LearnExperienceV2{
		Source:        "owner",
		ObservedAtUTC: "2026-12-08T12:12:00Z",
		Topic:         "ephemeral_code",
		Text:          "Temporary cipher is SIERRA-8821.",
	})
	if err != nil {
		t.Fatalf("IngestExperienceV2(secret) failed: %v", err)
	}
	headDir := t.TempDir()
	branchDir := t.TempDir()
	mergedDir := t.TempDir()
	if _, err := world.SaveGeneration(headDir, 1); err != nil {
		t.Fatalf("SaveGeneration(head) failed: %v", err)
	}
	purgeRec, err := world.PurgeRecordsV2(LearnPurgeRequestV2{
		ObservedStartUTCMs:          -1,
		ObservedEndUTCMs:            -1,
		RecordTombstones:            true,
		PruneUnleasedOldGenerations: true,
		OriginEventID:               secret.OriginEventID,
		StateDir:                    headDir,
	})
	if err != nil || purgeRec.PurgedHotSlots+purgeRec.PurgedColdRecords < 1 || purgeRec.TombstonesRecorded < 1 {
		t.Fatalf("PurgeRecordsV2 = %+v err=%v", purgeRec, err)
	}

	branch, err := NewLearnSession(LearnConfig{
		TierKind:      LearnTierStandard,
		MaxHotSlots:   16,
		ProjectionKey: "go_v2_proj",
		SketchKey:     "go_v2_sketch",
		OwnerKey:      "go_v2_world_owner",
	})
	if err != nil {
		t.Fatalf("NewLearnSession(branch) failed: %v", err)
	}
	defer branch.Close()
	_, _ = branch.IngestExperienceV2(LearnExperienceV2{
		Source:        "owner",
		ObservedAtUTC: "2026-12-08T12:12:00Z",
		Topic:         "ephemeral_code",
		Text:          "Temporary cipher is SIERRA-8821.",
	})
	_, _ = branch.IngestExperienceV2(LearnExperienceV2{
		Source:        "owner",
		ObservedAtUTC: "2026-12-08T12:15:00Z",
		Topic:         "spare_buoy",
		Text:          "Spare buoy stored in Dock Shed 3.",
	})
	if _, err := branch.SaveGeneration(branchDir, 1); err != nil {
		t.Fatalf("SaveGeneration(branch) failed: %v", err)
	}

	mergeRec, err := world.MergeRetainedBranchV2(headDir, branchDir, mergedDir)
	if err != nil || mergeRec.MergedGenerationID < 2 || mergeRec.TombstoneSuppressedCount < 1 {
		t.Fatalf("MergeRetainedBranchV2 = %+v err=%v", mergeRec, err)
	}
	if _, err := world.LoadGeneration(mergedDir, false); err != nil {
		t.Fatalf("LoadGeneration(merged) failed: %v", err)
	}
	mounted, err := world.ColdPagingStatsV2()
	if err != nil || !mounted.PagedEnabled || !mounted.PagedMounted || mounted.TotalPages < 1 {
		t.Fatalf("Mounted ColdPagingStatsV2 = %+v err=%v", mounted, err)
	}
}

func TestLearnZeroConfigVaultAndPortableBundleMigration(t *testing.T) {
	tmp := t.TempDir()
	ksA := filepath.Join(tmp, "ks_a")
	ksB := filepath.Join(tmp, "ks_b")
	ksEmpty := filepath.Join(tmp, "ks_empty")
	for _, d := range []string{ksA, ksB, ksEmpty} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatalf("MkdirAll(%s) failed: %v", d, err)
		}
	}

	t.Setenv("CHRONOS_MASTER_KEY", "")
	t.Setenv("CHRONOS_KEYSTORE_DIR", ksA)

	dirOrig := filepath.Join(tmp, "mem_orig")
	dirRenamed := filepath.Join(tmp, "mem_renamed")
	s1, err := NewLearnSession(LearnConfig{StateDir: dirOrig})
	if err != nil {
		t.Fatalf("NewLearnSession(zero-config) failed: %v", err)
	}
	if _, err := s1.IngestObservation("owner", LearnSourceOwnerExplicit, "2026-12-11T10:00:00Z", "vault_pin", "Airlock keypad code is 4927."); err != nil {
		t.Fatalf("IngestObservation failed: %v", err)
	}
	if _, err := s1.SaveGeneration(dirOrig, 1); err != nil {
		t.Fatalf("SaveGeneration failed: %v", err)
	}
	_ = s1.Close()

	if _, err := os.Stat(filepath.Join(dirOrig, "vault.json")); err != nil {
		t.Fatalf("expected vault.json in %s: %v", dirOrig, err)
	}
	if err := os.Rename(dirOrig, dirRenamed); err != nil {
		t.Fatalf("Rename failed: %v", err)
	}

	s2, err := NewLearnSession(LearnConfig{StateDir: dirRenamed})
	if err != nil {
		t.Fatalf("NewLearnSession(renamed) failed: %v", err)
	}
	ro, err := s2.RouteReadoutV2("What is the airlock keypad code?", LearnRouteOptionsV2{RouteMode: LearnRouteAuto, MaxSlots: 4})
	if err != nil || !strings.Contains(ro.Capsule, "4927") {
		t.Fatalf("RouteReadoutV2 = %+v err=%v", ro, err)
	}

	peerPK, err := DevicePublicKey(ksB)
	if err != nil || !strings.HasPrefix(peerPK, "chrpk1_") {
		t.Fatalf("DevicePublicKey = %q err=%v", peerPK, err)
	}
	passBundle := filepath.Join(tmp, "pass.chronos-bundle")
	peerBundle := filepath.Join(tmp, "peer.chronos-bundle")
	if err := s2.ExportBundle(dirRenamed, passBundle, "go-vault-passphrase", ""); err != nil {
		t.Fatalf("ExportBundle(passphrase) failed: %v", err)
	}
	if err := s2.ExportBundle(dirRenamed, peerBundle, "", peerPK); err != nil {
		t.Fatalf("ExportBundle(peer) failed: %v", err)
	}
	_ = s2.Close()

	// Raw copy to empty keystore fails closed with -403 and migration guidance
	t.Setenv("CHRONOS_KEYSTORE_DIR", ksEmpty)
	if _, err := NewLearnSession(LearnConfig{StateDir: dirRenamed}); err == nil {
		t.Fatalf("expected raw copy with missing vault key to fail with -403")
	} else if ne, ok := err.(*NativeError); !ok || ne.Code != -403 {
		t.Fatalf("expected NativeError(-403), got %v", err)
	}
	if msg := LearnLastError(); !strings.Contains(msg, "export_bundle") {
		t.Fatalf("expected migration guidance in LearnLastError(), got %q", msg)
	}

	// Wrong passphrase -> -403
	if _, err := ImportBundle(passBundle, filepath.Join(tmp, "bad_pass"), "wrong", ksB); err == nil {
		t.Fatalf("expected wrong passphrase to fail")
	}

	// Target device X25519 zero-passphrase import -> PASS & reopen with 0 keys
	dstPeer := filepath.Join(tmp, "dst_peer")
	rec, err := ImportBundle(peerBundle, dstPeer, "", ksB)
	if err != nil || rec.GenerationID < 1 {
		t.Fatalf("ImportBundle(peer) = %+v err=%v", rec, err)
	}

	t.Setenv("CHRONOS_KEYSTORE_DIR", ksB)
	s3, err := NewLearnSession(LearnConfig{StateDir: dstPeer})
	if err != nil {
		t.Fatalf("NewLearnSession(imported) failed: %v", err)
	}
	defer s3.Close()
	ro3, err := s3.RouteReadoutV2("What is the airlock keypad code?", LearnRouteOptionsV2{RouteMode: LearnRouteAuto, MaxSlots: 4})
	if err != nil || !strings.Contains(ro3.Capsule, "4927") {
		t.Fatalf("RouteReadoutV2(imported) = %+v err=%v", ro3, err)
	}
}
