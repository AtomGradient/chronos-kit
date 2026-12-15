import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash, generateKeyPairSync, randomBytes } from "node:crypto";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createInterface } from "node:readline";
import { DatabaseSync } from "node:sqlite";
const [source, binary, contract, report, rawDimension = "1024"] = process.argv.slice(2);
assert(source && binary && contract && report, "Usage: node smoke_cloud.mjs CLOUD_SOURCE EDGE_NODE CONTRACT REPORT [1024|4096]");
const dimension = Number(rawDimension);
assert(dimension === 1024 || dimension === 4096);
const cloudSource = relative => import(pathToFileURL(resolve(source, "src", "server", relative)).href);
const { createApp } = await cloudSource("app.ts");
const { id } = await cloudSource("ids.ts");
const { platformSigningIdentity } = await cloudSource("platform-signing.ts");
const { readLocalReleaseCatalog } = await cloudSource("release-catalog.ts");
const root = await mkdtemp(join(tmpdir(), "chronos-go-daemon-"));
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const dir = join(root, "cloud");
const releaseId = "rls_" + "g".repeat(24);
const modelId = "chronos/go-fixture";
const modelSha = sha("local synthetic model file");
const started = Math.floor(Date.now() / 1000);
const platform = generateKeyPairSync("ec", { namedCurve: "prime256v1" });
const signer = platformSigningIdentity("go-daemon-test", platform.privateKey);
const platformPub = platform.publicKey.export({ format: "jwk" });
const p256Public = jwk => Buffer.concat([Buffer.from([4]), Buffer.from(jwk.x, "base64url"), Buffer.from(jwk.y, "base64url")]);
const platformRaw = p256Public(platformPub);
const ed = () => {
  const key = generateKeyPairSync("ed25519").privateKey.export({ format: "jwk" });
  return { public: key.x, secret: Buffer.from(key.d, "base64url").toString("hex"), sha: sha(Buffer.from(key.x, "base64url")) };
};
const kem = generateKeyPairSync("x25519").publicKey.export({ format: "jwk" }).x;
const evidence = { dimension, credential_planes_isolated: true };
let cloud;
let clockOffset = 0;
const nodes = new Set();
let lose = "";
const seen = new Map();

async function privateFile(path, value) {
  await writeFile(path, typeof value === "string" ? value : JSON.stringify(value), { mode: 0o600 });
}

function openNode(config) {
  const child = spawn(binary, ["--config", config], { stdio: ["pipe", "pipe", "pipe"] });
  const replies = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  let stderr = "";
  child.stderr.on("data", data => { stderr += data; });
  const done = new Promise(resolve => child.once("exit", resolve));
  const node = {
    async send(op, data = {}, expected) {
      child.stdin.write(JSON.stringify({ id: op, op, ...data }) + "\n");
      const next = await replies.next();
      assert(!next.done, "node stopped: " + stderr);
      const reply = JSON.parse(next.value);
      assert.equal(reply.id, op);
      if (expected !== undefined) {
        assert.equal(reply.ok, false, op);
        assert.equal(reply.error_code, expected, op);
      } else {
        assert.equal(reply.ok, true, JSON.stringify(reply));
      }
      return reply.result;
    },
    async close() {
      child.stdin.end();
      assert.equal(await done, 0, stderr);
      assert.equal(stderr, "", stderr);
      nodes.delete(node);
    },
    abort() { child.kill("SIGTERM"); },
  };
  nodes.add(node);
  return node;
}

try {
  await mkdir(dir, { mode: 0o700 });
  const release = signer.sign({
    schema: "chronos.cloud.release_manifest.v1", contract_version: 1, release_id: releaseId, iat: started,
    native_version_contract_sha256: sha(await readFile(contract)), default_model_id: modelId,
    artifacts: [{
      kind: "locked_model", artifact_id: "sample", url: "https://fixture.example/model",
      sha256: modelSha, bytes: 26, source_revision: "1".repeat(40), license: "Apache-2.0",
      format: "gguf", model_id: modelId, model_revision: "2".repeat(40), backend: "native", protection_id: "go-test-lock",
    }],
  });
  const catalog = join(root, "catalog.json");
  await privateFile(catalog, [{ manifest: release, unlock_by_artifact: { sample: randomBytes(32).toString("base64url") } }]);
  cloud = createApp(dir, {
    platformSigningKeys: { test: signer }, modelReleases: { test: readLocalReleaseCatalog(catalog) },
    nowUnixSeconds: () => Math.floor(Date.now() / 1000) + clockOffset,
  });
  const org = cloud.store.createOrganization();
  const aKey = ed(), bKey = ed(), pKey = ed();
  const space = cloud.store.provisionCognitiveSpace({
    organizationId: org, signingKey: { suite: "Ed25519", public_key_b64url: aKey.public },
    maxUploadBytesPerMinute: 64 << 20,
  });
  const bID = id("dev"), peerToken = "spc_v1_" + randomBytes(32).toString("base64url");
  const sqlite = new DatabaseSync(join(dir, "chronos.sqlite"));
  sqlite.prepare("INSERT INTO space_devices (space_id, device_id, auth_digest, signing_key_json, admission_state) VALUES (?, ?, ?, ?, 'authorized')")
    .run(space.spaceId, bID, sha(peerToken), JSON.stringify({ suite: "Ed25519", public_key_b64url: bKey.public }));
  sqlite.close();
  const project = cloud.store.provisionProject({
    organizationId: org, environment: "test", admissionMode: "open",
    maxIssuancesPerMinute: 30, maxActiveDevices: 1, modelIds: [modelId], minimumSdkVersion: "1.0.0",
  });
  const spacePath = "/v1/spaces/" + space.spaceId;
  const projectPath = "/v1/projects/" + project.projectId;
  cloud.app.addHook("onRequest", async request => {
    if (request.url.startsWith(spacePath)) {
      assert.equal(request.headers.authorization, undefined);
      assert.equal(request.headers["chronos-device-grant"], undefined);
    }
    if (request.url.startsWith(projectPath)) assert.equal(request.headers["chronos-space-authorization"], undefined);
  });
  cloud.app.addHook("onSend", async (request, reply, payload) => {
    const route = request.url;
    let phase = "";
    if (route === spacePath + "/versions" && request.method === "POST") phase = "upload";
    if (route.startsWith(spacePath + "/versions/") && request.method === "DELETE") phase = "delete";
    if (route === projectPath + "/devices" && request.method === "POST") phase = "activate";
    if (route.endsWith("/model-unlock") && request.method === "POST") phase = "renew";
    if (phase && reply.statusCode < 300 && typeof payload === "string") {
      const key = request.headers["idempotency-key"] ?? request.body?.idempotency_key;
      const attempts = seen.get(phase) ?? [];
      attempts.push({ body: sha(JSON.stringify(request.body ?? null)), key, result: JSON.parse(payload) });
      seen.set(phase, attempts);
      if (lose === phase) {
        lose = "";
        reply.code(503);
        return JSON.stringify({ code: "unavailable" });
      }
    }
    return payload;
  });
  const origin = await cloud.app.listen({ host: "127.0.0.1", port: 0 });
  const keyring = join(root, "keyring.json");
  await privateFile(keyring, {
    schema: "chronos.cloud.platform_keyring.v1", contract_version: 1,
    keys: [{ kid: "go-daemon-test", suite: "ECDSA-P256-SHA256", public_key_b64url: platformRaw.toString("base64url"), revoked: false }],
  });
  const projectKey = join(root, "project.credential");
  const projectSigner = join(root, "project.signer");
  await privateFile(projectKey, project.publicKey);
  await privateFile(projectSigner, pKey.secret);

  async function config(name, key, device, credential, withProject = false, owner = "daemon-synthetic-owner") {
    const filename = join(root, name + ".json");
    const credentialFile = join(root, name + ".credential");
    const keyFile = join(root, name + ".signer");
    await privateFile(credentialFile, credential);
    await privateFile(keyFile, key.secret);
    const options = {
      state_dir: join(root, name), contract_file: contract, raw_dimension: dimension,
      projection_key: "daemon-synthetic-projection", sketch_key: "daemon-synthetic-sketch", owner_key: owner,
      cloud: {
        origin,
        space: {
          space_id: space.spaceId, lineage_id: "daemon-fixture", device_id: device, signature_suite: "Ed25519",
          device_signing_pubkey_sha256: key.sha, credential_file: credentialFile, signing_key_file: keyFile,
          trusted_issuer_public_key_b64url: aKey.public, trusted_issuer_sha256: aKey.sha,
        },
      },
    };
    if (withProject) options.cloud.project = {
      project_id: project.projectId, environment: "test", signing_suite: "Ed25519", signing_pubkey_b64url: pKey.public,
      kem_suite: "DHKEM-X25519-HKDF-SHA256", kem_pubkey_b64url: kem, signing_key_file: projectSigner,
      platform_keyring_file: keyring, credential_file: projectKey, sdk_version: "9.3.0", platform: "macos",
      model: { release_id: releaseId, model_id: modelId, model_sha256: modelSha },
    };
    await privateFile(filename, options);
    return filename;
  }
  function replay(phase) {
    const entries = seen.get(phase);
    assert.equal(entries.length, 2, phase);
    assert.deepEqual(entries[0], entries[1], phase);
    evidence[phase + "_replay"] = true;
    return entries[1].result;
  }

  const aCfg = await config("a", aKey, space.deviceId, space.deviceCredential, true);
  const bCfg = await config("b", bKey, bID, peerToken);
  const wrong = await config("wrong", bKey, bID, peerToken, false, "another-synthetic-owner");
  let a = openNode(aCfg);
  let b = openNode(bCfg);
  const event = { Source: "owner", Timestamp: "2026-11-16T10:00:00Z", Topic: "architecture-review", Text: "星海七号架构评审在B座402室举行。" };
  const query = { Text: "星海七号架构评审在哪个房间举行？", ValidAt: "2026-11-16T12:00:00Z", KnownAt: "2026-11-16T12:00:00Z" };
  const learned = await a.send("learn", { event });
  const source = await a.send("plan", { query });
  assert(learned.Committed && source.RoutedSlots > 0 && source.Capsule.includes("402"));
  lose = "upload";
  await a.send("sync_push", {}, -503);
  await a.close();
  a = openNode(aCfg);
  const committed = await a.send("sync_push");
  assert.equal(replay("upload").version_id, committed.version_id);
  const spaceAuth = { "Chronos-Space-Authorization": space.deviceCredential };
  const remoteManifest = await fetch(origin + spacePath + "/versions/" + committed.version_id, { headers: spaceAuth });
  assert.equal(remoteManifest.status, 200);
  const uploaded = await remoteManifest.json();
  for (const object of [uploaded.objects.hot, uploaded.objects.cold]) {
    const response = await fetch(origin + spacePath + "/objects/" + object.sha256, { headers: spaceAuth });
    assert.equal(response.status, 200);
    const bytes = Buffer.from(await response.arrayBuffer());
    assert.equal(bytes.length, object.bytes);
    assert.equal(sha(bytes), object.sha256);
    assert(!bytes.includes(Buffer.from(event.Text)));
  }
  evidence.ciphertext_matches_manifest = true;
  const restored = await b.send("sync_pull");
  assert.equal(restored.restored_version_id, committed.version_id);
  assert.equal(restored.hot_persisted_hash, learned.HotHash);
  assert.equal(restored.cold_persisted_hash, learned.ColdHash);
  assert.equal((await b.send("plan", { query })).CapsuleHash, source.CapsuleHash);
  await b.close();
  b = openNode(bCfg);
  assert.equal((await b.send("plan", { query })).CapsuleHash, source.CapsuleHash);
  const continued = await b.send("learn", { event: { ...event, Text: "星海七号架构评审还有一份独立复核记录。", Timestamp: "2026-11-16T11:00:00Z" } });
  assert(continued.Committed && continued.Generation > learned.Generation);
  evidence.restored_readout_and_relearn = true;

  assert((await a.send("learn", { event: { ...event, Text: "星海七号架构评审周五有校对。", Timestamp: "2026-11-16T11:10:00Z" } })).Committed);
  const newHead = await a.send("sync_push");
  assert(newHead.advanced_head);
  const retained = await b.send("sync_push");
  assert(retained.retained_branch);
  assert.equal(retained.head_version_id, newHead.version_id);
  evidence.retained_branch = true;

  const unauthorized = openNode(wrong);
  await unauthorized.send("sync_pull", { version_id: committed.version_id }, -403);
  assert.equal((await unauthorized.send("status")).Generation, 0);
  await unauthorized.close();
  evidence.wrong_owner_rejected_without_local_mutation = true;

  lose = "delete";
  await b.send("sync_delete", { version_id: retained.version_id }, -503);
  await b.close();
  b = openNode(bCfg);
  assert.equal((await b.send("sync_delete", { version_id: retained.version_id })).fact_id, replay("delete").fact_id);
  await b.close();

  // Correct ordinary admission inputs after a definitive rejection and restart
  // against the same store before testing ambiguous response loss.
  await a.close();
  const validConfig = await readFile(aCfg, "utf8");
  const olderSDK = JSON.parse(validConfig);
  olderSDK.cloud.project.sdk_version = "0.9.0";
  await privateFile(aCfg, olderSDK);
  a = openNode(aCfg);
  await a.send("lease_activate", {}, -403);
  await a.close();
  await privateFile(aCfg, validConfig);
  a = openNode(aCfg);

  lose = "activate";
  await a.send("lease_activate", {}, -503);
  await a.close();
  a = openNode(aCfg);
  const first = await a.send("lease_activate");
  assert(first.lease_valid_offline);
  assert.equal(first.expires_at_unix - first.issued_at_unix, 2592000);
  const activation = replay("activate");
  assert.equal(first.lease_id, activation.model_unlock_envelope.lease_id);
  evidence.activation_recovers_after_rejection = true;

  await a.close();
  const retiredRelease = JSON.parse(validConfig);
  retiredRelease.cloud.project.model.release_id = "rls_" + "u".repeat(24);
  await privateFile(aCfg, retiredRelease);
  a = openNode(aCfg);
  await a.send("lease_renew", {}, -403);
  await a.send("lease_check", {}, -409);
  await a.close();
  await privateFile(aCfg, validConfig);
  a = openNode(aCfg);

  clockOffset = 2;
  lose = "renew";
  await a.send("lease_renew", {}, -503);
  assert.equal((await a.send("lease_check")).lease_id, first.lease_id);
  await a.close();
  a = openNode(aCfg);
  const next = await a.send("lease_renew");
  assert.notEqual(next.lease_id, first.lease_id);
  assert.equal(replay("renew").lease_id, next.lease_id);
  assert.equal((await a.send("lease_check")).lease_id, next.lease_id);
  evidence.renewal_recovers_after_rejection = true;
  const revoke = await fetch(origin + projectPath + "/devices/" + activation.device_grant.device_id + "?environment=test", {
    method: "DELETE", headers: { Authorization: "Bearer " + project.managementKey },
  });
  assert.equal(revoke.status, 204);
  await a.send("lease_renew", {}, -403);
  await a.close();
  a = openNode(aCfg);
  await a.send("lease_check", {}, -403);
  await a.close();
  evidence.revocation_persisted = true;
  evidence.lease_lifetime_seconds = first.expires_at_unix - first.issued_at_unix;

  const ticketProject = cloud.store.provisionProject({
    organizationId: org, environment: "test", admissionMode: "ticket_only",
    maxIssuancesPerMinute: 20, maxActiveDevices: 1, modelIds: [modelId], minimumSdkVersion: "1.0.0",
  });
  const signing = generateKeyPairSync("ec", { namedCurve: "prime256v1" }).privateKey.export({ format: "jwk" });
  const wrapping = generateKeyPairSync("ec", { namedCurve: "prime256v1" }).publicKey.export({ format: "jwk" });
  const signingRaw = p256Public(signing);
  const wrappingRaw = p256Public(wrapping);
  const ticketReply = await fetch(origin + "/v1/projects/" + ticketProject.projectId + "/enrollment-tickets", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + ticketProject.managementKey },
    body: JSON.stringify({
      scope: { project_id: ticketProject.projectId, environment: "test" },
      target_signing_pubkey_sha256: sha(signingRaw), target_kem_pubkey_sha256: sha(wrappingRaw),
      target_signing_suite: "ECDSA-P256-SHA256", target_kem_suite: "DHKEM-P256-HKDF-SHA256",
      model_ids: [modelId], idempotency_key: randomBytes(24).toString("base64url"),
    }),
  });
  assert.equal(ticketReply.status, 201);
  const ticketCfg = JSON.parse(await readFile(aCfg, "utf8"));
  ticketCfg.state_dir = join(root, "ticket-node");
  delete ticketCfg.cloud.space;
  delete ticketCfg.cloud.project.credential_file;
  const ticketFile = join(root, "ticket.json");
  const ticketSigner = join(root, "ticket.signer");
  await privateFile(ticketFile, await ticketReply.json());
  await privateFile(ticketSigner, Buffer.from(signing.d, "base64url").toString("hex"));
  Object.assign(ticketCfg.cloud.project, {
    project_id: ticketProject.projectId, signing_suite: "ECDSA-P256-SHA256",
    signing_pubkey_b64url: signingRaw.toString("base64url"), signing_key_file: ticketSigner,
    kem_suite: "DHKEM-P256-HKDF-SHA256", kem_pubkey_b64url: wrappingRaw.toString("base64url"),
    enrollment_ticket_file: ticketFile,
  });
  const ticketCfgFile = join(root, "ticket-node.json");
  await privateFile(ticketCfgFile, ticketCfg);
  const ticketNode = openNode(ticketCfgFile);
  assert((await ticketNode.send("lease_activate")).lease_valid_offline);
  assert((await ticketNode.send("lease_check")).lease_valid_offline);
  await ticketNode.close();
  evidence.ticket_activation = true;
  evidence.completed = true;
  await privateFile(report, evidence);
  console.log(JSON.stringify(evidence));
} finally {
  for (const node of nodes) node.abort();
  await cloud?.app.close();
  await rm(root, { recursive: true, force: true, maxRetries: 3 });
}
