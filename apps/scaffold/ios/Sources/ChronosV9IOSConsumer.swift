import Darwin
import Foundation
import Security

@main
struct ChronosV9IOSConsumer {
    private static func preparePrivateRunDir(rawWorkDir: String) throws -> URL {
        let fm = FileManager.default
        let callerURL = URL(fileURLWithPath: rawWorkDir, isDirectory: true)
        var st = stat()
        let lstRc = callerURL.path.withCString { lstat($0, &st) }
        if lstRc == 0 {
            let modeType = st.st_mode & S_IFMT
            if modeType == S_IFLNK || modeType != S_IFDIR {
                throw NSError(
                    domain: "IOSConsumer",
                    code: 10,
                    userInfo: [NSLocalizedDescriptionKey: "Refusing non-directory or symlink --work-dir: \(callerURL.path)"]
                )
            }
        } else {
            try fm.createDirectory(at: callerURL, withIntermediateDirectories: true)
        }
        let runURL = callerURL.appendingPathComponent("chronos-run-\(UUID().uuidString)", isDirectory: true)
        try fm.createDirectory(
            at: runURL,
            withIntermediateDirectories: false,
            attributes: [.posixPermissions: NSNumber(value: Int16(0o700))]
        )
        _ = runURL.path.withCString { chmod($0, mode_t(0o700)) }
        var runSt = stat()
        guard runURL.path.withCString({ lstat($0, &runSt) }) == 0,
              (runSt.st_mode & 0o777) == 0o700 else {
            throw NSError(
                domain: "IOSConsumer",
                code: 11,
                userInfo: [NSLocalizedDescriptionKey: "Failed to enforce 0700 mode on private run directory"]
            )
        }
        return runURL
    }

    static func main() {
        var contractPath = ""
        var workDir = ""
        var outputPath = ""
        var bundledFixturePath = ""
        var isAppBundleRun = false

        let args = CommandLine.arguments
        var idx = 1
        while idx < args.count {
            switch args[idx] {
            case "--contract":
                idx += 1
                if idx < args.count { contractPath = args[idx] }
            case "--work-dir":
                idx += 1
                if idx < args.count { workDir = args[idx] }
            case "--output":
                idx += 1
                if idx < args.count { outputPath = args[idx] }
            default:
                break
            }
            idx += 1
        }

        if contractPath.isEmpty,
           workDir.isEmpty,
           outputPath.isEmpty,
           let bundledContract = Bundle.main.path(forResource: "chronos_v9_version_contract", ofType: "json"),
           let bundledFx = Bundle.main.path(forResource: "slice_a6_b1_lease_vectors", ofType: "json") {
            let fm = FileManager.default
            let appSup = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            let docs = fm.urls(for: .documentDirectory, in: .userDomainMask)[0]
            contractPath = bundledContract
            bundledFixturePath = bundledFx
            workDir = appSup.appendingPathComponent("chronos_ios_consumer_work", isDirectory: true).path
            outputPath = docs.appendingPathComponent("chronos_ios_consumer_smoke.json").path
            isAppBundleRun = true
        }

        guard !contractPath.isEmpty, !workDir.isEmpty, !outputPath.isEmpty else {
            FileHandle.standardError.write(
                Data("Usage: ChronosV9IOSConsumer --learn-only --contract <file> --work-dir <dir> --output <json>\n".utf8)
            )
            exit(2)
        }

        let fm = FileManager.default
        do {
            let rootURL = try preparePrivateRunDir(rawWorkDir: workDir)
            defer {
                try? fm.removeItem(at: rootURL)
            }

            let contractJSON = try String(contentsOfFile: contractPath, encoding: .utf8)
            guard ChronosV9Session.validateVersionManifestJSON(contractJSON) == 0 else {
                throw NSError(domain: "IOSConsumer", code: 1, userInfo: [NSLocalizedDescriptionKey: "version contract failed"])
            }

            let ksPath = rootURL.appendingPathComponent("ks/ios_owner.v9ks").path
            let ks1 = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                serviceDomain: "com.atomgradient.scaffold.ios",
                accountAlias: "owner_default",
                fallbackKeystoreFile: ksPath
            )
            let ks2 = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                serviceDomain: "com.atomgradient.scaffold.ios",
                accountAlias: "owner_default",
                fallbackKeystoreFile: ksPath
            )
            guard ks1.ownerKeyHex.count == 64, ks1.ownerKeyHex == ks2.ownerKeyHex else {
                throw NSError(domain: "IOSConsumer", code: 2, userInfo: [NSLocalizedDescriptionKey: "keystore roundtrip mismatch"])
            }
            _ = ksPath.withCString { chmod($0, mode_t(0o644)) }
            var badPermCode = 0
            do {
                _ = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                    serviceDomain: "com.atomgradient.scaffold.ios",
                    accountAlias: "owner_default",
                    fallbackKeystoreFile: ksPath
                )
            } catch let err as NSError {
                badPermCode = err.code
            }
            _ = ksPath.withCString { chmod($0, mode_t(0o600)) }
            guard badPermCode == -403 else {
                throw NSError(domain: "IOSConsumer", code: 20, userInfo: nil)
            }

            var badLabelCode = 0
            do {
                _ = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                    serviceDomain: "../bad",
                    accountAlias: "owner_default",
                    fallbackKeystoreFile: ksPath
                )
            } catch let err as NSError {
                badLabelCode = err.code
            }
            guard badLabelCode == -1 else {
                throw NSError(domain: "IOSConsumer", code: 21, userInfo: nil)
            }

            var hardwareKeychainProvider = ks1.providerLabel
            if isAppBundleRun {
                let kcService = "com.atomgradient.scaffold.ios.keychain"
                let kcAccount = "owner_smoke_ephemeral"
                let delQuery: [String: Any] = [
                    kSecClass as String: kSecClassGenericPassword,
                    kSecAttrService as String: kcService,
                    kSecAttrAccount as String: kcAccount,
                ]
                _ = SecItemDelete(delQuery as CFDictionary)
                defer {
                    _ = SecItemDelete(delQuery as CFDictionary)
                }
                let kc1 = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                    serviceDomain: kcService,
                    accountAlias: kcAccount,
                    fallbackKeystoreFile: nil
                )
                let kc2 = try ChronosV9Session.getOrCreateOsOwnerKeyHex(
                    serviceDomain: kcService,
                    accountAlias: kcAccount,
                    fallbackKeystoreFile: nil
                )
                guard kc1.ownerKeyHex.count == 64, kc1.ownerKeyHex == kc2.ownerKeyHex else {
                    throw NSError(domain: "IOSConsumer", code: 22, userInfo: nil)
                }
                hardwareKeychainProvider = kc1.providerLabel
            }

            let devA = try ChronosV9Session.generateDeviceIdentityJSON(
                signingSuite: "Ed25519",
                kemSuite: "DHKEM-X25519-HKDF-SHA256"
            )
            let devB = try ChronosV9Session.generateDeviceIdentityJSON(
                signingSuite: "Ed25519",
                kemSuite: "DHKEM-X25519-HKDF-SHA256"
            )
            let p256Id = try ChronosV9Session.generateDeviceIdentityJSON(
                signingSuite: "ECDSA-P256-SHA256",
                kemSuite: "DHKEM-P256-HKDF-SHA256"
            )
            let devAPub = (try JSONSerialization.jsonObject(with: Data(devA.publicIdentityJSON.utf8)) as? [String: Any]) ?? [:]
            let devBPub = (try JSONSerialization.jsonObject(with: Data(devB.publicIdentityJSON.utf8)) as? [String: Any]) ?? [:]
            let p256Pub = (try JSONSerialization.jsonObject(with: Data(p256Id.publicIdentityJSON.utf8)) as? [String: Any]) ?? [:]
            let devASha = (devAPub["signing_pubkey_sha256"] as? String) ?? ""
            let devAB64 = (devAPub["signing_pubkey_b64url"] as? String) ?? ""
            let devBSha = (devBPub["signing_pubkey_sha256"] as? String) ?? ""
            let p256SigB64 = (p256Pub["signing_pubkey_b64url"] as? String) ?? ""
            let p256KemB64 = (p256Pub["kem_pubkey_b64url"] as? String) ?? ""

            let projKey = "proj-ios-scaffold"
            let sketchKey = "sketch-ios-scaffold"
            var lastVerId = ""
            var lastGen = 0

            // Default (1024x256) and non-default (512x128) dimensions
            let dims: [(Int32, Int32)] = [(1024, 256), (512, 128)]
            for (dRaw, dModel) in dims {
                let sub = rootURL.appendingPathComponent("dim_\(dRaw)", isDirectory: true)
                let stateA = sub.appendingPathComponent("state_a").path
                let stateB = sub.appendingPathComponent("state_b").path

                do {
                    let sA = ChronosV9Session(
                        dRaw: dRaw, dModel: dModel,
                        projectionKey: projKey, sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex, preferMetal: false
                    )
                    _ = try sA.openOrRecoverStateDir(stateDir: stateA, allowRollback: false)
                    let tx1 = try sA.transactLearnEvent(
                        stateDir: stateA,
                        source: "owner",
                        timestampISO: "2026-11-19T06:00:00Z",
                        topic: "flight_gate",
                        text: "Flight NH108 boarding gate is C38."
                    )
                    guard tx1.committed != 0 else {
                        throw NSError(domain: "IOSConsumer", code: 3, userInfo: nil)
                    }
                    let zeroPlan = sA.routeQueryCapsule(query: "2 + 2 = ?")
                    guard zeroPlan.routedCount == 0 else {
                        throw NSError(domain: "IOSConsumer", code: 31, userInfo: nil)
                    }
                }

                let staged: (stagedSummaryJSON: String, signedManifestJSON: String)
                let verId: String
                let hotCt: Data
                let coldCt: Data
                do {
                    let syncA = try ChronosV9SyncClient(
                        syncStoreDir: sub.appendingPathComponent("sync_a").path,
                        configJSON: "{\"space_id\":\"spc_iosscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_iosscaffa0123456789a\",\"device_signing_pubkey_sha256\":\"\(devASha)\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}"
                    )
                    defer { syncA.close() }
                    staged = try syncA.stageLocal(
                        activeStateDir: stateA,
                        dRaw: dRaw,
                        dModel: dModel,
                        projectionKey: projKey,
                        sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex,
                        issuedAtUnixSec: 1795000100,
                        deviceSigningPrivHex: devA.signingPrivHex
                    )
                    let sumObj = (try JSONSerialization.jsonObject(with: Data(staged.stagedSummaryJSON.utf8)) as? [String: Any]) ?? [:]
                    verId = (sumObj["version_id"] as? String) ?? ""
                    lastVerId = verId
                    let idemKey = (sumObj["idempotency_key"] as? String) ?? ""
                    let intentSha = (sumObj["intent_sha256"] as? String) ?? ""
                    hotCt = try Data(contentsOf: URL(fileURLWithPath: (sumObj["staged_hot_path"] as? String) ?? ""))
                    coldCt = try Data(contentsOf: URL(fileURLWithPath: (sumObj["staged_cold_path"] as? String) ?? ""))

                    let receipt = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,\"space_id\":\"spc_iosscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"version_id\":\"\(verId)\",\"receipt_id\":\"rcp_iosscaff0123456789ab\",\"transaction_id\":\"txn_iosscaff0123456789ab\",\"idempotency_key\":\"\(idemKey)\",\"intent_sha256\":\"\(intentSha)\",\"disposition\":\"advanced_head\",\"head_version_id\":\"\(verId)\",\"used_ciphertext_bytes\":\(hotCt.count + coldCt.count),\"committed_at\":1795000105}"
                    let applyOut = try syncA.applyReceiptJSON(
                        commitReceiptJSON: receipt,
                        dRaw: dRaw,
                        dModel: dModel,
                        projectionKey: projKey,
                        sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex
                    )
                    guard applyOut.contains("\"advanced_head\":true") else {
                        throw NSError(domain: "IOSConsumer", code: 32, userInfo: nil)
                    }
                }

                do {
                    let syncB = try ChronosV9SyncClient(
                        syncStoreDir: sub.appendingPathComponent("sync_b").path,
                        configJSON: "{\"space_id\":\"spc_iosscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_iosscaffb0123456789a\",\"device_signing_pubkey_sha256\":\"\(devBSha)\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}"
                    )
                    defer { syncB.close() }
                    let restoreOut = try syncB.restoreRemote(
                        generationManifestJSON: staged.signedManifestJSON,
                        hotCiphertext: hotCt,
                        coldCiphertext: coldCt,
                        dRaw: dRaw,
                        dModel: dModel,
                        projectionKey: projKey,
                        sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex,
                        targetStateDir: stateB,
                        trustedIssuerPubkeySHA256: devASha,
                        trustedIssuerPubkeyB64url: devAB64
                    )
                    guard restoreOut.contains(verId) else {
                        throw NSError(domain: "IOSConsumer", code: 4, userInfo: nil)
                    }
                }

                do {
                    let sB = ChronosV9Session(
                        dRaw: dRaw, dModel: dModel,
                        projectionKey: projKey, sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex, preferMetal: false
                    )
                    _ = try sB.openOrRecoverStateDir(stateDir: stateB, allowRollback: false)
                    let cap1 = sB.routeQueryCapsule(query: "What is Flight NH108 boarding gate?")
                    guard cap1.capsule.contains("C38") else {
                        throw NSError(domain: "IOSConsumer", code: 5, userInfo: nil)
                    }
                    let tx2 = try sB.transactLearnEvent(
                        stateDir: stateB,
                        source: "owner",
                        timestampISO: "2026-11-19T06:10:00Z",
                        topic: "hotel_room",
                        text: "Hotel check-in suite is 1904."
                    )
                    guard tx2.committed != 0 else {
                        throw NSError(domain: "IOSConsumer", code: 51, userInfo: nil)
                    }
                    lastGen = Int(tx2.generation_id)
                    let cap2 = sB.routeQueryCapsule(query: "What is Hotel check-in suite?")
                    guard cap2.capsule.contains("1904") else {
                        throw NSError(domain: "IOSConsumer", code: 52, userInfo: nil)
                    }
                    let agentHandleJSON = try sB.mintPublicAgentHandle(
                        lineageId: "chronos-v9-lineage-v1",
                        generationId: tx2.generation_id,
                        taskNonce: "nonce_ios_scaffold"
                    )
                    guard agentHandleJSON.contains("\"chronos.v9.agent_public_handle.v1\""),
                          !agentHandleJSON.contains(ks1.ownerKeyHex),
                          !agentHandleJSON.contains("C38") else {
                        throw NSError(domain: "IOSConsumer", code: 6, userInfo: nil)
                    }
                    for badTok in ["\"B125\"", "-21.5", "021.5", "21."] {
                        let badEnv = "{\"schema\":\"chronos.cloud.model_unlock_envelope.v1\",\"contract_version\":\(badTok)}"
                        var ulErr = 0
                        do {
                            _ = try sB.applyModelUnlockEnvelopeP256(
                                envelopeJSON: badEnv,
                                platformKeyringJSON: "[]",
                                expectedProjectId: "prj_iosscaff0123456789ab",
                                expectedEnvironment: "live",
                                expectedDeviceId: "dev_iosp2560123456789abc",
                                expectedGrantId: "grt_iosscaff0123456789ab",
                                expectedReleaseId: "rls_iosscaff0123456789ab",
                                expectedModelId: "AtomGradient/Qwen3.5-0.8B-Chronos-4bit",
                                expectedModelSHA256: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                                deviceP256KemPrivHex: p256Id.kemPrivHex,
                                nowUnixSec: 1795000200
                            )
                        } catch let err as NSError {
                            ulErr = err.code
                        }
                        guard ulErr < 0 else {
                            throw NSError(domain: "IOSConsumer", code: 61, userInfo: nil)
                        }
                    }
                }

                // C-03 historical version delete staging + cross-instance outbox replay + quota watermark ack
                let syncACfg = "{\"space_id\":\"spc_iosscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"device_id\":\"dev_iosscaffa0123456789a\",\"device_signing_pubkey_sha256\":\"\(devASha)\",\"signature_suite\":\"Ed25519\",\"initial_key_generation\":1,\"space_quota_bytes\":536870912}"
                let syncAPath = sub.appendingPathComponent("sync_a").path
                let verId2: String
                let v2QuotaBytes: UInt64
                let delIdemKey: String
                let delIntentSha: String
                do {
                    let syncA2 = try ChronosV9SyncClient(syncStoreDir: syncAPath, configJSON: syncACfg)
                    defer { syncA2.close() }
                    let staged2 = try syncA2.stageLocal(
                        activeStateDir: stateB,
                        dRaw: dRaw,
                        dModel: dModel,
                        projectionKey: projKey,
                        sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex,
                        issuedAtUnixSec: 1795000110,
                        deviceSigningPrivHex: devA.signingPrivHex
                    )
                    let sum2Obj = (try JSONSerialization.jsonObject(with: Data(staged2.stagedSummaryJSON.utf8)) as? [String: Any]) ?? [:]
                    verId2 = (sum2Obj["version_id"] as? String) ?? ""
                    let idem2 = (sum2Obj["idempotency_key"] as? String) ?? ""
                    let intent2 = (sum2Obj["intent_sha256"] as? String) ?? ""
                    let hot2Bytes = (sum2Obj["hot_bytes"] as? Int) ?? 0
                    let cold2Bytes = (sum2Obj["cold_bytes"] as? Int) ?? 0
                    v2QuotaBytes = UInt64(hot2Bytes + cold2Bytes)
                    let totalBytes = hotCt.count + coldCt.count + hot2Bytes + cold2Bytes
                    let receipt2 = "{\"schema\":\"chronos.cloud.commit_receipt.v1\",\"contract_version\":1,\"space_id\":\"spc_iosscaff0123456789ab\",\"lineage_id\":\"chronos-v9-lineage-v1\",\"version_id\":\"\(verId2)\",\"receipt_id\":\"rcp_iosscaf20123456789ab\",\"transaction_id\":\"txn_iosscaf20123456789ab\",\"idempotency_key\":\"\(idem2)\",\"intent_sha256\":\"\(intent2)\",\"disposition\":\"advanced_head\",\"head_version_id\":\"\(verId2)\",\"used_ciphertext_bytes\":\(totalBytes),\"committed_at\":1795000115}"
                    let apply2Out = try syncA2.applyReceiptJSON(
                        commitReceiptJSON: receipt2,
                        dRaw: dRaw,
                        dModel: dModel,
                        projectionKey: projKey,
                        sketchKey: sketchKey,
                        ownerKey: ks1.ownerKeyHex
                    )
                    guard apply2Out.contains("\"advanced_head\":true") else {
                        throw NSError(domain: "IOSConsumer", code: 62, userInfo: nil)
                    }
                    let delJSON = try syncA2.stageDeleteJSON(versionId: verId)
                    let delObj = (try JSONSerialization.jsonObject(with: Data(delJSON.utf8)) as? [String: Any]) ?? [:]
                    delIdemKey = (delObj["idempotency_key"] as? String) ?? ""
                    delIntentSha = (delObj["intent_sha256"] as? String) ?? ""
                    guard (delObj["version_id"] as? String) == verId,
                          (delObj["replayed_from_outbox"] as? Bool) == false,
                          delIdemKey.hasPrefix("idem_del_") else {
                        throw NSError(domain: "IOSConsumer", code: 63, userInfo: nil)
                    }
                }

                do {
                    let syncA3 = try ChronosV9SyncClient(syncStoreDir: syncAPath, configJSON: syncACfg)
                    defer { syncA3.close() }
                    let replayJSON = try syncA3.stageDeleteJSON(versionId: verId)
                    let replayObj = (try JSONSerialization.jsonObject(with: Data(replayJSON.utf8)) as? [String: Any]) ?? [:]
                    guard (replayObj["replayed_from_outbox"] as? Bool) == true,
                          (replayObj["idempotency_key"] as? String) == delIdemKey,
                          (replayObj["intent_sha256"] as? String) == delIntentSha else {
                        throw NSError(domain: "IOSConsumer", code: 64, userInfo: nil)
                    }
                    for bad in ["B125", "-21.5", "021.5", "21."] {
                        var stCode = 0
                        do {
                            _ = try syncA3.stageDeleteJSON(versionId: bad)
                        } catch let err as NSError {
                            stCode = err.code
                        }
                        var ackCode = 0
                        do {
                            try syncA3.applyDeleteAck(versionId: verId, idempotencyKey: bad, updatedUsedCiphertextBytes: v2QuotaBytes)
                        } catch let err as NSError {
                            ackCode = err.code
                        }
                        guard stCode == -3, ackCode == -409 else {
                            throw NSError(domain: "IOSConsumer", code: 65, userInfo: nil)
                        }
                    }
                    var overCapCode = 0
                    do {
                        try syncA3.applyDeleteAck(versionId: verId, idempotencyKey: delIdemKey, updatedUsedCiphertextBytes: 9_007_199_254_740_992)
                    } catch let err as NSError {
                        overCapCode = err.code
                    }
                    guard overCapCode == -3 else {
                        throw NSError(domain: "IOSConsumer", code: 66, userInfo: nil)
                    }
                    try syncA3.applyDeleteAck(versionId: verId, idempotencyKey: delIdemKey, updatedUsedCiphertextBytes: v2QuotaBytes)
                    try syncA3.applyDeleteAck(versionId: verId, idempotencyKey: delIdemKey, updatedUsedCiphertextBytes: 999_999_999)
                }

                do {
                    let syncA4 = try ChronosV9SyncClient(syncStoreDir: syncAPath, configJSON: syncACfg)
                    defer { syncA4.close() }
                    let stJSON = try syncA4.statusJSON()
                    let stObj = (try JSONSerialization.jsonObject(with: Data(stJSON.utf8)) as? [String: Any]) ?? [:]
                    guard (stObj["head_version_id"] as? String) == verId2,
                          (stObj["used_ciphertext_bytes"] as? UInt64) == v2QuotaBytes || (stObj["used_ciphertext_bytes"] as? Int) == Int(v2QuotaBytes) else {
                        throw NSError(domain: "IOSConsumer", code: 67, userInfo: nil)
                    }
                }
            }

            let envFx = ProcessInfo.processInfo.environment["CHRONOS_V9_TEST_B1_FIXTURE_PATH"] ?? ""
            let fxPath = !envFx.isEmpty ? envFx : bundledFixturePath
            guard !fxPath.isEmpty else {
                throw NSError(domain: "IOSConsumer", code: 60, userInfo: nil)
            }
            let fxData = try Data(contentsOf: URL(fileURLWithPath: fxPath))
            let minted = (try JSONSerialization.jsonObject(with: fxData) as? [String: Any]) ?? [:]
            let fxKid = (minted["kid"] as? String) ?? ""
            let fxPrj = (minted["project_id"] as? String) ?? ""
            let fxEnv = (minted["environment"] as? String) ?? ""
            let fxDev = (minted["device_id"] as? String) ?? ""
            let fxGrt = (minted["grant_id"] as? String) ?? ""
            let fxRls = (minted["release_id"] as? String) ?? ""
            let modelId = (minted["model_id"] as? String) ?? ""
            let modelSha = (minted["model_sha256"] as? String) ?? ""
            let fxSigPriv = (minted["signing_priv_hex"] as? String) ?? ""
            let fxSigPub = (minted["signing_pubkey_b64url"] as? String) ?? ""
            let fxKemPriv = (minted["kem_priv_hex"] as? String) ?? ""
            let fxKemPub = (minted["kem_pubkey_b64url"] as? String) ?? ""
            let fxLeaseId = (minted["lease_id"] as? String) ?? ""
            let activeKrJSON = (minted["platform_keyring_json"] as? String) ?? ""

            let leaseDir = rootURL.appendingPathComponent("lease_store").path
            let leaseCfg = "{\"project_id\":\"\(fxPrj)\",\"environment\":\"\(fxEnv)\",\"device_id\":\"\(fxDev)\",\"signing_suite\":\"ECDSA-P256-SHA256\",\"signing_pubkey_b64url\":\"\(fxSigPub)\",\"kem_suite\":\"DHKEM-P256-HKDF-SHA256\",\"kem_pubkey_b64url\":\"\(fxKemPub)\",\"renewal_lead_seconds\":86400}"
            do {
                let lsWrite = try ChronosV9LeaseStore(leaseStoreDir: leaseDir, configJSON: leaseCfg)
                defer { lsWrite.close() }
                var missingBindCode = 0
                do {
                    _ = try lsWrite.getGrantBindingJSON(modelId: modelId)
                } catch let err as NSError {
                    missingBindCode = err.code
                }
                guard missingBindCode == -404 else {
                    throw NSError(domain: "IOSConsumer", code: 70, userInfo: nil)
                }
                let regJSON = try lsWrite.buildRegistrationJSON(
                    sdkVersion: "0.1.0",
                    platform: "ios",
                    appId: "com.atomgradient.scaffold.ios",
                    challengeId: "chl_iosscaff0123456789ab",
                    challengeNonceB64url: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    releaseId: fxRls,
                    modelId: modelId,
                    modelSHA256: modelSha,
                    idempotencyKey: "idem_ios_scaffold_reg_000100",
                    nowUnixSec: 1795000120,
                    deviceSigningPrivHex: fxSigPriv
                )
                guard regJSON.contains("\"platform\":\"ios\"") else {
                    throw NSError(domain: "IOSConsumer", code: 7, userInfo: nil)
                }

                try lsWrite.saveArtifactsWithKeyring(
                    deviceGrantJSON: (minted["device_grant_json"] as? String),
                    modelUnlockEnvelopeJSON: nil,
                    platformKeyringJSON: activeKrJSON,
                    nowUnixSec: 1795000130
                )
                let bindInitObj = (try JSONSerialization.jsonObject(with: Data((try lsWrite.getGrantBindingJSON(modelId: modelId)).utf8)) as? [String: Any]) ?? [:]
                guard (bindInitObj["device_id"] as? String) == fxDev,
                      (bindInitObj["grant_id"] as? String) == fxGrt,
                      (bindInitObj["prior_lease_id"] as? String) == "" else {
                    throw NSError(domain: "IOSConsumer", code: 71, userInfo: nil)
                }
                for bad in ["B125", "-21.5", "021.5", "21."] {
                    var badRenCode = 0
                    do {
                        _ = try lsWrite.buildRenewalJSON(
                            challengeId: bad,
                            challengeNonceB64url: "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
                            releaseId: fxRls,
                            modelId: modelId,
                            modelSHA256: modelSha,
                            idempotencyKey: "idem_ios_scaffold_ren_bad001",
                            nowUnixSec: 1795000140,
                            deviceSigningPrivHex: fxSigPriv
                        )
                    } catch let err as NSError {
                        badRenCode = err.code
                    }
                    guard badRenCode == -3 else {
                        throw NSError(domain: "IOSConsumer", code: 72, userInfo: nil)
                    }
                }
                let initRenJSON = try lsWrite.buildRenewalJSON(
                    challengeId: "chl_iosscaffren012345678",
                    challengeNonceB64url: "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE",
                    releaseId: fxRls,
                    modelId: modelId,
                    modelSHA256: modelSha,
                    idempotencyKey: "idem_ios_scaffold_ren_000100",
                    nowUnixSec: 1795000140,
                    deviceSigningPrivHex: fxSigPriv
                )
                guard initRenJSON.contains("\"chronos.cloud.model_unlock_request.v1\""),
                      initRenJSON.contains("\"\(fxGrt)\"") else {
                    throw NSError(domain: "IOSConsumer", code: 73, userInfo: nil)
                }

                try lsWrite.saveArtifactsWithKeyring(
                    deviceGrantJSON: nil,
                    modelUnlockEnvelopeJSON: (minted["model_unlock_envelope_json"] as? String),
                    platformKeyringJSON: activeKrJSON,
                    nowUnixSec: 1795000150
                )
            }

            do {
                let lsRead = try ChronosV9LeaseStore(leaseStoreDir: leaseDir, configJSON: leaseCfg)
                defer { lsRead.close() }
                let bindReopenObj = (try JSONSerialization.jsonObject(with: Data((try lsRead.getGrantBindingJSON(modelId: modelId)).utf8)) as? [String: Any]) ?? [:]
                guard (bindReopenObj["prior_lease_id"] as? String) == fxLeaseId else {
                    throw NSError(domain: "IOSConsumer", code: 74, userInfo: nil)
                }
                let chk = try lsRead.checkOfflineJSON(
                    expectedReleaseId: fxRls,
                    modelId: modelId,
                    expectedModelSHA256: modelSha,
                    nowUnixSec: 1795000200
                )
                let ren2JSON = try lsRead.buildRenewalJSON(
                    challengeId: "chl_iosscaffren201234567",
                    challengeNonceB64url: "IIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIIII",
                    releaseId: fxRls,
                    modelId: modelId,
                    modelSHA256: modelSha,
                    idempotencyKey: "idem_ios_scaffold_ren_000200",
                    nowUnixSec: 1795000205,
                    deviceSigningPrivHex: fxSigPriv
                )
                guard ren2JSON.contains("\"chronos.cloud.model_unlock_request.v1\"") else {
                    throw NSError(domain: "IOSConsumer", code: 75, userInfo: nil)
                }
                let sUl = ChronosV9Session(
                    dRaw: 1024, dModel: 256,
                    projectionKey: projKey, sketchKey: sketchKey,
                    ownerKey: ks1.ownerKeyHex, preferMetal: false
                )
                guard (try sUl.sovereignStatus()).has_fa_unlock_kernel == 0 else {
                    throw NSError(domain: "IOSConsumer", code: 80, userInfo: nil)
                }
                _ = try sUl.applyModelUnlockEnvelopeP256(
                    envelopeJSON: chk.cachedEnvelopeJSON,
                    platformKeyringJSON: activeKrJSON,
                    expectedProjectId: fxPrj,
                    expectedEnvironment: fxEnv,
                    expectedDeviceId: fxDev,
                    expectedGrantId: fxGrt,
                    expectedReleaseId: fxRls,
                    expectedModelId: modelId,
                    expectedModelSHA256: modelSha,
                    deviceP256KemPrivHex: fxKemPriv,
                    nowUnixSec: 1795000200,
                    archTag: "0_8b"
                )
                guard (try sUl.sovereignStatus()).has_fa_unlock_kernel == 1 else {
                    throw NSError(domain: "IOSConsumer", code: 8, userInfo: nil)
                }
                try lsRead.recordRevocation(revokedKid: fxKid)
                var postRevCode = 0
                do {
                    _ = try lsRead.checkOfflineJSON(
                        expectedReleaseId: fxRls,
                        modelId: modelId,
                        expectedModelSHA256: modelSha,
                        nowUnixSec: 1795000210
                    )
                } catch let err as NSError {
                    postRevCode = err.code
                }
                var postRevBindCode = 0
                do {
                    _ = try lsRead.getGrantBindingJSON(modelId: modelId)
                } catch let err as NSError {
                    postRevBindCode = err.code
                }
                var postRevRenCode = 0
                do {
                    _ = try lsRead.buildRenewalJSON(
                        challengeId: "chl_iosscaffren301234567",
                        challengeNonceB64url: "MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM",
                        releaseId: fxRls,
                        modelId: modelId,
                        modelSHA256: modelSha,
                        idempotencyKey: "idem_ios_scaffold_ren_000300",
                        nowUnixSec: 1795000215,
                        deviceSigningPrivHex: fxSigPriv
                    )
                } catch let err as NSError {
                    postRevRenCode = err.code
                }
                guard postRevCode == -403, postRevBindCode == -403, postRevRenCode == -403 else {
                    throw NSError(domain: "IOSConsumer", code: 81, userInfo: nil)
                }
            }

            for badNum in ["B125", "-21.5", "021.5", "21."] {
                let badCfg = "{\"project_id\":\"prj_iosscaff0123456789ab\",\"environment\":\"live\",\"signing_pubkey_b64url\":\"\(p256SigB64)\",\"kem_pubkey_b64url\":\"\(p256KemB64)\",\"renewal_lead_seconds\":\(badNum)}"
                var lsCode = 0
                do {
                    _ = try ChronosV9LeaseStore(leaseStoreDir: rootURL.appendingPathComponent("bad_ls").path, configJSON: badCfg)
                } catch let err as NSError {
                    lsCode = err.code
                }
                var scCode = 0
                do {
                    _ = try ChronosV9SyncClient(syncStoreDir: rootURL.appendingPathComponent("bad_sc").path, configJSON: badCfg)
                } catch let err as NSError {
                    scCode = err.code
                }
                guard lsCode == -3, scCode == -3 else {
                    throw NSError(domain: "IOSConsumer", code: 9, userInfo: nil)
                }
            }

            // C-04 KeyEnvelope v1 (`device_to_device` + `recovery_rebind`), offline RecoveryKey, anti-downgrade (-403), & 3-class counterexamples
            let devC = try ChronosV9Session.generateDeviceIdentityJSON(
                signingSuite: "Ed25519",
                kemSuite: "DHKEM-X25519-HKDF-SHA256"
            )
            let devCPub = (try JSONSerialization.jsonObject(with: Data(devC.publicIdentityJSON.utf8)) as? [String: Any]) ?? [:]
            let devBKemB64 = (devBPub["kem_pubkey_b64url"] as? String) ?? ""
            let devCSigB64 = (devCPub["signing_pubkey_b64url"] as? String) ?? ""
            let devCKemB64 = (devCPub["kem_pubkey_b64url"] as? String) ?? ""

            let recCode = try ChronosV9KeyEnvelopeBridge.generateRecoveryKeyCode()
            guard recCode.hasPrefix("CHRK-"), recCode.count >= 50 else {
                throw NSError(domain: "IOSConsumer", code: 91, userInfo: nil)
            }
            let comJSON = try ChronosV9KeyEnvelopeBridge.createRecoveryCommitmentJSON(
                spaceId: "spc_iosscaff0123456789ab",
                keyGeneration: 1,
                kdfSuite: "HKDF-SHA256-RECOVERY-256",
                kdfIterations: 1,
                recoveryCode: recCode,
                projectionKey: projKey,
                sketchKey: sketchKey,
                ownerKey: ks1.ownerKeyHex,
                createdByDeviceId: "dev_iosscaffa0123456789a",
                creatorEd25519PrivHex: devA.signingPrivHex,
                createdAtUnixSec: 1795000220
            )
            let comObj = (try JSONSerialization.jsonObject(with: Data(comJSON.utf8)) as? [String: Any]) ?? [:]
            let recVerPub = (comObj["recovery_verifier_pubkey_b64url"] as? String) ?? ""

            let d2dEnvJSON = try ChronosV9KeyEnvelopeBridge.sealDeviceToDeviceKeyEnvelopeJSON(
                envelopeId: "env_iosd2d0123456789abcde",
                spaceId: "spc_iosscaff0123456789ab",
                lineageId: "chronos-v9-lineage-v1",
                keyGeneration: 1,
                issuerDeviceId: "dev_iosscaffa0123456789a",
                issuerEd25519PrivHex: devA.signingPrivHex,
                recipientDeviceId: "dev_iosscaffb0123456789a",
                recipientX25519PubkeyB64url: devBKemB64,
                projectionKey: projKey,
                sketchKey: sketchKey,
                ownerKey: ks1.ownerKeyHex,
                iatUnixSec: 1795000230,
                expUnixSec: 1795000830
            )
            let d2dUnsealed = try ChronosV9KeyEnvelopeBridge.unsealKeyEnvelopeCredentialsJSON(
                envelopeJSON: d2dEnvJSON,
                expectedSpaceId: "spc_iosscaff0123456789ab",
                expectedLineageId: "chronos-v9-lineage-v1",
                expectedRecipientDeviceId: "dev_iosscaffb0123456789a",
                trustedIssuerEd25519PubkeyB64url: devAB64,
                recipientX25519PrivHex: devB.kemPrivHex,
                nowUnixSec: 1795000240
            )
            let d2dCredObj = (try JSONSerialization.jsonObject(with: Data(d2dUnsealed.credentialsJSON.utf8)) as? [String: Any]) ?? [:]
            guard (d2dCredObj["owner_key"] as? String) == ks1.ownerKeyHex else {
                throw NSError(domain: "IOSConsumer", code: 92, userInfo: nil)
            }

            let chalId = "chl_iosrec0123456789abcde"
            let chalNonce = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
            let rebound = try ChronosV9KeyEnvelopeBridge.recoveryRebindAndSealKeyEnvelopeJSON(
                commitmentJSON: comJSON,
                recoveryCode: recCode,
                expectedSpaceId: "spc_iosscaff0123456789ab",
                trustedCreatorEd25519PubkeyB64url: devAB64,
                envelopeId: "env_iosrec0123456789abcde",
                lineageId: "chronos-v9-lineage-v1",
                newDeviceId: "dev_iosscaffc0123456789a",
                newDeviceEd25519PrivHex: devC.signingPrivHex,
                newDeviceX25519PubkeyB64url: devCKemB64,
                recoveryChallengeId: chalId,
                recoveryChallengeNonceB64url: chalNonce,
                iatUnixSec: 1795000250,
                expUnixSec: 1795000550
            )
            var downgradeRc = 0
            do {
                _ = try ChronosV9KeyEnvelopeBridge.unsealKeyEnvelopeCredentialsJSON(
                    envelopeJSON: d2dEnvJSON,
                    expectedSpaceId: "spc_iosscaff0123456789ab",
                    expectedLineageId: "chronos-v9-lineage-v1",
                    expectedRecipientDeviceId: "dev_iosscaffb0123456789a",
                    trustedIssuerEd25519PubkeyB64url: devAB64,
                    recipientX25519PrivHex: devB.kemPrivHex,
                    expectedRecoveryVerifierPubkeyB64url: recVerPub,
                    expectedRecoveryChallengeId: chalId,
                    expectedRecoveryChallengeNonceB64url: chalNonce,
                    nowUnixSec: 1795000260
                )
            } catch let err as NSError {
                downgradeRc = err.code
            }
            guard downgradeRc == -403 else {
                throw NSError(domain: "IOSConsumer", code: 93, userInfo: nil)
            }

            let recUnsealed = try ChronosV9KeyEnvelopeBridge.unsealKeyEnvelopeCredentialsJSON(
                envelopeJSON: rebound.envelopeJSON,
                expectedSpaceId: "spc_iosscaff0123456789ab",
                expectedLineageId: "chronos-v9-lineage-v1",
                expectedRecipientDeviceId: "dev_iosscaffc0123456789a",
                trustedIssuerEd25519PubkeyB64url: devCSigB64,
                recipientX25519PrivHex: devC.kemPrivHex,
                expectedRecoveryVerifierPubkeyB64url: recVerPub,
                expectedRecoveryChallengeId: chalId,
                expectedRecoveryChallengeNonceB64url: chalNonce,
                nowUnixSec: 1795000260
            )
            let recCredObj = (try JSONSerialization.jsonObject(with: Data(recUnsealed.credentialsJSON.utf8)) as? [String: Any]) ?? [:]
            guard (recCredObj["owner_key"] as? String) == ks1.ownerKeyHex else {
                throw NSError(domain: "IOSConsumer", code: 94, userInfo: nil)
            }

            for badKg in ["\"B125\"", "-21.5", "021.5", "21."] {
                let badEnv = d2dEnvJSON.replacingOccurrences(of: "\"key_generation\":1", with: "\"key_generation\":\(badKg)")
                var badRc = 0
                do {
                    _ = try ChronosV9KeyEnvelopeBridge.unsealKeyEnvelopeCredentialsJSON(
                        envelopeJSON: badEnv,
                        expectedSpaceId: "spc_iosscaff0123456789ab",
                        expectedLineageId: "chronos-v9-lineage-v1",
                        expectedRecipientDeviceId: "dev_iosscaffb0123456789a",
                        trustedIssuerEd25519PubkeyB64url: devAB64,
                        recipientX25519PrivHex: devB.kemPrivHex,
                        nowUnixSec: 1795000240
                    )
                } catch let err as NSError {
                    badRc = err.code
                }
                guard badRc == -3 else {
                    throw NSError(domain: "IOSConsumer", code: 95, userInfo: nil)
                }
            }

            let devBSigB64 = (devBPub["signing_pubkey_b64url"] as? String) ?? ""
            let spcRegJSON = try ChronosV9KeyEnvelopeBridge.buildSpaceDeviceRegistrationJSON(
                spaceId: "spc_iosscaff0123456789ab",
                signingSuite: "Ed25519",
                signingPubkeyB64url: devBSigB64,
                kemSuite: "DHKEM-X25519-HKDF-SHA256",
                kemPubkeyB64url: devBKemB64,
                challengeId: chalId,
                challengeNonceB64url: chalNonce,
                idempotencyKey: "idem_ios_space_enroll_000100",
                deviceSigningPrivHex: devB.signingPrivHex
            )
            guard spcRegJSON.contains("\"chronos.cloud.space_device_registration.v1\"") else {
                throw NSError(domain: "IOSConsumer", code: 96, userInfo: nil)
            }
            var wrongSpcRc = 0
            do {
                _ = try ChronosV9KeyEnvelopeBridge.buildSpaceDeviceRegistrationJSON(
                    spaceId: "spc_iosscaff0123456789ab",
                    signingSuite: "Ed25519",
                    signingPubkeyB64url: devBSigB64,
                    kemSuite: "DHKEM-X25519-HKDF-SHA256",
                    kemPubkeyB64url: devBKemB64,
                    challengeId: chalId,
                    challengeNonceB64url: chalNonce,
                    idempotencyKey: "idem_ios_space_enroll_000100",
                    deviceSigningPrivHex: devA.signingPrivHex
                )
            } catch let err as NSError {
                wrongSpcRc = err.code
            }
            guard wrongSpcRc == -403 else {
                throw NSError(domain: "IOSConsumer", code: 97, userInfo: nil)
            }
            for badTok in ["B125", "-21.5", "021.5", "21."] {
                var badSpcRc = 0
                do {
                    _ = try ChronosV9KeyEnvelopeBridge.buildSpaceDeviceRegistrationJSON(
                        spaceId: badTok,
                        signingSuite: "Ed25519",
                        signingPubkeyB64url: devBSigB64,
                        kemSuite: "DHKEM-X25519-HKDF-SHA256",
                        kemPubkeyB64url: devBKemB64,
                        challengeId: chalId,
                        challengeNonceB64url: chalNonce,
                        idempotencyKey: "idem_ios_space_enroll_000100",
                        deviceSigningPrivHex: devB.signingPrivHex
                    )
                } catch let err as NSError {
                    badSpcRc = err.code
                }
                guard badSpcRc == -3 else {
                    throw NSError(domain: "IOSConsumer", code: 98, userInfo: nil)
                }
            }

            let outReport: [String: Any] = [
                "consumer": "ios_swift_xcframework",
                "release_tier": "ga",
                "os_keystore_provider": hardwareKeychainProvider,
                "private_run_dir_mode": "0700",
                "restored_version_id": lastVerId,
                "continued_generation": lastGen,
                "b1_fa_unlock_kernel_active": true,
                "c03_delete_and_c04_lease_renewal_verified": true,
                "c04_key_envelope_and_recovery_verified": true,
                "c04_space_device_enrollment_verified": true,
                "agent_handle_schema": "chronos.v9.agent_public_handle.v1",
            ]
            try fm.createDirectory(
                at: URL(fileURLWithPath: outputPath).deletingLastPathComponent(),
                withIntermediateDirectories: true
            )
            let outData = try JSONSerialization.data(withJSONObject: outReport, options: [.prettyPrinted, .sortedKeys])
            try outData.write(to: URL(fileURLWithPath: outputPath), options: .atomic)
            let compactData = try JSONSerialization.data(withJSONObject: outReport, options: [.sortedKeys])
            if let compactStr = String(data: compactData, encoding: .utf8) {
                FileHandle.standardOutput.write(Data("CHRONOS_IOS_CONSUMER_SMOKE_JSON:\(compactStr)\n".utf8))
            }
        } catch {
            FileHandle.standardError.write(Data("IOSConsumer failed: \(error)\n".utf8))
            exit(1)
        }
    }
}
