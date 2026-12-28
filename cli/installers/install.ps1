# SPDX-License-Identifier: LicenseRef-MITNC-1.1-NoClaude
# Copyright (c) 2026 AtomGradient. All rights reserved.
#
# Canonical static Windows x86_64 installer for Chronos C/C++ SDK (`chronos_learn.dll` +
# `chronos_infer.dll`) and `chronos-cli.exe` (`v0.8.0`).
#
# Install from the latest GitHub Release
#   irm https://github.com/AtomGradient/chronos-kit/releases/latest/download/install.ps1 | iex
#
# Offline air-gapped / local release directory override:
#   $env:CHRONOS_RELEASE_DIR = "C:\path\to\github-releases"; .\install.ps1 -InstallDir "C:\chronos"
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -FromDir "C:\path\to\github-releases" -InstallDir "C:\chronos"

[CmdletBinding()]
param(
    [string]$FromDir = $env:CHRONOS_RELEASE_DIR,
    [Alias("Prefix")]
    [string]$InstallDir = $(if ($env:CHRONOS_INSTALL_DIR) { $env:CHRONOS_INSTALL_DIR } elseif ($env:CHRONOS_PREFIX) { $env:CHRONOS_PREFIX } else { "" }),
    [string]$Version = $(if ($env:CHRONOS_VERSION) { $env:CHRONOS_VERSION } else { "0.8.0" }),
    [string]$BaseUrl = $env:CHRONOS_RELEASE_BASE_URL,
    [string]$Platform = $(if ($env:CHRONOS_PLATFORM) { $env:CHRONOS_PLATFORM } else { "windows-x86_64" })
)

$ErrorActionPreference = "Stop"

if ($Version.StartsWith("v")) {
    $Version = $Version.Substring(1)
}
if ($Version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$') {
    throw "chronos-install: invalid semantic version '$Version'"
}
if ($Platform -cne "windows-x86_64") {
    throw "chronos-install: unsupported Windows platform '$Platform' (expected windows-x86_64)"
}

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $userBase = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } elseif ($HOME) { $HOME } else { $env:USERPROFILE }
    if ([string]::IsNullOrWhiteSpace($userBase)) {
        throw "chronos-install: cannot determine user home directory; specify -InstallDir <dir>"
    }
    $InstallDir = Join-Path $userBase "Chronos"
}

if ([string]::IsNullOrWhiteSpace($BaseUrl)) {
    $BaseUrl = "https://github.com/AtomGradient/chronos-kit/releases/download/v$Version"
} else {
    $BaseUrl = $BaseUrl.TrimEnd('/')
}

$ArchiveName = "chronos-sdk-cli-v$Version-$Platform.zip"
$SumsName = "SHA256SUMS.txt"

function Invoke-ChronosDownload([string]$Url, [string]$OutFile) {
    if (-not ($Url.StartsWith("https://") -or $Url.StartsWith("http://127.0.0.1:") -or $Url.StartsWith("http://localhost:"))) {
        throw "chronos-install: refusing non-HTTPS download URL '$Url'"
    }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing -TimeoutSec 120
}

$TmpWork = Join-Path ([System.IO.Path]::GetTempPath()) ("chronos-install-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TmpWork -Force | Out-Null

try {
    $ArchivePath = Join-Path $TmpWork $ArchiveName
    $SumsPath = Join-Path $TmpWork $SumsName

    if (-not [string]::IsNullOrWhiteSpace($FromDir)) {
        if (-not (Test-Path -LiteralPath $FromDir -PathType Container)) {
            throw "chronos-install: local release directory not found: $FromDir"
        }
        $LocalSums = Join-Path $FromDir $SumsName
        $LocalArchive = Join-Path $FromDir $ArchiveName
        if (-not (Test-Path -LiteralPath $LocalSums -PathType Leaf)) {
            throw "chronos-install: missing $SumsName in $FromDir"
        }
        if (-not (Test-Path -LiteralPath $LocalArchive -PathType Leaf)) {
            throw "chronos-install: missing $ArchiveName in $FromDir"
        }
        Copy-Item -LiteralPath $LocalSums -Destination $SumsPath -Force
        Copy-Item -LiteralPath $LocalArchive -Destination $ArchivePath -Force
    } else {
        Invoke-ChronosDownload "$BaseUrl/$SumsName" $SumsPath
        Invoke-ChronosDownload "$BaseUrl/$ArchiveName" $ArchivePath
    }

    $ExpectedSha = $null
    foreach ($line in (Get-Content -LiteralPath $SumsPath -Encoding UTF8)) {
        $trimmed = $line.Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed)) { continue }
        $parts = $trimmed -split '\s+', 2
        if ($parts.Count -lt 2) { continue }
        $candHash = $parts[0].ToLowerInvariant()
        $candFile = $parts[1].TrimStart('*').Replace('\', '/')
        $candLeaf = [System.IO.Path]::GetFileName($candFile)
        if ($candFile -ceq $ArchiveName -or $candLeaf -ceq $ArchiveName) {
            $ExpectedSha = $candHash
            break
        }
    }

    if ([string]::IsNullOrWhiteSpace($ExpectedSha) -or ($ExpectedSha -notmatch '^[0-9a-f]{64}$')) {
        throw "chronos-install: entry for $ArchiveName missing or malformed in $SumsName"
    }

    $ActualSha = (Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualSha -cne $ExpectedSha) {
        throw "chronos-install: SHA-256 verification FAILED for $ArchiveName (expected $ExpectedSha, got $ActualSha)"
    }

    $ExtractDir = Join-Path $TmpWork "extracted"
    New-Item -ItemType Directory -Path $ExtractDir -Force | Out-Null
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $ExtractDir -Force

    $SrcRoot = $ExtractDir
    if (-not (Test-Path -LiteralPath (Join-Path $SrcRoot "bin\chronos-cli.exe") -PathType Leaf)) {
        foreach ($sub in (Get-ChildItem -LiteralPath $ExtractDir -Directory)) {
            if (Test-Path -LiteralPath (Join-Path $sub.FullName "bin\chronos-cli.exe") -PathType Leaf) {
                $SrcRoot = $sub.FullName
                break
            }
        }
    }

    $RequiredFiles = @(
        "bin\chronos-cli.exe",
        "include\chronos_learn.h",
        "include\chronos_infer.h",
        "lib\pkgconfig\chronos-learn.pc",
        "lib\pkgconfig\chronos-infer.pc"
    )
    foreach ($req in $RequiredFiles) {
        $p = Join-Path $SrcRoot $req
        if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {
            throw "chronos-install: incomplete Windows SDK/CLI bundle (missing $req)"
        }
    }

    $DstBin = Join-Path $InstallDir "bin"
    $DstLib = Join-Path $InstallDir "lib"
    $DstPkg = Join-Path $DstLib "pkgconfig"
    $DstInc = Join-Path $InstallDir "include"
    foreach ($d in @($DstBin, $DstLib, $DstPkg, $DstInc)) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
    }

    Get-ChildItem -LiteralPath (Join-Path $SrcRoot "bin") -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $DstBin $_.Name) -Force
    }
    Get-ChildItem -LiteralPath (Join-Path $SrcRoot "include") -Filter "*.h" -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $DstInc $_.Name) -Force
    }
    Get-ChildItem -LiteralPath (Join-Path $SrcRoot "lib") -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $DstLib $_.Name) -Force
    }
    Copy-Item -LiteralPath (Join-Path $SrcRoot "lib\pkgconfig\chronos-learn.pc") -Destination (Join-Path $DstPkg "chronos-learn.pc") -Force
    Copy-Item -LiteralPath (Join-Path $SrcRoot "lib\pkgconfig\chronos-infer.pc") -Destination (Join-Path $DstPkg "chronos-infer.pc") -Force

    Write-Host "Chronos v$Version ($Platform) installed to $InstallDir"
    Write-Host "  CLI:        $DstBin\chronos-cli.exe"
    Write-Host "  Libraries:  $DstLib"
    Write-Host "  Headers:    $DstInc"
    Write-Host "  pkg-config: $DstPkg"
} finally {
    if (Test-Path -LiteralPath $TmpWork) {
        Remove-Item -LiteralPath $TmpWork -Recurse -Force -ErrorAction SilentlyContinue
    }
}
