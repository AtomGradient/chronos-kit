# Copyright (c) 2026 AtomGradient
"""Read-only authenticated binary parser for `em_cache/strategy_prototypes.v9sp` (`V9SP` v1).

Zero mandatory third-party dependencies (stdlib-only fallback when `numpy` is absent; returns
`float32` / `int64` `numpy.ndarray` views when `numpy` is available).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import struct
from typing import Any

try:
    import numpy as _np
except ImportError:  # pragma: no cover - zero-dependency stdlib fallback
    _np = None  # type: ignore[assignment]

V9SP_MAGIC = 0x50533956  # "V9SP" LE
V9SP_VERSION = 1
V9SP_FLAGS = 1
V9SP_DIM_Z = 256
V9SP_SEM_DIM = 192
V9SP_PROTO_SPANS = 4
V9SP_MAX_SUPPORT = 32
V9SP_MIN_SUPPORT = 3
V9SP_FIXED_POINT_SCALE = 1_000_000
V9SP_OID_SLOT_BYTES = 128

_HEADER_STRUCT = struct.Struct("<10IQ16s")       # 64B
_POOL_HEADER_STRUCT = struct.Struct("<4I")       # 16B
_SUPPORT_ITEM_BYTES = 128 + 8 + 256 * 8 + 4 * 256 * 8  # 10,376B
_CENTROID_BYTES = 16 + 256 * 8 + 4 * 256 * 8 + 256 * 4 + 4 * 256 * 4  # 15,376B


@dataclass(frozen=True)
class StrategyPrototypeSupportItem:
    origin_event_id: str
    obs_ms: int
    z_summary_q64: Any  # np.ndarray [256] int64 or tuple[int, ...]
    z_spans_q64: Any    # np.ndarray [4, 256] int64 or tuple[tuple[int, ...], ...]


@dataclass(frozen=True)
class StrategyPrototypeCentroid:
    proto_id: str
    polarity: int               # 1 = SUCCESS, 2 = FAILURE
    centroid_idx: int           # 0..K-1
    member_count: int
    member_bitmask32: int
    supporting_event_ids: tuple[str, ...]
    sum_summary_q64: Any        # np.ndarray [256] int64 or tuple[int, ...]
    sum_spans_q64: Any          # np.ndarray [4, 256] int64 or tuple[tuple[int, ...], ...]
    z_summary256: Any           # np.ndarray [256] float32 or tuple[float, ...]
    z_spans256: Any             # np.ndarray [4, 256] float32 or tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class StrategyPrototypePool:
    polarity: int
    support_count: int
    centroid_count: int
    support_items: tuple[StrategyPrototypeSupportItem, ...]
    centroids: tuple[StrategyPrototypeCentroid, ...]


@dataclass(frozen=True)
class StrategyPrototypesBundle:
    path: Path
    sha256: str
    version: int
    flags: int
    d_z: int
    k_proto_spans: int
    m_max_support: int
    min_support: int
    pool_count: int
    active_centroid_count: int
    consolidation_count: int
    fixed_point_scale: int
    pools: tuple[StrategyPrototypePool, ...]
    centroids: tuple[StrategyPrototypeCentroid, ...]


def _expected_k(m: int) -> int:
    if m < V9SP_MIN_SUPPORT:
        return 0
    if m == 3:
        return 1
    if m <= 7:
        return 2
    return 3


def load_strategy_prototypes(path: str | Path) -> StrategyPrototypesBundle:
    """Authenticate and parse an `em_cache/strategy_prototypes.v9sp` (`V9SP` v1) binary bundle."""
    p = Path(path)
    for part in p.parts:
        if part == "persist":
            raise PermissionError(f"Refusing V9SP path inside sovereign persist/ boundary: {p}")
    if p.is_symlink():
        raise ValueError(f"Refusing symlinked V9SP file: {p}")
    if not p.is_file():
        raise FileNotFoundError(f"Missing V9SP strategy prototypes file: {p}")

    raw = p.read_bytes()
    if len(raw) < _HEADER_STRUCT.size + 64 or len(raw) > 2 * 1024 * 1024:
        raise ValueError(f"Invalid V9SP file size ({len(raw)} bytes): {p}")

    body_len = len(raw) - 64
    trailer_ascii = raw[body_len:].decode("ascii", errors="strict")
    calc_sha = hashlib.sha256(raw[:body_len]).hexdigest()
    if trailer_ascii != calc_sha:
        raise ValueError(f"V9SP trailing 64B SHA-256 mismatch: {trailer_ascii!r} != {calc_sha!r}")

    (
        magic,
        version,
        flags,
        d_z,
        k_proto_spans,
        m_max_support,
        min_support,
        pool_count,
        active_centroid_count,
        consolidation_count,
        fixed_point_scale,
        reserved,
    ) = _HEADER_STRUCT.unpack_from(raw, 0)

    if (
        magic != V9SP_MAGIC
        or version != V9SP_VERSION
        or flags != V9SP_FLAGS
        or d_z != V9SP_DIM_Z
        or k_proto_spans != V9SP_PROTO_SPANS
        or m_max_support != V9SP_MAX_SUPPORT
        or min_support != V9SP_MIN_SUPPORT
        or fixed_point_scale != V9SP_FIXED_POINT_SCALE
        or pool_count > 2
        or active_centroid_count > 6
        or consolidation_count < 1
        or any(b != 0 for b in reserved)
    ):
        raise ValueError(f"Invalid V9SP header geometry/magic in {p}")

    off = _HEADER_STRUCT.size
    prev_pol = 0
    pools_out: list[StrategyPrototypePool] = []
    all_centroids: list[StrategyPrototypeCentroid] = []

    for _ in range(pool_count):
        if off + _POOL_HEADER_STRUCT.size > body_len:
            raise ValueError("Truncated V9SP pool header")
        pol, sup_cnt, cent_cnt, pool_res0 = _POOL_HEADER_STRUCT.unpack_from(raw, off)
        off += _POOL_HEADER_STRUCT.size
        if pol not in (1, 2) or pol <= prev_pol or pool_res0 != 0:
            raise ValueError(f"Invalid V9SP pool polarity/order: pol={pol}")
        prev_pol = pol
        if not (V9SP_MIN_SUPPORT <= sup_cnt <= V9SP_MAX_SUPPORT):
            raise ValueError(f"Invalid V9SP support_count={sup_cnt}")
        if not (1 <= cent_cnt <= _expected_k(sup_cnt)):
            raise ValueError(f"Invalid V9SP centroid_count={cent_cnt} for M={sup_cnt}")

        need_b = sup_cnt * _SUPPORT_ITEM_BYTES + cent_cnt * _CENTROID_BYTES
        if off + need_b > body_len:
            raise ValueError("Truncated V9SP pool payload")

        items: list[StrategyPrototypeSupportItem] = []
        prev_oid = ""
        for _ in range(sup_cnt):
            oid_raw = raw[off : off + 128]
            nul = oid_raw.find(b"\x00")
            if nul <= 0 or any(b != 0 for b in oid_raw[nul:]):
                raise ValueError("Corrupted zero-padded origin_event_id in V9SP support item")
            oid = oid_raw[:nul].decode("utf-8")
            if prev_oid and not (prev_oid < oid):
                raise ValueError(f"Non-canonical support item order: {prev_oid!r} >= {oid!r}")
            prev_oid = oid
            (obs_ms,) = struct.unpack_from("<q", raw, off + 128)
            q_off = off + 136
            if _np is not None:
                z_sum_q = _np.frombuffer(raw, dtype="<i8", count=256, offset=q_off).copy()
                z_sp_q = (
                    _np.frombuffer(raw, dtype="<i8", count=4 * 256, offset=q_off + 2048)
                    .reshape(4, 256)
                    .copy()
                )
                if _np.any(z_sum_q[192:] != 0) or _np.any(z_sp_q[:, 192:] != 0):
                    raise ValueError("V9SP lexical sketch tail z[192:256] must be strictly zero")
            else:
                vals = struct.unpack_from("<1280q", raw, q_off)
                z_sum_q = vals[:256]
                z_sp_q = tuple(vals[256 + 256 * k : 256 + 256 * (k + 1)] for k in range(4))
                if any(v != 0 for v in z_sum_q[192:]) or any(
                    any(v != 0 for v in row[192:]) for row in z_sp_q
                ):
                    raise ValueError("V9SP lexical sketch tail z[192:256] must be strictly zero")
            items.append(
                StrategyPrototypeSupportItem(
                    origin_event_id=oid,
                    obs_ms=int(obs_ms),
                    z_summary_q64=z_sum_q,
                    z_spans_q64=z_sp_q,
                )
            )
            off += _SUPPORT_ITEM_BYTES

        pool_centroids: list[StrategyPrototypeCentroid] = []
        full_mask = (1 << sup_cnt) - 1
        union_mask = 0
        for ci in range(cent_cnt):
            c_idx, c_pol, mem_cnt, bitmask = struct.unpack_from("<4I", raw, off)
            if (
                c_idx != ci
                or c_pol != pol
                or mem_cnt == 0
                or mem_cnt > sup_cnt
                or (bitmask & ~full_mask) != 0
                or (union_mask & bitmask) != 0
                or bitmask.bit_count() != mem_cnt
            ):
                raise ValueError("Invalid V9SP centroid metadata/bitmask partition")
            union_mask |= bitmask

            q_off = off + 16
            f_off = off + 16 + 1280 * 8
            if _np is not None:
                sum_sum_q = _np.frombuffer(raw, dtype="<i8", count=256, offset=q_off).copy()
                sum_sp_q = (
                    _np.frombuffer(raw, dtype="<i8", count=4 * 256, offset=q_off + 2048)
                    .reshape(4, 256)
                    .copy()
                )
                z_sum_f = _np.frombuffer(raw, dtype="<f4", count=256, offset=f_off).copy()
                z_sp_f = (
                    _np.frombuffer(raw, dtype="<f4", count=4 * 256, offset=f_off + 1024)
                    .reshape(4, 256)
                    .copy()
                )
                if not (_np.all(_np.isfinite(z_sum_f)) and _np.all(_np.isfinite(z_sp_f))):
                    raise ValueError("Non-finite float in V9SP centroid")
                if (
                    _np.any(sum_sum_q[192:] != 0)
                    or _np.any(sum_sp_q[:, 192:] != 0)
                    or _np.any(z_sum_f[192:] != 0.0)
                    or _np.any(z_sp_f[:, 192:] != 0.0)
                ):
                    raise ValueError("Non-zero sketch tail in V9SP centroid")
            else:
                q_vals = struct.unpack_from("<1280q", raw, q_off)
                f_vals = struct.unpack_from("<1280f", raw, f_off)
                if not all(math.isfinite(v) for v in f_vals):
                    raise ValueError("Non-finite float in V9SP centroid")
                sum_sum_q = q_vals[:256]
                sum_sp_q = tuple(q_vals[256 + 256 * k : 256 + 256 * (k + 1)] for k in range(4))
                z_sum_f = f_vals[:256]
                z_sp_f = tuple(f_vals[256 + 256 * k : 256 + 256 * (k + 1)] for k in range(4))
                if (
                    any(v != 0 for v in sum_sum_q[192:])
                    or any(any(v != 0 for v in row[192:]) for row in sum_sp_q)
                    or any(v != 0.0 for v in z_sum_f[192:])
                    or any(any(v != 0.0 for v in row[192:]) for row in z_sp_f)
                ):
                    raise ValueError("Non-zero sketch tail in V9SP centroid")

            sup_oids = tuple(
                items[mi].origin_event_id for mi in range(sup_cnt) if (bitmask & (1 << mi)) != 0
            )
            c_obj = StrategyPrototypeCentroid(
                proto_id=f"v9sp:pol{pol}:c{ci}",
                polarity=int(pol),
                centroid_idx=int(ci),
                member_count=int(mem_cnt),
                member_bitmask32=int(bitmask),
                supporting_event_ids=sup_oids,
                sum_summary_q64=sum_sum_q,
                sum_spans_q64=sum_sp_q,
                z_summary256=z_sum_f,
                z_spans256=z_sp_f,
            )
            pool_centroids.append(c_obj)
            all_centroids.append(c_obj)
            off += _CENTROID_BYTES

        if union_mask != full_mask:
            raise ValueError("V9SP centroid bitmasks do not partition support pool")

        pools_out.append(
            StrategyPrototypePool(
                polarity=int(pol),
                support_count=int(sup_cnt),
                centroid_count=int(cent_cnt),
                support_items=tuple(items),
                centroids=tuple(pool_centroids),
            )
        )

    if off != body_len or len(all_centroids) != active_centroid_count:
        raise ValueError("V9SP payload length or active_centroid_count mismatch")

    return StrategyPrototypesBundle(
        path=p,
        sha256=calc_sha,
        version=int(version),
        flags=int(flags),
        d_z=int(d_z),
        k_proto_spans=int(k_proto_spans),
        m_max_support=int(m_max_support),
        min_support=int(min_support),
        pool_count=int(pool_count),
        active_centroid_count=int(active_centroid_count),
        consolidation_count=int(consolidation_count),
        fixed_point_scale=int(fixed_point_scale),
        pools=tuple(pools_out),
        centroids=tuple(all_centroids),
    )
