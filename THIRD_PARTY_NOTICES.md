# Third-Party Notices & Native Binary Distribution Terms

## 1. Scope of Open-Source License vs. Compiled Native Binaries

- **Public Thin SDK Wrappers & Public C ABI Headers (`Apache-2.0`)**:
  The Python (`chronos-learn`, `chronos-infer`, `v9_runtime`), Apple SwiftPM
  (`ChronosLearnKit`, `ChronosInferKit`, `Package.swift`), and cross-language
  thin SDK source wrappers, along with the public C ABI headers
  (`chronos_learn.h`, `chronos_infer.h`, `edge_native_infer.h`, and public
  multimodal headers), are licensed under the Apache License, Version 2.0
  (see `LICENSE`).
- **Compiled Native Binary Libraries (`libchronos_learn` / `libchronos_infer`)**:
  Prebuilt compiled native libraries (`.dylib`, `.so`, `.dll`, `.xcframework`)
  distributed inside official Chronos SDK releases, PyPI wheels, and SwiftPM
  binary targets are copyright (c) 2026 AtomGradient. They are provided in
  compiled binary form for redistribution and integration via the published
  public C ABI without reverse engineering, decompilation, or extraction of
  proprietary continual-learning and kernel internals beyond rights granted by
  applicable law.

---

## 2. Third-Party Open-Source Components

Chronos native inference and tooling builds incorporate or interface with the
following third-party open-source components:

### MLX / Cmlx
- **Copyright**: Copyright (c) 2023-2026 Apple Inc.
- **License**: MIT License
- **Usage**: Apple Silicon Metal GPU execution kernels and tensor primitives
  linked inside Apple builds of `libchronos_infer`.

### metal-cpp
- **Copyright**: Copyright (c) Apple Inc.
- **License**: Apache License, Version 2.0
- **Usage**: C++ Metal framework header bindings for macOS/iOS builds.

### {fmt}
- **Copyright**: Copyright (c) 2012-present, Victor Zverovich and {fmt} contributors
- **License**: MIT License
- **Usage**: Internal formatting support inside C++20 Metal backend components.

### Intel OpenVINO Runtime
- **Copyright**: Copyright (c) Intel Corporation
- **License**: Apache License, Version 2.0
- **Usage**: Optional x86_64 CPU/GPU/NPU inference runtime interface for
  `libchronos_infer` LLM, ASR, and TTS pipelines on Windows and Linux.

### External Phase-1 Lockless Model Weights (Referenced, Not Bundled)
- **Qwen3.5 / Qwen3-ASR / Qwen3-TTS**:
  Copyright (c) Alibaba Cloud / Qwen Team, distributed separately under the
  Apache License, Version 2.0. Phase-1 SDK packages do not bundle model weights;
  `from_pretrained()` resolves external or locally staged weights alongside
  `.v9rk` coordinate bridges.
