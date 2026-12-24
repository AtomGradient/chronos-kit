// swift-tools-version: 5.9
// SPDX-License-Identifier: Apache-2.0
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
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.7.0/ChronosLearnKit.xcframework.zip",
            checksum: "8f6e0826f9ed86e5f725258b081e852229185f338a1278acd0d15a597395b0ef"
        ),
        .binaryTarget(
            name: "ChronosInferC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.7.0/ChronosInferKit.xcframework.zip",
            checksum: "43f1ea1af4ceea49344082998c47258cb8611c1272278779cf0b974ee3298770"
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
