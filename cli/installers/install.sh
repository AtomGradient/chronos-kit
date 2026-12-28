#!/bin/sh
# SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
# Copyright (c) 2026 AtomGradient. All rights reserved.
#
# Canonical static installer for Chronos C/C++ SDK (`libchronos_learn` +
# `libchronos_infer`) and `chronos-cli` (`v0.8.0`).
#
# Install from the latest GitHub Release
#   curl -fsSL https://github.com/AtomGradient/chronos-kit/releases/latest/download/install.sh | sh
#
# Offline air-gapped / local release directory override:
#   CHRONOS_RELEASE_DIR=/path/to/github-releases sh install.sh --prefix /path/to/prefix
#   sh install.sh --from-dir /path/to/github-releases --prefix /path/to/prefix

set -eu

DEFAULT_VERSION="0.8.0"
VERSION="${CHRONOS_VERSION:-$DEFAULT_VERSION}"
FROM_DIR="${CHRONOS_RELEASE_DIR:-}"
PREFIX_DIR="${CHRONOS_INSTALL_DIR:-${CHRONOS_PREFIX:-}}"
BASE_URL="${CHRONOS_RELEASE_BASE_URL:-}"
PLATFORM_OVERRIDE="${CHRONOS_PLATFORM:-}"

usage() {
  cat <<'EOF' >&2
Usage: install.sh [OPTIONS]

Install precompiled Chronos v0.8.0 C/C++ Dual SDK (lib/, include/, lib/pkgconfig/*.pc)
and zero-account chronos-cli after SHA-256 verification against SHA256SUMS.txt.

Options:
  --from-dir <dir>      Install offline from a local release asset directory
                        (also configurable via CHRONOS_RELEASE_DIR)
  --prefix <dir>        Target installation prefix (default: $HOME/.local)
                        (aliases: --install-dir, CHRONOS_INSTALL_DIR, CHRONOS_PREFIX)
  --install-dir <dir>   Alias for --prefix <dir>
  --version <semver>    Release version to install (default: 0.8.0)
  --base-url <url>      HTTPS release asset base URL override
  --platform <id>       Explicit platform override (macos-arm64|linux-x86_64|linux-x86_64-cuda|linux-arm64)
  -h, --help            Show this help text
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --from-dir)
      [ "$#" -ge 2 ] || { usage; exit 2; }
      FROM_DIR="$2"
      shift 2
      ;;
    --prefix|--install-dir)
      [ "$#" -ge 2 ] || { usage; exit 2; }
      PREFIX_DIR="$2"
      shift 2
      ;;
    --version)
      [ "$#" -ge 2 ] || { usage; exit 2; }
      VERSION="$2"
      shift 2
      ;;
    --base-url)
      [ "$#" -ge 2 ] || { usage; exit 2; }
      BASE_URL="$2"
      shift 2
      ;;
    --platform)
      [ "$#" -ge 2 ] || { usage; exit 2; }
      PLATFORM_OVERRIDE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'chronos-install: unknown option: %s\n' "$1" >&2
      usage
      exit 2
      ;;
  esac
done

VERSION="${VERSION#v}"
case "$VERSION" in
  [0-9]*.[0-9]*.[0-9]*) ;;
  *)
    printf 'chronos-install: invalid semantic version: %s\n' "$VERSION" >&2
    exit 2
    ;;
esac

detect_platform() {
  if [ -n "$PLATFORM_OVERRIDE" ]; then
    printf '%s\n' "$PLATFORM_OVERRIDE"
    return 0
  fi
  os_s="$(uname -s 2>/dev/null || printf 'unknown')"
  arch_m="$(uname -m 2>/dev/null || printf 'unknown')"
  case "${os_s}:${arch_m}" in
    Darwin:arm64|Darwin:aarch64) printf 'macos-arm64\n' ;;
    Linux:x86_64|Linux:amd64)    printf 'linux-x86_64\n' ;;
    Linux:aarch64|Linux:arm64)   printf 'linux-arm64\n' ;;
    *)
      printf 'chronos-install: unsupported platform %s/%s (supported: macos-arm64, linux-x86_64, linux-arm64)\n' "$os_s" "$arch_m" >&2
      exit 3
      ;;
  esac
}

PLATFORM_ID="$(detect_platform)"
case "$PLATFORM_ID" in
  macos-arm64|linux-x86_64|linux-x86_64-cuda|linux-arm64) ;;
  *)
    printf 'chronos-install: unsupported platform id: %s\n' "$PLATFORM_ID" >&2
    exit 3
    ;;
esac

if [ -z "$PREFIX_DIR" ]; then
  if [ -z "${HOME:-}" ]; then
    printf 'chronos-install: HOME is unset; specify --prefix <dir>\n' >&2
    exit 2
  fi
  PREFIX_DIR="${HOME}/.local"
fi

if [ -z "$BASE_URL" ]; then
  BASE_URL="https://github.com/AtomGradient/chronos-kit/releases/download/v${VERSION}"
else
  BASE_URL="${BASE_URL%/}"
fi

ARCHIVE_NAME="chronos-sdk-cli-v${VERSION}-${PLATFORM_ID}.tar.gz"
SUMS_NAME="SHA256SUMS.txt"

compute_sha256() {
  target_file="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$target_file" | awk '{print tolower($1)}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$target_file" | awk '{print tolower($1)}'
  elif command -v openssl >/dev/null 2>&1; then
    openssl dgst -sha256 "$target_file" | awk '{print tolower($NF)}'
  else
    printf 'chronos-install: missing sha256sum, shasum, or openssl\n' >&2
    exit 2
  fi
}

download_https() {
  src_url="$1"
  dst_file="$2"
  case "$src_url" in
    https://*|http://127.0.0.1:*|http://localhost:*) ;;
    *)
      printf 'chronos-install: refusing insecure non-HTTPS URL: %s\n' "$src_url" >&2
      exit 3
      ;;
  esac
  if command -v curl >/dev/null 2>&1; then
    case "$src_url" in
      https://*) curl --proto '=https' --tlsv1.2 -fsSL "$src_url" -o "$dst_file" ;;
      *)         curl -fsSL "$src_url" -o "$dst_file" ;;
    esac
  elif command -v wget >/dev/null 2>&1; then
    case "$src_url" in
      https://*) wget --https-only -q -O "$dst_file" "$src_url" ;;
      *)         wget -q -O "$dst_file" "$src_url" ;;
    esac
  else
    printf 'chronos-install: missing curl or wget for download\n' >&2
    exit 2
  fi
}

TMP_WORK="$(mktemp -d "${TMPDIR:-/tmp}/chronos-install.XXXXXX")"
cleanup() {
  rm -rf "$TMP_WORK"
}
trap cleanup EXIT INT TERM

ARCHIVE_PATH="${TMP_WORK}/${ARCHIVE_NAME}"
SUMS_PATH="${TMP_WORK}/${SUMS_NAME}"

if [ -n "$FROM_DIR" ]; then
  if [ ! -d "$FROM_DIR" ]; then
    printf 'chronos-install: local release directory not found: %s\n' "$FROM_DIR" >&2
    exit 4
  fi
  if [ ! -f "${FROM_DIR}/${SUMS_NAME}" ]; then
    printf 'chronos-install: missing %s in %s\n' "$SUMS_NAME" "$FROM_DIR" >&2
    exit 4
  fi
  if [ ! -f "${FROM_DIR}/${ARCHIVE_NAME}" ]; then
    printf 'chronos-install: missing %s in %s\n' "$ARCHIVE_NAME" "$FROM_DIR" >&2
    exit 4
  fi
  cp "${FROM_DIR}/${SUMS_NAME}" "$SUMS_PATH"
  cp "${FROM_DIR}/${ARCHIVE_NAME}" "$ARCHIVE_PATH"
else
  download_https "${BASE_URL}/${SUMS_NAME}" "$SUMS_PATH"
  download_https "${BASE_URL}/${ARCHIVE_NAME}" "$ARCHIVE_PATH"
fi

EXPECTED_SHA="$(awk -v target="$ARCHIVE_NAME" '
  NF >= 2 {
    fname = $2
    sub(/^\*/, "", fname)
    sub(/^\.\//, "", fname)
    n = split(fname, parts, "/")
    if (fname == target || parts[n] == target) {
      print tolower($1)
      exit
    }
  }
' "$SUMS_PATH")"

case "$EXPECTED_SHA" in
  [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
  *)
    printf 'chronos-install: entry for %s missing or malformed in %s\n' "$ARCHIVE_NAME" "$SUMS_NAME" >&2
    exit 5
    ;;
esac

ACTUAL_SHA="$(compute_sha256 "$ARCHIVE_PATH")"
if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
  printf 'chronos-install: SHA-256 verification FAILED for %s\n  expected: %s\n  actual:   %s\n' "$ARCHIVE_NAME" "$EXPECTED_SHA" "$ACTUAL_SHA" >&2
  exit 6
fi

STAGE_EXTRACT="${TMP_WORK}/extracted"
mkdir -p "$STAGE_EXTRACT"
tar -xzf "$ARCHIVE_PATH" -C "$STAGE_EXTRACT"

# Support either flat archive root or single top-level directory root
SRC_ROOT="$STAGE_EXTRACT"
if [ ! -f "${SRC_ROOT}/bin/chronos-cli" ]; then
  for sub in "${STAGE_EXTRACT}"/*; do
    if [ -d "$sub" ] && [ -f "${sub}/bin/chronos-cli" ]; then
      SRC_ROOT="$sub"
      break
    fi
  done
fi

for req in \
  "bin/chronos-cli" \
  "include/chronos_learn.h" \
  "include/chronos_infer.h" \
  "lib/pkgconfig/chronos-learn.pc" \
  "lib/pkgconfig/chronos-infer.pc"
do
  if [ ! -f "${SRC_ROOT}/${req}" ]; then
    printf 'chronos-install: incomplete SDK/CLI bundle (missing %s)\n' "$req" >&2
    exit 7
  fi
done

mkdir -p "${PREFIX_DIR}/bin" "${PREFIX_DIR}/lib/pkgconfig" "${PREFIX_DIR}/include"

cp "${SRC_ROOT}/bin/chronos-cli" "${PREFIX_DIR}/bin/chronos-cli"
chmod 0755 "${PREFIX_DIR}/bin/chronos-cli"

for hdr in "${SRC_ROOT}/include/"*.h; do
  [ -f "$hdr" ] || continue
  cp "$hdr" "${PREFIX_DIR}/include/"
done

for libf in "${SRC_ROOT}/lib/"*; do
  [ -e "$libf" ] || continue
  if [ -d "$libf" ]; then
    continue
  fi
  cp -P "$libf" "${PREFIX_DIR}/lib/"
done

cp "${SRC_ROOT}/lib/pkgconfig/chronos-learn.pc" "${PREFIX_DIR}/lib/pkgconfig/chronos-learn.pc"
cp "${SRC_ROOT}/lib/pkgconfig/chronos-infer.pc" "${PREFIX_DIR}/lib/pkgconfig/chronos-infer.pc"

printf 'Chronos v%s (%s) installed to %s\n' "$VERSION" "$PLATFORM_ID" "$PREFIX_DIR"
printf '  CLI:        %s/bin/chronos-cli\n' "$PREFIX_DIR"
printf '  Libraries:  %s/lib\n' "$PREFIX_DIR"
printf '  Headers:    %s/include\n' "$PREFIX_DIR"
printf '  pkg-config: PKG_CONFIG_PATH="%s/lib/pkgconfig" pkg-config --cflags --libs chronos-learn chronos-infer\n' "$PREFIX_DIR"
