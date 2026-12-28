// SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
// Copyright (c) 2026 AtomGradient. All rights reserved.

#if os(macOS) || os(iOS)

import CryptoKit
import Foundation

public struct ChronosModelCatalogEntry: Sendable, Equatable {
    public let modelId: String
    public let modelSlug: String
    public let modality: String
    public let requiredFiles: [String]
    public let v9rkFilename: String?
    public let visionV9rkFilename: String?
    public let v9ppFilename: String?

    public init(
        modelId: String,
        modelSlug: String,
        modality: String,
        requiredFiles: [String],
        v9rkFilename: String? = nil,
        visionV9rkFilename: String? = nil,
        v9ppFilename: String? = nil
    ) {
        self.modelId = modelId
        self.modelSlug = modelSlug
        self.modality = modality
        self.requiredFiles = requiredFiles
        self.v9rkFilename = v9rkFilename
        self.visionV9rkFilename = visionV9rkFilename
        self.v9ppFilename = v9ppFilename
    }
}

public struct ChronosResolvedModel: Sendable, Equatable {
    public let modelId: String
    public let modelSlug: String
    public let modelDir: String
    public let weightsPath: String
    public let v9rkPath: String?
    public let visionV9rkPath: String?
    public let v9ekPath: String?
    public let v9ppPath: String?
    public let resolvedFormat: String
    public let verifiedFileHashes: [String: String]
    public let huggingFaceURL: String
    public let modelScopeURL: String

    public init(
        modelId: String,
        modelSlug: String,
        modelDir: String,
        weightsPath: String,
        v9rkPath: String?,
        visionV9rkPath: String? = nil,
        verifiedFileHashes: [String: String],
        huggingFaceURL: String,
        modelScopeURL: String,
        v9ekPath: String? = nil,
        resolvedFormat: String = "safetensors",
        v9ppPath: String? = nil
    ) {
        self.modelId = modelId
        self.modelSlug = modelSlug
        self.modelDir = modelDir
        self.weightsPath = weightsPath
        self.v9rkPath = v9rkPath
        self.visionV9rkPath = visionV9rkPath
        self.v9ekPath = v9ekPath
        self.v9ppPath = v9ppPath
        self.resolvedFormat = resolvedFormat
        self.verifiedFileHashes = verifiedFileHashes
        self.huggingFaceURL = huggingFaceURL
        self.modelScopeURL = modelScopeURL
    }
}

/// Offline-first local cache & `.local/staging/models/` model resolver (`M5` `fromPretrained`).
/// Resolves lockless model weights + `chronos_coupling.v9rk` and verifies `manifest.json` SHA-256 digests
/// without making network calls during offline execution.
public enum ChronosModelLoader {
    public static let errorDomain = "ChronosInferKit.ModelLoaderError"
    public static let defaultLLMModelId = "AtomGradient/Qwen3.5-Chronos-0.8B-4bit"
    public static let defaultVLMModelId = "AtomGradient/Qwen3.5-Chronos-2B-VLM-4bit"
    public static let defaultASRModelId = "AtomGradient/Qwen3-Chronos-ASR-0.6B"
    public static let defaultTTSModelId = "AtomGradient/Qwen3-Chronos-TTS-0.6B"
    public static let defaultV9rkFilename = "chronos_coupling.v9rk"
    public static let defaultVisionV9rkFilename = "chronos_coupling_vision.v9rk"
    public static let defaultV9ekFilename = "chronos_epistemic_fast_kernel.v9ek"
    public static let defaultV9ppFilename = "chronos_polarity_port.v9pp"
    public static let defaultModelScopeModelBaseURL = "https://modelscope.cn/models/AtomGradIent"

    public static let builtinV9ppSha256BySlug: [String: String] = [
        "Qwen3.5-Chronos-0.8B-4bit": "7c3da5fc89025bf409fe1a7b097a64e6941af7fbdfcfadf60f61ac2b667b8820",
        "Qwen3.5-Chronos-2B-4bit": "fd73fd309b0d6c48504830bbabbaf2c58ec841a27b40abdb51a0304a1934b38f",
        "Qwen3.5-Chronos-4B-4bit": "95e1dd7c8b341fd3acf99f37f4205b8c5eefba08a75091fce3d976e8140cfade",
    ]

    public static let builtinCatalog: [ChronosModelCatalogEntry] = [
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-0.8B-4bit",
            modelSlug: "Qwen3.5-Chronos-0.8B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            v9ppFilename: defaultV9ppFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-2B-4bit",
            modelSlug: "Qwen3.5-Chronos-2B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            v9ppFilename: defaultV9ppFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-2B-VLM-4bit",
            modelSlug: "Qwen3.5-Chronos-2B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-4B-4bit",
            modelSlug: "Qwen3.5-Chronos-4B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            v9ppFilename: defaultV9ppFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-4B-VLM-4bit",
            modelSlug: "Qwen3.5-Chronos-4B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-9B-4bit",
            modelSlug: "Qwen3.5-Chronos-9B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-9B-VLM-4bit",
            modelSlug: "Qwen3.5-Chronos-9B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.8-Chronos-27B-8bit",
            modelSlug: "Qwen3.8-Chronos-27B-8bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.8-Chronos-27B-VLM-8bit",
            modelSlug: "Qwen3.8-Chronos-27B-VLM-8bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-0.8B-OpenVINO-INT4",
            modelSlug: "Qwen3.5-Chronos-0.8B-OpenVINO-INT4",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json", "openvino_language_model.xml", "openvino_language_model.bin"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-2B-OpenVINO-INT4",
            modelSlug: "Qwen3.5-Chronos-2B-OpenVINO-INT4",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json", "openvino_language_model.xml", "openvino_language_model.bin"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4",
            modelSlug: "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4",
            modality: "llm_vlm",
            requiredFiles: [
                "config.json",
                "preprocessor_config.json",
                "tokenizer.json",
                "openvino_vision_embeddings_model.xml",
                "openvino_vision_embeddings_model.bin",
                "openvino_vision_embeddings_pos_model.xml",
                "openvino_vision_embeddings_pos_model.bin",
                "openvino_vision_embeddings_merger_model.xml",
                "openvino_vision_embeddings_merger_model.bin",
                "openvino_text_embeddings_model.xml",
                "openvino_text_embeddings_model.bin",
                "openvino_language_model.xml",
                "openvino_language_model.bin",
            ],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-4B-OpenVINO-INT4",
            modelSlug: "Qwen3.5-Chronos-4B-OpenVINO-INT4",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json", "openvino_language_model.xml", "openvino_language_model.bin"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4",
            modelSlug: "Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4",
            modality: "llm_vlm",
            requiredFiles: [
                "config.json",
                "preprocessor_config.json",
                "tokenizer.json",
                "openvino_vision_embeddings_model.xml",
                "openvino_vision_embeddings_model.bin",
                "openvino_vision_embeddings_pos_model.xml",
                "openvino_vision_embeddings_pos_model.bin",
                "openvino_vision_embeddings_merger_model.xml",
                "openvino_vision_embeddings_merger_model.bin",
                "openvino_text_embeddings_model.xml",
                "openvino_text_embeddings_model.bin",
                "openvino_language_model.xml",
                "openvino_language_model.bin",
            ],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-ASR-0.6B",
            modelSlug: "Qwen3-Chronos-ASR-0.6B",
            modality: "asr",
            requiredFiles: ["config.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-ASR-0.6B-OpenVINO-INT8",
            modelSlug: "Qwen3-Chronos-ASR-0.6B-OpenVINO-INT8",
            modality: "asr",
            requiredFiles: ["config.json", "openvino_encoder_model.xml", "openvino_encoder_model.bin"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-TTS-0.6B",
            modelSlug: "Qwen3-Chronos-TTS-0.6B",
            modality: "tts",
            requiredFiles: ["config.json"],
            v9rkFilename: nil
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-TTS-0.6B-OpenVINO-INT8",
            modelSlug: "Qwen3-Chronos-TTS-0.6B-OpenVINO-INT8",
            modality: "tts",
            requiredFiles: ["config.json", "openvino_talker_language_model.xml", "openvino_talker_language_model.bin"],
            v9rkFilename: nil
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-E2B-4bit",
            modelSlug: "Gemma-4-Chronos-E2B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-E2B-VLM-4bit",
            modelSlug: "Gemma-4-Chronos-E2B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-E4B-4bit",
            modelSlug: "Gemma-4-Chronos-E4B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-E4B-VLM-4bit",
            modelSlug: "Gemma-4-Chronos-E4B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-26B-A4B-4bit",
            modelSlug: "Gemma-4-Chronos-26B-A4B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-26B-A4B-VLM-4bit",
            modelSlug: "Gemma-4-Chronos-26B-A4B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-31B-4bit",
            modelSlug: "Gemma-4-Chronos-31B-4bit",
            modality: "llm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Gemma-4-Chronos-31B-VLM-4bit",
            modelSlug: "Gemma-4-Chronos-31B-VLM-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename,
            visionV9rkFilename: defaultVisionV9rkFilename
        ),
    ]

    private static let legacySlugAliases: [String: String] = [
        "Qwen3.5-0.8B-4bit": "Qwen3.5-Chronos-0.8B-4bit",
        "Qwen3.5-2B-4bit": "Qwen3.5-Chronos-2B-4bit",
        "Qwen3.5-2B-VLM-4bit": "Qwen3.5-Chronos-2B-VLM-4bit",
        "Qwen3.5-4B-4bit": "Qwen3.5-Chronos-4B-4bit",
        "Qwen3.5-4B-VLM-4bit": "Qwen3.5-Chronos-4B-VLM-4bit",
        "Qwen3.5-9B-4bit": "Qwen3.5-Chronos-9B-4bit",
        "Qwen3.5-9B-VLM-4bit": "Qwen3.5-Chronos-9B-VLM-4bit",
        "Qwen3.8-27B-8bit": "Qwen3.8-Chronos-27B-8bit",
        "Qwen3.8-27B-Chronos-8bit": "Qwen3.8-Chronos-27B-8bit",
        "Qwen3.8-27B-VLM-8bit": "Qwen3.8-Chronos-27B-VLM-8bit",
        "Qwen3.5-0.8B-OpenVINO-INT4": "Qwen3.5-Chronos-0.8B-OpenVINO-INT4",
        "Qwen3.5-2B-OpenVINO-INT4": "Qwen3.5-Chronos-2B-OpenVINO-INT4",
        "Qwen3.5-2B-VLM-OpenVINO-INT4": "Qwen3.5-Chronos-2B-VLM-OpenVINO-INT4",
        "Qwen3.5-4B-OpenVINO-INT4": "Qwen3.5-Chronos-4B-OpenVINO-INT4",
        "Qwen3.5-4B-VLM-OpenVINO-INT4": "Qwen3.5-Chronos-4B-VLM-OpenVINO-INT4",
        "Qwen3-ASR-0.6B": "Qwen3-Chronos-ASR-0.6B",
        "Qwen3-ASR-0.6B-4bit": "Qwen3-Chronos-ASR-0.6B",
        "Qwen3-ASR-0.6B-OpenVINO-INT8": "Qwen3-Chronos-ASR-0.6B-OpenVINO-INT8",
        "Qwen3-TTS-0.6B": "Qwen3-Chronos-TTS-0.6B",
        "Qwen3-TTS-0.6B-4bit": "Qwen3-Chronos-TTS-0.6B",
        "Qwen3-TTS-0.6B-OpenVINO-INT8": "Qwen3-Chronos-TTS-0.6B-OpenVINO-INT8",
        "Gemma-4-E2B-4bit": "Gemma-4-Chronos-E2B-4bit",
        "gemma-4-e2b-it-4bit": "Gemma-4-Chronos-E2B-4bit",
        "Gemma-4-E2B-VLM-4bit": "Gemma-4-Chronos-E2B-VLM-4bit",
        "Gemma-4-E4B-4bit": "Gemma-4-Chronos-E4B-4bit",
        "gemma-4-e4b-it-4bit": "Gemma-4-Chronos-E4B-4bit",
        "Gemma-4-E4B-VLM-4bit": "Gemma-4-Chronos-E4B-VLM-4bit",
        "Gemma-4-26B-A4B-4bit": "Gemma-4-Chronos-26B-A4B-4bit",
        "gemma-4-26b-a4b-it-4bit": "Gemma-4-Chronos-26B-A4B-4bit",
        "Gemma-4-26B-A4B-VLM-4bit": "Gemma-4-Chronos-26B-A4B-VLM-4bit",
        "Gemma-4-31B-4bit": "Gemma-4-Chronos-31B-4bit",
        "gemma-4-31b-it-4bit": "Gemma-4-Chronos-31B-4bit",
        "Gemma-4-31B-VLM-4bit": "Gemma-4-Chronos-31B-VLM-4bit",
    ]

    public static func catalogEntry(for modelIdOrSlug: String) -> ChronosModelCatalogEntry {
        let trimmed = modelIdOrSlug.trimmingCharacters(in: .whitespacesAndNewlines)
        let rawSlug = trimmed.split(separator: "/").last.map(String.init) ?? trimmed
        let slug = legacySlugAliases[rawSlug] ?? rawSlug
        if let hit = builtinCatalog.first(where: { $0.modelId == trimmed || $0.modelSlug == slug }) {
            return hit
        }
        return ChronosModelCatalogEntry(
            modelId: trimmed.contains("/") ? trimmed : "AtomGradient/\(slug)",
            modelSlug: slug,
            modality: "custom",
            requiredFiles: ["config.json"],
            v9rkFilename: defaultV9rkFilename
        )
    }

    public static func resolvePreferredModelFormat(
        _ preferFormat: String = "auto",
        modelDir: String? = nil
    ) throws -> String {
        let normalized = preferFormat.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let effective = normalized.isEmpty ? "auto" : normalized
        switch effective {
        case "safetensors", "openvino", "gguf":
            return effective
        case "auto":
            if let dir = modelDir, !dir.isEmpty {
                let fm = FileManager.default
                let dirURL = URL(fileURLWithPath: dir, isDirectory: true)
                let hasSafetensors =
                    fm.fileExists(atPath: dirURL.appendingPathComponent("model.safetensors").path)
                    || fm.fileExists(atPath: dirURL.appendingPathComponent("model.safetensors.index.json").path)
                let hasOpenVino =
                    fm.fileExists(atPath: dirURL.appendingPathComponent("openvino_language_model.xml").path)
                    || fm.fileExists(atPath: dirURL.appendingPathComponent("openvino_model.xml").path)
                    || fm.fileExists(atPath: dirURL.appendingPathComponent("openvino_encoder_model.xml").path)
                let hasGguf = ((try? fm.contentsOfDirectory(atPath: dirURL.path)) ?? [])
                    .contains { $0.lowercased().hasSuffix(".gguf") }
                #if arch(arm64)
                if hasSafetensors { return "safetensors" }
                if hasOpenVino { return "openvino" }
                if hasGguf { return "gguf" }
                return "safetensors"
                #else
                if hasOpenVino { return "openvino" }
                if hasSafetensors { return "safetensors" }
                if hasGguf { return "gguf" }
                return "safetensors"
                #endif
            }
            return "safetensors"
        default:
            throw NSError(
                domain: errorDomain,
                code: -22,
                userInfo: [
                    NSLocalizedDescriptionKey:
                        "Unsupported preferFormat '\(preferFormat)' (expected 'auto', 'safetensors', 'openvino', or 'gguf')."
                ]
            )
        }
    }

    public static func resolvePretrained(
        modelId: String = defaultLLMModelId,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        revision: String = "main",
        verifyChecksums: Bool = true,
        preferFormat: String = "auto"
    ) throws -> ChronosResolvedModel {
        let requestedFormat = try resolvePreferredModelFormat(preferFormat)
        let explicitFormatRaw = preferFormat.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let fm = FileManager.default
        let env = ProcessInfo.processInfo.environment
        let entry = catalogEntry(for: modelId)
        let hfBase = env["CHRONOS_MODEL_BASE_URL"] ?? "https://huggingface.co/AtomGradient"
        let msBase = defaultModelScopeModelBaseURL
        let hfURL = "\(hfBase)/\(entry.modelSlug)/resolve/\(revision)"
        let msURL = "\(msBase)/\(entry.modelSlug)/resolve/\(revision)"

        var candidateDirs: [URL] = []

        // 1. Direct file or directory path passed as `modelId`
        let directURL = URL(fileURLWithPath: (modelId as NSString).expandingTildeInPath)
        var isDir: ObjCBool = false
        if fm.fileExists(atPath: directURL.path, isDirectory: &isDir) {
            if isDir.boolValue {
                candidateDirs.append(directURL.standardizedFileURL)
            } else {
                candidateDirs.append(directURL.deletingLastPathComponent().standardizedFileURL)
            }
        }

        // 2. Explicit `stagingDir` argument and staging environment variables (offline-first priority)
        let stagingRoots: [String] = [
            stagingDir,
            env["CHRONOS_LOCAL_MODEL_STAGING_DIR"],
            env["CHRONOS_STAGING_MODELS_DIR"],
        ].compactMap { $0?.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }

        func localDirCandidates(for slug: String) -> [String] {
            var out: [String] = [slug]
            let stripped = slug
                .replacingOccurrences(of: "Qwen3.5-Chronos-", with: "Qwen3.5-")
                .replacingOccurrences(of: "Qwen3.8-Chronos-", with: "Qwen3.8-")
                .replacingOccurrences(of: "Qwen3-Chronos-", with: "Qwen3-")
                .replacingOccurrences(of: "Gemma-4-Chronos-", with: "Gemma-4-")
            if stripped != slug {
                out.append(stripped)
            }
            switch slug {
            case "Gemma-4-Chronos-E2B-4bit", "Gemma-4-Chronos-E2B-VLM-4bit":
                out.append("gemma-4-e2b-it-4bit")
            case "Gemma-4-Chronos-E4B-4bit", "Gemma-4-Chronos-E4B-VLM-4bit":
                out.append("gemma-4-e4b-it-4bit")
            case "Gemma-4-Chronos-26B-A4B-4bit", "Gemma-4-Chronos-26B-A4B-VLM-4bit":
                out.append("gemma-4-26b-a4b-it-4bit")
            case "Gemma-4-Chronos-31B-4bit", "Gemma-4-Chronos-31B-VLM-4bit":
                out.append("gemma-4-31b-it-4bit")
            case "Qwen3.8-Chronos-27B-8bit":
                out.append("Qwen3.8-27B-Chronos-8bit")
            default:
                break
            }
            return out
        }

        let dirAlts = localDirCandidates(for: entry.modelSlug)
        for root in stagingRoots {
            let rootURL = URL(fileURLWithPath: (root as NSString).expandingTildeInPath, isDirectory: true)
            for alt in dirAlts {
                candidateDirs.append(rootURL.appendingPathComponent(alt, isDirectory: true))
            }
            candidateDirs.append(rootURL.appendingPathComponent(modelId, isDirectory: true))
            candidateDirs.append(rootURL)
        }

        // 3. Relative workspace `.local/runs/single_track_staging/models/<slug>` and `.local/staging/models/<slug>` walk-up
        var walkURL = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true).standardizedFileURL
        for _ in 0..<6 {
            for relStage in [".local/runs/single_track_staging/models", ".local/staging/models"] {
                let stageBase = walkURL.appendingPathComponent(relStage, isDirectory: true)
                for alt in dirAlts {
                    candidateDirs.append(stageBase.appendingPathComponent(alt, isDirectory: true))
                }
            }
            let parent = walkURL.deletingLastPathComponent()
            if parent.path == walkURL.path {
                break
            }
            walkURL = parent
        }

        // 4. Local cache directory (`cacheDir` / `CHRONOS_MODEL_CACHE_DIR` / user Library/Caches/Chronos/models)
        let resolvedCacheRoot: URL = {
            if let explicitCache = cacheDir, !explicitCache.isEmpty {
                return URL(fileURLWithPath: (explicitCache as NSString).expandingTildeInPath, isDirectory: true)
            }
            if let envCache = env["CHRONOS_MODEL_CACHE_DIR"], !envCache.isEmpty {
                return URL(fileURLWithPath: (envCache as NSString).expandingTildeInPath, isDirectory: true)
            }
            let base = fm.urls(for: .cachesDirectory, in: .userDomainMask).first
                ?? URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
            return base.appendingPathComponent("Chronos/models", isDirectory: true)
        }()
        candidateDirs.append(resolvedCacheRoot.appendingPathComponent(entry.modelSlug, isDirectory: true))

        guard let sourceDir = candidateDirs.first(where: { isValidModelDirectory($0, requiredFiles: entry.requiredFiles) }) else {
            throw NSError(
                domain: errorDomain,
                code: -2,
                userInfo: [
                    NSLocalizedDescriptionKey:
                        "Pretrained model '\(modelId)' (slug '\(entry.modelSlug)') not found in local staging or cache. "
                        + "Stage offline weights under .local/staging/models/\(entry.modelSlug) (HF: \(hfURL), ModelScope: \(msURL))."
                ]
            )
        }

        var verifiedHashes: [String: String] = [:]
        if verifyChecksums {
            verifiedHashes = try verifyManifestIfPresent(in: sourceDir)
            if let ppName = entry.v9ppFilename, verifiedHashes[ppName] == nil {
                let ppSourceURL = sourceDir.appendingPathComponent(ppName)
                if fm.fileExists(atPath: ppSourceURL.path),
                   let expectedPpSha = builtinV9ppSha256BySlug[entry.modelSlug] {
                    let actualPpSha = try sha256Hex(ofFile: ppSourceURL.path)
                    if actualPpSha != expectedPpSha {
                        throw NSError(
                            domain: errorDomain,
                            code: -401,
                            userInfo: [
                                NSLocalizedDescriptionKey:
                                    "SHA-256 mismatch for '\(ppName)': expected \(expectedPpSha), got \(actualPpSha)"
                            ]
                        )
                    }
                    verifiedHashes[ppName] = actualPpSha
                }
            }
        }

        // Link into explicit `cacheDir` when requested so downstream consumers can use unified local cache layout
        let finalDir: URL
        if let explicitCache = cacheDir, !explicitCache.isEmpty {
            let dstDir = resolvedCacheRoot.appendingPathComponent(entry.modelSlug, isDirectory: true).standardizedFileURL
            if dstDir.path != sourceDir.standardizedFileURL.path {
                try linkModelDirectory(from: sourceDir, to: dstDir)
            }
            finalDir = dstDir
        } else {
            finalDir = sourceDir.standardizedFileURL
        }

        let singleSafetensors = finalDir.appendingPathComponent("model.safetensors")
        let weightsPath = fm.fileExists(atPath: singleSafetensors.path) ? singleSafetensors.path : finalDir.path

        let v9rkCandidate: URL? = entry.v9rkFilename.map { finalDir.appendingPathComponent($0) }
        let resolvedV9rk = v9rkCandidate.flatMap { fm.fileExists(atPath: $0.path) ? $0.path : nil }
        let visionCandidate: URL? = entry.visionV9rkFilename.map { finalDir.appendingPathComponent($0) }
        let resolvedVisionV9rk = visionCandidate.flatMap { fm.fileExists(atPath: $0.path) ? $0.path : nil }
        let v9ppCandidate: URL? = entry.v9ppFilename.map { finalDir.appendingPathComponent($0) }
        let resolvedV9pp = v9ppCandidate.flatMap { fm.fileExists(atPath: $0.path) ? $0.path : nil }

        let v9ekCandidates = [
            finalDir.appendingPathComponent(defaultV9ekFilename),
            sourceDir.standardizedFileURL.appendingPathComponent(defaultV9ekFilename),
            sourceDir.standardizedFileURL.deletingLastPathComponent().appendingPathComponent(defaultV9ekFilename),
        ]
        let resolvedV9ek = v9ekCandidates.first(where: { fm.fileExists(atPath: $0.path) })?.path

        let resolvedFormat: String
        if explicitFormatRaw.isEmpty || explicitFormatRaw == "auto" {
            resolvedFormat = try resolvePreferredModelFormat("auto", modelDir: finalDir.path)
        } else {
            resolvedFormat = requestedFormat
        }

        return ChronosResolvedModel(
            modelId: entry.modelId,
            modelSlug: entry.modelSlug,
            modelDir: finalDir.path,
            weightsPath: weightsPath,
            v9rkPath: resolvedV9rk,
            visionV9rkPath: resolvedVisionV9rk,
            verifiedFileHashes: verifiedHashes,
            huggingFaceURL: hfURL,
            modelScopeURL: msURL,
            v9ekPath: resolvedV9ek,
            resolvedFormat: resolvedFormat,
            v9ppPath: resolvedV9pp
        )
    }

    public static func sha256Hex(ofFile path: String) throws -> String {
        let url = URL(fileURLWithPath: path)
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hasher = SHA256()
        while true {
            let chunk = try handle.read(upToCount: 1024 * 1024) ?? Data()
            if chunk.isEmpty {
                break
            }
            hasher.update(data: chunk)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    private static func isValidModelDirectory(_ dir: URL, requiredFiles: [String]) -> Bool {
        let fm = FileManager.default
        var isDir: ObjCBool = false
        guard fm.fileExists(atPath: dir.path, isDirectory: &isDir), isDir.boolValue else {
            return false
        }
        for req in requiredFiles {
            if !fm.fileExists(atPath: dir.appendingPathComponent(req).path) {
                return false
            }
        }
        let hasWeights =
            fm.fileExists(atPath: dir.appendingPathComponent("model.safetensors").path)
            || fm.fileExists(atPath: dir.appendingPathComponent("model.safetensors.index.json").path)
            || fm.fileExists(atPath: dir.appendingPathComponent("openvino_model.xml").path)
            || fm.fileExists(atPath: dir.appendingPathComponent("openvino_language_model.xml").path)
            || fm.fileExists(atPath: dir.appendingPathComponent("manifest.json").path)
        return hasWeights
    }

    private static func verifyManifestIfPresent(in dir: URL) throws -> [String: String] {
        let fm = FileManager.default
        let manifestURL = dir.appendingPathComponent("manifest.json")
        guard fm.fileExists(atPath: manifestURL.path) else {
            return [:]
        }
        let rawData = try Data(contentsOf: manifestURL)
        guard let root = try JSONSerialization.jsonObject(with: rawData) as? [String: Any] else {
            throw NSError(
                domain: errorDomain,
                code: -401,
                userInfo: [NSLocalizedDescriptionKey: "Malformed manifest.json in \(dir.lastPathComponent)"]
            )
        }

        let expectedPairs = extractManifestFileHashes(from: root)
        var verified: [String: String] = [:]
        for (relPath, expectedHexRaw) in expectedPairs {
            let expectedHex = expectedHexRaw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            if relPath.contains("..") || relPath.hasPrefix("/") {
                throw NSError(
                    domain: errorDomain,
                    code: -401,
                    userInfo: [NSLocalizedDescriptionKey: "Unsafe relative path '\(relPath)' in manifest.json"]
                )
            }
            let targetURL = dir.appendingPathComponent(relPath)
            guard fm.fileExists(atPath: targetURL.path) else {
                throw NSError(
                    domain: errorDomain,
                    code: -2,
                    userInfo: [NSLocalizedDescriptionKey: "Missing manifest-required file '\(relPath)'"]
                )
            }
            let actualHex = try sha256Hex(ofFile: targetURL.path)
            if actualHex != expectedHex {
                throw NSError(
                    domain: errorDomain,
                    code: -401,
                    userInfo: [
                        NSLocalizedDescriptionKey:
                            "SHA-256 mismatch for '\(relPath)': expected \(expectedHex), got \(actualHex)"
                    ]
                )
            }
            verified[relPath] = actualHex
        }
        return verified
    }

    private static func extractManifestFileHashes(from root: [String: Any]) -> [(String, String)] {
        var out: [(String, String)] = []
        if let filesList = root["files"] as? [[String: Any]] {
            for item in filesList {
                let name = (item["path"] as? String)
                    ?? (item["filename"] as? String)
                    ?? (item["name"] as? String)
                if let name = name, let sha = item["sha256"] as? String, !sha.isEmpty {
                    out.append((name, sha))
                }
            }
        } else if let filesMap = root["files"] as? [String: Any] {
            for key in filesMap.keys.sorted() {
                if let sha = filesMap[key] as? String, !sha.isEmpty {
                    out.append((key, sha))
                } else if let sub = filesMap[key] as? [String: Any], let sha = sub["sha256"] as? String, !sha.isEmpty {
                    out.append((key, sha))
                }
            }
        }
        if let artifactsList = root["artifacts"] as? [[String: Any]] {
            for item in artifactsList {
                let name = (item["path"] as? String)
                    ?? (item["filename"] as? String)
                    ?? (item["name"] as? String)
                if let name = name, let sha = item["sha256"] as? String, !sha.isEmpty {
                    out.append((name, sha))
                }
            }
        }
        if let shaMap = root["sha256"] as? [String: String] {
            for key in shaMap.keys.sorted() {
                if let sha = shaMap[key], !sha.isEmpty {
                    out.append((key, sha))
                }
            }
        }
        return out
    }

    private static func linkModelDirectory(from srcDir: URL, to dstDir: URL) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: dstDir, withIntermediateDirectories: true)
        let entries = try fm.contentsOfDirectory(atPath: srcDir.path)
        for name in entries {
            let srcItem = srcDir.appendingPathComponent(name)
            let dstItem = dstDir.appendingPathComponent(name)
            if fm.fileExists(atPath: dstItem.path) {
                try fm.removeItem(at: dstItem)
            }
            try fm.createSymbolicLink(at: dstItem, withDestinationURL: srcItem)
        }
    }
}

#endif
