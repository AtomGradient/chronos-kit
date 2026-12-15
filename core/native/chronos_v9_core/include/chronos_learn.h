#ifndef CHRONOS_LEARN_H
#define CHRONOS_LEARN_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
#if defined(V9_WIN_DEF_EXPORTS_ONLY)
#define CHRONOS_LEARN_API
#else
#define CHRONOS_LEARN_API __declspec(dllexport)
#endif
#else
#define CHRONOS_LEARN_API __attribute__((visibility("default")))
#endif

#define CHRONOS_LEARN_ABI_VERSION                1U
#define CHRONOS_LEARN_ABI_V2_VERSION             2U
#define CHRONOS_LEARN_HOT_BUNDLE_SCHEMA_VERSION  3U
#define CHRONOS_LEARN_COLD_BUNDLE_SCHEMA_VERSION 3U
#define CHRONOS_LEARN_MAX_HOT_BUNDLE_BYTES       (16ULL * 1024ULL * 1024ULL)  /* 16,777,216 B */
#define CHRONOS_LEARN_LEGACY_V1_HOT_ENVELOPE_BYTES (813004ULL * 4ULL)         /* 3.10 MiB v1 read-only compat */
#define CHRONOS_LEARN_COLD_PAGE_BYTES            16384ULL                     /* 16 KiB dynamic cold page */
#define CHRONOS_LEARN_MAX_COLD_BUNDLE_BYTES      (256ULL * 1024ULL * 1024ULL) /* 256 MiB cold ceiling */

/* Backward-compatible sequence trailer bitmasks on n_tok / query_n_tok (> 0):
 *   T = n_tok & CHRONOS_LEARN_NTOK_COUNT_MASK (1 <= T <= 2048)
 *   CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG:  T float32 per-token conditional NLLs appended at hm_hidden + T * d_hidden
 *   CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG: T uint64_t token-span canonical hashes appended at e0_hidden + T * d_hidden
 */
#define CHRONOS_LEARN_NTOK_COUNT_MASK            0x0000FFFF
#define CHRONOS_LEARN_NTOK_NLL_TRAILER_FLAG      0x04000000
#define CHRONOS_LEARN_NTOK_HASH_TRAILER_FLAG     0x08000000

/**
 * Developer-facing configuration tier selector.
 * STRICT DECOUPLING INVARIANT: Tier presets exist ONLY in the SDK configuration layer
 * and are NEVER serialized into V9HX, V9CX, .v9rk, or generation_manifest.json headers.
 */
typedef enum ChronosLearnTierKind {
    CHRONOS_LEARN_TIER_STANDARD = 0,
    CHRONOS_LEARN_TIER_PRO      = 1,
    CHRONOS_LEARN_TIER_MAX      = 2
} ChronosLearnTierKind;

/**
 * Source authority classification for experience ingestion.
 */
typedef enum ChronosLearnSourceKind {
    CHRONOS_LEARN_SOURCE_OWNER_EXPLICIT     = 0,
    CHRONOS_LEARN_SOURCE_PASSIVE_OBSERVE    = 1,
    CHRONOS_LEARN_SOURCE_EXTERNAL_UNTRUSTED = 2,
    CHRONOS_LEARN_SOURCE_PENDING_TELEMETRY  = 3
} ChronosLearnSourceKind;

/**
 * Readout routing scope across Hot H and Cold C.
 */
typedef enum ChronosLearnRouteMode {
    CHRONOS_LEARN_ROUTE_HOT_ONLY     = 0,
    CHRONOS_LEARN_ROUTE_AUTO         = 1,
    CHRONOS_LEARN_ROUTE_COLD_ALLOWED = 2,
    CHRONOS_LEARN_ROUTE_EVENT_HISTORY = 3  /* v2: include closed versions and completed episodes */
} ChronosLearnRouteMode;

typedef struct ChronosLearnSession ChronosLearnSession;

typedef struct ChronosLearnTierProfile {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t tier_kind;
    int32_t d_model;
    int32_t d_raw;
    int32_t max_hot_slots;
    int32_t default_cold_max_records;
    int32_t binary_schema_coupled; /* Always 0 */
    uint64_t hot_bundle_max_bytes;
    uint64_t default_cold_max_bytes;
    char tier_name[16];
    char placeholder_profile[48];
} ChronosLearnTierProfile;

typedef struct ChronosLearnConfig {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t tier_kind;             /* Config-only preset selector (A-Pro-Slots: Standard=s32/4096/16MiB, Pro=s64/16384/64MiB, Max=s128/32768/128MiB); never written to binary schema */
    int32_t d_raw;                 /* 0 -> tier default (1024); supports {1024, 2048, 2560, 4096} */
    int32_t d_model;               /* 0 -> tier default (256); bounded so V9HX <= 16 MiB */
    int32_t max_hot_slots;         /* 0 -> tier default (32/64/128); [4, 256] within <= 16 MiB V9HX */
    int32_t max_cold_records;      /* 0 -> tier default (4096/16384/32768); [16, 262144] */
    int32_t enable_awake_micro_swr;
    int32_t micro_swr_cooldown_steps;
    int32_t micro_swr_max_cold_scan;
    uint64_t max_cold_bytes;       /* 0 -> tier default (16/64/128 MiB); [65536, 268435456] */
    const char* state_dir_optional_utf8;
    const char* v9rk_path_optional_utf8;
    const char* projection_key_utf8; /* NULL/"" -> HKDF-SHA256 64-hex derived from effective owner_key; non-empty -> explicit override */
    const char* sketch_key_utf8;     /* NULL/"" -> HKDF-SHA256 64-hex derived from effective owner_key; non-empty -> explicit override */
    const char* owner_key_utf8;      /* NULL/"" -> zero-config sovereign auto-vault (CSPRNG / CHRONOS_MASTER_KEY / OS keystore); non-empty -> verbatim owner_key */
} ChronosLearnConfig;

typedef struct ChronosLearnSessionInfo {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t d_raw;
    int32_t d_model;
    int32_t max_hot_slots;
    int32_t active_slot_count;
    int32_t cold_record_count;
    int32_t cold_neural_trace_count;
    int32_t hindsight_episodic_count;
    int32_t hindsight_capsule_count;
    int32_t has_v9rk_bridge;
    int32_t v9rk_d_em;
    int32_t current_generation_id;
    int32_t hot_bundle_schema_version;
    int32_t cold_bundle_schema_version;
    int32_t autonomous_micro_swr_enabled;
    uint64_t hot_bundle_max_bytes;
    uint64_t max_cold_bytes;
    uint64_t hindsight_main_path_invocations;
    uint64_t hindsight_main_path_hits;
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnSessionInfo;

typedef struct ChronosLearnIngestReceipt {
    uint32_t struct_size;
    uint32_t contract_version;
    /* 5 = undecided. An unkeyed owner proposal is retained as evidence only.
       Use cold introspection to find its pending_confirmation status. */
    int32_t relation_to_prior;
    int32_t active_slot_count;
    int32_t cold_record_count;
    int32_t autonomous_swr_triggered;
    char origin_event_id[65];
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnIngestReceipt;

typedef struct ChronosLearnReadoutResult {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t routed_slot_count;
    int32_t epistemic_single_observation;
    int32_t transient_coexistence;
    int32_t rehydrated_neural_trace_count;
    char capsule_sha256[65];
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
    int32_t contains_secret_slot;
} ChronosLearnReadoutResult;

typedef struct ChronosLearnPersistenceReceipt {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t generation_id;
    int32_t hot_schema_version;
    int32_t rolled_back;
    int32_t reserved0;                    /* query_modality_kind: 0=TEXT (default), 1=VISION, 2=AUDIO */
    uint64_t hot_bytes;
    uint64_t cold_bytes;
    char hot_sha256[65];
    char cold_sha256[65];
} ChronosLearnPersistenceReceipt;

typedef struct ChronosLearnReplayReceipt {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t reinterpreted_cold_count;
    int32_t consolidated_slot_count;
    int32_t phase_level;
    int32_t reserved0;                    /* query_modality_kind: 0=TEXT (default), 1=VISION, 2=AUDIO */
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnReplayReceipt;

/* 1. Version, Error Diagnostics & Decoupled Tier Presets */
CHRONOS_LEARN_API uint32_t chronos_learn_abi_version(void);
CHRONOS_LEARN_API const char* chronos_learn_last_error(void);

CHRONOS_LEARN_API int32_t chronos_learn_resolve_tier_profile(
    int32_t tier_kind,
    ChronosLearnTierProfile* profile_out
);

CHRONOS_LEARN_API int32_t chronos_learn_resolve_tier_profile_by_name(
    const char* tier_name_utf8,
    ChronosLearnTierProfile* profile_out
);

CHRONOS_LEARN_API int32_t chronos_learn_config_init_default(
    ChronosLearnConfig* cfg_out
);

/* 2. Session Lifecycle */
CHRONOS_LEARN_API int32_t chronos_learn_session_create(
    const ChronosLearnConfig* cfg,
    ChronosLearnSession** session_out
);

CHRONOS_LEARN_API void chronos_learn_session_destroy(
    ChronosLearnSession* session
);

CHRONOS_LEARN_API int32_t chronos_learn_session_get_info(
    const ChronosLearnSession* session,
    ChronosLearnSessionInfo* info_out
);

/* 3. Filtered Experience Ingest & Bounded Capsule Readout */
CHRONOS_LEARN_API int32_t chronos_learn_ingest_observation(
    ChronosLearnSession* session,
    const char* source_utf8,
    int32_t source_kind,
    const char* timestamp_utc_iso_utf8,
    const char* topic_utf8,
    const char* text_utf8,
    ChronosLearnIngestReceipt* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_route_readout(
    ChronosLearnSession* session,
    const char* query_utf8,
    int32_t route_mode,
    const char* valid_at_iso_optional_utf8,
    const char* known_at_iso_optional_utf8,
    int32_t max_slots,
    char* capsule_utf8_out,
    size_t capsule_cap,
    ChronosLearnReadoutResult* result_out_optional
);

/* 4. Generational V9HX (<= 16 MiB v2 + legacy v1 read-only) & V9CX Persistence */
CHRONOS_LEARN_API int32_t chronos_learn_save_generation(
    ChronosLearnSession* session,
    const char* state_dir_utf8,
    int32_t generation_id,
    ChronosLearnPersistenceReceipt* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_load_generation(
    ChronosLearnSession* session,
    const char* state_dir_utf8,
    int32_t allow_rollback,
    ChronosLearnPersistenceReceipt* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_load_hot_bundle_readonly(
    ChronosLearnSession* session,
    const char* hot_bundle_path_utf8,
    char hot_sha256_out_65[65]
);

/* 5. First-Class Introspection, Replay & Self-Reference (自省 / 回放 / 自指) */
CHRONOS_LEARN_API int32_t chronos_learn_introspect(
    const ChronosLearnSession* session,
    const char* source_filter_optional_utf8,
    int32_t include_cold,
    int32_t limit,
    int32_t offset,
    char* json_out,
    size_t json_cap
);

CHRONOS_LEARN_API int32_t chronos_learn_configure_autonomous_policy(
    ChronosLearnSession* session,
    int32_t enable_awake_micro_swr,
    int32_t micro_swr_cooldown_steps,
    int32_t micro_swr_max_cold_scan
);

CHRONOS_LEARN_API int32_t chronos_learn_replay(
    ChronosLearnSession* session,
    const char* clue_optional_utf8,
    const char* now_utc_iso_utf8,
    int32_t phase_level,
    ChronosLearnReplayReceipt* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_self_set_invariant(
    ChronosLearnSession* session,
    const char* entity_key_utf8,
    const char* holder_key_utf8,
    float quantity,
    float confidence
);

CHRONOS_LEARN_API int32_t chronos_learn_self_query_invariant(
    const ChronosLearnSession* session,
    const char* entity_key_utf8,
    char* json_out,
    size_t json_cap
);

CHRONOS_LEARN_API int32_t chronos_learn_self_sync_interoception(
    ChronosLearnSession* session,
    const char* now_utc_iso_utf8,
    float thermal_load,
    float memory_pressure,
    float battery_level,
    int32_t* updated_slots_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_self_set_intent(
    ChronosLearnSession* session,
    const char* intent_id_utf8,
    const char* trigger_condition_utf8,
    const char* action_summary_utf8,
    const char* now_utc_iso_utf8,
    double horizon_minutes
);

/* 6. Gate-Verified V9CX-Encrypted Causal Hindsight */
CHRONOS_LEARN_API int32_t chronos_learn_hindsight_observe_transition(
    ChronosLearnSession* session,
    const char* const* prev_spans_utf8,
    int32_t prev_span_count,
    const char* action_utf8,
    const char* const* next_spans_utf8,
    int32_t next_span_count,
    int32_t step_idx,
    const char* timestamp_optional_utf8,
    const char* locus_optional_utf8,
    int32_t* progressing_out_optional,
    int32_t* capsule_count_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_hindsight_reset_session(
    ChronosLearnSession* session
);

CHRONOS_LEARN_API int32_t chronos_learn_hindsight_route(
    const ChronosLearnSession* session,
    const char* query_or_obs_utf8,
    int32_t limit,
    char* json_out,
    size_t json_cap
);

/* 7. .v9rk Role-Decoupled Manifold Bridge Coupling with Chronos Infer */
CHRONOS_LEARN_API int32_t chronos_learn_load_v9rk_bridge(
    ChronosLearnSession* session,
    const char* v9rk_path_utf8
);

CHRONOS_LEARN_API int32_t chronos_learn_save_v9rk_bridge(
    const ChronosLearnSession* session,
    const char* v9rk_path_utf8
);

CHRONOS_LEARN_API int32_t chronos_learn_project_em_to_anchor(
    const ChronosLearnSession* session,
    const float* em_hidden_d_em,
    int32_t d_em,
    float* anchor_out_d_model
);

CHRONOS_LEARN_API int32_t chronos_learn_append_coupled_neural_trace(
    ChronosLearnSession* session,
    const float* em_key_d_em,
    const float* em_val_d_em,
    int32_t d_em,
    float ws_nlms_lr,
    int32_t* trace_count_out_optional
);

/* 8. Zero-Knowledge Ciphertext Cloud Relay */
CHRONOS_LEARN_API int32_t chronos_learn_zk_verify_outbound_wire_json(
    const char* wire_json_utf8
);

CHRONOS_LEARN_API int32_t chronos_learn_zk_export_relay_envelope(
    ChronosLearnSession* session,
    const char* state_dir_utf8,
    const char* space_id_optional_utf8,
    const char* device_id_optional_utf8,
    char* envelope_json_out,
    size_t envelope_json_cap
);

CHRONOS_LEARN_API int32_t chronos_learn_zk_restore_relay_envelope(
    ChronosLearnSession* session,
    const char* envelope_json_utf8,
    const char* target_state_dir_utf8,
    int32_t install_mode,
    ChronosLearnPersistenceReceipt* receipt_out_optional
);

/* 8b. Zero-Config Device Identity & Zero-Raw-Key Portable Bundle Migration */
CHRONOS_LEARN_API int32_t chronos_learn_device_get_or_create_pubkey(
    const char* keystore_dir_optional_utf8,
    char* pubkey_token_out,
    size_t pubkey_token_cap
);

CHRONOS_LEARN_API int32_t chronos_learn_export_portable_bundle(
    ChronosLearnSession* session,
    const char* state_dir_utf8,
    const char* bundle_out_path_utf8,
    const char* passphrase_optional_utf8,
    const char* recipient_device_pubkey_optional_utf8
);

CHRONOS_LEARN_API int32_t chronos_learn_import_portable_bundle(
    const char* bundle_path_utf8,
    const char* target_state_dir_utf8,
    const char* passphrase_optional_utf8,
    const char* keystore_dir_optional_utf8,
    ChronosLearnPersistenceReceipt* receipt_out_optional
);

/* ============================================================================
 * 9. Backward-Compatible v2 System Closure Extensions (#5, #6, #7, #8, #9, #10)
 *    - Zero breakage of all 30 v1 symbols & contract_version == 1U callers.
 *    - All v2 structs require struct_size >= sizeof(StructV2) and
 *      contract_version in {1U, 2U} (other versions fail closed with -426).
 * ============================================================================ */

typedef enum ChronosLearnCapsuleFormatV2 {
    CHRONOS_LEARN_CAPSULE_COMPACT_XML           = 0,
    CHRONOS_LEARN_CAPSULE_STANDARD_MARKDOWN     = 1,
    CHRONOS_LEARN_CAPSULE_FLAT_PLAIN_TOP_K      = 2,
    CHRONOS_LEARN_CAPSULE_STRUCTURED_ANTI_BLEED = 3
} ChronosLearnCapsuleFormatV2;

typedef enum ChronosLearnObservationKindV2 {
    CHRONOS_LEARN_OBSERVATION_STATE_HEAD     = 0,
    CHRONOS_LEARN_OBSERVATION_EPISODIC_EVENT = 1,
    CHRONOS_LEARN_OBSERVATION_BOUNDED_WINDOW = 2
} ChronosLearnObservationKindV2;

typedef enum ChronosLearnSpatialScopeV2 {
    CHRONOS_LEARN_SPATIAL_UNSPECIFIED = 0,
    CHRONOS_LEARN_SPATIAL_LOCAL_FOV   = 1,
    CHRONOS_LEARN_SPATIAL_DOMAIN_WIDE = 2
} ChronosLearnSpatialScopeV2;

typedef enum ChronosLearnOutcomeStatusV2 {
    CHRONOS_LEARN_OUTCOME_UNSPECIFIED       = 0,
    CHRONOS_LEARN_OUTCOME_SUCCEEDED         = 1,
    CHRONOS_LEARN_OUTCOME_FAILED            = 2,
    CHRONOS_LEARN_OUTCOME_PENDING_TELEMETRY = 3,
    CHRONOS_LEARN_OUTCOME_CONFLICTED = 4, /* derived, never a submitted receipt */
    CHRONOS_LEARN_OUTCOME_NO_OP = 5
} ChronosLearnOutcomeStatusV2;

typedef enum ChronosLearnFederatedOriginV2 {
    CHRONOS_LEARN_FEDERATED_WORLD = 0,
    CHRONOS_LEARN_FEDERATED_SELF  = 1
} ChronosLearnFederatedOriginV2;

typedef enum ChronosLearnArchivalPolicyV2 {
    CHRONOS_LEARN_ARCHIVAL_DEFAULT               = 0,
    CHRONOS_LEARN_ARCHIVAL_AWAIT_SEMANTIC_INTERP = 1,
    CHRONOS_LEARN_ARCHIVAL_REINTERPRET_COLD_CLUE = 2,
    CHRONOS_LEARN_ARCHIVAL_LEGACY_EVENT_OID      = 3
} ChronosLearnArchivalPolicyV2;

typedef struct ChronosLearnColdPagingStatsV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t paged_enabled;
    int32_t paged_mounted;
    int32_t total_pages;
    int32_t resident_dir_entries;
    int32_t lru_cached_pages;
    int32_t max_lru_pages;
    uint64_t resident_dir_ram_bytes;
    uint64_t lru_cache_ram_bytes;
    uint64_t pread_page_decrypts;
    uint64_t lru_cache_hits;
    uint64_t sublinear_pages_skipped;
    uint64_t dirty_page_rewrites;
    uint64_t full_cold_records_unpacked;
} ChronosLearnColdPagingStatsV2;

typedef struct ChronosLearnExperienceV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t source_kind;                  /* ChronosLearnSourceKind */
    int32_t observation_kind;             /* ChronosLearnObservationKindV2 */
    int32_t spatial_scope;                /* ChronosLearnSpatialScopeV2 */
    int32_t sensitivity;                  /* 0=PUBLIC, 1=SENSITIVE, 2=SECRET */
    int32_t valid_ttl_sec;                /* 0 -> persistent state head / default episodic TTL */
    int32_t outcome_status;               /* ChronosLearnOutcomeStatusV2 */
    int32_t archival_policy;              /* 0=DEFAULT, 1=AWAIT_SEMANTIC_INTERP */
    int32_t d_hidden;                     /* 0 (text-hash Plane A1), or v9rk_d_em / d_raw */
    int32_t n_tok;                        /* >= 1 when e0/hm provided; 0 when text-only */
    float epistemic_precision;            /* <= 0 -> defaults to 1.0f */
    const char* source_utf8;
    const char* observed_at_utc_utf8;
    const char* ingested_at_utc_optional_utf8;
    const char* event_start_utc_optional_utf8;
    const char* event_end_utc_optional_utf8;
    const char* spatial_locus_optional_utf8;
    const char* modality_optional_utf8;
    const char* state_fingerprint_optional_utf8;
    const char* topic_utf8;
    const char* text_utf8;
    const float* e0_hidden_optional;      /* [n_tok x d_hidden] */
    const float* hm_hidden_optional;      /* [n_tok x d_hidden] */
    /* Optional size-gated suffix. Offsets refer to UTF-8 bytes [start,end). */
    const char* episode_id_optional_utf8;
    uint32_t fragment_idx;
    uint32_t byte_span_start;
    uint32_t byte_span_end;
    const char* receipt_source_optional_utf8; /* reporter, distinct from the original attempt */
} ChronosLearnExperienceV2;

typedef struct ChronosLearnRoutedSlotV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    float score;
    float m_slow;
    int32_t step;
    int32_t confirm_count;
    int32_t independent_support_count;
    int32_t interpretation_revision;
    int32_t from_cold;
    int32_t is_transient_exception;
    int32_t epistemic_tier;
    int32_t source_kind;
    int32_t tool_kind;
    int32_t federated_origin;             /* 0=WORLD, 1=SELF */
    int32_t observation_kind;
    int32_t outcome_status;
    int64_t event_start_utc_ms;
    int64_t event_end_utc_ms;
    char origin_event_id[65];
    char valid_start[40];
    char valid_end[40];
    char known_at[40];
} ChronosLearnRoutedSlotV2;

typedef struct ChronosLearnRouteOptionsV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t route_mode;                   /* ChronosLearnRouteMode */
    int32_t max_slots;                    /* <= 0 -> defaults to 4 */
    int32_t neighbor_hops;                /* < 0 -> defaults to 1 */
    int32_t d_hidden;                     /* 0, or v9rk_d_em / d_raw */
    int32_t query_n_tok;                  /* >= 1 when query_e0/hm provided */
    int32_t reserved0;                    /* query_modality_kind: 0=TEXT (default), 1=VISION, 2=AUDIO */
    const char* valid_at_iso_optional_utf8;
    const char* known_at_iso_optional_utf8;
    const char* prior_tool_call_optional_utf8;
    const char* tool_observation_optional_utf8;
    const float* query_e0_hidden_optional;
    const float* query_hm_hidden_optional;
} ChronosLearnRouteOptionsV2;

typedef struct ChronosLearnFederatedResultV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t routed_slot_count;
    int32_t world_slot_count;
    int32_t self_slot_count;
    int32_t self_override_active;
    char capsule_sha256[65];
    char world_hot_digest[65];
    char world_cold_digest[65];
    char self_hot_digest[65];
    char self_cold_digest[65];
    int32_t contains_secret_slot;
} ChronosLearnFederatedResultV2;

typedef enum ChronosLearnPurgeScopeV2 {
    CHRONOS_LEARN_PURGE_AUTO = 0, /* legacy prefix, OID selects one event */
    CHRONOS_LEARN_PURGE_SINGLE_EVENT = 1,
    CHRONOS_LEARN_RETRACT_CLAIM = 2, /* connected confirmations only */
    CHRONOS_LEARN_PURGE_SUBJECT = 3 /* topic, source and/or half-open time range */
} ChronosLearnPurgeScopeV2;

typedef struct ChronosLearnPurgeRequestV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int64_t observed_start_utc_ms;        /* -1 -> unbounded */
    int64_t observed_end_utc_ms;          /* -1 -> unbounded */
    int32_t record_tombstones;            /* 1 -> record 32 B HMAC-SHA256 zero-plaintext tombstones */
    int32_t prune_unleased_old_generations; /* 1 -> unlink superseded old generation files in state_dir */
    const char* origin_event_id_optional_utf8;
    const char* topic_exact_optional_utf8;
    const char* source_exact_optional_utf8;
    const char* state_dir_optional_utf8;  /* If non-null, re-encrypts & commits fresh generation atomically */
    int32_t scope; /* ChronosLearnPurgeScopeV2, optional size-gated suffix */
} ChronosLearnPurgeRequestV2;

typedef struct ChronosLearnPurgeReceiptV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t purged_hot_slots;
    int32_t purged_pending_slots;
    int32_t purged_cold_records;
    int32_t purged_hindsight_records;
    int32_t purged_omega_records;
    int32_t dirty_cold_pages_rewritten;
    int32_t tombstones_recorded;
    int32_t committed_generation_id;
    int32_t old_generation_files_unlinked;
    int32_t reserved0;
    uint64_t hot_bytes;
    uint64_t cold_bytes;
    char hot_sha256[65];
    char cold_sha256[65];
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnPurgeReceiptV2;

typedef int32_t (*ChronosLearnReembedCallbackV2Fn)(
    void* user_ctx,
    int32_t count,
    const char* const* origin_event_ids_utf8,
    const char* const* sources_utf8,
    const char* const* topics_utf8,
    const char* const* texts_utf8,
    int32_t d_vec,
    float* e0_vecs_out,                   /* [count x d_vec], where d_vec == v9rk_d_em (or packed sequence stride) */
    float* hm_vecs_out                    /* [count x d_vec] */
);

typedef struct ChronosLearnReembedReceiptV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t upgraded_hot_count;
    int32_t upgraded_cold_count;
    int32_t remaining_plane_a1_count;
    int32_t reinterpreted_cold_count;
    int32_t consolidated_slot_count;
    int32_t dirty_cold_pages_rewritten;
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnReembedReceiptV2;

typedef struct ChronosLearnMergeReceiptV2 {
    uint32_t struct_size;
    uint32_t contract_version;
    int32_t merged_generation_id;
    int32_t active_slot_count;
    int32_t cold_record_count;
    int32_t deduped_event_count;
    int32_t tombstone_suppressed_count;
    int32_t reserved0;
    uint64_t hot_bytes;
    uint64_t cold_bytes;
    char hot_sha256[65];
    char cold_sha256[65];
    char hot_cognitive_digest[65];
    char cold_records_digest[65];
} ChronosLearnMergeReceiptV2;

CHRONOS_LEARN_API int32_t chronos_learn_set_capsule_format_v2(
    ChronosLearnSession* session,
    int32_t capsule_format
);

CHRONOS_LEARN_API int32_t chronos_learn_configure_cold_paging_v2(
    ChronosLearnSession* session,
    int32_t enable_paged_v2,
    int32_t max_lru_pages,
    int32_t reset_counters
);

CHRONOS_LEARN_API int32_t chronos_learn_get_cold_paging_stats_v2(
    const ChronosLearnSession* session,
    ChronosLearnColdPagingStatsV2* stats_out
);

CHRONOS_LEARN_API int32_t chronos_learn_ingest_experience_v2(
    ChronosLearnSession* session,
    const ChronosLearnExperienceV2* experience,
    ChronosLearnIngestReceipt* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_route_readout_v2(
    ChronosLearnSession* session,
    const char* query_utf8,
    const ChronosLearnRouteOptionsV2* options_optional,
    char* capsule_utf8_out,
    size_t capsule_cap,
    char* clean_chat_utf8_out_optional,
    size_t clean_chat_cap,
    ChronosLearnRoutedSlotV2* slots_out_optional,
    int32_t slots_cap,
    ChronosLearnReadoutResult* result_out_optional
);

/* A successful call may return an empty capsule. Inspect both per-domain
 * counts before treating a result as a joint answer. In 0.6.15, unkeyed
 * semantic co-retrieval without shared terms is experimental. Text search
 * for images in paged history is outside the supported readout contract. */
CHRONOS_LEARN_API int32_t chronos_learn_route_federated_v2(
    ChronosLearnSession* world_session_optional,
    ChronosLearnSession* self_session_optional,
    const char* query_utf8,
    const ChronosLearnRouteOptionsV2* options_optional,
    char* capsule_utf8_out,
    size_t capsule_cap,
    ChronosLearnRoutedSlotV2* slots_out_optional,
    int32_t slots_cap,
    ChronosLearnFederatedResultV2* result_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_purge_records_v2(
    ChronosLearnSession* session,
    const ChronosLearnPurgeRequestV2* request,
    ChronosLearnPurgeReceiptV2* receipt_out_optional
);

/**
 * One bounded batch. The callback may call foreground APIs on the same
 * session. A nonzero callback result cancels the batch without publishing
 * any vectors. A concurrent writer preempts the batch (-11), and a second
 * concurrent replay returns -16. Retry to resume at the first remaining A1
 * observation. A successful batch counts unique OIDs, including archived
 * witnesses, once even if the same OID also has an active projection.
 */
CHRONOS_LEARN_API int32_t chronos_learn_replay_reembed_v2(
    ChronosLearnSession* session,
    int32_t max_reembed_records,
    int32_t callback_d_vec,
    ChronosLearnReembedCallbackV2Fn reembed_cb,
    void* user_ctx,
    const char* clue_optional_utf8,
    const char* now_utc_iso_optional_utf8,
    int32_t idle_phase_level,
    ChronosLearnReembedReceiptV2* receipt_out_optional
);

CHRONOS_LEARN_API int32_t chronos_learn_zk_merge_retained_branch_v2(
    ChronosLearnSession* session,
    const char* head_state_dir_utf8,
    const char* branch_state_dir_utf8,
    const char* target_merged_state_dir_utf8,
    ChronosLearnMergeReceiptV2* receipt_out_optional
);

#ifdef __cplusplus
}
#endif

#endif /* CHRONOS_LEARN_H */
