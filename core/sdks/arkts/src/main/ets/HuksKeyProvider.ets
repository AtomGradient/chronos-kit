// SPDX-License-Identifier: LicenseRef-AtomGradient-Proprietary
// Copyright (c) 2026 AtomGradient. All rights reserved.
//
// Typed HarmonyOS HUKS (`@ohos.security.huks` / `@kit.UniversalKeystoreKit`) hardware
// owner-key derivation adapter. Never fabricates hardware TEE output on host: callers on
// HarmonyOS NEXT pass the platform `@ohos.security.huks` module, while host verification
// tests pass explicit mock backends (and real HarmonyOS NEXT device execution remains OPEN
// until a physical HarmonyOS NEXT device is registered).

import { ChronosNativeError } from './ChronosV9Types';

export interface HuksParam {
  tag: number;
  value: number | bigint | boolean | Uint8Array;
}

export interface HuksOptions {
  properties?: HuksParam[];
  inData?: Uint8Array;
}

export interface HuksSessionHandle {
  handle: number;
  challenge?: Uint8Array;
}

export interface HuksReturnResult {
  outData?: Uint8Array;
}

export interface HuksBackend {
  isKeyItemExist(keyAlias: string, options: HuksOptions): Promise<boolean>;
  generateKeyItem(keyAlias: string, options: HuksOptions): Promise<void>;
  initSession(keyAlias: string, options: HuksOptions): Promise<HuksSessionHandle>;
  updateSession(handle: number, options: HuksOptions): Promise<HuksReturnResult>;
  finishSession(handle: number, options: HuksOptions): Promise<HuksReturnResult>;
  abortSession(handle: number, options: HuksOptions): Promise<void>;
}

// Official OpenHarmony 5.0 / API 12 `@ohos.security.huks` tag & algorithm constants:
//   HuksTagType.HUKS_TAG_TYPE_UINT = 2 << 28 = 0x20000000
//   HUKS_TAG_ALGORITHM = UINT | 1, HUKS_TAG_PURPOSE = UINT | 2,
//   HUKS_TAG_KEY_SIZE = UINT | 3, HUKS_TAG_DIGEST = UINT | 4,
//   HUKS_TAG_KEY_STORAGE_FLAG = UINT | 1002 = 0x200003ea
//   HuksKeyAlg.HUKS_ALG_HMAC = 50, HuksKeyPurpose.HUKS_KEY_PURPOSE_MAC = 128,
//   HuksKeySize.HUKS_AES_KEY_SIZE_256 = 256, HuksKeyDigest.HUKS_DIGEST_SHA256 = 12,
//   HuksKeyStorageType.HUKS_STORAGE_ONLY_USED_IN_HUKS = 2
export const HUKS_TAG_ALGORITHM: number = 0x20000001;
export const HUKS_TAG_PURPOSE: number = 0x20000002;
export const HUKS_TAG_KEY_SIZE: number = 0x20000003;
export const HUKS_TAG_DIGEST: number = 0x20000004;
export const HUKS_TAG_KEY_STORAGE_FLAG: number = 0x200003ea;

export const HUKS_ALG_HMAC: number = 50;
export const HUKS_KEY_PURPOSE_MAC: number = 128;
export const HUKS_KEY_SIZE_256: number = 256;
export const HUKS_DIGEST_SHA256: number = 12;
export const HUKS_STORAGE_ONLY_USED_IN_HUKS: number = 2;

function isAllowedAliasChar(code: number): boolean {
  const isDigit: boolean = code >= 0x30 && code <= 0x39;
  const isUpper: boolean = code >= 0x41 && code <= 0x5a;
  const isLower: boolean = code >= 0x61 && code <= 0x7a;
  const isPunct: boolean = code === 0x2e || code === 0x5f || code === 0x2d; // . _ -
  return isDigit || isUpper || isLower || isPunct;
}

export function validateHuksKeyAlias(keyAlias: string): void {
  if (typeof keyAlias !== 'string' || keyAlias.length < 1 || keyAlias.length > 64) {
    throw new ChronosNativeError('huks key alias', -22);
  }
  for (let i: number = 0; i < keyAlias.length; i += 1) {
    const code: number = keyAlias.charCodeAt(i);
    if (!isAllowedAliasChar(code)) {
      throw new ChronosNativeError('huks key alias', -22);
    }
  }
}

export function encodeStrictUtf8Bytes(text: string, opName: string): Uint8Array {
  if (typeof text !== 'string' || text.length === 0) {
    throw new ChronosNativeError(opName, -22);
  }
  const bytes: number[] = [];
  for (let i: number = 0; i < text.length; i += 1) {
    let cp: number = text.charCodeAt(i);
    if (cp === 0) {
      throw new ChronosNativeError(opName, -22);
    }
    if (cp >= 0xd800 && cp <= 0xdbff) {
      if (i + 1 >= text.length) {
        throw new ChronosNativeError(opName, -22);
      }
      const low: number = text.charCodeAt(i + 1);
      if (low < 0xdc00 || low > 0xdfff) {
        throw new ChronosNativeError(opName, -22);
      }
      cp = 0x10000 + (((cp - 0xd800) << 10) | (low - 0xdc00));
      i += 1;
    } else if (cp >= 0xdc00 && cp <= 0xdfff) {
      throw new ChronosNativeError(opName, -22);
    }

    if (cp < 0x80) {
      bytes.push(cp);
    } else if (cp < 0x800) {
      bytes.push(0xc0 | (cp >> 6));
      bytes.push(0x80 | (cp & 0x3f));
    } else if (cp < 0x10000) {
      bytes.push(0xe0 | (cp >> 12));
      bytes.push(0x80 | ((cp >> 6) & 0x3f));
      bytes.push(0x80 | (cp & 0x3f));
    } else {
      bytes.push(0xf0 | (cp >> 18));
      bytes.push(0x80 | ((cp >> 12) & 0x3f));
      bytes.push(0x80 | ((cp >> 6) & 0x3f));
      bytes.push(0x80 | (cp & 0x3f));
    }
  }
  const out: Uint8Array = new Uint8Array(bytes.length);
  for (let i: number = 0; i < bytes.length; i += 1) {
    out[i] = bytes[i];
    bytes[i] = 0;
  }
  return out;
}

const HEX_DIGITS: string = '0123456789abcdef';

function encodeLowerHex32(mac: Uint8Array): string {
  if (!(mac instanceof Uint8Array) || mac.byteLength !== 32) {
    throw new ChronosNativeError('huks derive owner key', -403);
  }
  let nonZeroBits: number = 0;
  let hex: string = '';
  for (let i: number = 0; i < 32; i += 1) {
    const b: number = mac[i];
    nonZeroBits = nonZeroBits | b;
    hex += HEX_DIGITS.charAt((b >> 4) & 0x0f) + HEX_DIGITS.charAt(b & 0x0f);
  }
  if (nonZeroBits === 0) {
    throw new ChronosNativeError('huks derive owner key', -403);
  }
  return hex;
}

export async function deriveHuksOwnerKeyHex(
  backend: HuksBackend,
  keyAlias: string,
  domainContext: string
): Promise<string> {
  if (!backend) {
    throw new ChronosNativeError('huks backend', -22);
  }
  validateHuksKeyAlias(keyAlias);
  if (typeof domainContext !== 'string' || domainContext.length === 0) {
    throw new ChronosNativeError('huks domain context', -22);
  }
  const messageBytes: Uint8Array = encodeStrictUtf8Bytes(
    `chronos.v9.ohos.owner.v1:${domainContext}`,
    'huks domain context'
  );

  const emptyOpts: HuksOptions = {};
  const genProps: HuksParam[] = [
    { tag: HUKS_TAG_ALGORITHM, value: HUKS_ALG_HMAC },
    { tag: HUKS_TAG_PURPOSE, value: HUKS_KEY_PURPOSE_MAC },
    { tag: HUKS_TAG_KEY_SIZE, value: HUKS_KEY_SIZE_256 },
    { tag: HUKS_TAG_DIGEST, value: HUKS_DIGEST_SHA256 },
  ];
  const macProps: HuksParam[] = [
    { tag: HUKS_TAG_ALGORITHM, value: HUKS_ALG_HMAC },
    { tag: HUKS_TAG_PURPOSE, value: HUKS_KEY_PURPOSE_MAC },
    { tag: HUKS_TAG_KEY_SIZE, value: HUKS_KEY_SIZE_256 },
    { tag: HUKS_TAG_DIGEST, value: HUKS_DIGEST_SHA256 },
  ];

  let outBufToWipe: Uint8Array | null = null;
  try {
    const exists: boolean = await backend.isKeyItemExist(keyAlias, emptyOpts);
    if (!exists) {
      const genOpts: HuksOptions = { properties: genProps };
      await backend.generateKeyItem(keyAlias, genOpts);
    }

    const initOpts: HuksOptions = { properties: macProps };
    const session: HuksSessionHandle = await backend.initSession(keyAlias, initOpts);
    if (!session || typeof session.handle !== 'number' || !Number.isFinite(session.handle)) {
      throw new ChronosNativeError('huks init session', -403);
    }

    let finished: boolean = false;
    try {
      const updateOpts: HuksOptions = {
        properties: macProps,
        inData: messageBytes,
      };
      await backend.updateSession(session.handle, updateOpts);

      const finishOpts: HuksOptions = {
        properties: macProps,
        inData: new Uint8Array(0),
      };
      const fin: HuksReturnResult = await backend.finishSession(session.handle, finishOpts);
      finished = true;
      if (!fin || !fin.outData) {
        throw new ChronosNativeError('huks derive owner key', -403);
      }
      outBufToWipe = fin.outData;
      return encodeLowerHex32(fin.outData);
    } catch (err) {
      if (!finished) {
        try {
          await backend.abortSession(session.handle, emptyOpts);
        } catch (_abortErr) {
          // Preserve primary error after best-effort HUKS TEE handle cleanup.
        }
      }
      if (err instanceof ChronosNativeError) {
        throw err;
      }
      throw new ChronosNativeError('huks derive owner key', -403);
    }
  } finally {
    messageBytes.fill(0);
    if (outBufToWipe !== null) {
      outBufToWipe.fill(0);
    }
  }
}
