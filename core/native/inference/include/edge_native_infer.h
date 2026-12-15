#ifndef EDGE_NATIVE_INFER_H
#define EDGE_NATIVE_INFER_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#if defined(V9_WIN_DEF_EXPORTS_ONLY)
#define EDGE_INFER_API
#else
#define EDGE_INFER_API __declspec(dllexport)
#endif
#else
#define EDGE_INFER_API __attribute__((visibility("default")))
#endif

/**
 * Supported LLM/VLM Model Families in EdgeStudio Cross-Platform Native Inference Kernel.
 * Per architecture specification, model family support is strictly scoped to:
 *   1. Qwen3.5 (Hybrid 3:1 Gated DeltaNet + Full Attention, Group-64 4-bit affine)
 *   2. Qwen3.8 (Hybrid Gated DeltaNet + Full Attention, Group-64 4-bit affine)
 *   3. Gemma-4 (Alternating Sliding-Window / Global GQA + GeGLU, Group-64 4-bit affine)
 */
typedef enum EdgeModelFamily {
    EDGE_MODEL_FAMILY_UNKNOWN = 0,
    EDGE_MODEL_FAMILY_QWEN3_5 = 1,
    EDGE_MODEL_FAMILY_QWEN3_8 = 2,
    EDGE_MODEL_FAMILY_GEMMA_4 = 3
} EdgeModelFamily;

/**
 * Multi-Modal Task Domain in NI2/V9/native/inference/.
 */
typedef enum EdgeModalityDomain {
    EDGE_MODALITY_LLM       = 1,
    EDGE_MODALITY_VLM       = 2,
    EDGE_MODALITY_ASR       = 3,
    EDGE_MODALITY_TTS       = 4,
    EDGE_MODALITY_VIDEO_GEN = 5,
    EDGE_MODALITY_MUSIC_GEN = 6
} EdgeModalityDomain;

/**
 * Hardware-Aware Memory Residency Policy (V9 DSR / MemoryBudgetPlanner).
 */
typedef enum EdgeMemoryPolicy {
    EDGE_MEM_POLICY_RESIDENT_RAM          = 1, /* Full in-RAM prefault when model <= 75% MemAvailable */
    EDGE_MEM_POLICY_STREAMING_MMAP_EVICT  = 2  /* Layer-streamed read-only mmap + page release (9B on 8GB) */
} EdgeMemoryPolicy;

typedef struct EdgeMemoryBudgetPlan {
    uint64_t total_physical_bytes;
    uint64_t available_physical_bytes;
    uint64_t model_file_bytes;
    EdgeMemoryPolicy policy;
    int32_t use_dsr_streaming;
    uint32_t recommended_kv_cap_tokens;
    char policy_reason[128];
} EdgeMemoryBudgetPlan;

typedef struct EdgeSafetensorsModelStats {
    EdgeModelFamily family;
    char family_name[32];
    char model_name[64];
    char safetensors_path[512];
    char tokenizer_json_path[512];
    uint64_t file_bytes;
    int32_t num_tensors;
    int32_t num_layers;
    int32_t num_gdn_layers;
    int32_t num_full_attn_layers;
    int32_t hidden_size;
    int32_t intermediate_size;
    int32_t vocab_size;
    int32_t group_size;
    int32_t bits;
    EdgeMemoryPolicy memory_policy;
    double mmap_open_ms;
    double prefill_ms;
    double decode_ms_per_token;
    double decode_tok_per_sec;
    double first_layer_qmv_checksum;
    double final_norm_checksum;
    int32_t greedy_top1_token_id;
    long rss_before_mb;
    long rss_peak_mb;
    long rss_after_mb;
    /* Operator-level bottleneck telemetry & GPU Compute SPIR-V acceleration stats (ULTRA-P7-7) */
    int32_t gpu_backend_active;
    char gpu_backend_name[32];
    char gpu_device_name[128];
    uint32_t gpu_spirv_kernel_count;
    uint64_t gpu_dispatch_count;
    double qmv_backbone_ms; /* Measured backbone QMV ms; in RESIDENT_BATCHED fused mode, holds measured full-step GPU ms */
    double qmv_lm_head_ms;  /* Measured LM-head QMV+Argmax ms; -1.0 when fused into single GPU submission (RESIDENT_BATCHED) */
    double gdn_ms;
    double sdpa_ms;
    double rmsnorm_elem_ms;
} EdgeSafetensorsModelStats;

typedef struct EdgeGpuBackendInfo {
    int32_t available;
    int32_t enabled;
    char backend_name[32];
    char device_name[128];
    uint32_t api_version;
    uint32_t spirv_kernel_count;
    uint64_t max_storage_buffer_range;
    uint64_t dispatch_count;
} EdgeGpuBackendInfo;

typedef struct EdgeProbeEvalItem {
    char probe_id[8];
    char topic[32];
    char question[256];
    char answer_before[256];
    int32_t pass_before;
    char answer_after[256];
    int32_t pass_after;
    int32_t generated_tokens;
    char finish_reason[16];
    double prefill_ms;
    double decode_ms;
} EdgeProbeEvalItem;

typedef struct EdgeStageBProbeEvalItem {
    char probe_id[8];
    char topic[32];
    int32_t mode;
    char valid_at[32];
    char question[256];
    char routed_capsule[640];
    char answer_before[384];
    int32_t generated_tokens_before;
    char finish_reason_before[16];
    double prefill_ms_before;
    double decode_ms_before;
    int32_t literal_substring_hit_before;
    int32_t semantic_target_fact_correct_before;
    char answer_after[384];
    int32_t generated_tokens_after;
    char finish_reason_after[16];
    double prefill_ms_after;
    double decode_ms_after;
    int32_t literal_substring_hit_after;
    int32_t semantic_target_fact_correct_after;
} EdgeStageBProbeEvalItem;

/**
 * Query hardware memory budget and select RESIDENT_RAM vs STREAMING_MMAP_EVICT (DSR).
 */
EDGE_INFER_API int32_t edge_infer_plan_memory_budget(
    uint64_t model_file_bytes,
    EdgeMemoryBudgetPlan* plan_out
);

/**
 * Detect supported model family (strictly Qwen3.5, Qwen3.8, or Gemma-4).
 */
EDGE_INFER_API EdgeModelFamily edge_infer_detect_model_family(
    const char* model_id_or_path
);

/**
 * Native C++ BPE Tokenizer: encode UTF-8 text into token IDs using HuggingFace `tokenizer.json`
 * (`added_tokens`, `model.vocab`, and `model.merges` Byte-Level BPE).
 */
EDGE_INFER_API int32_t edge_bpe_encode(
    const char* tokenizer_json_path_utf8,
    const char* text_utf8,
    int32_t vocab_size,
    int32_t* token_ids_out,
    int32_t max_tokens
);

/**
 * Native C++ BPE Tokenizer: decode token IDs into UTF-8 text using HuggingFace `tokenizer.json`.
 */
EDGE_INFER_API int32_t edge_bpe_decode(
    const char* tokenizer_json_path_utf8,
    const int32_t* token_ids,
    int32_t num_tokens,
    char* text_utf8_out,
    int32_t max_bytes
);

/**
 * Tokenizer Strict-Prefix Subword Closure query (domain-agnostic, zero regex):
 * Returns vocabulary token IDs `t_alt != target_token_id` whose decoded byte string is a
 * strict UTF-8-aligned prefix (>= 2 non-leading-whitespace bytes) of `target_token_id` and
 * is NOT a prefix of any allowed candidate token sequence in `allowed_token_ids_flat`.
 */
EDGE_INFER_API int32_t edge_bpe_find_strict_prefix_tokens(
    const char* tokenizer_json_path_utf8,
    int32_t target_token_id,
    const int32_t* allowed_token_ids_flat,
    const int32_t* allowed_seq_offsets,
    int32_t allowed_seq_count,
    int32_t* prefix_token_ids_out,
    int32_t max_out
);

/**
 * Execute real zero-copy mmap .safetensors model inspection + full-width (`hidden_size`)
 * Group-64 4-bit affine QMV + Gated DeltaNet single-token recurrence + cooperative
 * online-softmax SDPA + full-width MLP + fused output-head argmax across all layers of a
 * Qwen3.5 / Qwen3.8 / Gemma-4 .safetensors file.
 */
EDGE_INFER_API int32_t edge_infer_run_safetensors_model(
    const char* safetensors_path_utf8,
    const char* model_name_utf8,
    int32_t n_prefill_tokens,
    int32_t n_decode_tokens,
    EdgeSafetensorsModelStats* stats_out
);

/**
 * Evaluate the 5 standard Chronos V9 continual learning probes (P1..P5) before and after
 * injecting a decrypted Sovereign 2FA memory capsule via real BPE tokenization, real
 * `embed_tokens` lookup, attention/GDN KV cache prefill, and token-by-token decoding.
 */
EDGE_INFER_API int32_t edge_infer_evaluate_chronos_v9_probes(
    const EdgeSafetensorsModelStats* model_stats,
    const char* active_capsule_utf8,
    EdgeProbeEvalItem probes_out[5],
    int32_t* pass_before_count_out,
    int32_t* pass_after_count_out
);

/**
 * Evaluate all 8 ULTRA-P8-2B Stage B continual learning probes (P1..P5, P6, P7a, P7b)
 * before and after injecting the routed capsules from (H_8, C_8) in a single model session.
 * Reports both literal substring hit and negation/boundary-verified semantic target fact accuracy.
 */
EDGE_INFER_API int32_t edge_infer_evaluate_stage_b_probes(
    const EdgeSafetensorsModelStats* model_stats,
    const char* const routed_capsules_8[8],
    EdgeStageBProbeEvalItem probes_out[8],
    int32_t* literal_before_count_out,
    int32_t* semantic_before_count_out,
    int32_t* literal_after_count_out,
    int32_t* semantic_after_count_out
);

/**
 * General Continual-Learning Query Answering (`answer(query)`):
 * Given a model `.safetensors` path, a routed or formatted memory capsule (`routed_capsule_utf8`),
 * and an arbitrary user query (`question_utf8`), runs real BPE tokenization, full-width layer
 * prefill, and token-by-token decoding, writing the generated UTF-8 answer, generated token
 * count, and finish reason (`"eos"` or `"length"`).
 */
EDGE_INFER_API int32_t edge_infer_answer_with_capsule(
    const char* safetensors_path_utf8,
    const char* routed_capsule_utf8,
    const char* question_utf8,
    int32_t max_new_tokens,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16]
);

/**
 * Shared Read-Only Model Weight Asset (`EdgeModelAsset`, ULTRA-P9-1 Batch A).
 * Separates immutable mmap'd Safetensors weights, shard descriptors, and architecture
 * metadata from per-session mutable execution state (`Qwen35Session` / `EdgeInferSession`).
 * Multiple concurrent or sequential sessions can share a single `EdgeModelAsset` without
 * duplicating weight mappings or contaminating session-local KV/GDN/conv state.
 */
typedef struct EdgeModelAsset EdgeModelAsset;

typedef struct EdgeModelAssetInfo {
    char safetensors_path[512];
    char tokenizer_json_path[512];
    EdgeModelFamily family;
    uint64_t file_bytes;
    EdgeMemoryPolicy memory_policy;
    int32_t num_tensors;
    int32_t num_layers;
    int32_t num_gdn_layers;
    int32_t num_full_attn_layers;
    int32_t hidden_size;
    int32_t intermediate_size;
    int32_t vocab_size;
    int32_t active_session_count;
    int32_t inflight_forward_count;
    int32_t use_count;
} EdgeModelAssetInfo;

EDGE_INFER_API EdgeModelAsset* edge_model_asset_acquire(const char* safetensors_path_utf8);
EDGE_INFER_API void edge_model_asset_retain(EdgeModelAsset* asset);
EDGE_INFER_API void edge_model_asset_release(EdgeModelAsset* asset);
EDGE_INFER_API int32_t edge_model_asset_get_info(
    const EdgeModelAsset* asset,
    EdgeModelAssetInfo* info_out
);

EDGE_INFER_API int32_t edge_model_asset_get_fingerprint_sha256(
    const EdgeModelAsset* asset,
    char fingerprint_hex_out_65[65],
    int32_t* config_requires_colock_out
);

/**
 * Persistent Native Inference Session & Bounded E_m Rehydration Memo (ULTRA-P8-2B Stage C & D2,
 * extended in ULTRA-P9-1 Batch A with shared asset binding, streaming UTF-8 callback,
 * cancellation, and trajectory/logits inspection).
 */
typedef struct EdgeInferSession EdgeInferSession;

typedef struct EdgeInferSessionStats {
    size_t kv_gdn_active_bytes;
    size_t activation_buffer_bytes;
    int32_t memo_live_entries;
    int32_t memo_max_capacity;
    int32_t memo_evicted_count;
    int32_t memo_hit_count;
    int32_t memo_miss_count;
    size_t memo_total_bytes;
    uint64_t gpu_dispatch_count;
    int32_t gpu_backend_active;
    char gpu_backend_name[32];
    char gpu_device_name[128];
} EdgeInferSessionStats;

/**
 * Token stream callback invoked during autoregressive decode once complete UTF-8 character
 * sequences are assembled (incomplete trailing UTF-8 bytes are buffered across token boundaries).
 * Return 0 to continue generation, or non-zero to request cooperative cancellation.
 */
typedef int32_t (*EdgeInferTokenStreamCallback)(
    int32_t step_index,
    int32_t token_id,
    const char* utf8_piece,
    void* user_data
);

EDGE_INFER_API EdgeInferSession* edge_infer_session_create(
    const char* safetensors_path_utf8,
    int32_t max_seq_tokens,
    int32_t max_rehydrate_memo_entries
);

EDGE_INFER_API EdgeInferSession* edge_infer_session_create_from_asset(
    EdgeModelAsset* asset,
    int32_t max_seq_tokens,
    int32_t max_rehydrate_memo_entries
);

EDGE_INFER_API void edge_infer_session_destroy(EdgeInferSession* session);

EDGE_INFER_API void edge_infer_session_request_cancel(EdgeInferSession* session);
EDGE_INFER_API void edge_infer_session_reset_cancel(EdgeInferSession* session);
EDGE_INFER_API int32_t edge_infer_session_reset_state(
    EdgeInferSession* session,
    int32_t clear_rehydrate_memo
);

EDGE_INFER_API int32_t edge_infer_session_rehydrate_capsule_memo(
    EdgeInferSession* session,
    const char* memo_key_utf8,
    const char* routed_capsule_utf8,
    int32_t* memo_hit_out
);

EDGE_INFER_API int32_t edge_infer_session_answer_with_capsule(
    EdgeInferSession* session,
    const char* routed_capsule_utf8,
    const char* question_utf8,
    int32_t max_new_tokens,
    int32_t allow_memo_reuse,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* prefill_ms_out,
    double* decode_ms_out,
    int32_t* memo_hit_out
);

typedef enum EdgeInferCapsuleExecFlags {
    EDGE_INFER_CAPSULE_EXEC_DEFAULT              = 0u,
    EDGE_INFER_CAPSULE_EXEC_ACTION_TOOL_PROTOCOL = (1u << 0),
    EDGE_INFER_CAPSULE_EXEC_ALLOW_THINKING = (1u << 1)
} EdgeInferCapsuleExecFlags;

EDGE_INFER_API int32_t edge_infer_session_answer_with_capsule_stream(
    EdgeInferSession* session,
    const char* routed_capsule_utf8,
    const char* question_utf8,
    int32_t max_new_tokens,
    int32_t allow_memo_reuse,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* prefill_ms_out,
    double* decode_ms_out,
    int32_t* memo_hit_out
);

EDGE_INFER_API int32_t edge_infer_session_answer_with_capsule_stream_ex(
    EdgeInferSession* session,
    const char* routed_capsule_utf8,
    const char* question_utf8,
    int32_t max_new_tokens,
    int32_t allow_memo_reuse,
    uint32_t exec_flags,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* prefill_ms_out,
    double* decode_ms_out,
    int32_t* memo_hit_out
);

EDGE_INFER_API int32_t edge_infer_session_answer_with_capsule_ex(
    EdgeInferSession* session,
    const char* routed_capsule_utf8,
    const char* question_utf8,
    int32_t max_new_tokens,
    int32_t allow_memo_reuse,
    uint32_t exec_flags,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* prefill_ms_out,
    double* decode_ms_out,
    int32_t* memo_hit_out
);

EDGE_INFER_API int32_t edge_infer_session_get_last_logits(
    const EdgeInferSession* session,
    int32_t step_kind,
    float* logits_out,
    int32_t max_floats
);

EDGE_INFER_API int32_t edge_infer_session_get_last_trajectory(
    const EdgeInferSession* session,
    int32_t* prompt_token_ids_out,
    int32_t max_prompt_tokens,
    int32_t* prompt_tokens_count_out,
    int32_t* generated_token_ids_out,
    int32_t max_generated_tokens,
    int32_t* generated_tokens_count_out
);

EDGE_INFER_API int32_t edge_infer_session_get_stats(
    const EdgeInferSession* session,
    EdgeInferSessionStats* stats_out
);

EDGE_INFER_API uint64_t edge_infer_session_get_last_forward_count(
    const EdgeInferSession* session
);

EDGE_INFER_API uint64_t edge_infer_session_get_total_forward_count(
    const EdgeInferSession* session
);

/**
 * Full-Prefix KV/GDN State Cache Save/Restore & Suffix Decode (ULTRA-P9-1 Batch B & B1 fix).
 *
 * Captures and restores the complete per-layer model state (GDN `conv_state` + `recurrent_state`
 * and FullAttention `key` + `value` caches) in the unified `.safetensors` schema
 * (`layer_%02d.state_0`, `layer_%02d.state_1`, `__metadata__.prefix_token_count`).
 * Never truncates or pads prefix tokens to a fixed 128-token window; if `prefix_token_count`
 * exceeds the session context budget, returns `-413` (`V9_ERR_PREFIX_BUDGET_EXCEEDED`).
 */
EDGE_INFER_API int32_t edge_infer_session_save_prefix_cache(
    EdgeInferSession* session,
    const char* rendered_prefix_utf8,
    const int32_t* prefix_token_ids_optional,
    int32_t prefix_token_count_optional,
    const char* artifact_path_utf8,
    int32_t* saved_prefix_token_count_out,
    char prefix_tokens_sha256_out[65],
    char artifact_sha256_out[65],
    uint64_t* artifact_bytes_out
);

/**
 * Timed & chunk-controllable variant of `edge_infer_session_save_prefix_cache` (Wave 1 `T-03` / `INFER-ACCEL-P2`):
 *   - Reports actual `[0..P)` forward prefill compute duration in `*capture_prefill_ms_out`.
 *   - `max_chunk_tokens_optional <= 0` uses the default 32-token tile; `8..64` enables finer
 *     cooperative cancellation checkpoints for foreground-yielding background `E_m` pre-rehydration.
 */
EDGE_INFER_API int32_t edge_infer_session_save_prefix_cache_timed(
    EdgeInferSession* session,
    const char* rendered_prefix_utf8,
    const int32_t* prefix_token_ids_optional,
    int32_t prefix_token_count_optional,
    const char* artifact_path_utf8,
    int32_t max_chunk_tokens_optional,
    int32_t* saved_prefix_token_count_out,
    char prefix_tokens_sha256_out[65],
    char artifact_sha256_out[65],
    uint64_t* artifact_bytes_out,
    double* capture_prefill_ms_out
);

EDGE_INFER_API int32_t edge_infer_session_save_prefix_cache_to_bytes_timed(
    EdgeInferSession* session, const char* rendered_prefix_utf8, const int32_t* prefix_token_ids_optional,
    int32_t prefix_token_count_optional, const char* artifact_path_optional_utf8, int32_t keep_artifact_on_disk,
    int32_t max_chunk_tokens_optional, uint8_t** exported_bytes_out_optional, size_t* exported_byte_len_out_optional,
    int32_t* saved_prefix_token_count_out, char prefix_tokens_sha256_out[65], char artifact_sha256_out[65],
    uint64_t* artifact_bytes_out, double* capture_prefill_ms_out);
EDGE_INFER_API void edge_infer_free_exported_bytes(uint8_t* ptr, size_t byte_len);

/**
 * Compact pre-transposed CPU prefix state snapshot for authorized in-memory `E_m` hot-slot reuse
 * (`INFER-ACCEL-P2`): stores native `[P, kv_heads, head_dim]` FA KV slices + `GDN / Conv1D` recurrent
 * states without `.safetensors` disk I/O, `max_seq` zero-filling, or layout transposes.
 * Securely zeroizes all host buffers upon `edge_cpu_prefix_hot_state_destroy`.
 */
typedef struct EdgeCpuPrefixHotState EdgeCpuPrefixHotState;

EDGE_INFER_API int32_t edge_infer_session_export_hot_prefix_state(
    const EdgeInferSession* session,
    const char* payload_sha256_or_empty,
    EdgeCpuPrefixHotState** out_state
);

EDGE_INFER_API int32_t edge_infer_session_restore_hot_prefix_state(
    EdgeInferSession* session,
    const EdgeCpuPrefixHotState* state,
    int32_t expected_prefix_token_count,
    int32_t* restored_prefix_token_count_out,
    char payload_sha256_out[65]
);

EDGE_INFER_API uint64_t edge_cpu_prefix_hot_state_get_bytes(
    const EdgeCpuPrefixHotState* state
);

EDGE_INFER_API void edge_cpu_prefix_hot_state_destroy(
    EdgeCpuPrefixHotState* state
);

EDGE_INFER_API void edge_cpu_prefix_hot_state_get_zeroize_telemetry(
    uint64_t* destroyed_count_out,
    uint64_t* zeroized_bytes_out
);

/**
 * Wave 1 `T-03` (`INFER-ACCEL-P2`): Strict LCP / Hot-Slot Policy Spec Parser &
 * Multi-Turn Hybrid (`GDN + Conv1D + FA KV`) Arbitrary LCP Checkpoint Fork Contract.
 */
typedef struct EdgeLcpPolicyConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t em_hot_slots;          /* 1..512 (default 8) */
    int32_t max_lcp_checkpoints;   /* 0..64  (default 8) */
    int32_t lcp_stride_tokens;     /* 0 (explicit/turn boundary) or 8..512 */
    int32_t prewarm_chunk_tokens;  /* 8..64  (default 16) */
} EdgeLcpPolicyConfig;

EDGE_INFER_API void edge_lcp_policy_config_init_default(
    EdgeLcpPolicyConfig* cfg_out
);

EDGE_INFER_API int32_t edge_infer_parse_lcp_policy_spec(
    const char* spec_utf8,
    EdgeLcpPolicyConfig* cfg_inout
);

EDGE_INFER_API int32_t edge_infer_session_configure_lcp_checkpoints(
    EdgeInferSession* session,
    int32_t max_checkpoints,
    int32_t stride_tokens
);

EDGE_INFER_API int32_t edge_infer_session_set_lcp_byte_budget(
    EdgeInferSession* session,
    uint64_t max_checkpoint_bytes
);

EDGE_INFER_API int32_t edge_infer_session_clear_lcp_checkpoints(
    EdgeInferSession* session
);

EDGE_INFER_API int32_t edge_infer_session_get_lcp_checkpoint_stats(
    const EdgeInferSession* session,
    int32_t* active_checkpoints_out,
    int32_t* max_checkpoints_out,
    int32_t* stride_tokens_out,
    uint64_t* resident_bytes_out,
    uint64_t* zeroized_bytes_out
);

EDGE_INFER_API int32_t edge_infer_session_capture_lcp_checkpoint_prefix(
    EdgeInferSession* session,
    const char* prefix_utf8,
    const int32_t* prefix_token_ids_optional,
    int32_t prefix_token_count_optional,
    int32_t* checkpoint_tokens_out,
    int32_t* reused_lcp_tokens_out,
    double* prefill_ms_out
);

/**
 * Diagnostic counterfactual helper for Lock-2 verification ONLY:
 * Restores ONLY FullAttention KV slices `[0..P)` from the matching LCP checkpoint while leaving
 * hybrid `GDN + Conv1D` recurrent states un-rolled-back, proving why naive FA-KV-only truncation
 * corrupts downstream logits on hybrid recurrent+attention architectures.
 */
EDGE_INFER_API int32_t edge_infer_session_restore_lcp_fa_kv_only_counterfactual(
    EdgeInferSession* session,
    const int32_t* prefix_token_ids,
    int32_t prefix_token_count
);

typedef struct EdgeMultiturnForkMetrics {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t total_prompt_tokens;
    int32_t reused_lcp_tokens;
    int32_t delta_prefill_tokens;
    int32_t generated_tokens;
    int32_t active_checkpoints;
    int32_t captured_post_turn_checkpoint;
    double rollback_restore_ms;
    double delta_prefill_ms;
    double decode_ms;
} EdgeMultiturnForkMetrics;

EDGE_INFER_API int32_t edge_infer_session_generate_multiturn_lcp_fork(
    EdgeInferSession* session,
    const char* prompt_utf8,
    const int32_t* prompt_token_ids_optional,
    int32_t prompt_token_count_optional,
    int32_t max_new_tokens,
    int32_t record_prompt_checkpoint,
    int32_t record_post_decode_checkpoint,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* output_utf8_out,
    size_t output_cap,
    char finish_reason_out[16],
    EdgeMultiturnForkMetrics* metrics_out
);

EDGE_INFER_API int32_t edge_infer_session_restore_prefix_cache(
    EdgeInferSession* session,
    const char* artifact_path_utf8,
    int32_t expected_prefix_token_count,
    int32_t* restored_prefix_token_count_out,
    char payload_sha256_out[65]
);

EDGE_INFER_API int32_t edge_infer_session_restore_prefix_cache_from_bytes(
    EdgeInferSession* session,
    const uint8_t* safetensors_bytes,
    size_t byte_len,
    int32_t expected_prefix_token_count,
    int32_t* restored_prefix_token_count_out,
    char payload_sha256_out[65]
);

EDGE_INFER_API int32_t edge_infer_session_configure_fa_colock(
    EdgeInferSession* session,
    int32_t num_locked_fa_layers,
    const int32_t* fa_layer_indices,
    const int32_t* pi_out_inv_flat,
    int32_t hidden_size,
    const uint32_t fa_permuted_sig_optional[4],
    int32_t unlock_enabled,
    int32_t require_colock
);

EDGE_INFER_API int32_t edge_infer_session_configure_pii_abliteration(
    EdgeInferSession* session,
    int32_t num_layers,
    const int32_t* layer_indices,
    const float* r_dirs_flat,
    int32_t hidden_size,
    float gamma_scale,
    int32_t enabled
);

EDGE_INFER_API int32_t edge_infer_session_query_colock_state(
    const EdgeInferSession* session,
    int32_t* model_is_colocked_out,
    int32_t* has_fa_unlock_kernel_out,
    uint64_t* fa_unlock_triggers_out,
    uint64_t* pii_abliteration_triggers_out
);

EDGE_INFER_API int32_t edge_infer_session_load_colock_safetensors(
    EdgeInferSession* session,
    const char* colock_safetensors_path_utf8,
    int32_t unlock_enabled,
    int32_t require_colock
);

EDGE_INFER_API int32_t edge_infer_session_generate_direct(
    EdgeInferSession* session,
    const char* prompt_utf8,
    const int32_t* prompt_token_ids_optional,
    int32_t prompt_token_count_optional,
    int32_t max_new_tokens,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* output_utf8_out,
    size_t output_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* prefill_ms_out,
    double* decode_ms_out
);

struct V9ResourcePolicyPlan;

EDGE_INFER_API int32_t edge_infer_session_apply_resource_plan(
    EdgeInferSession* session,
    const struct V9ResourcePolicyPlan* plan
);

EDGE_INFER_API int32_t edge_infer_session_get_resource_plan(
    const EdgeInferSession* session,
    struct V9ResourcePolicyPlan* plan_out
);

EDGE_INFER_API int32_t edge_infer_session_query_residency_telemetry(
    const EdgeInferSession* session,
    EdgeMemoryPolicy* policy_out,
    int32_t* effective_max_seq_out,
    uint64_t* streaming_evict_calls_out,
    uint64_t* streaming_evict_bytes_out
);

EDGE_INFER_API int32_t edge_infer_session_get_restored_prefix_token_count(
    const EdgeInferSession* session
);

#if !defined(_WIN32)
__attribute__((visibility("hidden")))
#endif
int32_t edge_infer_session_consume_last_split_prefill_hit(
    EdgeInferSession* session
);

EDGE_INFER_API EdgeModelFamily edge_infer_session_get_model_family(
    const EdgeInferSession* session
);

EDGE_INFER_API int32_t edge_infer_session_query_execution_mode(
    const EdgeInferSession* session,
    char* mode_utf8_out,
    size_t mode_cap,
    char* backend_utf8_out,
    size_t backend_cap,
    char* fallback_reason_utf8_out,
    size_t fallback_cap
);

EDGE_INFER_API int32_t edge_infer_session_generate_from_restored_prefix(
    EdgeInferSession* session,
    const char* suffix_utf8,
    const int32_t* suffix_token_ids_optional,
    int32_t suffix_token_count_optional,
    int32_t max_new_tokens,
    EdgeInferTokenStreamCallback stream_cb,
    void* stream_user_data,
    char* answer_utf8_out,
    size_t answer_cap,
    int32_t* generated_tokens_out,
    char finish_reason_out[16],
    double* suffix_prefill_ms_out,
    double* decode_ms_out
);

/**
 * Sampling configuration for autoregressive token selection (`INFER-ACCEL-P3`, `T-05`).
 * Default (`temperature == 0.0f` and `repeat_penalty == 1.0f`) executes greedy argmax;
 * when `temperature > 0.0f` or `repeat_penalty != 1.0f`, applies `repeat_penalty -> temperature
 * -> top_k -> top_p` with deterministic `splitmix64` RNG (`has_seed = 1`), rejects invalid
 * option fields with `V9_ERR_INVALID_ARGUMENT (-1)`, and rejects non-finite logits during
 * forward/decode with `-22` (`-EINVAL`).
 */
typedef struct EdgeInferSamplingOptions {
    float temperature;
    float top_p;
    int32_t top_k;
    float repeat_penalty;
    int32_t has_seed;
    int32_t reserved0;
    uint64_t seed;
    uint64_t reserved1;
} EdgeInferSamplingOptions;

EDGE_INFER_API void edge_infer_session_sampling_init_default(
    EdgeInferSamplingOptions* opts_out
);

EDGE_INFER_API int32_t edge_infer_session_configure_sampling(
    EdgeInferSession* session,
    const EdgeInferSamplingOptions* opts
);

EDGE_INFER_API int32_t edge_infer_session_get_sampling(
    const EdgeInferSession* session,
    EdgeInferSamplingOptions* opts_out
);

#define EDGE_INFER_LOGIT_ENERGY_FLAG_SUFFIX_MATCH 1

typedef struct EdgeInferLogitEnergyRule {
    const int32_t* prefix_token_ids; /* Match against tokens emitted so far in THIS turn (NULL allowed iff prefix_len <= 0) */
    int32_t prefix_len;              /* 0..64: 0 matches step 0 (first generated token of turn); -1 matches ANY decode step */
    int32_t target_token_id;         /* >= 0 vocab token ID to bias */
    float delta_logit;               /* Finite additive logit energy delta in [-100.0f, +100.0f] */
    int32_t reserved0;               /* 0 = anchored turn-start match; EDGE_INFER_LOGIT_ENERGY_FLAG_SUFFIX_MATCH (1, requires prefix_len >= 1) = rolling suffix match */
} EdgeInferLogitEnergyRule;

EDGE_INFER_API int32_t edge_infer_session_set_logit_energy_rules(
    EdgeInferSession* session,
    const EdgeInferLogitEnergyRule* rules,
    int32_t rule_count
);

EDGE_INFER_API int32_t edge_infer_session_clear_logit_energy_rules(
    EdgeInferSession* session
);

/**
 * Wave 2 `T-06a` (`INFER-ACCEL-P5`): Zero-Weight-Memory Capsule-Guided Target Verification.
 *
 * Strictly gated on:
 *   1. Non-empty routed memory capsule (`routed_slot_count > 0`; `ZERO_GATE` empty turns bypass
 *      with `speculative_batches == 0`), AND
 *   2. Production penalty-free greedy decoding (`temperature == 0.0f && repeat_penalty == 1.0f`;
 *      stochastic sampling or `repeat_penalty != 1.0f` bypasses untouched), AND
 *   3. `remaining_budget >= 2` on CPU execution path.
 */
typedef struct EdgeCapsuleSpeculativeConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t enabled;            /* 0 = disabled (default), 1 = enabled */
    int32_t max_draft_tokens;   /* 1..8 (default 4) */
    int32_t min_suffix_tokens;  /* 1..8 (default 2) */
    int32_t reserved0;
} EdgeCapsuleSpeculativeConfig;

typedef struct EdgeCapsuleSpeculativeStats {
    uint64_t speculative_batches;
    uint64_t decode_weight_passes;
    uint64_t proposed_draft_tokens;
    uint64_t accepted_draft_tokens;
    uint64_t rollback_events;
    uint64_t single_step_fallbacks;
    uint64_t bypassed_turns;
    double acceptance_rate;
} EdgeCapsuleSpeculativeStats;

EDGE_INFER_API void edge_capsule_speculative_config_init_default(
    EdgeCapsuleSpeculativeConfig* cfg_out
);

/**
 * Strictly parse "<ON|OFF>:<max_draft_tokens>:<min_suffix_tokens>" (e.g. "ON:4:2", "OFF:4:2").
 * Rejects alphanumeric distractors ("B125"), negative/signed/float numbers ("-21.5"),
 * and leading-zero or trailing-dot numbers ("021.5", "21.") with V9_ERR_INVALID_ARGUMENT (-1).
 */
EDGE_INFER_API int32_t edge_infer_parse_capsule_speculative_spec(
    const char* spec_utf8,
    EdgeCapsuleSpeculativeConfig* cfg_out
);

EDGE_INFER_API int32_t edge_infer_session_configure_capsule_speculative(
    EdgeInferSession* session,
    const EdgeCapsuleSpeculativeConfig* cfg
);

EDGE_INFER_API int32_t edge_infer_session_get_capsule_speculative_config(
    const EdgeInferSession* session,
    EdgeCapsuleSpeculativeConfig* cfg_out
);

EDGE_INFER_API int32_t edge_infer_session_get_capsule_speculative_stats(
    const EdgeInferSession* session,
    EdgeCapsuleSpeculativeStats* stats_out
);

EDGE_INFER_API int32_t edge_infer_session_reset_capsule_speculative_stats(
    EdgeInferSession* session
);

/**
 * Diagnostic counterfactual helper for Lock-2 verification ONLY:
 * Injects a ground-truth greedy token sequence `oracle_target_ids[0..oracle_len-1]` so that
 * on step `t`, the proposer deterministically proposes `[(oracle_target_ids[t+j] + 1) % V]`
 * (skipping EOS and guaranteed `!= oracle_target_ids[t+j]` at every position), proving
 * `accepted_draft_tokens == 0` and exact `S[0]` rollback equivalence. Pass `oracle_target_ids = NULL`
 * or `oracle_len = 0` to clear.
 */
EDGE_INFER_API int32_t edge_infer_session_set_speculative_shifted_counterfactual_for_test(
    EdgeInferSession* session,
    const int32_t* oracle_target_ids,
    int32_t oracle_len
);

/**
 * Export the live in-memory hybrid prefix state (`GDN + Conv1D + FA KV[0..committed_len)`)
 * directly from the session's current buffers (e.g. immediately after `answer_with_capsule_stream`
 * finishes on EOS or length budget) for cross-instance `E_m` state equivalence & continuation tests.
 */
EDGE_INFER_API int32_t edge_infer_session_export_live_prefix_state(
    const EdgeInferSession* session,
    int32_t committed_prefix_token_count,
    const int32_t* committed_prefix_token_ids,
    const char* payload_sha256_or_empty,
    EdgeCpuPrefixHotState** out_state
);

/**
 * Enable or disable non-Apple GPU Compute SPIR-V acceleration at runtime (1 = enabled, 0 = force CPU).
 */
EDGE_INFER_API void edge_infer_set_gpu_acceleration_enabled(int32_t enabled);
EDGE_INFER_API int32_t edge_infer_get_gpu_acceleration_enabled(void);

/**
 * Query active GPU Compute SPIR-V backend status and device properties.
 */
EDGE_INFER_API int32_t edge_infer_query_gpu_backend(EdgeGpuBackendInfo* info_out);

/**
 * Validate a SPIR-V binary module header, bounds, and instruction stream (Lock 2 parser/adapter gate).
 */
EDGE_INFER_API int32_t edge_spirv_validate_module(
    const uint32_t* spirv_words,
    size_t word_count,
    const char* profile_tag_utf8
);

/**
 * Execute 4-bit Group-64 affine QMV with parameter validation and GPU Compute SPIR-V dispatch.
 */
EDGE_INFER_API int32_t edge_gpu_qmv_group64_4bit_checked(
    const uint32_t* packed_weights,
    const uint16_t* scales_u16,
    const uint16_t* biases_u16,
    int32_t scales_are_bf16,
    const float* x,
    int32_t out_rows,
    int32_t in_cols,
    int32_t group_size,
    float* y_out
);

/* ============================================================================
 * P3-2: Closed-Form Isomorphic Fast-Weight Synaptic Injection (H -> S_GDN)
 * Model-Bound Synaptic Adapter E_m ('V9GA', magic 0x56394741, version = 1)
 * ============================================================================ */
typedef struct EdgeGdnSynapticAdapter EdgeGdnSynapticAdapter;

typedef struct EdgeGdnSynapticAdapterInfo {
    uint32_t struct_size;
    uint32_t format_version;
    int32_t d_model_v9;
    int32_t num_layers;
    int32_t num_v_heads;
    int32_t head_v_dim;
    int32_t head_k_dim;
    uint64_t gdn_layer_mask;
    int32_t fitted_head_count;
    int32_t reserved0;
    char model_arch_tag[64];
} EdgeGdnSynapticAdapterInfo;

EDGE_INFER_API int32_t edge_infer_gdn_adapter_create(
    const char* model_arch_tag_utf8,
    int32_t d_model_v9,
    int32_t num_layers,
    int32_t num_v_heads,
    int32_t head_v_dim,
    int32_t head_k_dim,
    EdgeGdnSynapticAdapter** out
);

EDGE_INFER_API void edge_infer_gdn_adapter_destroy(
    EdgeGdnSynapticAdapter* adapter
);

EDGE_INFER_API int32_t edge_infer_gdn_adapter_get_info(
    const EdgeGdnSynapticAdapter* adapter,
    EdgeGdnSynapticAdapterInfo* info_out
);

EDGE_INFER_API int32_t edge_infer_gdn_adapter_check_arch_tag(
    const EdgeGdnSynapticAdapter* adapter,
    const char* expected_arch_tag_utf8
);

EDGE_INFER_API int32_t edge_infer_gdn_adapter_fit_head_ridge(
    EdgeGdnSynapticAdapter* adapter,
    int32_t layer_idx,
    int32_t v_head_idx,
    const float part_weights_4[4],
    float gamma,
    int32_t sample_count,
    const float* v9_keys_nxd,
    const float* v9_vals_nxd,
    const float* gdn_queries_nxdk,
    const float* gdn_targets_nxdv,
    float ridge_lambda
);

EDGE_INFER_API int32_t edge_infer_gdn_adapter_save(
    const EdgeGdnSynapticAdapter* adapter,
    const char* path_utf8
);

EDGE_INFER_API int32_t edge_infer_gdn_adapter_load(
    const char* path_utf8,
    EdgeGdnSynapticAdapter** out
);

EDGE_INFER_API int32_t edge_infer_project_gdn_synaptic_delta(
    const EdgeGdnSynapticAdapter* adapter,
    int32_t layer_idx,
    const float* blended_4xdxd,
    int32_t d_model_v9,
    float global_scale,
    float* delta_s_layer_out,
    int32_t out_cap_floats
);

EDGE_INFER_API int32_t edge_infer_session_inject_gdn_synaptic_state(
    EdgeInferSession* session,
    const EdgeGdnSynapticAdapter* adapter,
    const float* blended_4xdxd,
    int32_t d_model_v9,
    const char* h_state_digest_utf8,
    float global_scale,
    double* elapsed_ms_out_optional
);

EDGE_INFER_API int32_t edge_infer_session_clear_gdn_synaptic_state(
    EdgeInferSession* session
);

EDGE_INFER_API int32_t edge_infer_session_query_gdn_synaptic_state(
    const EdgeInferSession* session,
    int32_t* is_active_out,
    float* global_scale_out_optional,
    char* h_state_digest_out_optional,
    size_t digest_cap,
    char* memo_tag_out_optional,
    size_t memo_tag_cap
);

EDGE_INFER_API int32_t edge_infer_gdn_recurrence_step_f32(
    float* s_layer_inout,
    const float* q_raw,
    const float* k_raw,
    const float* v_raw,
    const float* g_gates,
    const float* beta_gates,
    int32_t num_v_heads,
    int32_t head_v_dim,
    int32_t num_k_heads,
    int32_t head_k_dim,
    float* gdn_y_out
);

/* ============================================================================
 * P5-1: Full-Attention a-film Gate Modulation + Virtual Synaptic KV Landmarks
 * Model-Bound FA Synaptic Adapter E_m ('V9FA', magic 0x56394641, version = 1)
 * ============================================================================ */
typedef struct EdgeFaSynapticAdapter EdgeFaSynapticAdapter;

typedef struct EdgeFaSynapticAdapterInfo {
    uint32_t struct_size;
    uint32_t format_version;
    int32_t d_model_v9;
    int32_t num_layers;
    int32_t num_attn_heads;
    int32_t num_kv_heads;
    int32_t attn_head_dim;
    int32_t max_landmarks;
    uint64_t fa_layer_mask;
    int32_t fitted_layer_count;
    int32_t reserved0;
    char model_arch_tag[64];
} EdgeFaSynapticAdapterInfo;

EDGE_INFER_API int32_t edge_infer_fa_adapter_create(
    const char* model_arch_tag_utf8,
    int32_t d_model_v9,
    int32_t num_layers,
    int32_t num_attn_heads,
    int32_t num_kv_heads,
    int32_t attn_head_dim,
    int32_t max_landmarks,
    EdgeFaSynapticAdapter** out
);

EDGE_INFER_API void edge_infer_fa_adapter_destroy(
    EdgeFaSynapticAdapter* adapter
);

EDGE_INFER_API int32_t edge_infer_fa_adapter_get_info(
    const EdgeFaSynapticAdapter* adapter,
    EdgeFaSynapticAdapterInfo* info_out
);

EDGE_INFER_API int32_t edge_infer_fa_adapter_check_arch_tag(
    const EdgeFaSynapticAdapter* adapter,
    const char* expected_arch_tag_utf8
);

EDGE_INFER_API int32_t edge_infer_fa_adapter_fit_layer_ridge(
    EdgeFaSynapticAdapter* adapter,
    int32_t layer_idx,
    const float part_weights_4[4],
    float kv_gain,
    float afilm_gain,
    int32_t sample_count,
    const float* v9_keys_nxd,
    const float* v9_vals_nxd,
    const float* fa_queries_nxhqd,
    const float* fa_targets_nxhkvd,
    const float* afilm_gamma_targets_nxhqd_optional,
    const float* afilm_beta_targets_nxhqd_optional,
    float ridge_lambda
);

EDGE_INFER_API int32_t edge_infer_fa_adapter_save(
    const EdgeFaSynapticAdapter* adapter,
    const char* path_utf8
);

EDGE_INFER_API int32_t edge_infer_fa_adapter_load(
    const char* path_utf8,
    EdgeFaSynapticAdapter** out
);

EDGE_INFER_API int32_t edge_infer_project_fa_synaptic_state(
    const EdgeFaSynapticAdapter* adapter,
    int32_t layer_idx,
    int32_t slot_count,
    const float* v9_keys_mxd,
    const float* v9_vals_mxd,
    const float* assoc_summary_d_optional,
    int32_t d_model_v9,
    float global_scale,
    int32_t* landmark_count_out,
    float* k_syn_mxhkvd_out,
    int32_t k_syn_cap_floats,
    float* v_syn_mxhkvd_out,
    int32_t v_syn_cap_floats,
    float* gamma_hqd_out_optional,
    float* beta_hqd_out_optional
);

EDGE_INFER_API int32_t edge_infer_fa_sdpa_with_landmarks_f32(
    const float* q_hqd,
    const float* seq_k_txhkvd_optional,
    const float* seq_v_txhkvd_optional,
    int32_t seq_len,
    const float* syn_k_mxhkvd_optional,
    const float* syn_v_mxhkvd_optional,
    int32_t landmark_count,
    const float* gate_z_hqd_optional,
    const float* afilm_gamma_hqd_optional,
    const float* afilm_beta_hqd_optional,
    int32_t num_attn_heads,
    int32_t num_kv_heads,
    int32_t attn_head_dim,
    float* attn_out_hqd
);

EDGE_INFER_API int32_t edge_infer_session_inject_fa_synaptic_state(
    EdgeInferSession* session,
    const EdgeFaSynapticAdapter* adapter,
    int32_t slot_count,
    const float* v9_keys_mxd,
    const float* v9_vals_mxd,
    const float* assoc_summary_d_optional,
    int32_t d_model_v9,
    const char* h_state_digest_utf8,
    float global_scale,
    double* elapsed_ms_out_optional
);

EDGE_INFER_API int32_t edge_infer_session_clear_fa_synaptic_state(
    EdgeInferSession* session
);

EDGE_INFER_API int32_t edge_infer_session_query_fa_synaptic_state(
    const EdgeInferSession* session,
    int32_t* is_active_out,
    int32_t* landmark_count_out_optional,
    float* global_scale_out_optional,
    char* h_state_digest_out_optional,
    size_t digest_cap,
    char* memo_tag_out_optional,
    size_t memo_tag_cap
);

/* ============================================================================
 * P5-3: Native C++ Proprioceptive First-Token Logit Self-Consistency Reflex
 * ============================================================================ */
#define EDGE_INFER_PROPRIO_FLAG_ABORT_ON_MISMATCH 1
#define EDGE_INFER_PROPRIO_FLAG_SUFFIX_MATCH 2

typedef struct EdgeInferProprioceptiveGateConfig {
    const int32_t* decision_prefix_token_ids; /* NULL allowed iff decision_prefix_len == 0 */
    int32_t decision_prefix_len;              /* 0..64 (>=1 required if EDGE_INFER_PROPRIO_FLAG_SUFFIX_MATCH) */
    const int32_t* valid_first_token_ids;     /* >= 1 valid schema first token IDs */
    int32_t valid_first_token_count;          /* 1..1024 */
    float min_valid_prior_mass;               /* finite in (0.0f, 1.0f] */
    int32_t abort_on_mismatch;                /* bit 0: abort ("proprio_reflex"), bit 1: rolling suffix match */
} EdgeInferProprioceptiveGateConfig;

typedef struct EdgeInferProprioceptiveReceipt {
    uint32_t struct_size;
    int32_t evaluated;
    int32_t triggered;
    int32_t aborted_turn;
    int32_t unmasked_top1_token_id;
    int32_t step_index;
    float valid_prior_mass;
    float min_valid_prior_mass;
} EdgeInferProprioceptiveReceipt;

EDGE_INFER_API int32_t edge_infer_session_set_proprioceptive_gate(
    EdgeInferSession* session,
    const EdgeInferProprioceptiveGateConfig* cfg
);

EDGE_INFER_API int32_t edge_infer_session_clear_proprioceptive_gate(
    EdgeInferSession* session
);

EDGE_INFER_API int32_t edge_infer_session_get_proprioceptive_receipt(
    const EdgeInferSession* session,
    EdgeInferProprioceptiveReceipt* receipt_out
);

/* Wave 2B: CPU K-Span & Unified Operator Telemetry */
typedef struct EdgeInferOperatorTelemetry {
    uint32_t struct_size, reserved0;
    uint64_t k_span_capture_calls, k_span_vectors_emitted;
    uint64_t gdn_synaptic_injections, fa_synaptic_injections, synaptic_turns_executed;
    uint64_t logit_energy_step_applications, proprio_gate_evaluations, proprio_reflex_aborts;
    uint64_t action_schema_dfa_step_applications;
} EdgeInferOperatorTelemetry;

EDGE_INFER_API int32_t edge_infer_session_get_operator_telemetry(const EdgeInferSession* session, EdgeInferOperatorTelemetry* telemetry_out);
EDGE_INFER_API int32_t edge_infer_session_has_synaptic_state(const EdgeInferSession* session);
EDGE_INFER_API int32_t edge_infer_session_get_model_dims(
    const EdgeInferSession* session,
    int32_t* hidden_size_out_optional,
    int32_t* num_layers_out_optional,
    int32_t* vocab_size_out_optional);
EDGE_INFER_API int32_t edge_infer_session_encode_text(const EdgeInferSession* session, const char* text_utf8, int32_t* token_ids_out, int32_t max_tokens);
EDGE_INFER_API int32_t edge_infer_session_decode_tokens(const EdgeInferSession* session, const int32_t* token_ids, int32_t num_tokens, char* text_utf8_out, int32_t max_bytes);
EDGE_INFER_API int32_t edge_infer_session_capture_k_span_hidden_f32(
    EdgeInferSession* session, const int32_t* token_ids, int32_t num_tokens, const int32_t* span_end_indices_optional,
    int32_t max_spans, int32_t target_layer, int32_t normalize_and_center, float* span_hidden_out,
    int32_t span_hidden_cap_floats, int32_t* span_end_indices_out_optional, int32_t* hidden_dim_out_optional);

EDGE_INFER_API int32_t edge_infer_session_capture_dual_hidden_f32(
    EdgeInferSession* session,
    const char* text_utf8,
    int32_t target_layer,
    float* e0_out,
    float* hm_out,
    int32_t hidden_cap,
    int32_t* token_count_out_optional);

/* Wave 2B-v2.1 / Wave 2C: Final-Layer Tangent-Space LM-Manifold Gate (Shared FP16), Dual ZERO_GATE, & Split-Head HRR Chain */
typedef struct EdgeInferTangentLogitGateConfig {
    uint32_t struct_size;
    int32_t vocab_size, d_model, max_chain_steps;
    float gamma_scale, min_activation_norm, norm_saturation;
    int32_t normalize_direction;
    float min_z_snr, min_top1_proj;
    const float* ws_sum_dxd;
    const float* z_q0_d;
    const float* m_lm_unit_vxd;       /* Optional fp32 (converted once to fp16 if m_lm_fp16_vxd is NULL) */
    const uint16_t* m_lm_fp16_vxd;    /* Optional non-owning shared IEEE-754 fp16 manifold (zero copy) */
    const float* ws_hrr_b0_dxd;       /* Optional Step-1..3 HRR matrix (W_s_local_hrr, or W_2 when ws_hrr_b1_dxd != NULL) */
    const float* ws_hrr_b1_dxd;       /* Optional Step-1..3 HRR bucket-1 matrix (W_3 for partitioned H fallback) */
} EdgeInferTangentLogitGateConfig;

typedef struct EdgeInferTangentLogitGateReceipt {
    uint32_t struct_size;
    int32_t active;
    uint64_t total_applications, total_zero_skips;
    int32_t last_turn_applied_steps, last_turn_zero_skips;
    float last_step0_act_norm, last_step0_max_delta_logit;
    float last_step0_z_snr, last_step0_top1_proj;
} EdgeInferTangentLogitGateReceipt;

EDGE_INFER_API int32_t edge_infer_hrr_bind_f32(const float* a, const float* b, int32_t d, float* out);
EDGE_INFER_API uint16_t edge_infer_f32_to_fp16_bits(float v);
EDGE_INFER_API float edge_infer_fp16_bits_to_f32(uint16_t h);
EDGE_INFER_API int32_t edge_infer_tangent_gate_eval_step_v2_f64(
    int32_t vocab_size, int32_t d_model, int32_t max_chain_steps, float gamma_scale,
    float min_activation_norm, float norm_saturation, int32_t normalize_direction,
    float min_z_snr, float min_top1_proj,
    const float* ws_step0_dxd, const float* ws_hrr_b0_dxd_opt, const float* ws_hrr_b1_dxd_opt,
    const float* z_q0_d,
    const float* m_lm_unit_vxd_opt, const uint16_t* m_lm_fp16_vxd_opt,
    const int32_t* emitted_token_ids, int32_t emitted_count,
    double* scores_f64_inout_opt, int32_t* applied_out, float* act_norm_out,
    float* max_delta_out, float* z_snr_out_opt, float* top1_proj_out_opt);
EDGE_INFER_API int32_t edge_infer_tangent_gate_eval_step_f64(
    int32_t vocab_size, int32_t d_model, int32_t max_chain_steps, float gamma_scale,
    float min_activation_norm, float norm_saturation, int32_t normalize_direction,
    float min_z_snr, float min_top1_proj,
    const float* ws_sum_dxd, const float* z_q0_d,
    const float* m_lm_unit_vxd_opt, const uint16_t* m_lm_fp16_vxd_opt,
    const int32_t* emitted_token_ids, int32_t emitted_count,
    double* scores_f64_inout_opt, int32_t* applied_out, float* act_norm_out,
    float* max_delta_out, float* z_snr_out_opt, float* top1_proj_out_opt);
EDGE_INFER_API int32_t edge_infer_session_set_tangent_logit_gate(
    EdgeInferSession* session, const EdgeInferTangentLogitGateConfig* cfg);
EDGE_INFER_API int32_t edge_infer_session_clear_tangent_logit_gate(EdgeInferSession* session);
EDGE_INFER_API int32_t edge_infer_session_get_tangent_gate_receipt(
    const EdgeInferSession* session, EdgeInferTangentLogitGateReceipt* receipt_out);

/* ============================================================================
 * Generic Domain-Agnostic Declarative Action-Schema Prefix-Trie & Arity/Slot DFA
 * ============================================================================ */
#define EDGE_INFER_ACTION_DFA_MAX_CMD_TOKENS 16
#define EDGE_INFER_ACTION_DFA_MAX_COMMANDS 128
#define EDGE_INFER_ACTION_DFA_MAX_ARGS 8
#define EDGE_INFER_ACTION_DFA_MAX_SUFFIXES 4
#define EDGE_INFER_ACTION_DFA_MAX_SUFFIX_LEN 32
#define EDGE_INFER_ACTION_DFA_MAX_TERMINATORS 8

typedef struct EdgeInferActionSchemaCommand {
    int32_t token_ids[EDGE_INFER_ACTION_DFA_MAX_CMD_TOKENS]; /* 1..16 canonical command prefix token IDs */
    int32_t token_count;                                     /* 1..16 */
    int32_t min_args;                                        /* 0 <= min_args <= max_args <= 8 */
    int32_t max_args;                                        /* 0 <= min_args <= max_args <= 8 */
    uint32_t numeric_arg_mask;                               /* bit k = 1 => 0-based arg k is numeric; 0 => non-numeric */
    uint32_t quoted_arg_mask;                                /* bit k = 1 => 0-based arg k may be a quoted string with spaces */
} EdgeInferActionSchemaCommand;

typedef struct EdgeInferActionSchemaDfaConfig {
    uint32_t struct_size;
    int32_t suffix_count;                                                          /* 0..4 (0 = active at step 0; 1..4 = rolling suffix trigger) */
    int32_t suffix_lengths[EDGE_INFER_ACTION_DFA_MAX_SUFFIXES];                    /* each in 1..32 for i < suffix_count */
    int32_t suffix_token_ids[EDGE_INFER_ACTION_DFA_MAX_SUFFIXES][EDGE_INFER_ACTION_DFA_MAX_SUFFIX_LEN];
    int32_t terminator_token_ids[EDGE_INFER_ACTION_DFA_MAX_TERMINATORS];           /* optional explicit closing token IDs (0..8) */
    int32_t terminator_count;                                                      /* 0..8 */
    const EdgeInferActionSchemaCommand* commands;                                  /* non-NULL, command_count in 1..128 */
    int32_t command_count;                                                         /* 1..128 */
} EdgeInferActionSchemaDfaConfig;

EDGE_INFER_API int32_t edge_infer_session_set_action_schema_dfa(
    EdgeInferSession* session,
    const EdgeInferActionSchemaDfaConfig* cfg
);

EDGE_INFER_API int32_t edge_infer_session_clear_action_schema_dfa(
    EdgeInferSession* session
);

#ifdef __cplusplus
}
#endif

#endif /* EDGE_NATIVE_INFER_H */
