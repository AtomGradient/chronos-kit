/*
 * chronos_split_prefill_coupling.h — Thin Public Dual-SDK Split-Prefill Coupling Layer (Wave 4.07)
 *
 * Pure C11 / C++17 header-only coupling over standalone `chronos_learn.h` + `chronos_infer.h`:
 *   - Zero private runtime or backend internals (`libchronos_learn` and `libchronos_infer` stay decoupled).
 *   - Single-forward `prefill_to_tap` zero-copy routing:
 *       1. `chronos_infer_session_capture_dual_hidden_f32` taps `[T x H]` `(e0, hm)` + `T` `uint64_t`
 *          canonical span hashes in-place on `e0_buf` while retaining `[0..L_tap]` KV/GDN + layer-`m`
 *          hidden state (`CHRONOS_INFER_TAP_RETAIN_STATE_FLAG | CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG`).
 *       2. `e0_buf` and `hm_buf` pass directly with zero tensor copy into `chronos_learn_route_readout_v2`.
 *       3. On `ZERO_GATE` (`routed_slot_count == 0`), `chronos_infer_session_answer_with_capsule` resumes
 *          decoding directly from retained layer `m + 1` state (`D_KL == 0.0`, zero double-Prefill).
 *       4. On non-empty hit (`routed_slot_count > 0`), controlled anti-bleed `capsule_format = 3` context
 *          continues generation cleanly (invalidating zero-capsule split state and reusing LCP prefix memo).
 *   - Explicit `plane_degraded` telemetry on `-95` backends without dynamic hidden tap.
 */

#ifndef CHRONOS_SPLIT_PREFILL_COUPLING_H
#define CHRONOS_SPLIT_PREFILL_COUPLING_H

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "chronos_infer.h"
#include "chronos_learn.h"

#ifdef __cplusplus
extern "C" {
#endif

#if defined(__GNUC__) || defined(__clang__)
#define CHRONOS_SPLIT_PREFILL_INLINE static inline __attribute__((unused))
#else
#define CHRONOS_SPLIT_PREFILL_INLINE static inline
#endif

typedef struct ChronosSplitPrefillScratch {
    float* e0_buf;
    float* hm_buf;
    int32_t e0_cap_floats;
    int32_t hm_cap_floats;
} ChronosSplitPrefillScratch;

typedef struct ChronosSplitPrefillAskResult {
    int32_t routed_slot_count;
    int32_t capsule_format;
    int32_t tap_token_count;
    int32_t dual_hidden_tapped;
    int32_t split_prefill_used;
    int32_t plane_degraded;
    uint64_t dual_hidden_call_count;
    char plane_degraded_reason[48];
    ChronosLearnReadoutResult readout;
    ChronosInferResult infer_result;
} ChronosSplitPrefillAskResult;

typedef struct ChronosSplitPrefillRememberResult {
    int32_t tap_token_count;
    int32_t dual_hidden_tapped;
    int32_t plane_degraded;
    uint64_t dual_hidden_call_count;
    char plane_degraded_reason[48];
    ChronosLearnIngestReceipt receipt;
} ChronosSplitPrefillRememberResult;

typedef struct ChronosSplitPrefillChatTurnResult {
    int32_t routed_slot_count;
    int32_t capsule_format;
    int32_t window_token_count;
    int32_t slice_token_offset;
    int32_t tap_token_count;
    int32_t dual_hidden_tapped;
    int32_t split_prefill_used;
    int32_t ingested;
    int32_t plane_degraded;
    uint64_t dual_hidden_call_count;
    char plane_degraded_reason[48];
    ChronosLearnReadoutResult readout;
    ChronosInferResult infer_result;
    ChronosLearnIngestReceipt receipt;
} ChronosSplitPrefillChatTurnResult;

CHRONOS_SPLIT_PREFILL_INLINE void chronos_split_prefill_scratch_init(ChronosSplitPrefillScratch* scratch) {
    if (!scratch) return;
    scratch->e0_buf = NULL;
    scratch->hm_buf = NULL;
    scratch->e0_cap_floats = 0;
    scratch->hm_cap_floats = 0;
}

CHRONOS_SPLIT_PREFILL_INLINE void chronos_split_prefill_scratch_free(ChronosSplitPrefillScratch* scratch) {
    if (!scratch) return;
    free(scratch->e0_buf);
    free(scratch->hm_buf);
    scratch->e0_buf = NULL;
    scratch->hm_buf = NULL;
    scratch->e0_cap_floats = 0;
    scratch->hm_cap_floats = 0;
}

CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_scratch_reserve(
    ChronosSplitPrefillScratch* scratch,
    int32_t hidden_size,
    int32_t max_seq_tokens,
    int32_t include_nll
) {
    if (!scratch || hidden_size <= 0 || hidden_size > 65536) return -22;
    const int64_t cap_tok = (max_seq_tokens < 8) ? 9 : ((max_seq_tokens > 512) ? 513 : ((int64_t)max_seq_tokens + 1));
    const int64_t need_e0_64 = cap_tok * (int64_t)hidden_size + (include_nll ? cap_tok : 0) + 3 * cap_tok;
    const int64_t need_hm_64 = cap_tok * (int64_t)hidden_size + (include_nll ? cap_tok : 0);
    if (need_e0_64 <= 0 || need_e0_64 > 0x3FFFFFFFLL || need_hm_64 <= 0 || need_hm_64 > 0x3FFFFFFFLL) {
        return -22;
    }
    const int32_t need_e0 = (int32_t)need_e0_64;
    const int32_t need_hm = (int32_t)need_hm_64;
    if (scratch->e0_cap_floats < need_e0) {
        float* next_e0 = (float*)realloc(scratch->e0_buf, (size_t)need_e0 * sizeof(float));
        if (!next_e0) return -12;
        scratch->e0_buf = next_e0;
        scratch->e0_cap_floats = need_e0;
    }
    if (scratch->hm_cap_floats < need_hm) {
        float* next_hm = (float*)realloc(scratch->hm_buf, (size_t)need_hm * sizeof(float));
        if (!next_hm) return -12;
        scratch->hm_buf = next_hm;
        scratch->hm_cap_floats = need_hm;
    }
    return 0;
}

CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_check_plane_a2_ready(
    const ChronosLearnSession* learn_session,
    const ChronosInferSession* infer_session,
    int32_t* hidden_size_out,
    char reason_out[48]
) {
    if (reason_out) reason_out[0] = '\0';
    if (hidden_size_out) *hidden_size_out = 0;
    if (!learn_session || !infer_session) return -22;

    ChronosLearnSessionInfo linfo;
    memset(&linfo, 0, sizeof(linfo));
    linfo.struct_size = (uint32_t)sizeof(linfo);
    linfo.contract_version = CHRONOS_LEARN_ABI_VERSION;
    int32_t rc = chronos_learn_session_get_info(learn_session, &linfo);
    if (rc != 0) return rc;

    ChronosInferSessionInfo iinfo;
    memset(&iinfo, 0, sizeof(iinfo));
    iinfo.struct_size = (uint32_t)sizeof(iinfo);
    iinfo.contract_version = CHRONOS_INFER_ABI_VERSION;
    rc = chronos_infer_session_get_info(infer_session, &iinfo);
    if (rc != 0) return rc;

    if (hidden_size_out) *hidden_size_out = iinfo.hidden_size;
    if (!linfo.has_v9rk_bridge) {
        if (reason_out) memcpy(reason_out, "v9rk_bridge_not_loaded", 23);
        return 0;
    }
    if (iinfo.hidden_size <= 0 || linfo.v9rk_d_em != iinfo.hidden_size) {
        if (reason_out) memcpy(reason_out, "v9rk_dem_mismatch", 18);
        return 0;
    }
    return 1;
}

/**
 * Tap `[T x H]` `(e0, hm)` + causal NLL + token hashes in a single forward pass and ingest into `learn_session`.
 * Rearranges only the `T`-element NLL/hash trailers in-place with zero `T x H` tensor copy.
 */
CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_remember_v2(
    ChronosLearnSession* learn_session,
    ChronosInferSession* infer_session,
    const ChronosLearnExperienceV2* base_experience,
    int32_t target_layer,
    ChronosSplitPrefillScratch* scratch_optional,
    ChronosSplitPrefillRememberResult* out_optional
) {
    if (!learn_session || !infer_session || !base_experience || !base_experience->text_utf8) {
        return -22;
    }
    ChronosSplitPrefillRememberResult local_out;
    memset(&local_out, 0, sizeof(local_out));
    local_out.receipt.struct_size = (uint32_t)sizeof(local_out.receipt);
    local_out.receipt.contract_version = CHRONOS_LEARN_ABI_VERSION;

    ChronosSplitPrefillScratch local_scratch;
    chronos_split_prefill_scratch_init(&local_scratch);
    ChronosSplitPrefillScratch* sc = scratch_optional ? scratch_optional : &local_scratch;

    const int32_t fmt_rc = chronos_learn_set_capsule_format_v2(
        learn_session,
        CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED
    );
    if (fmt_rc != 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return fmt_rc;
    }

    int32_t hidden_size = 0;
    const int32_t ready = chronos_split_prefill_check_plane_a2_ready(
        learn_session, infer_session, &hidden_size, local_out.plane_degraded_reason
    );
    if (ready < 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return ready;
    }

    ChronosLearnExperienceV2 exp_copy = *base_experience;
    exp_copy.struct_size = (uint32_t)sizeof(exp_copy);
    exp_copy.contract_version = CHRONOS_LEARN_ABI_V2_VERSION;

    if (ready == 1) {
        const int32_t rsv_rc = chronos_split_prefill_scratch_reserve(sc, hidden_size, 512, 1);
        if (rsv_rc != 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return rsv_rc;
        }
        const int32_t layer_bits = (target_layer < 0)
            ? CHRONOS_INFER_TAP_DEFAULT_LAYER
            : (target_layer & CHRONOS_INFER_TAP_LAYER_MASK);
        const int32_t flags = layer_bits
            | CHRONOS_INFER_TAP_SEQ_FLAG
            | CHRONOS_INFER_TAP_NLL_FLAG
            | CHRONOS_INFER_TAP_HASH_FLAG
            | CHRONOS_INFER_TAP_BYTESPAN_FLAG;
        int32_t tok_cnt = 0;
        const int32_t tap_rc = chronos_infer_session_capture_dual_hidden_f32(
            infer_session,
            base_experience->text_utf8,
            flags,
            sc->e0_buf,
            sc->hm_buf,
            sc->e0_cap_floats,
            &tok_cnt
        );
        if (tap_rc == -95) {
            local_out.plane_degraded = 1;
            memcpy(local_out.plane_degraded_reason, "backend_unsupported_rc_-95", 27);
        } else if (tap_rc <= 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return (tap_rc == 0) ? -2 : tap_rc;
        } else {
            const int32_t n_tok = (tok_cnt > 0) ? tok_cnt : 1;
            const size_t th_floats = (size_t)n_tok * (size_t)tap_rc;
            if (th_floats + (size_t)n_tok > (size_t)sc->hm_cap_floats ||
                th_floats + 4U * (size_t)n_tok > (size_t)sc->e0_cap_floats) {
                if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
                return -28;
            }
            /* Move T NLL floats from e0_buf[T*H .. T*H+T) to hm_buf[T*H .. T*H+T), then shift T uint64 hashes + T u32 byte spans down */
            memcpy(sc->hm_buf + th_floats, sc->e0_buf + th_floats, (size_t)n_tok * sizeof(float));
            memmove(sc->e0_buf + th_floats, sc->e0_buf + th_floats + (size_t)n_tok, 3U * (size_t)n_tok * sizeof(float));
            exp_copy.d_hidden = tap_rc;
            exp_copy.n_tok = n_tok
                | CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG
                | CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG;
            exp_copy.e0_hidden_optional = sc->e0_buf;
            exp_copy.hm_hidden_optional = sc->hm_buf;
            local_out.tap_token_count = n_tok;
            local_out.dual_hidden_tapped = 1;
        }
    } else {
        local_out.plane_degraded = 1;
    }

    const int32_t ing_rc = chronos_learn_ingest_experience_v2(learn_session, &exp_copy, &local_out.receipt);
    local_out.dual_hidden_call_count = chronos_infer_session_get_dual_hidden_call_count(infer_session);
    if (out_optional) *out_optional = local_out;
    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
    return ing_rc;
}

/**
 * Execute P3 Split-Prefill single-forward `prefill_to_tap` zero-copy routing + generation:
 *   - `ZERO_GATE` (`routed_slot_count == 0`): resumes directly from retained `[0..L_tap]` Prefill state
 *     (`D_KL == 0.0`, `split_prefill_used == 1`, zero double-Prefill).
 *   - Non-empty hit (`routed_slot_count > 0`): passes structured anti-bleed `capsule_utf8_out` (`format = 3`)
 *     into `chronos_infer_session_answer_with_capsule` (with LCP prefix memo reuse when `allow_memo_reuse != 0`).
 */
CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_ask_v2(
    ChronosLearnSession* learn_session,
    ChronosInferSession* infer_session,
    const char* question_utf8,
    const ChronosLearnRouteOptionsV2* base_route_options_optional,
    int32_t target_layer,
    int32_t enable_split_prefill,
    int32_t allow_memo_reuse,
    int32_t max_new_tokens,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* capsule_utf8_out,
    size_t capsule_cap,
    ChronosLearnRoutedSlotV2* slots_out_optional,
    int32_t slots_cap,
    char* answer_utf8_out,
    size_t answer_cap,
    ChronosSplitPrefillScratch* scratch_optional,
    ChronosSplitPrefillAskResult* out_optional
) {
    if (!learn_session || !infer_session || !question_utf8 ||
        !capsule_utf8_out || capsule_cap == 0 || !answer_utf8_out || answer_cap == 0) {
        return -22;
    }
    capsule_utf8_out[0] = '\0';
    answer_utf8_out[0] = '\0';

    ChronosSplitPrefillAskResult local_out;
    memset(&local_out, 0, sizeof(local_out));
    local_out.readout.struct_size = (uint32_t)sizeof(local_out.readout);
    local_out.readout.contract_version = CHRONOS_LEARN_ABI_VERSION;
    local_out.infer_result.struct_size = (uint32_t)sizeof(local_out.infer_result);
    local_out.infer_result.contract_version = CHRONOS_INFER_ABI_VERSION;

    ChronosSplitPrefillScratch local_scratch;
    chronos_split_prefill_scratch_init(&local_scratch);
    ChronosSplitPrefillScratch* sc = scratch_optional ? scratch_optional : &local_scratch;

    const int32_t fmt_rc = chronos_learn_set_capsule_format_v2(
        learn_session,
        CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED
    );
    if (fmt_rc != 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return fmt_rc;
    }

    int32_t hidden_size = 0;
    const int32_t ready = chronos_split_prefill_check_plane_a2_ready(
        learn_session, infer_session, &hidden_size, local_out.plane_degraded_reason
    );
    if (ready < 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return ready;
    }

    ChronosLearnRouteOptionsV2 ropts;
    memset(&ropts, 0, sizeof(ropts));
    if (base_route_options_optional) {
        ropts = *base_route_options_optional;
    } else {
        ropts.route_mode = CHRONOS_LEARN_ROUTE_AUTO;
        ropts.max_slots = 4;
        ropts.neighbor_hops = 1;
    }
    ropts.struct_size = (uint32_t)sizeof(ropts);
    ropts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION;

    const int32_t want_split = (enable_split_prefill != 0 && allow_memo_reuse != 0) ? 1 : 0;
    int32_t retained_split_state = 0;

    if (ready == 1) {
        const int32_t rsv_rc = chronos_split_prefill_scratch_reserve(sc, hidden_size, 512, 0);
        if (rsv_rc != 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return rsv_rc;
        }
        const int32_t layer_bits = (target_layer < 0)
            ? CHRONOS_INFER_TAP_DEFAULT_LAYER
            : (target_layer & CHRONOS_INFER_TAP_LAYER_MASK);
        int32_t flags = layer_bits | CHRONOS_INFER_TAP_SEQ_FLAG | CHRONOS_INFER_TAP_HASH_FLAG;
        if (want_split) {
            flags |= CHRONOS_INFER_TAP_RETAIN_STATE_FLAG | CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG;
        }
        int32_t tok_cnt = 0;
        const int32_t tap_rc = chronos_infer_session_capture_dual_hidden_f32(
            infer_session,
            question_utf8,
            flags,
            sc->e0_buf,
            sc->hm_buf,
            sc->e0_cap_floats,
            &tok_cnt
        );
        if (tap_rc == -95) {
            local_out.plane_degraded = 1;
            memcpy(local_out.plane_degraded_reason, "backend_unsupported_rc_-95", 27);
        } else if (tap_rc <= 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return (tap_rc == 0) ? -2 : tap_rc;
        } else {
            /* Zero-copy handoff: e0_buf already holds [T*H floats][T uint64_t hashes]; hm_buf holds [T*H floats] */
            const int32_t n_tok = (tok_cnt > 0) ? tok_cnt : 1;
            const size_t th_floats = (size_t)n_tok * (size_t)tap_rc;
            if (th_floats > (size_t)sc->hm_cap_floats ||
                th_floats + 2U * (size_t)n_tok > (size_t)sc->e0_cap_floats) {
                if (want_split) (void)chronos_infer_session_reset(infer_session, 0);
                if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
                return -28;
            }
            ropts.d_hidden = tap_rc;
            ropts.query_n_tok = n_tok | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG;
            ropts.query_e0_hidden_optional = sc->e0_buf;
            ropts.query_hm_hidden_optional = sc->hm_buf;
            local_out.tap_token_count = n_tok;
            local_out.dual_hidden_tapped = 1;
            retained_split_state = want_split;
        }
    } else {
        local_out.plane_degraded = 1;
    }

    const int32_t route_rc = chronos_learn_route_readout_v2(
        learn_session,
        question_utf8,
        &ropts,
        capsule_utf8_out,
        capsule_cap,
        NULL,
        0,
        slots_out_optional,
        slots_cap,
        &local_out.readout
    );
    if (route_rc != 0) {
        if (retained_split_state != 0) {
            (void)chronos_infer_session_reset(infer_session, 0);
        }
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return route_rc;
    }

    local_out.routed_slot_count = local_out.readout.routed_slot_count;
    local_out.capsule_format = CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED;
    if (local_out.routed_slot_count <= 0) {
        capsule_utf8_out[0] = '\0';
    }

    const char* active_capsule = (local_out.routed_slot_count > 0 && capsule_utf8_out[0] != '\0')
        ? capsule_utf8_out
        : "";
    const int32_t gen_rc = chronos_infer_session_answer_with_capsule(
        infer_session,
        active_capsule,
        question_utf8,
        max_new_tokens,
        allow_memo_reuse,
        stream_cb,
        stream_user_data,
        answer_utf8_out,
        answer_cap,
        &local_out.infer_result
    );
    local_out.dual_hidden_call_count = chronos_infer_session_get_dual_hidden_call_count(infer_session);
    local_out.split_prefill_used = (
        gen_rc == 0 &&
        local_out.routed_slot_count == 0 &&
        retained_split_state != 0 &&
        local_out.infer_result.memo_hit != 0
    ) ? 1 : 0;
    if (out_optional) *out_optional = local_out;
    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
    return gen_rc;
}

/**
 * In-place zero-malloc leftward compaction of raw `chronos_infer_session_capture_dual_hidden_f32`
 * sequence buffers (`e0_buf`: `[T*H][optional T NLL][2*T u64 hashes][T u32 byte_spans]`,
 * `hm_buf`: `[T*H]`) down to the trailing `[t_u0 .. T)` slice for `u_t` starting at UTF-8 byte
 * offset `u_byte_offset`, shifting packed `(raw_s, raw_e)` spans by `-u_byte_offset` into `[0, u_byte_len]`.
 */
CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_slice_dual_hidden_inplace(
    float* e0_buf,
    int32_t e0_cap_floats,
    float* hm_buf,
    int32_t hm_cap_floats,
    int32_t hidden_size,
    int32_t total_tokens,
    int32_t has_nll,
    size_t u_byte_offset,
    size_t u_byte_len,
    int32_t* slice_offset_out,
    int32_t* slice_tokens_out
) {
    if (!e0_buf || !hm_buf || hidden_size <= 0 || total_tokens <= 0) return -22;
    const size_t T = (size_t)total_tokens;
    const size_t H = (size_t)hidden_size;
    const size_t th = T * H;
    const size_t nll_cnt = (has_nll != 0) ? T : 0U;
    const size_t hash_off = th + nll_cnt;
    const size_t bs_off = hash_off + 2U * T;
    if (th + nll_cnt > (size_t)hm_cap_floats || bs_off + T > (size_t)e0_cap_floats) {
        return -28;
    }

    size_t t_u0 = 0U;
    if (u_byte_offset > 0U) {
        t_u0 = T - 1U;
        for (size_t t = 0U; t < T; ++t) {
            uint32_t bs = 0U;
            memcpy(&bs, e0_buf + bs_off + t, sizeof(uint32_t));
            const size_t raw_e = (size_t)((bs >> 16) & 0xFFFFU);
            if (raw_e > u_byte_offset) {
                t_u0 = t;
                break;
            }
        }
    }
    const size_t T_u = T - t_u0;
    const size_t tu_h = T_u * H;

    if (t_u0 > 0U) {
        memmove(hm_buf, hm_buf + t_u0 * H, tu_h * sizeof(float));
    }
    if (has_nll != 0) {
        memcpy(hm_buf + tu_h, e0_buf + th + t_u0, T_u * sizeof(float));
    }

    if (t_u0 > 0U) {
        memmove(e0_buf, e0_buf + t_u0 * H, tu_h * sizeof(float));
    }
    memmove(e0_buf + tu_h, e0_buf + hash_off + 2U * t_u0, 2U * T_u * sizeof(float));

    const int32_t u_cap = (u_byte_len > 65535U) ? 65535 : (int32_t)u_byte_len;
    const int32_t u_off_i = (u_byte_offset > 65535U) ? 65535 : (int32_t)u_byte_offset;
    for (size_t i = 0U; i < T_u; ++i) {
        uint32_t bs = 0U;
        memcpy(&bs, e0_buf + bs_off + t_u0 + i, sizeof(uint32_t));
        const int32_t raw_s = (int32_t)(bs & 0xFFFFU);
        const int32_t raw_e = (int32_t)((bs >> 16) & 0xFFFFU);
        int32_t s_p = raw_s - u_off_i;
        if (s_p < 0) s_p = 0;
        if (s_p > u_cap) s_p = u_cap;
        int32_t e_p = raw_e - u_off_i;
        if (e_p < s_p) e_p = s_p;
        if (e_p > u_cap) e_p = u_cap;
        const uint32_t packed = ((uint32_t)s_p & 0xFFFFU) | (((uint32_t)e_p & 0xFFFFU) << 16);
        memcpy(e0_buf + tu_h + 2U * T_u + i, &packed, sizeof(uint32_t));
    }

    if (slice_offset_out) *slice_offset_out = (int32_t)t_u0;
    if (slice_tokens_out) *slice_tokens_out = (int32_t)T_u;
    return 0;
}

/**
 * Single-forward sliding-window conversational turn (`W_{t-1} + u_t`):
 *   - Captures `(e0, hm)` once over `window_prefix_optional_utf8 + user_turn_utf8` (`dual_hidden_call_count` delta == 1).
 *   - Compacts `sc->e0_buf` and `sc->hm_buf` in-place to the `u_t` slice with zero `malloc`.
 *   - Feeds the exact same `(e0_slice, hm_slice)` buffer to `chronos_learn_route_readout_v2` +
 *     `chronos_infer_session_answer_with_capsule`, and then (when `ingest_turn != 0`) directly to
 *     `chronos_learn_ingest_experience_v2` with zero extra Prefill forward pass.
 *   - `EXTERNAL_UNTRUSTED` turns ignore `window_prefix_optional_utf8` and stay zero-trust isolated.
 */
CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_chat_turn_v2(
    ChronosLearnSession* learn_session,
    ChronosInferSession* infer_session,
    const char* window_prefix_optional_utf8,
    const char* user_turn_utf8,
    int32_t ingest_turn,
    const ChronosLearnExperienceV2* base_experience_optional,
    const ChronosLearnRouteOptionsV2* base_route_options_optional,
    int32_t target_layer,
    int32_t enable_split_prefill,
    int32_t allow_memo_reuse,
    int32_t max_new_tokens,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* capsule_utf8_out,
    size_t capsule_cap,
    ChronosLearnRoutedSlotV2* slots_out_optional,
    int32_t slots_cap,
    char* answer_utf8_out,
    size_t answer_cap,
    ChronosSplitPrefillScratch* scratch_optional,
    ChronosSplitPrefillChatTurnResult* out_optional
) {
    if (!learn_session || !infer_session || !user_turn_utf8 ||
        !capsule_utf8_out || capsule_cap == 0 || !answer_utf8_out || answer_cap == 0) {
        return -22;
    }
    capsule_utf8_out[0] = '\0';
    answer_utf8_out[0] = '\0';

    ChronosSplitPrefillChatTurnResult local_out;
    memset(&local_out, 0, sizeof(local_out));
    local_out.readout.struct_size = (uint32_t)sizeof(local_out.readout);
    local_out.readout.contract_version = CHRONOS_LEARN_ABI_VERSION;
    local_out.infer_result.struct_size = (uint32_t)sizeof(local_out.infer_result);
    local_out.infer_result.contract_version = CHRONOS_INFER_ABI_VERSION;
    local_out.receipt.struct_size = (uint32_t)sizeof(local_out.receipt);
    local_out.receipt.contract_version = CHRONOS_LEARN_ABI_VERSION;

    ChronosSplitPrefillScratch local_scratch;
    chronos_split_prefill_scratch_init(&local_scratch);
    ChronosSplitPrefillScratch* sc = scratch_optional ? scratch_optional : &local_scratch;

    const int32_t fmt_rc = chronos_learn_set_capsule_format_v2(
        learn_session,
        CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED
    );
    if (fmt_rc != 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return fmt_rc;
    }

    int32_t hidden_size = 0;
    const int32_t ready = chronos_split_prefill_check_plane_a2_ready(
        learn_session, infer_session, &hidden_size, local_out.plane_degraded_reason
    );
    if (ready < 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return ready;
    }

    ChronosLearnRouteOptionsV2 ropts;
    memset(&ropts, 0, sizeof(ropts));
    if (base_route_options_optional) {
        ropts = *base_route_options_optional;
    } else {
        ropts.route_mode = CHRONOS_LEARN_ROUTE_AUTO;
        ropts.max_slots = 4;
        ropts.neighbor_hops = 1;
    }
    ropts.struct_size = (uint32_t)sizeof(ropts);
    ropts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION;

    const int32_t is_untrusted = (
        base_experience_optional &&
        base_experience_optional->source_kind == CHRONOS_LEARN_SOURCE_EXTERNAL_UNTRUSTED
    ) ? 1 : 0;
    const char* eff_prefix = (!is_untrusted && window_prefix_optional_utf8 && window_prefix_optional_utf8[0] != '\0')
        ? window_prefix_optional_utf8
        : NULL;

    char combined_stack[16384];
    const size_t u_len = strlen(user_turn_utf8);
    size_t u_off = 0U;
    const char* tap_text = user_turn_utf8;
    if (eff_prefix) {
        if (u_len + 2U >= sizeof(combined_stack)) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return -28;
        }
        size_t p_len = strlen(eff_prefix);
        const size_t max_p = sizeof(combined_stack) - u_len - 1U;
        if (p_len > max_p) {
            eff_prefix += (p_len - max_p);
            while (*eff_prefix != '\0' && (((unsigned char)*eff_prefix & 0xC0U) == 0x80U)) {
                ++eff_prefix;
            }
            p_len = strlen(eff_prefix);
        }
        if (p_len > 0U) {
            memcpy(combined_stack, eff_prefix, p_len);
            memcpy(combined_stack + p_len, user_turn_utf8, u_len + 1U);
            tap_text = combined_stack;
            u_off = p_len;
        }
    }

    const int32_t want_split = (ingest_turn == 0 && u_off == 0U && enable_split_prefill != 0 && allow_memo_reuse != 0) ? 1 : 0;
    int32_t retained_split_state = 0;

    if (ready == 1) {
        const int32_t need_slice_or_nll = (ingest_turn != 0 || u_off > 0U) ? 1 : 0;
        const int32_t has_nll = (ingest_turn != 0) ? 1 : 0;
        const int32_t rsv_rc = chronos_split_prefill_scratch_reserve(sc, hidden_size, 512, need_slice_or_nll);
        if (rsv_rc != 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return rsv_rc;
        }
        const int32_t layer_bits = (target_layer < 0)
            ? CHRONOS_INFER_TAP_DEFAULT_LAYER
            : (target_layer & CHRONOS_INFER_TAP_LAYER_MASK);
        int32_t flags = layer_bits | CHRONOS_INFER_TAP_SEQ_FLAG | CHRONOS_INFER_TAP_HASH_FLAG;
        if (need_slice_or_nll) {
            flags |= CHRONOS_INFER_TAP_BYTESPAN_FLAG;
            if (has_nll) flags |= CHRONOS_INFER_TAP_NLL_FLAG;
        } else if (want_split) {
            flags |= CHRONOS_INFER_TAP_RETAIN_STATE_FLAG | CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG;
        }

        int32_t tok_cnt = 0;
        const int32_t tap_rc = chronos_infer_session_capture_dual_hidden_f32(
            infer_session,
            tap_text,
            flags,
            sc->e0_buf,
            sc->hm_buf,
            sc->e0_cap_floats,
            &tok_cnt
        );
        if (tap_rc == -95) {
            local_out.plane_degraded = 1;
            memcpy(local_out.plane_degraded_reason, "backend_unsupported_rc_-95", 27);
        } else if (tap_rc <= 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return (tap_rc == 0) ? -2 : tap_rc;
        } else {
            const int32_t n_tok = (tok_cnt > 0) ? tok_cnt : 1;
            local_out.window_token_count = n_tok;
            if (need_slice_or_nll) {
                int32_t slice_off = 0;
                int32_t slice_toks = n_tok;
                const int32_t sl_rc = chronos_split_prefill_slice_dual_hidden_inplace(
                    sc->e0_buf, sc->e0_cap_floats, sc->hm_buf, sc->hm_cap_floats,
                    tap_rc, n_tok, has_nll, u_off, u_len, &slice_off, &slice_toks
                );
                if (sl_rc != 0) {
                    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
                    return sl_rc;
                }
                ropts.d_hidden = tap_rc;
                ropts.query_n_tok = slice_toks
                    | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG
                    | CHRONOS_LEARN_NTOK_BYTESPAN_TRAILER_FLAG
                    | (has_nll ? CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG : 0);
                ropts.query_e0_hidden_optional = sc->e0_buf;
                ropts.query_hm_hidden_optional = sc->hm_buf;
                local_out.slice_token_offset = slice_off;
                local_out.tap_token_count = slice_toks;
                local_out.dual_hidden_tapped = 1;
            } else {
                const size_t th_floats = (size_t)n_tok * (size_t)tap_rc;
                if (th_floats > (size_t)sc->hm_cap_floats ||
                    th_floats + 2U * (size_t)n_tok > (size_t)sc->e0_cap_floats) {
                    if (want_split) (void)chronos_infer_session_reset(infer_session, 0);
                    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
                    return -28;
                }
                ropts.d_hidden = tap_rc;
                ropts.query_n_tok = n_tok | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG;
                ropts.query_e0_hidden_optional = sc->e0_buf;
                ropts.query_hm_hidden_optional = sc->hm_buf;
                local_out.slice_token_offset = 0;
                local_out.tap_token_count = n_tok;
                local_out.dual_hidden_tapped = 1;
                retained_split_state = want_split;
            }
        }
    } else {
        local_out.plane_degraded = 1;
    }

    const int32_t route_rc = chronos_learn_route_readout_v2(
        learn_session,
        user_turn_utf8,
        &ropts,
        capsule_utf8_out,
        capsule_cap,
        NULL,
        0,
        slots_out_optional,
        slots_cap,
        &local_out.readout
    );
    if (route_rc != 0) {
        if (retained_split_state != 0) {
            (void)chronos_infer_session_reset(infer_session, 0);
        }
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return route_rc;
    }

    local_out.routed_slot_count = local_out.readout.routed_slot_count;
    local_out.capsule_format = CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED;
    if (local_out.routed_slot_count <= 0) {
        capsule_utf8_out[0] = '\0';
    }

    const char* active_capsule = (local_out.routed_slot_count > 0 && capsule_utf8_out[0] != '\0')
        ? capsule_utf8_out
        : "";
    const int32_t gen_rc = chronos_infer_session_answer_with_capsule(
        infer_session,
        active_capsule,
        user_turn_utf8,
        max_new_tokens,
        allow_memo_reuse,
        stream_cb,
        stream_user_data,
        answer_utf8_out,
        answer_cap,
        &local_out.infer_result
    );
    if (gen_rc != 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return gen_rc;
    }

    if (ingest_turn != 0) {
        ChronosLearnExperienceV2 exp_copy;
        memset(&exp_copy, 0, sizeof(exp_copy));
        if (base_experience_optional) {
            exp_copy = *base_experience_optional;
        } else {
            exp_copy.source_utf8 = "owner";
            exp_copy.topic_utf8 = "";
            exp_copy.source_kind = CHRONOS_LEARN_SOURCE_OWNER_EXPLICIT;
            exp_copy.observation_kind = CHRONOS_LEARN_OBSERVATION_STATE_HEAD;
            exp_copy.epistemic_precision = 1.0f;
        }
        exp_copy.struct_size = (uint32_t)sizeof(exp_copy);
        exp_copy.contract_version = CHRONOS_LEARN_ABI_V2_VERSION;
        exp_copy.text_utf8 = user_turn_utf8;
        if (!exp_copy.source_utf8) exp_copy.source_utf8 = "owner";
        if (!exp_copy.topic_utf8) exp_copy.topic_utf8 = "";
        if (local_out.dual_hidden_tapped != 0) {
            exp_copy.d_hidden = ropts.d_hidden;
            exp_copy.n_tok = ropts.query_n_tok;
            exp_copy.e0_hidden_optional = sc->e0_buf;
            exp_copy.hm_hidden_optional = sc->hm_buf;
        } else {
            exp_copy.d_hidden = 0;
            exp_copy.n_tok = 0;
            exp_copy.e0_hidden_optional = NULL;
            exp_copy.hm_hidden_optional = NULL;
        }
        const int32_t ing_rc = chronos_learn_ingest_experience_v2(
            learn_session, &exp_copy, &local_out.receipt
        );
        if (ing_rc != 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return ing_rc;
        }
        local_out.ingested = 1;
    }

    local_out.dual_hidden_call_count = chronos_infer_session_get_dual_hidden_call_count(infer_session);
    local_out.split_prefill_used = (
        ingest_turn == 0 &&
        u_off == 0U &&
        local_out.routed_slot_count == 0 &&
        retained_split_state != 0 &&
        local_out.infer_result.memo_hit != 0
    ) ? 1 : 0;
    if (out_optional) *out_optional = local_out;
    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
    return 0;
}

typedef struct ChronosSplitPrefillPolarityAskResult {
    int32_t routed_slot_count;
    int32_t polarity_mode;
    int32_t tap_token_count;
    int32_t dual_hidden_tapped;
    int32_t plane_degraded;
    uint64_t dual_hidden_call_count;
    char plane_degraded_reason[48];
    ChronosLearnReadoutResult readout;
    ChronosInferResult infer_result;
    ChronosInferPolarityTelemetryV1 polarity_telemetry;
} ChronosSplitPrefillPolarityAskResult;

/**
 * Map a `libchronos_learn` routed slot descriptor (`ChronosLearnRoutedSlotV2`) into a
 * `ChronosInferPolaritySlotV1` descriptor for `.v9pp` v1 prefill modulation.
 */
CHRONOS_SPLIT_PREFILL_INLINE void chronos_split_prefill_map_routed_slot_to_polarity_v1(
    const ChronosLearnRoutedSlotV2* routed_slot,
    const char* slot_text_optional_utf8,
    const char* rigid_binding_optional_utf8,
    ChronosInferPolaritySlotV1* out_slot
) {
    if (!out_slot) return;
    memset(out_slot, 0, sizeof(*out_slot));
    out_slot->struct_size = (uint32_t)sizeof(*out_slot);
    out_slot->contract_version = CHRONOS_INFER_ABI_VERSION;
    out_slot->slot_text_optional_utf8 = slot_text_optional_utf8;
    out_slot->rigid_binding_optional_utf8 = rigid_binding_optional_utf8;
    out_slot->span_count = 0;
    out_slot->delta_t_bucket = 0;
    if (!routed_slot) {
        out_slot->polarity = 0;
        out_slot->role = 0;
        return;
    }
    switch (routed_slot->outcome_status) {
        case CHRONOS_LEARN_OUTCOME_SUCCEEDED:
            out_slot->polarity = 1; /* SUCCESS */
            out_slot->role = 2;     /* OUTCOME_RECEIPT */
            break;
        case CHRONOS_LEARN_OUTCOME_FAILED:
            out_slot->polarity = 2; /* FAILURE */
            out_slot->role = 2;     /* OUTCOME_RECEIPT */
            break;
        case CHRONOS_LEARN_OUTCOME_PENDING_TELEMETRY:
            out_slot->polarity = 4; /* PENDING */
            out_slot->role = 1;     /* ACTION_ATTEMPT */
            break;
        case CHRONOS_LEARN_OUTCOME_CONFLICTED:
            out_slot->polarity = 3; /* CONFLICT */
            out_slot->role = 0;     /* FACT_STATE */
            break;
        default:
            out_slot->polarity = 0; /* OWNER_ACTIVE */
            out_slot->role = (routed_slot->observation_kind == CHRONOS_LEARN_OBSERVATION_EPISODIC_EVENT) ? 1 : 0;
            break;
    }
}

/**
 * Route `question_utf8` against `learn_session` and answer directly through native `.v9pp` v1
 * `chronos_infer_session_answer_with_polarity_slots`.
 */
CHRONOS_SPLIT_PREFILL_INLINE int32_t chronos_split_prefill_ask_polarity_v1(
    ChronosLearnSession* learn_session,
    ChronosInferSession* infer_session,
    const char* question_utf8,
    const ChronosLearnRouteOptionsV2* base_route_options_optional,
    int32_t target_layer,
    int32_t polarity_mode,
    int32_t max_new_tokens,
    const char* const* slot_texts_optional_utf8,
    int32_t slot_texts_count,
    ChronosInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    ChronosLearnRoutedSlotV2* routed_slots_out_optional,
    int32_t routed_slots_cap,
    char* answer_utf8_out,
    size_t answer_cap,
    ChronosSplitPrefillScratch* scratch_optional,
    ChronosSplitPrefillPolarityAskResult* out_optional
) {
    if (!learn_session || !infer_session || !question_utf8 || !answer_utf8_out || answer_cap == 0) {
        return -22;
    }
    answer_utf8_out[0] = '\0';

    ChronosSplitPrefillPolarityAskResult local_out;
    memset(&local_out, 0, sizeof(local_out));
    local_out.polarity_mode = polarity_mode;
    local_out.readout.struct_size = (uint32_t)sizeof(local_out.readout);
    local_out.readout.contract_version = CHRONOS_LEARN_ABI_VERSION;
    local_out.infer_result.struct_size = (uint32_t)sizeof(local_out.infer_result);
    local_out.infer_result.contract_version = CHRONOS_INFER_ABI_VERSION;
    local_out.polarity_telemetry.struct_size = (uint32_t)sizeof(local_out.polarity_telemetry);
    local_out.polarity_telemetry.contract_version = CHRONOS_INFER_ABI_VERSION;

    ChronosSplitPrefillScratch local_scratch;
    chronos_split_prefill_scratch_init(&local_scratch);
    ChronosSplitPrefillScratch* sc = scratch_optional ? scratch_optional : &local_scratch;

    int32_t hidden_size = 0;
    const int32_t ready = chronos_split_prefill_check_plane_a2_ready(
        learn_session, infer_session, &hidden_size, local_out.plane_degraded_reason
    );
    if (ready < 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return ready;
    }

    ChronosLearnRouteOptionsV2 ropts;
    memset(&ropts, 0, sizeof(ropts));
    if (base_route_options_optional) {
        ropts = *base_route_options_optional;
    } else {
        ropts.route_mode = 1;
        ropts.max_slots = 4;
        ropts.neighbor_hops = 1;
    }
    ropts.struct_size = (uint32_t)sizeof(ropts);
    ropts.contract_version = CHRONOS_LEARN_ABI_V2_VERSION;

    if (ready == 1) {
        const int32_t rsv_rc = chronos_split_prefill_scratch_reserve(sc, hidden_size, 512, 0);
        if (rsv_rc != 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return rsv_rc;
        }
        const int32_t layer_bits = (target_layer < 0)
            ? CHRONOS_INFER_TAP_DEFAULT_LAYER
            : (target_layer & CHRONOS_INFER_TAP_LAYER_MASK);
        const int32_t flags = layer_bits | CHRONOS_INFER_TAP_SEQ_FLAG | CHRONOS_INFER_TAP_HASH_FLAG;
        int32_t tok_cnt = 0;
        const int32_t tap_rc = chronos_infer_session_capture_dual_hidden_f32(
            infer_session,
            question_utf8,
            flags,
            sc->e0_buf,
            sc->hm_buf,
            sc->e0_cap_floats,
            &tok_cnt
        );
        if (tap_rc == -95) {
            local_out.plane_degraded = 1;
            memcpy(local_out.plane_degraded_reason, "backend_unsupported_rc_-95", 27);
        } else if (tap_rc <= 0) {
            if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
            return (tap_rc == 0) ? -2 : tap_rc;
        } else {
            const int32_t n_tok = (tok_cnt > 0) ? tok_cnt : 1;
            ropts.d_hidden = tap_rc;
            ropts.query_n_tok = n_tok | CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG;
            ropts.query_e0_hidden_optional = sc->e0_buf;
            ropts.query_hm_hidden_optional = sc->hm_buf;
            local_out.tap_token_count = n_tok;
            local_out.dual_hidden_tapped = 1;
        }
    } else {
        local_out.plane_degraded = 1;
    }

    ChronosLearnRoutedSlotV2 local_slots[CHRONOS_INFER_POLARITY_MAX_SLOTS];
    memset(local_slots, 0, sizeof(local_slots));
    char dummy_capsule[4096];
    dummy_capsule[0] = '\0';
    const int32_t route_rc = chronos_learn_route_readout_v2(
        learn_session,
        question_utf8,
        &ropts,
        dummy_capsule,
        sizeof(dummy_capsule),
        NULL,
        0,
        local_slots,
        CHRONOS_INFER_POLARITY_MAX_SLOTS,
        &local_out.readout
    );
    if (route_rc != 0) {
        if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
        return route_rc;
    }

    int32_t n_routed = local_out.readout.routed_slot_count;
    if (n_routed < 0) n_routed = 0;
    if (n_routed > CHRONOS_INFER_POLARITY_MAX_SLOTS) n_routed = CHRONOS_INFER_POLARITY_MAX_SLOTS;
    local_out.routed_slot_count = n_routed;

    if (routed_slots_out_optional && routed_slots_cap > 0) {
        const int32_t n_copy = (n_routed < routed_slots_cap) ? n_routed : routed_slots_cap;
        if (n_copy > 0) {
            memcpy(routed_slots_out_optional, local_slots, (size_t)n_copy * sizeof(ChronosLearnRoutedSlotV2));
        }
    }

    ChronosInferPolaritySlotV1 pol_slots[CHRONOS_INFER_POLARITY_MAX_SLOTS];
    int32_t eff_pol_count = 0;
    for (int32_t i = 0; i < n_routed; ++i) {
        const char* stxt = (slot_texts_optional_utf8 && i < slot_texts_count)
            ? slot_texts_optional_utf8[i]
            : NULL;
        if (!stxt || stxt[0] == '\0') continue;
        chronos_split_prefill_map_routed_slot_to_polarity_v1(
            &local_slots[i],
            stxt,
            NULL,
            &pol_slots[eff_pol_count]
        );
        ++eff_pol_count;
    }

    const int32_t ans_rc = chronos_infer_session_answer_with_polarity_slots(
        infer_session,
        (eff_pol_count > 0) ? pol_slots : NULL,
        eff_pol_count,
        polarity_mode,
        question_utf8,
        max_new_tokens,
        stream_cb,
        stream_user_data,
        answer_utf8_out,
        answer_cap,
        &local_out.infer_result,
        &local_out.polarity_telemetry
    );
    local_out.dual_hidden_call_count = chronos_infer_session_get_dual_hidden_call_count(infer_session);
    if (out_optional) *out_optional = local_out;
    if (!scratch_optional) chronos_split_prefill_scratch_free(&local_scratch);
    return ans_rc;
}

#ifdef __cplusplus
}
#endif

#endif /* CHRONOS_SPLIT_PREFILL_COUPLING_H */
