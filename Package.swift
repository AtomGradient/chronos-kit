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
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.15/ChronosLearnKit.xcframework.zip",
            checksum: "1a6361c13bf59d5befd6172064704e91ad6b1cc811e15932113d9a065e234bec"
        ),
        .binaryTarget(
            name: "ChronosInferC",
            url: "https://github.com/AtomGradient/chronos-kit/releases/download/v0.6.15/ChronosInferKit.xcframework.zip",
            checksum: "476ae4c3996c1e6575150d35e005ece5652522dd970cd03bf908e7c943ea3be3"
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
