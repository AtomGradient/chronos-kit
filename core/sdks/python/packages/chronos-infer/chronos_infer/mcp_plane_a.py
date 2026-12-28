# Copyright (c) 2026 AtomGradient
"""Plane A External Agent Integration & Fail-Closed MCP `stdio` Bridge.

Strictly obeys `docs/guides/agent_public_integration_plane.md` (§1-§2):
  - `chronos_mint_agent_handle` emits ONLY the exact 9-field
    `chronos.v9.agent_public_handle.v1` JSON payload (`plane: "public_opaque_handle"`,
    `private_cognition_exposed: false`, `handle_id: "hdl_<24hex>"`).
  - `chronos_plane_a_health` emits ONLY aggregate numeric counts/rates with
    `private_cognition_exposed: false` and zero private strings/digests/paths.
  - `verify_outbound_plane_a_json` enforces a fail-closed outbound firewall.
  - Any Plane B / local diagnostics request (`ask_local`, `plan-local`, `ask`,
    `status`, `introspect`, `recall`, `readout`, `capsule`, `raw_slots`) fails
    closed (`-403` / JSON-RPC `-32003`) with zero private cognition on stdout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, TextIO

from .daemon import DEFAULT_DOGFOOD_STATE_DIR, LifelongDaemonConfig, LifelongSessionDaemon

AGENT_PUBLIC_HANDLE_SCHEMA = "chronos.v9.agent_public_handle.v1"
PLANE_A_HEALTH_SCHEMA = "chronos.v9.plane_a_health.v1"
PLANE_A_CONTRACT_VERSION = 1
PLANE_A_NAME = "public_opaque_handle"
MCP_PROTOCOL_VERSION = "2024-11-05"

AGENT_PUBLIC_HANDLE_FIELDS = frozenset(
    {
        "schema",
        "contract_version",
        "plane",
        "private_cognition_exposed",
        "handle_id",
        "lineage_id",
        "generation_id",
        "active_slot_count",
        "cold_record_count",
    }
)

_LINEAGE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,95}$")
_HANDLE_ID_RE = re.compile(r"^hdl_[0-9a-f]{24}$")
_HOME_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])/" + r"(Users|home)/")

_FORBIDDEN_KEYS = frozenset(
    {
        "routed_capsule_utf8",
        "capsule",
        "hot_digest",
        "cold_digest",
        "hot_cognitive_digest",
        "cold_records_digest",
        "committed_hot_hash",
        "committed_cold_hash",
        "owner_key",
        "owner_key_utf8",
        "proj_key",
        "projection_key",
        "sketch_key",
        "dek",
        "dek_b64url",
        "dek_hex",
        "plaintext_dek",
        "private_key",
        "private_key_pem",
        "text",
        "text_utf8",
        "slot_text",
        "slots",
        "memories_page",
        "raw_readout",
        "origin_event_id",
    }
)

_FORBIDDEN_SUBSTRINGS = (
    "routed_capsule_utf8",
    "capsule",
    "hot_digest",
    "cold_digest",
    "committed_hot_hash",
    "committed_cold_hash",
    "owner_key",
    "dek",
    "text",
    "begin private key",
    "begin ec private key",
    "begin openssh private key",
)

_FORBIDDEN_PLANE_B_METHODS = frozenset(
    {
        "ask_local",
        "plan-local",
        "plan_local",
        "ask",
        "status",
        "introspect",
        "recall",
        "readout",
        "capsule",
        "raw_slots",
    }
)


class PlaneAFirewallError(ValueError):
    """Raised when an outbound Plane A JSON payload violates isolation invariants."""


def _validate_lineage_id(lineage_id: str) -> str:
    if not isinstance(lineage_id, str) or not _LINEAGE_ID_RE.match(lineage_id):
        raise ValueError(f"Invalid lineage_id: {lineage_id!r}")
    return lineage_id


def _scan_forbidden_obj(obj: Any) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            k_low = str(k).lower()
            if k_low in _FORBIDDEN_KEYS:
                raise PlaneAFirewallError(f"Forbidden Plane A key: {k!r}")
            for sub in _FORBIDDEN_SUBSTRINGS:
                if sub in k_low:
                    raise PlaneAFirewallError(f"Forbidden Plane A key substring {sub!r} in {k!r}")
            _scan_forbidden_obj(v)
    elif isinstance(obj, list):
        for elem in obj:
            _scan_forbidden_obj(elem)
    elif isinstance(obj, str):
        if _HOME_PATH_RE.search(obj):
            raise PlaneAFirewallError("Forbidden private user home path in Plane A payload")
        s_low = obj.lower()
        for sub in _FORBIDDEN_SUBSTRINGS:
            if sub in s_low:
                raise PlaneAFirewallError(f"Forbidden Plane A string content {sub!r}")


def verify_outbound_plane_a_json(
    payload: dict[str, Any] | str,
    *,
    require_handle_schema: bool = False,
) -> dict[str, Any]:
    """Fail-closed outbound JSON firewall for Plane A payloads."""
    if isinstance(payload, str):
        try:
            doc = json.loads(payload)
        except ValueError as exc:
            raise PlaneAFirewallError(f"Malformed Plane A JSON: {exc}") from exc
    elif isinstance(payload, dict):
        doc = payload
    else:
        raise PlaneAFirewallError("Plane A payload must be a JSON object")

    if not isinstance(doc, dict):
        raise PlaneAFirewallError("Plane A payload root must be a JSON object")
    if doc.get("private_cognition_exposed") is not False:
        raise PlaneAFirewallError("Plane A private_cognition_exposed must be False")
    if doc.get("plane") != PLANE_A_NAME:
        raise PlaneAFirewallError(f"Plane A plane must equal {PLANE_A_NAME!r}")

    _scan_forbidden_obj(doc)
    serialized = json.dumps(doc, sort_keys=True, ensure_ascii=True)
    if _HOME_PATH_RE.search(serialized):
        raise PlaneAFirewallError("Forbidden private user home path in serialized Plane A JSON")
    ser_low = serialized.lower()
    for sub in _FORBIDDEN_SUBSTRINGS:
        if sub in ser_low:
            raise PlaneAFirewallError(f"Forbidden Plane A substring {sub!r} in serialized JSON")

    if require_handle_schema:
        if set(doc.keys()) != AGENT_PUBLIC_HANDLE_FIELDS:
            raise PlaneAFirewallError(
                f"Handle payload keys mismatch: got {sorted(doc.keys())}, expected {sorted(AGENT_PUBLIC_HANDLE_FIELDS)}"
            )
        if doc.get("schema") != AGENT_PUBLIC_HANDLE_SCHEMA:
            raise PlaneAFirewallError("Invalid handle schema identifier")
        if int(doc.get("contract_version", 0)) != PLANE_A_CONTRACT_VERSION:
            raise PlaneAFirewallError("Invalid handle contract_version")
        if not _HANDLE_ID_RE.match(str(doc.get("handle_id", ""))):
            raise PlaneAFirewallError("Invalid handle_id format")
        _validate_lineage_id(str(doc.get("lineage_id", "")))
        if int(doc.get("generation_id", -1)) < 0:
            raise PlaneAFirewallError("generation_id must be >= 0")

    return doc


def mint_public_agent_handle(
    *,
    lineage_id: str = "chronos-v9-lineage-v1",
    generation_id: int = 1,
    task_nonce: str,
    active_slot_count: int = 0,
    cold_record_count: int = 0,
) -> dict[str, Any]:
    """Mint and firewall-verify the 9-field `chronos.v9.agent_public_handle.v1` object."""
    clean_lineage = _validate_lineage_id(lineage_id)
    gen_i = int(generation_id)
    if gen_i < 0:
        raise ValueError("generation_id must be >= 0")
    if not isinstance(task_nonce, str) or not task_nonce.strip() or "\0" in task_nonce:
        raise ValueError("task_nonce must be a non-empty string without NUL bytes")

    seed = f"{clean_lineage}|{gen_i}|{task_nonce}".encode("utf-8")
    handle_id = "hdl_" + hashlib.sha256(seed).hexdigest()[:24]

    doc: dict[str, Any] = {
        "schema": AGENT_PUBLIC_HANDLE_SCHEMA,
        "contract_version": PLANE_A_CONTRACT_VERSION,
        "plane": PLANE_A_NAME,
        "private_cognition_exposed": False,
        "handle_id": handle_id,
        "lineage_id": clean_lineage,
        "generation_id": gen_i,
        "active_slot_count": max(0, int(active_slot_count)),
        "cold_record_count": max(0, int(cold_record_count)),
    }
    return verify_outbound_plane_a_json(doc, require_handle_schema=True)


class PlaneAMcpBridge:
    """Strict Plane A JSON-RPC 2.0 `stdio` MCP bridge over `LifelongSessionDaemon`."""

    TOOLS: tuple[dict[str, Any], ...] = (
        {
            "name": "chronos_mint_agent_handle",
            "description": (
                "Mint an opaque Plane A handle (`chronos.v9.agent_public_handle.v1`) "
                "with zero private cognition, zero slot content, and zero local digests."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "task_nonce": {"type": "string", "minLength": 1},
                    "lineage_id": {"type": "string"},
                    "generation_id": {"type": "integer", "minimum": 0},
                },
                "required": ["task_nonce"],
                "additionalProperties": False,
            },
        },
        {
            "name": "chronos_plane_a_health",
            "description": (
                "Return aggregate numeric Plane A health counters and rates with "
                "private_cognition_exposed=false and zero private strings or paths."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    )

    def __init__(
        self,
        daemon: LifelongSessionDaemon,
        *,
        owns_daemon: bool = False,
    ) -> None:
        self._daemon = daemon
        self._owns_daemon = bool(owns_daemon)
        self._closed = False

    @classmethod
    def open_cpu_only(
        cls,
        *,
        state_dir: str | Path = DEFAULT_DOGFOOD_STATE_DIR,
        em_cache_dir: str | Path | None = None,
        owner_key: str | None = None,
        learn_library: str | Path | None = None,
    ) -> PlaneAMcpBridge:
        cfg = LifelongDaemonConfig(
            state_dir=state_dir,
            em_cache_dir=em_cache_dir,
            owner_key=owner_key,
            learn_library=learn_library,
        )
        daemon = LifelongSessionDaemon.open_cpu_only(config=cfg)
        return cls(daemon, owns_daemon=True)

    @property
    def daemon(self) -> LifelongSessionDaemon:
        return self._daemon

    def mint_public_handle(
        self,
        *,
        task_nonce: str,
        lineage_id: str | None = None,
        generation_id: int | None = None,
    ) -> dict[str, Any]:
        payload = self._daemon.mint_public_handle(
            lineage_id=lineage_id,
            generation_id=generation_id,
            task_nonce=task_nonce,
        )
        return verify_outbound_plane_a_json(payload, require_handle_schema=True)

    def plane_a_health(self) -> dict[str, Any]:
        snap = self._daemon.health_snapshot()
        doc: dict[str, Any] = {
            "schema": PLANE_A_HEALTH_SCHEMA,
            "contract_version": PLANE_A_CONTRACT_VERSION,
            "plane": PLANE_A_NAME,
            "private_cognition_exposed": False,
            "turn_index": int(snap["turn_index"]),
            "active_slot_count": int(snap["active_slot_count"]),
            "cold_record_count": int(snap["cold_record_count"]),
            "pending_confirmation_count": int(snap["pending_confirmation_count"]),
            "unresolved_conflict_edges": int(snap["unresolved_conflict_edges"]),
            "ambiguous_deferred_backlog_rate": float(snap["ambiguous_deferred_backlog_rate"]),
            "tier1_fast_kernel_invocations": int(snap["tier1_fast_kernel_invocations"]),
            "tier2_latent_arbiter_invocations": int(snap["tier2_latent_arbiter_invocations"]),
            "tier2_generated_tokens": int(snap["tier2_generated_text_tokens"]),
            "tier2_wakeup_rate": float(snap["tier2_wakeup_rate"]),
            "zero_gate_skip_count": int(snap["zero_gate_skip_count"]),
            "zero_gate_ask_count": int(snap["zero_gate_ask_count"]),
            "zero_gate_skip_rate": float(snap["zero_gate_skip_rate"]),
            "explicit_correction_events": int(snap["explicit_correction_events"]),
            "purge_events": int(snap["purge_events"]),
            "plane_degraded": bool(snap["plane_degraded"]),
        }
        return verify_outbound_plane_a_json(doc, require_handle_schema=False)

    @staticmethod
    def _error_response(
        req_id: Any,
        *,
        code: int,
        message: str,
        error_code: int | None = None,
    ) -> dict[str, Any]:
        err_obj: dict[str, Any] = {"code": int(code), "message": str(message)}
        if error_code is not None:
            err_obj["data"] = {
                "error_code": int(error_code),
                "plane": PLANE_A_NAME,
                "private_cognition_exposed": False,
            }
        return {"jsonrpc": "2.0", "id": req_id, "error": err_obj}

    def handle_jsonrpc_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request and fail closed on any Plane B / invalid request."""
        if not isinstance(msg, dict):
            return self._error_response(None, code=-32600, message="Invalid Request")

        req_id = msg.get("id")
        is_notification = "id" not in msg
        method = str(msg.get("method") or "").strip()
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if not method:
            return None if is_notification else self._error_response(req_id, code=-32600, message="Missing method")

        if method in ("notifications/initialized", "notifications/cancelled"):
            return None

        if method.lower() in _FORBIDDEN_PLANE_B_METHODS:
            return self._error_response(
                req_id,
                code=-32003,
                message="Forbidden: Plane B / local diagnostics are refused on Plane A",
                error_code=-403,
            )

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "chronos-plane-a-mcp",
                        "version": "0.8.0",
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": [dict(t) for t in self.TOOLS]},
            }

        if method == "tools/call":
            tool_name = str(params.get("name") or "").strip()
            args = params.get("arguments")
            if args is None:
                args = {}
            if not isinstance(args, dict):
                return self._error_response(req_id, code=-32602, message="Invalid tool arguments")

            if tool_name == "chronos_mint_agent_handle":
                task_nonce = args.get("task_nonce")
                if not isinstance(task_nonce, str) or not task_nonce.strip():
                    return self._error_response(
                        req_id,
                        code=-32602,
                        message="chronos_mint_agent_handle requires non-empty string task_nonce",
                    )
                lineage_id = args.get("lineage_id")
                generation_id = args.get("generation_id")
                try:
                    handle = self.mint_public_handle(
                        task_nonce=task_nonce,
                        lineage_id=str(lineage_id) if lineage_id is not None else None,
                        generation_id=int(generation_id) if generation_id is not None else None,
                    )
                except (ValueError, PlaneAFirewallError) as exc:
                    return self._error_response(
                        req_id,
                        code=-32003,
                        message=f"Plane A mint refused: {exc}",
                        error_code=-403,
                    )
                encoded = json.dumps(handle, sort_keys=True, ensure_ascii=True)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": encoded}],
                        "structuredContent": handle,
                        "isError": False,
                    },
                }

            if tool_name == "chronos_plane_a_health":
                try:
                    health = self.plane_a_health()
                except (ValueError, PlaneAFirewallError) as exc:
                    return self._error_response(
                        req_id,
                        code=-32003,
                        message=f"Plane A health refused: {exc}",
                        error_code=-403,
                    )
                encoded = json.dumps(health, sort_keys=True, ensure_ascii=True)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": encoded}],
                        "structuredContent": health,
                        "isError": False,
                    },
                }

            if tool_name.lower() in _FORBIDDEN_PLANE_B_METHODS or tool_name:
                return self._error_response(
                    req_id,
                    code=-32003,
                    message=f"Forbidden on Plane A: tool {tool_name!r} refused (Plane B / local diagnostics isolated)",
                    error_code=-403,
                )

        if is_notification:
            return None
        return self._error_response(req_id, code=-32601, message=f"Method not found: {method}")

    def serve_stdio(self, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
        in_stream = stdin if stdin is not None else sys.stdin
        out_stream = stdout if stdout is not None else sys.stdout
        while True:
            raw = in_stream.readline()
            if not raw:
                break
            stripped = raw.strip()
            if not stripped:
                continue
            payload_text = stripped
            if stripped.lower().startswith("content-length:"):
                try:
                    length = int(stripped.split(":", 1)[1].strip())
                except ValueError:
                    resp = self._error_response(None, code=-32700, message="Invalid Content-Length")
                    out_stream.write(json.dumps(resp, sort_keys=True, ensure_ascii=True) + "\n")
                    out_stream.flush()
                    continue
                while True:
                    hdr = in_stream.readline()
                    if not hdr or hdr in ("\r\n", "\n"):
                        break
                payload_text = in_stream.read(length)
                if not payload_text:
                    break
            try:
                msg = json.loads(payload_text)
            except ValueError:
                resp = self._error_response(None, code=-32700, message="Parse error")
                out_stream.write(json.dumps(resp, sort_keys=True, ensure_ascii=True) + "\n")
                out_stream.flush()
                continue
            resp = self.handle_jsonrpc_message(msg)
            if resp is not None:
                out_stream.write(json.dumps(resp, sort_keys=True, ensure_ascii=True) + "\n")
                out_stream.flush()
        return 0

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._owns_daemon:
            self._daemon.close()

    def __enter__(self) -> PlaneAMcpBridge:
        return self

    def __exit__(self, *unused: Any) -> None:
        self.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m chronos_infer.mcp_plane_a",
        description="Chronos V9 Plane A MCP stdio bridge (exposes only opaque handles and aggregate health).",
    )
    parser.add_argument(
        "--state-dir",
        default=str(DEFAULT_DOGFOOD_STATE_DIR),
        help="Sovereign state directory (persist/ forbidden).",
    )
    parser.add_argument("--em-cache-dir", default=None, help="Optional disposable em_cache/ directory.")
    parser.add_argument("--owner-key", default=None, help="Optional owner key override (prefer env var).")
    args = parser.parse_args(argv)
    eff_owner_key = args.owner_key or os.environ.get("CHRONOS_OWNER_KEY") or None
    with PlaneAMcpBridge.open_cpu_only(
        state_dir=args.state_dir,
        em_cache_dir=args.em_cache_dir,
        owner_key=eff_owner_key,
    ) as bridge:
        return bridge.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
