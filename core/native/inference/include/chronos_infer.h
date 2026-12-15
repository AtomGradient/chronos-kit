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
 * Target hardware families for standalone `libchronos_infer` (Wave 2 `N2.2`).
 */
typedef enum ChronosInferHardwareFamily {
    CHRONOS_INFER_HW_UNKNOWN     = 0,
    CHRONOS_INFER_HW_APPLE_METAL = 1,
    CHRONOS_INFER_HW_INTEL       = 2,
    CHRONOS_INFER_HW_ARM         = 3
} ChronosInferHardwareFamily;

/**
 * Execution backend selection for `ChronosInferSession`.
 */
typedef enum ChronosInferBackendKind {
    CHRONOS_INFER_BACKEND_AUTO        = 0,
    CHRONOS_INFER_BACKEND_APPLE_METAL = 1,
    CHRONOS_INFER_BACKEND_CPU_SIMD    = 2,
    CHRONOS_INFER_BACKEND_OPENVINO    = 3,
    CHRONOS_INFER_BACKEND_CUDA        = 4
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
    CHRONOS_INFER_TAP_SPLIT_QUESTION_FLAG = (1 << 20)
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

#ifdef __cplusplus
}
#endif

#endif /* CHRONOS_INFER_H */
