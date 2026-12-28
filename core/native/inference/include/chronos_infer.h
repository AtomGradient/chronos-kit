#ifndef CHRONOS_INFER_H
#define CHRONOS_INFER_H

#include <stddef.h>
#include <stdint.h>

#include "edge_native_infer.h"

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#if defined(V9_WIN_DEF_EXPORTS_ONLY)
#define CHRONOS_INFER_API
#else
#define CHRONOS_INFER_API __declspec(dllexport)
#endif
#else
#define CHRONOS_INFER_API __attribute__((visibility("default")))
#endif

#define CHRONOS_INFER_ABI_VERSION 1U

/**
 * Target hardware families for standalone `libchronos_infer` (Wave 2 `N2.2`, extended W43 Seg 5).
 * `chronos_infer_detect_hardware_family()` continues returning the primary host ISA/platform
 * family `{0, 1, 2, 3}` for backward compatibility; extended telemetry tags `{4, 5, 6}`
 * are recognized by `chronos_infer_hardware_family_name()`.
 */
typedef enum ChronosInferHardwareFamily {
    CHRONOS_INFER_HW_UNKNOWN         = 0,
    CHRONOS_INFER_HW_APPLE_METAL     = 1,
    CHRONOS_INFER_HW_INTEL           = 2,
    CHRONOS_INFER_HW_ARM             = 3,
    CHRONOS_INFER_HW_NVIDIA_GPU      = 4, /* discrete NVIDIA CUDA-capable GPU telemetry tag */
    CHRONOS_INFER_HW_AMD_VULKAN      = 5, /* AMD RDNA/Vulkan compute GPU telemetry tag */
    CHRONOS_INFER_HW_NPU_COPROCESSOR = 6  /* Intel NPU / RK3576+RK1828 / QNN HTP coprocessor tag */
} ChronosInferHardwareFamily;

/**
 * Execution backend selection for `ChronosInferSession`.
 *
 * When `CHRONOS_INFER_BACKEND_AUTO (0)` is selected, `V9HardwareRouter` executes a
 * non-blocking `< 2.0 ms` cached hardware probe and resolves deterministically in 5-tier
 * priority order:
 *   1. `APPLE_METAL` (Apple Silicon arm64 + Metal)
 *   2. `CUDA` (NVIDIA SM >= 75 via pure `dlopen` loader)
 *   3. `OPENVINO` (Intel/x86 OpenVINO IR; static VLM/ASR encoders may offload to `"NPU"` / `"HETERO:NPU,GPU,CPU"`, while LLM KV-cache decode remains on `"GPU"` / `"CPU"`)
 *   4. `VULKAN` (Vulkan 1.2/1.3 FP16 resident graph compute on non-Apple hosts, or when enabled)
 *   5. `CPU_SIMD` (unconditional terminal fallback)
 * Note: `Apple ANE / CoreML` is `INTENTIONALLY_EXCLUDED` (zero CoreML/ANEServices `dlopen`).
 */
typedef enum ChronosInferBackendKind {
    CHRONOS_INFER_BACKEND_AUTO        = 0,
    CHRONOS_INFER_BACKEND_APPLE_METAL = 1,
    CHRONOS_INFER_BACKEND_CPU_SIMD    = 2,
    CHRONOS_INFER_BACKEND_OPENVINO    = 3,
    CHRONOS_INFER_BACKEND_CUDA        = 4,
    CHRONOS_INFER_BACKEND_VULKAN      = 5
} ChronosInferBackendKind;

/**
 * Model co-lock enforcement mode.
 * Phase-1 default is `CHRONOS_INFER_COLOCK_COMPAT (0)` for zero-auth offline execution
 * on unpermuted quantized weights + `.v9rk` coupling bridge, while keeping `C-04`
 * co-lock verification intact for `CHRONOS_INFER_COLOCK_REQUIRED (1)`.
 */
typedef enum ChronosInferColockMode {
    CHRONOS_INFER_COLOCK_COMPAT   = 0,
    CHRONOS_INFER_COLOCK_REQUIRED = 1
} ChronosInferColockMode;

typedef struct ChronosInferSession ChronosInferSession;

typedef struct ChronosInferConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    const char* model_path_utf8;
    const char* v9rk_path_optional_utf8;
    int32_t max_seq_tokens;
    int32_t max_rehydrate_memo_entries;
    int32_t backend_preference;
    int32_t colock_enforcement_mode;
} ChronosInferConfig;

typedef struct ChronosInferOpenVinoConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    const char* model_dir_utf8;
    const char* device_utf8;
    const char* tokenizer_extension_optional_utf8;
    const char* compiled_cache_dir_optional_utf8;
    const char* v9rk_path_optional_utf8;
    int32_t max_context_tokens;
    int32_t prefill_chunk_tokens;
    int32_t max_memo_entries;
    int32_t colock_enforcement_mode;
    uint64_t max_memo_bytes;
} ChronosInferOpenVinoConfig;

/**
 * Per-session Qwen chat policy. AUTO preserves the backend default and
 * CHRONOS_INFER_DISABLE_THINKING. DISABLED closes the thinking turn before
 * decoding. ENABLED leaves it open. Gemma and caller-framed raw text are
 * unchanged. max_new_tokens remains the total decode limit.
 */
typedef enum ChronosInferThinkingMode {
    CHRONOS_INFER_THINKING_AUTO = 0,
    CHRONOS_INFER_THINKING_DISABLED = 1,
    CHRONOS_INFER_THINKING_ENABLED = -1
} ChronosInferThinkingMode;

typedef struct ChronosInferSamplingConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    float temperature;
    float top_p;
    int32_t top_k;
    float repeat_penalty;
    int32_t has_seed;
    int32_t disable_thinking; /* ChronosInferThinkingMode, formerly reserved0 */
    uint64_t seed;
} ChronosInferSamplingConfig;

/**
 * Session telemetry snapshot (`struct_size` ABI-locked; do not reorder or append fields).
 *
 * - `hardware_family`: primary host ISA/platform family `{0..3}` for backward compatibility.
 * - `active_backend`: resolved `ChronosInferBackendKind` (`1..5`).
 * - `gpu_backend_active`: `1` for `APPLE_METAL`/`CUDA`/`VULKAN` or `OPENVINO` on `GPU`/`NPU`/`HETERO`, `0` for `CPU_SIMD` or `OPENVINO` on `CPU`.
 * - `backend_name[32]`: canonical identifier (`"metal"`, `"cuda"`, `"openvino"`, `"vulkan"`, or `"cpu_simd"`).
 * - `device_name[128]`: physical device / OpenVINO sub-device (`"HETERO:NPU,GPU,CPU"`, etc.) and `AUTO` router provenance.
 */
typedef struct ChronosInferSessionInfo {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t hardware_family;
    int32_t active_backend;
    int32_t colock_enforcement_mode;
    int32_t model_family;
    int32_t hidden_size;
    int32_t num_layers;
    int32_t vocab_size;
    int32_t max_seq_tokens;
    int32_t has_v9rk_bridge;
    int32_t gpu_backend_active;
    uint64_t v9rk_bytes;
    uint64_t peak_rss_bytes;
    char backend_name[32];
    char device_name[128];
    char model_fingerprint_sha256[65];
} ChronosInferSessionInfo;

typedef struct ChronosInferResult {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t prompt_tokens;
    int32_t generated_tokens;
    int32_t memo_hit;
    int32_t active_backend;
    double prefill_ms;
    double decode_ms;
    double total_ms;
    double decode_tokens_per_sec;
    uint64_t peak_rss_bytes;
    char finish_reason[16];
    char backend_name[32];
    char device_name[128];
} ChronosInferResult;

CHRONOS_INFER_API uint32_t chronos_infer_abi_version(void);

CHRONOS_INFER_API int32_t chronos_infer_default_colock_mode(void);

CHRONOS_INFER_API int32_t chronos_infer_detect_hardware_family(void);

CHRONOS_INFER_API const char* chronos_infer_hardware_family_name(int32_t family);

CHRONOS_INFER_API const char* chronos_infer_last_error(void);

CHRONOS_INFER_API int32_t chronos_infer_config_init_default(
    ChronosInferConfig* cfg_out
);

CHRONOS_INFER_API int32_t chronos_infer_openvino_config_init_default(
    ChronosInferOpenVinoConfig* cfg_out
);

CHRONOS_INFER_API int32_t chronos_infer_sampling_init_default(
    ChronosInferSamplingConfig* sampling_out
);

CHRONOS_INFER_API int32_t chronos_infer_session_create(
    const ChronosInferConfig* cfg,
    ChronosInferSession** session_out
);

CHRONOS_INFER_API int32_t chronos_infer_session_create_openvino(
    const ChronosInferOpenVinoConfig* cfg,
    ChronosInferSession** session_out
);

CHRONOS_INFER_API void chronos_infer_session_destroy(
    ChronosInferSession* session
);

/**
 * Validate and attach a single-track `.v9rk` coupling bridge file (`magic == 0x4B523956`, `"V9RK"` LE,
 * `version == 1`, authenticated 64-byte SHA-256 tail, finite basis floats, and
 * `d_em == session->hidden_size`). Fails closed with `-2` if missing, `-401` on bad magic,
 * symlink, truncated header, or checksum failure, and `-409` on `d_em != hidden_size`.
 */
CHRONOS_INFER_API int32_t chronos_infer_session_attach_v9rk(
    ChronosInferSession* session,
    const char* v9rk_path_utf8,
    int32_t* d_em_out_optional,
    int32_t* d_model_out_optional
);

CHRONOS_INFER_API int32_t chronos_infer_session_configure_sampling(
    ChronosInferSession* session,
    const ChronosInferSamplingConfig* sampling
);

CHRONOS_INFER_API int32_t chronos_infer_session_get_info(
    const ChronosInferSession* session,
    ChronosInferSessionInfo* info_out
);

CHRONOS_INFER_API void chronos_infer_session_request_cancel(
    ChronosInferSession* session
);

CHRONOS_INFER_API int32_t chronos_infer_session_reset(
    ChronosInferSession* session,
    int32_t clear_memo
);

CHRONOS_INFER_API int32_t chronos_infer_session_generate(
    ChronosInferSession* session,
    const char* prompt_utf8,
    int32_t max_new_tokens,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* output_utf8_out,
    size_t output_cap,
    ChronosInferResult* result_out_optional
);

CHRONOS_INFER_API int32_t chronos_infer_session_answer_with_capsule(
    ChronosInferSession* session,
    const char* routed_capsule_utf8_optional,
    const char* question_utf8,
    int32_t max_new_tokens,
    int32_t allow_memo_reuse,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* answer_utf8_out,
    size_t answer_cap,
    ChronosInferResult* result_out_optional
);

/**
 * Render the model-family-dispatched chat/capsule prompt for `session` (`Gemma-4` turn tags vs
 * `Qwen3.5/3.8` ChatML framing) into `prompt_utf8_out`. Returns the rendered UTF-8 byte length
 * (excluding NUL) on success, `-28` if `prompt_cap` is too small, or `< 0` on invalid arguments.
 */
CHRONOS_INFER_API int32_t chronos_infer_session_format_capsule_prompt(
    const ChronosInferSession* session,
    const char* routed_capsule_utf8_optional,
    const char* question_utf8,
    char* prompt_utf8_out,
    size_t prompt_cap
);

/**
 * Bitmask flags encoded in `target_layer` of `chronos_infer_session_capture_dual_hidden_f32`
 * when `CHRONOS_INFER_TAP_SEQ_FLAG` is set (preserving 100% backward compatibility with
 * `v0.6.15` callers that pass `-1` or `0 <= layer < num_layers`).
 *
 * When `CHRONOS_INFER_TAP_SEQ_FLAG` is set:
 *   - `raw_layer = target_layer & CHRONOS_INFER_TAP_LAYER_MASK` (`CHRONOS_INFER_TAP_DEFAULT_LAYER`
 *     selects the family's semantic bottleneck layer: `first_kv_shared - 2` on Gemma-4, `floor(3L/4)`
 *     on Qwen3.5/3.8).
 *   - `e0_out[0 .. T*H)` and `hm_out[0 .. T*H)` receive L2-normalized per-token `[T x H]` input
 *     embedding (`e^(0)`) and layer-`m` hidden state (`h^(m)`) sequences (`1 <= T <= 512`).
 *   - If `CHRONOS_INFER_TAP_NLL_FLAG` is set, `T` causal final-layer token NLL floats (with pure
 *     punctuation tokens masked to `0.0f`) are appended at `e0_out[T*H .. T*H + T)`.
 *   - If `CHRONOS_INFER_TAP_HASH_FLAG` is set, `T` `uint64_t` canonical SI/identifier span hashes
 *     (`2*T` float slots) are appended immediately after `T*H` (or after the `T` NLL floats).
 *   - If `CHRONOS_INFER_TAP_RETAIN_STATE_FLAG` is set, KV/GDN and layer-`m` hidden states are
 *     retained in-place so an immediately following `ZERO_GATE` generation on the identical prompt
 *     resumes from layer `m + 1` (`D_KL == 0.0`).
 *   - If `CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG` is also set with `RETAIN_STATE_FLAG`, `text_utf8`
 *     is treated as a raw `question_utf8`: the backend wraps it in the exact zero-capsule chat
 *     frame (`answer_with_capsule("", question_utf8)`), retains full-frame Split-Prefill state,
 *     and slices the `[T_q x H]` question token span into `e0_out` / `hm_out`.
 */
typedef enum ChronosInferDualHiddenTapFlags {
    CHRONOS_INFER_TAP_LAYER_MASK          = 0x0000FFFF,
    CHRONOS_INFER_TAP_DEFAULT_LAYER       = 0x0000FFFF,
    CHRONOS_INFER_TAP_SEQ_FLAG            = (1 << 16),
    CHRONOS_INFER_TAP_RETAIN_STATE_FLAG   = (1 << 17),
    CHRONOS_INFER_TAP_NLL_FLAG            = (1 << 18),
    CHRONOS_INFER_TAP_HASH_FLAG           = (1 << 19),
    CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG = (1 << 20),
    CHRONOS_INFER_TAP_BYTESPAN_FLAG       = (1 << 21)
} ChronosInferDualHiddenTapFlags;

/**
 * Single-pass dual-stream hidden state tap `(e0, hm)` for `Plane A2` `.v9rk` coupling
 * on Apple Metal and CPU SIMD sessions (zero new backend operators; standalone OpenVINO IR
 * graph sessions return `-95`).
 * In default legacy mode (`CHRONOS_INFER_TAP_SEQ_FLAG` unset), tokenizes `text_utf8` (<= 512 tokens)
 * and writes layer-0 mean-pooled `e0_out` and `target_layer` (< 0 selects default ~7/8 depth)
 * final-token `hm_out` (`hidden_size` floats each).
 * Returns `hidden_size` (> 0) on success, `-28` if `hidden_cap` is smaller than required, or `< 0` on error.
 */
CHRONOS_INFER_API int32_t chronos_infer_session_capture_dual_hidden_f32(
    ChronosInferSession* session,
    const char* text_utf8,
    int32_t target_layer,
    float* e0_out,
    float* hm_out,
    int32_t hidden_cap,
    int32_t* token_count_out_optional
);

CHRONOS_INFER_API uint64_t chronos_infer_session_get_dual_hidden_call_count(
    const ChronosInferSession* session
);

CHRONOS_INFER_API int32_t chronos_infer_encode_text(
    const ChronosInferSession* session,
    const char* text_utf8,
    int32_t* token_ids_out,
    int32_t max_tokens
);

CHRONOS_INFER_API int32_t chronos_infer_decode_tokens(
    const ChronosInferSession* session,
    const int32_t* token_ids,
    int32_t num_tokens,
    char* text_utf8_out,
    int32_t max_bytes
);

/* ============================================================================
 * Wave 4.09 Tier-2 Pure-Latent Soft-Prefix Slow Arbiter (generated_tokens == 0)
 * & Disposable `em_cache/` Compiled Slot Fast-State Blocks
 * ============================================================================ */

#define CHRONOS_INFER_SPAN_DIM_V3               256
#define CHRONOS_INFER_MAX_SPANS_V3              12
#define CHRONOS_INFER_MAX_ARBITER_CANDIDATES_V3 3

typedef struct ChronosInferSpanMetaV3 {
    uint8_t  role_op_proto;
    uint8_t  parent_span_idx;
    uint8_t  salience_q8;
    uint8_t  span_flags;
    uint16_t byte_or_box_start;
    uint16_t byte_or_box_end;
} ChronosInferSpanMetaV3;
#ifdef __cplusplus
static_assert(sizeof(ChronosInferSpanMetaV3) == 8, "ChronosInferSpanMetaV3 must be 8 bytes");
#else
_Static_assert(sizeof(ChronosInferSpanMetaV3) == 8, "ChronosInferSpanMetaV3 must be 8 bytes");
#endif

typedef struct ChronosInferArbiterCandidateV3 {
    char origin_event_id[65];
    uint8_t pad0[3];
    int32_t active_span_count;
    uint16_t active_subspan_mask;
    uint16_t original_span_count;
    int32_t source_kind;
    float epistemic_precision;
    float h_epistemic_tier1;
    int64_t delta_valid_ms;
    ChronosInferSpanMetaV3 span_meta[CHRONOS_INFER_MAX_SPANS_V3];
    float spans_z128[CHRONOS_INFER_MAX_SPANS_V3 * CHRONOS_INFER_SPAN_DIM_V3];
} ChronosInferArbiterCandidateV3;

typedef struct ChronosInferArbiterDecisionV3 {
    int32_t arbiter_class; /* 0=ENTAIL_CONFIRM, 1=SPATIOTEMPORAL_OR_STATE_REPLACE, 2=CONDITIONAL_SCOPED_COEXIST, 3=INDEPENDENT_SUPPLEMENT, 4=GENUINE_EXTERNAL_CONTRADICTION */
    uint16_t src_mask;
    uint16_t dst_mask;
    float calibrated_confidence;
    int32_t generated_tokens; /* Strictly 0 */
    uint64_t arbiter_model_fp64;
    float class_probs[5];
} ChronosInferArbiterDecisionV3;

typedef struct ChronosInferArbiterTelemetryV3 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t candidate_count;
    int32_t soft_prefix_tokens;
    int32_t generated_tokens; /* Strictly 0 */
    int32_t active_backend;
    double elapsed_ms;
} ChronosInferArbiterTelemetryV3;

typedef struct ChronosInferFastStateSpecV3 {
    uint32_t struct_size;
    uint32_t contract_version;
    const char* em_cache_dir_utf8;
    const char* origin_event_id_utf8;
    const char* slot_text_optional_utf8;
    int32_t active_span_count;
    uint16_t active_subspan_mask;
    uint16_t reserved0;
    float epistemic_precision;
    float temporal_confidence;
    int32_t independent_support_count;
    float m_slow;
    const ChronosInferSpanMetaV3* span_meta;
    const float* spans_z128; /* [active_span_count x 256] */
} ChronosInferFastStateSpecV3;

typedef struct ChronosInferFastStateReceiptV3 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t compiled_or_loaded;
    int32_t mounted_slot_count;
    int32_t virtual_landmark_count;
    int32_t block_diagonal_mask_active;
    float precision_gate_gain;
    uint64_t cache_file_bytes;
    char model_fingerprint_sha256[65];
    char block_sha256[65];
} ChronosInferFastStateReceiptV3;

/**
 * Execute single-pass zero-autoregressive-decode (`generated_tokens == 0`, no `lm_head`)
 * Tier-2 Soft-Latent Prefix adjudication over `1 <= candidate_count <= 3` competing slots
 * using the attached `.v9rk` (`V9RK_FLAG_LATENT_ARBITER_PINV = 0x80`) inverse bridge `P_inv + W_arb`.
 * Returns `0` on success, `-95` on static backends without soft-embedding entry (e.g. OpenVINO IR).
 */
CHRONOS_INFER_API int32_t chronos_infer_session_eval_latent_arbiter_f32(
    ChronosInferSession* session,
    int32_t candidate_count,
    const ChronosInferArbiterCandidateV3* candidates,
    int32_t new_span_count,
    const ChronosInferSpanMetaV3* new_span_meta,
    const float* new_spans_z128,
    ChronosInferArbiterDecisionV3* decisions_out,
    ChronosInferArbiterTelemetryV3* telemetry_out_optional
);

/**
 * Execute single-pass zero-autoregressive-decode (`generated_tokens == 0`, no `lm_head`)
 * Tier-2 Continuous Soft-Prefix adjudication over raw cold-ledger experience texts
 * `[U_arb, E0(old_text), U_vs, E0(new_text), U_probe]` using the attached `.v9rk`
 * (`V9RK_FLAG_SOFT_PREFIX_ARBITER = 0x100`, `VSP1` block).
 * Returns `0` on success, `-95` when the attached `.v9rk` lacks the `0x100` block
 * (callers fall back seamlessly to `chronos_infer_session_eval_latent_arbiter_f32`).
 */
CHRONOS_INFER_API int32_t chronos_infer_session_eval_soft_prefix_arbiter_f32(
    ChronosInferSession* session,
    const char* old_text_utf8,
    const char* new_text_utf8,
    const ChronosInferArbiterCandidateV3* cand_optional,
    int32_t new_span_count_optional,
    const ChronosInferSpanMetaV3* new_span_meta_optional,
    const float* new_spans_z128_optional,
    ChronosInferArbiterDecisionV3* decision_out,
    ChronosInferArbiterTelemetryV3* telemetry_out_optional
);

/**
 * Compile (or reload if verified) a high-confidence stable belief slot into a disposable
 * model-fingerprint-bound virtual KV Landmark / GDN fast-state block under `em_cache/`
 * with block-diagonal anti-bleed isolation and precision-weighted decoding gain
 * `g_i = sigmoid(alpha_p * ln(pi_i) + beta_p)`.
 */
CHRONOS_INFER_API int32_t chronos_infer_session_compile_slot_fast_state_v3(
    ChronosInferSession* session,
    const ChronosInferFastStateSpecV3* spec,
    ChronosInferFastStateReceiptV3* receipt_out_optional
);

/**
 * Atomically unmount, zeroize in memory/VRAM, and `unlink` from `em_cache_dir_optional_utf8`
 * all disposable compiled fast-state blocks matching `origin_event_id_optional_utf8`
 * (or all compiled blocks when `origin_event_id_optional_utf8 == NULL` or `""`).
 * Returns the count of evicted/unlinked blocks (`>= 0`), or `< 0` on invalid arguments.
 */
CHRONOS_INFER_API int32_t chronos_infer_session_evict_slot_fast_state_v3(
    ChronosInferSession* session,
    const char* em_cache_dir_optional_utf8,
    const char* origin_event_id_optional_utf8
);

/* ==========================================================================
 * P4-A Native .v9pp v1 Static Polarity Ports & Forward V9SP Action Scorer
 * ========================================================================== */

typedef EdgeInferTokenStreamCallback ChronosInferTokenStreamCallback;

#define CHRONOS_INFER_POLARITY_MAX_SLOTS 32
#define CHRONOS_INFER_POLARITY_MAX_SPANS 8

typedef enum ChronosInferPolarityMode {
    CHRONOS_INFER_POLARITY_MODE_ALPHA_PURE_LATENT = 0,
    CHRONOS_INFER_POLARITY_MODE_GAMMA_RELATIONAL  = 1
} ChronosInferPolarityMode;

typedef struct ChronosInferPolaritySlotV1 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t polarity;          /* 0=OWNER_ACTIVE, 1=SUCCESS, 2=FAILURE, 3=CONFLICT, 4=PENDING */
    int32_t delta_t_bucket;    /* 0..7 */
    int32_t role;              /* 0=FACT_STATE, 1=ACTION_ATTEMPT, 2=OUTCOME_RECEIPT, 3=POLICY_PROTOTYPE */
    int32_t span_count;        /* 1..8 (or 0 when slot_text_optional_utf8 is projected internally via .v9rk) */
    const char* slot_text_optional_utf8;     /* Optional raw text for <20% (handle=value) extraction in GAMMA mode */
    const char* rigid_binding_optional_utf8; /* Optional pre-extracted <20% (handle=value) UTF-8 anchor */
    float z_summary256[256];
    float z_spans256[CHRONOS_INFER_POLARITY_MAX_SPANS * 256];
} ChronosInferPolaritySlotV1;

typedef struct ChronosInferV9spPriorConfigV1 {
    uint32_t struct_size;
    uint32_t contract_version;
    const char* v9sp_path_optional_utf8;
    float beta;             /* default 16.0f (or caller-specified > 0.0f) */
    float sink_cos;         /* closed-form null supremum */
    float sa_action_floor;  /* .v9pp speech-act floor */
    float alpha_prior;      /* closed-form NLL scale */
} ChronosInferV9spPriorConfigV1;

typedef struct ChronosInferPolarityTelemetryV1 {
    uint32_t struct_size;
    uint32_t contract_version;
    uint64_t total_port_invocations;      /* Cumulative prefill port layer calls on this session */
    uint64_t total_active_head_hits;      /* Cumulative (token, head) pairs with hard_gate == 1.0 */
    int32_t last_prefill_port_calls;      /* 0 or n_ports (4) on last answer/score call */
    int32_t last_packed_span_entries;     /* 0..32 */
    int32_t last_speech_act_accepted;     /* Slots with sa_margin >= 0.0 */
    int32_t last_speech_act_rejected;     /* Slots rejected by continuous Z_192 sa_margin < 0.0 */
    int32_t last_active_gate_tokens;      /* Tokens where at least one head had hard_gate == 1.0 */
    int32_t last_relational_anchor_bytes; /* UTF-8 bytes of [Verified Active Records] anchor (0 in ALPHA) */
    float last_max_attn_minus_sink;       /* max(max_valid_score - sink_logit) across ports/heads */
    int32_t active_backend;
    char v9pp_sha256[65];
} ChronosInferPolarityTelemetryV1;

typedef struct ChronosInferActionScoreV1 {
    float option_mean_nll;
    int32_t option_token_len;
    float v9sp_prior_delta;
    float v9sp_hard_gate;
    float v9sp_max_sim;
    float combined_log_score; /* -option_mean_nll * option_token_len + v9sp_prior_delta */
} ChronosInferActionScoreV1;

CHRONOS_INFER_API int32_t chronos_infer_session_attach_v9pp(
    ChronosInferSession* session,
    const char* v9pp_path_optional_utf8 /* NULL or "" detaches */
);

CHRONOS_INFER_API int32_t chronos_infer_session_get_polarity_telemetry(
    const ChronosInferSession* session,
    ChronosInferPolarityTelemetryV1* out_telemetry
);

CHRONOS_INFER_API int32_t chronos_infer_session_answer_with_polarity_slots(
    ChronosInferSession* session,
    const ChronosInferPolaritySlotV1* slots_optional,
    int32_t slot_count,
    int32_t polarity_mode,
    const char* question_utf8,
    int32_t max_new_tokens,
    ChronosInferTokenStreamCallback stream_cb_optional,
    void* stream_user_data,
    char* answer_utf8_out,
    size_t answer_cap,
    ChronosInferResult* result_out,
    ChronosInferPolarityTelemetryV1* telemetry_out_optional
);

CHRONOS_INFER_API int32_t chronos_infer_session_score_candidate_actions_v1(
    ChronosInferSession* session,
    const ChronosInferPolaritySlotV1* slots_optional,
    int32_t slot_count,
    int32_t polarity_mode,
    const ChronosInferV9spPriorConfigV1* v9sp_prior_optional,
    const char* question_utf8,
    const char* const* candidate_actions_utf8,
    int32_t candidate_count,
    ChronosInferActionScoreV1* scores_out,
    ChronosInferPolarityTelemetryV1* telemetry_out_optional
);

#ifdef __cplusplus
}
#endif

#endif /* CHRONOS_INFER_H */
