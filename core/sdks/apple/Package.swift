// swift-tools-version: 5.9
// SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
// Copyright (c) 2026 AtomGradient. All rights reserved.

import Foundation
import PackageDescription

let env = ProcessInfo.processInfo.environment

func makeBinaryTarget(
    name: String,
    localPath: String,
    urlEnvKey: String,
    checksumEnvKey: String
) -> Target {
    if let remoteURL = env[urlEnvKey],
       let checksum = env[checksumEnvKey],
       !remoteURL.isEmpty,
       !checksum.isEmpty {
        return .binaryTarget(name: name, url: remoteURL, checksum: checksum)
    }
    return .binaryTarget(name: name, path: localPath)
}

let package = Package(
    name: "ChronosAppleSDK",
    platforms: [
        .macOS(.v14),
        .iOS("18.0"),
        .watchOS(.v10),
    ],
    products: [
        // Standalone continual-learning SDK (`H/C` cognition + `ChronosMemory`, macOS / iOS / watchOS, ~1.5 MiB, zero inference dependency)
        .library(name: "ChronosLearnKit", targets: ["ChronosLearnKit"]),
        // Standalone 4-modality inference SDK (`LLM / VLM / ASR / TTS` + `captureDualHidden` + `fromPretrained`, macOS / iOS)
        .library(name: "ChronosInferKit", targets: ["ChronosInferKit"]),
        // Unified continual-learning + inference DX target (`ChronosBrain`, macOS / iOS)
        .library(name: "ChronosKit", targets: ["ChronosKit"]),
    ],
    targets: [
        makeBinaryTarget(
            name: "ChronosLearnC",
            localPath: "ChronosLearnKit.xcframework",
            urlEnvKey: "CHRONOS_SPM_LEARN_XCFRAMEWORK_URL",
            checksumEnvKey: "CHRONOS_SPM_LEARN_XCFRAMEWORK_CHECKSUM"
        ),
        makeBinaryTarget(
            name: "ChronosInferC",
            localPath: "ChronosInferKit.xcframework",
            urlEnvKey: "CHRONOS_SPM_INFER_XCFRAMEWORK_URL",
            checksumEnvKey: "CHRONOS_SPM_INFER_XCFRAMEWORK_CHECKSUM"
        ),
        .target(
            name: "ChronosLearnKit",
            dependencies: ["ChronosLearnC"],
            path: "ChronosLearnKit",
            exclude: ["Tests"],
            linkerSettings: [
                .linkedLibrary("c++"),
                .linkedFramework("Accelerate"),
                .linkedFramework("Foundation"),
                .linkedFramework("Security", .when(platforms: [.macOS, .iOS, .watchOS])),
            ]
        ),
        .target(
            name: "ChronosInferKit",
            dependencies: [
                .target(name: "ChronosInferC", condition: .when(platforms: [.macOS, .iOS])),
            ],
            path: "ChronosInferKit",
            exclude: ["Brain", "Tests"],
            linkerSettings: [
                .linkedLibrary("c++", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("Accelerate", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("CoreFoundation", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("CoreGraphics", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("Foundation", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("ImageIO", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("Metal", .when(platforms: [.macOS, .iOS])),
                .linkedFramework("QuartzCore", .when(platforms: [.macOS, .iOS])),
            ]
        ),
        .target(
            name: "ChronosKit",
            dependencies: [
                "ChronosLearnKit",
                .target(name: "ChronosInferKit", condition: .when(platforms: [.macOS, .iOS])),
            ],
            path: "ChronosInferKit/Brain"
        ),
        .testTarget(
            name: "ChronosAppleSDKTests",
            dependencies: [
                "ChronosLearnKit",
                .target(name: "ChronosInferKit", condition: .when(platforms: [.macOS, .iOS])),
                .target(name: "ChronosKit", condition: .when(platforms: [.macOS, .iOS])),
            ],
            path: "ChronosInferKit/Tests"
        ),
    ]
)
