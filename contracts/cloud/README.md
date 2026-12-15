# Chronos Cloud wire contracts

The [OpenAPI 3.1 index](openapi/chronos-cloud.v1.yaml) describes server-owned
interfaces. The JSON Schemas use [Draft 2020-12](https://json-schema.org/draft/2020-12/schema).
Resolve schema IDs against files from the same commit. Bundle schema resources
with the consumer and load them without network access.

The [PRD](../docs/CHRONOS-CLOUD-PRODUCT-REQUIREMENTS.md) defines product scope.
This document defines the wire checks shared by the service and its consumers.
Schema validation checks structure. Consumers also perform the authorization,
signature, time, and persistence checks below.

## Signatures and key encoding

- Signed objects use UTF-8 [RFC 8785 JCS](https://www.rfc-editor.org/rfc/rfc8785.html).
  Reject duplicate JSON members and invalid Unicode before canonicalization.
  Numeric quantities are safe integers. Time fields count Unix seconds.
- The signing input is the UTF-8 schema name, one LF byte, then the JCS
  bytes of the object with its own signature field removed. For project/space
  registration and model unlock requests, remove only `proof.signature_b64url`. Every other
  member, including the proof nonce and key identifier, is signed.
- P-256 public keys are 65-byte uncompressed SEC1 points. Ed25519 and X25519 use
  their own 32-byte raw public-key encodings. Validate each encoding and curve
  input before use. SHA-256 fingerprints are over the decoded key bytes. Signing
  and wrapping keys are distinct and explicitly bound with their suites by the
  registration proof. Binary fields use canonical unpadded base64url.
- `ECDSA-P256-SHA256` uses the 64-byte `r || s` encoding of ES256
  [RFC 7518 §3.4](https://www.rfc-editor.org/rfc/rfc7518.html#section-3.4).
  Verify range `1 <= r,s < n` and the signature without assuming low-S.
  `Ed25519` uses [RFC 8032 §5.1](https://www.rfc-editor.org/rfc/rfc8032.html#section-5.1).
  For user-space signatures, resolve the signing key and suite from the space's
  authorized device record.
- The verifier resolves platform `kid` through a separately trusted key ring.
  A manifest or envelope cannot install its own trust root. Key rotation must
  preserve verification of live leases while current policy permits them.

## Activation and offline model leases

Use versioned release IDs and exact artifact digests. The release manifest binds
each asset to a source revision, size, license, format and platform or model
variant. Match the native version contract SHA-256 against the exact NI2 file
bytes. Check the chosen artifact and its digest before consuming its unlock key.

Challenges are single-use, scoped to project, environment, operation and the
intended device keys or existing grant. The server generates 32 random bytes
and sets an expiry at most 60 seconds after issue. The device signs the request
including the scope, challenge and desired release/model. The service checks
scope agreement with the path and the admission credential before mutation.
Client app claims are admission filters. Device PoP establishes possession of
the registered signing key. Hardware protection claims require separate evidence
in the C-01 matrix.

Open projects admit with the matching public project identifier and device PoP.
Ticket-only projects require a platform-signed `EnrollmentTicket`. It expires
at most 300 seconds after issue and binds both device public-key fingerprints,
project/environment and allowed models. The service consumes it exactly once in
the same transaction that records the device grant, initial lease, quota and
receipt. A permitted exact retry can return the recorded grant and lease.
Current revocation and grant restrictions apply before returning cached material.

Later issuance uses the live `DeviceGrant` and fresh PoP for that device. The
scope, model allowlist and exact release asset must still match. Project
revocation stops new issue and renewal immediately. An offline reader can
detect revocation at online validation or stop at the existing lease's expiry.
Project credentials and model grants carry no authority for a cognitive space.

A `ModelUnlockEnvelope` contains only publisher model unlock material.
The v1 profiles use [RFC 9180](https://www.rfc-editor.org/rfc/rfc9180.html)
base mode. Select the profile matching the registered wrapping key.

| Profile | KEM / KDF / AEAD identifiers |
| --- | --- |
| HPKE-P256-HKDF-SHA256-AES256GCM | `0x0010 / 0x0001 / 0x0002` |
| HPKE-X25519-HKDF-SHA256-CHACHA20POLY1305 | `0x0020 / 0x0001 / 0x0003` |

Use the UTF-8 schema name as HPKE `info`. HPKE derives the nonce, so neither
profile carries an explicit wire nonce. HPKE AAD is the JCS bytes of the envelope with
`encapsulated_key_b64url`, `ciphertext_b64url` and `signature_b64url` omitted.
Use one Seal per new HPKE context. The platform signature also covers the KEM
output and ciphertext. Verify the envelope and recipient/model binding before
opening the ciphertext. Grant, recipient, model, release, signing suite, cipher
suite and times are authenticated.

Reject `exp <= iat`, `exp - iat > 2592000`, `iat > now + 60`, or `now >= exp`.
The bounded clock allowance applies to a future issue time only. It never
extends expiry. The default model lease is 30 days. Clients must use a locally
trusted effective clock and refuse an unusable clock or an already observed
revocation. Model lease verification is separate from offline `--learn-only`.

## Ciphertext versions and space quotas

A user or authorized device acts within its own cognitive space. The online
authentication layer binds the principal, space and permitted action. Project
membership, project keys and model grants do not confer space authorization.
User key wrapping and recovery stay on authorized devices. The service handles
signed outer metadata and the ciphertext authorized for relay. The Track A
`KeyEnvelope` and `RecoveryCommitment` schemas define their own canonical
inputs and recovery proof, independently of the publisher model suite.

The personal-space owner starts new device enrollment. Fresh PoP binds both
public keys to the addressed space. A pending device may retrieve its addressed
encrypted envelope and request its own recovery challenge. The challenge binds
the recipient key pair, space, lineage, key generation and active recovery
commitment. Verify the current registered recovery proof and consume the
challenge in the transaction that records the rebind. The owner's access to
encrypted recovery metadata is independent of device authorization. Existing
authorized holders must authenticate recipient keys before sealing.
Only an explicitly authorized issuer or a valid recovery proof can admit a
recipient. Only an authorized owner device can revoke a space device.
Revocation blocks subsequent access and rekeying excludes that device from the
new key generation. Existing offline copies are unaffected.

Stage and validate each declared ciphertext object inside its space, checking
the byte count and SHA-256 of the stored bytes. Then verify the device signature,
key generation, lineage, and the exact two-object set in `GenerationManifest`.
Only the committed version is readable for restore. The service sees declared
same-generation metadata, while the receiving device verifies the recovered
plaintext state and format before native import.

A null parent establishes a lineage with no previous version. A known parent
in the same space and lineage may advance the head or produce a retained branch
if the head already moved. Version listings can filter by lineage and report
preferred and retained branch heads separately for each represented lineage.
A missing parent, wrong space, stale key generation
or incomplete object pair leaves the head unchanged. No implicit merge occurs.

Record the manifest, quota change, transaction identity and receipt together
after durable object staging. Reusing a scoped idempotency key for the same
authorized operation and intent returns the original receipt. Different intent
with the same key yields a conflict. Preserve parent links on deletion, and
release capacity only under the retention and reference rules. Project issuance
limits and personal-space limits are separate. Capacity uses raw bytes
(512 MiB = 536870912 bytes by default and configurable per space).
Capacity exhaustion blocks additional charged storage, leaving authorized
downloads and deletion available. Audit and usage records are
server-generated, scoped and allowlisted. Activation and renewal record online
facts only. Logs and errors carry bounded IDs and labels.
