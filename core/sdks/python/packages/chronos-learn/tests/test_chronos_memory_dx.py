# SPDX-License-Identifier: Apache-2.0
"""Standalone public API verification for `chronos_learn.ChronosMemory`."""
from __future__ import annotations

from pathlib import Path

from chronos_learn import ChronosMemory, PurgeScope


def test_chronos_memory_remember_recall_zero_gate_and_purge(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CHRONOS_KEYSTORE_DIR", str(tmp_path / "keystore"))
    state_dir = tmp_path / "memory_state"
    with ChronosMemory(state_dir=state_dir) as mem:
        rec = mem.remember(
            "Cryogenic bay calibration code is 9417.",
            topic="cryo_bay",
            observed_at_utc="2026-12-18T08:00:00Z",
        )
        oid = rec["origin_event_id"]
        assert len(oid) >= 16

        hit = mem.ask("What is the cryogenic bay calibration code?")
        assert hit.routed_slot_count >= 1
        assert "9417" in hit.capsule

        zero = mem.ask("2+3=?")
        assert zero.routed_slot_count == 0
        assert zero.capsule == ""

        purged = mem.purge(origin_event_id=oid, scope=PurgeScope.SINGLE_EVENT)
        assert purged["tombstones_recorded"] == 1
        after = mem.ask("What is the cryogenic bay calibration code?")
        assert "9417" not in after.capsule
