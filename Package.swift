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
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.16/ChronosLearnKit.xcframework.zip",
            checksum: "e5c00c4c0d2f24c0f3b5dc59ebc06c9e4d13dd247ffcb9bfe34258931f05b0e8"
        ),
        .binaryTarget(
            name: "ChronosInferC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.16/ChronosInferKit.xcframework.zip",
            checksum: "8d207ed9ead3eea794d0d46b86bb70a0e5158d4fe19f97297b943ecb63a2845f"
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
