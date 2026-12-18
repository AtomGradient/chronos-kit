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
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.17/ChronosLearnKit.xcframework.zip",
            checksum: "b83f175536504a1190f8f67f68a536d210ff1fbc7cfb314cc4adeae9da3f596a"
        ),
        .binaryTarget(
            name: "ChronosInferC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.17/ChronosInferKit.xcframework.zip",
            checksum: "c1129e88a5a5c78aacbe98d1fc037adf2883bf9da37260a371c74ab457d9d2c7"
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
