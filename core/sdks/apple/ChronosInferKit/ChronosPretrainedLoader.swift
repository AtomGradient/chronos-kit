// SPDX-License-Identifier: Apache-2.0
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

    public init(
        modelId: String,
        modelSlug: String,
        modality: String,
        requiredFiles: [String],
        v9rkFilename: String? = nil
    ) {
        self.modelId = modelId
        self.modelSlug = modelSlug
        self.modality = modality
        self.requiredFiles = requiredFiles
        self.v9rkFilename = v9rkFilename
    }
}

public struct ChronosResolvedModel: Sendable, Equatable {
    public let modelId: String
    public let modelSlug: String
    public let modelDir: String
    public let weightsPath: String
    public let v9rkPath: String?
    public let verifiedFileHashes: [String: String]
    public let huggingFaceURL: String
    public let modelScopeURL: String
}

/// Offline-first local cache & `.local/staging/models/` model resolver (`M5` `fromPretrained`).
/// Resolves lockless model weights + `chronos_coupling.v9rk` and verifies `manifest.json` SHA-256 digests
/// without making network calls during offline execution.
public enum ChronosModelLoader {
    public static let errorDomain = "ChronosInferKit.ModelLoaderError"
    public static let defaultLLMModelId = "AtomGradient/Qwen3.5-Chronos-0.8B-4bit"
    public static let defaultVLMModelId = "AtomGradient/Qwen3.5-Chronos-0.8B-4bit"
    public static let defaultASRModelId = "AtomGradient/Qwen3-Chronos-ASR-0.6B"
    public static let defaultTTSModelId = "AtomGradient/Qwen3-Chronos-TTS-0.6B"
    public static let defaultV9rkFilename = "chronos_coupling.v9rk"

    public static let builtinCatalog: [ChronosModelCatalogEntry] = [
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-0.8B-4bit",
            modelSlug: "Qwen3.5-Chronos-0.8B-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-2B-4bit",
            modelSlug: "Qwen3.5-Chronos-2B-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-4B-4bit",
            modelSlug: "Qwen3.5-Chronos-4B-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3.5-Chronos-9B-4bit",
            modelSlug: "Qwen3.5-Chronos-9B-4bit",
            modality: "llm_vlm",
            requiredFiles: ["config.json", "tokenizer.json"],
            v9rkFilename: defaultV9rkFilename
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-ASR-0.6B",
            modelSlug: "Qwen3-Chronos-ASR-0.6B",
            modality: "asr",
            requiredFiles: ["config.json"],
            v9rkFilename: nil
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-ASR-0.6B",
            modelSlug: "Qwen3-Chronos-ASR-0.6B",
            modality: "asr",
            requiredFiles: ["config.json"],
            v9rkFilename: nil
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-TTS-0.6B",
            modelSlug: "Qwen3-Chronos-TTS-0.6B",
            modality: "tts",
            requiredFiles: ["config.json"],
            v9rkFilename: nil
        ),
        ChronosModelCatalogEntry(
            modelId: "AtomGradient/Qwen3-Chronos-TTS-0.6B",
            modelSlug: "Qwen3-Chronos-TTS-0.6B",
            modality: "tts",
            requiredFiles: ["config.json"],
            v9rkFilename: nil
        ),
    ]

    private static let legacySlugAliases: [String: String] = [
        "Qwen3.5-0.8B-4bit": "Qwen3.5-Chronos-0.8B-4bit",
        "Qwen3.5-2B-4bit": "Qwen3.5-Chronos-2B-4bit",
        "Qwen3.5-2B-VLM-4bit": "Qwen3.5-Chronos-2B-VLM-4bit",
        "Qwen3.5-4B-4bit": "Qwen3.5-Chronos-4B-4bit",
        "Qwen3.5-4B-VLM-4bit": "Qwen3.5-Chronos-4B-VLM-4bit",
        "Qwen3.5-9B-4bit": "Qwen3.5-Chronos-9B-4bit",
        "Qwen3-ASR-0.6B": "Qwen3-Chronos-ASR-0.6B",
        "Qwen3-ASR-0.6B-4bit": "Qwen3-Chronos-ASR-0.6B",
        "Qwen3-TTS-0.6B": "Qwen3-Chronos-TTS-0.6B",
        "Qwen3-TTS-0.6B-4bit": "Qwen3-Chronos-TTS-0.6B",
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

    public static func resolvePretrained(
        modelId: String = defaultLLMModelId,
        stagingDir: String? = nil,
        cacheDir: String? = nil,
        revision: String = "main",
        verifyChecksums: Bool = true
    ) throws -> ChronosResolvedModel {
        let fm = FileManager.default
        let env = ProcessInfo.processInfo.environment
        let entry = catalogEntry(for: modelId)
        let hfBase = env["CHRONOS_MODEL_BASE_URL"] ?? "https://huggingface.co/AtomGradient"
        let msBase = "https://modelscope.cn/models/AtomGradient"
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

        for root in stagingRoots {
            let rootURL = URL(fileURLWithPath: (root as NSString).expandingTildeInPath, isDirectory: true)
            candidateDirs.append(rootURL.appendingPathComponent(entry.modelSlug, isDirectory: true))
            let legacyLocal = entry.modelSlug
                .replacingOccurrences(of: "Qwen3.5-Chronos-", with: "Qwen3.5-")
                .replacingOccurrences(of: "Qwen3-Chronos-", with: "Qwen3-")
            if legacyLocal != entry.modelSlug {
                candidateDirs.append(rootURL.appendingPathComponent(legacyLocal, isDirectory: true))
            }
            candidateDirs.append(rootURL.appendingPathComponent(modelId, isDirectory: true))
            candidateDirs.append(rootURL)
        }

        // 3. Relative workspace `.local/staging/models/<slug>` walk-up from current working directory
        var walkURL = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true).standardizedFileURL
        for _ in 0..<6 {
            let relStage = walkURL
                .appendingPathComponent(".local/staging/models", isDirectory: true)
                .appendingPathComponent(entry.modelSlug, isDirectory: true)
            candidateDirs.append(relStage)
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

        let v9rkCandidate = finalDir.appendingPathComponent(entry.v9rkFilename ?? defaultV9rkFilename)
        let resolvedV9rk = fm.fileExists(atPath: v9rkCandidate.path) ? v9rkCandidate.path : nil

        return ChronosResolvedModel(
            modelId: entry.modelId,
            modelSlug: entry.modelSlug,
            modelDir: finalDir.path,
            weightsPath: weightsPath,
            v9rkPath: resolvedV9rk,
            verifiedFileHashes: verifiedHashes,
            huggingFaceURL: hfURL,
            modelScopeURL: msURL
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
