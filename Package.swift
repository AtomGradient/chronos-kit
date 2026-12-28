// swift-tools-version: 5.9
// SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
// Copyright (c) 2026 AtomGradient. All rights reserved.

import PackageDescription

let package = Package(
    name: "ChronosAppleSDK",
    platforms: [
        .macOS(.v14),
        .iOS("18.0"),
        .watchOS(.v10),
    ],
    products: [
        .library(name: "ChronosLearnKit", targets: ["ChronosLearnKit"]),
        .library(name: "ChronosInferKit", targets: ["ChronosInferKit"]),
        .library(name: "ChronosKit", targets: ["ChronosKit"]),
    ],
    targets: [
        .binaryTarget(
            name: "ChronosLearnC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.8.0/ChronosLearnKit.xcframework.zip",
            checksum: "da841931ed745bbe4bea9a8930e450c77100871372c3fd4c8a2bbd41c1ae6814"
        ),
        .binaryTarget(
            name: "ChronosInferC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.8.0/ChronosInferKit.xcframework.zip",
            checksum: "88f7f5253c24dd5ce4d9381e45ac2e30b406ec343299a87cbc0434071ab1fc91"
        ),
        .target(
            name: "ChronosLearnKit",
            dependencies: ["ChronosLearnC"],
            path: "core/sdks/apple/ChronosLearnKit",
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
            path: "core/sdks/apple/ChronosInferKit",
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
            path: "core/sdks/apple/ChronosInferKit/Brain"
        ),
    ]
)
