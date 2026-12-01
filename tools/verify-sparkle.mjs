import { createPublicKey, verify } from 'node:crypto';
import { readFileSync } from 'node:fs';

const [archive, signature] = process.argv.slice(2);
const publicKey = Buffer.from('gi1pBCemmSVpHM36dT5BJPPTcKC98QwS19mztCTyd4s=', 'base64');
const canonical = Buffer.from(signature, 'base64');
if (canonical.length !== 64 || canonical.toString('base64') !== signature) {
  throw new Error('Invalid official Sparkle signature encoding');
}
const der = Buffer.concat([Buffer.from('302a300506032b6570032100', 'hex'), publicKey]);
const key = createPublicKey({ key: der, format: 'der', type: 'spki' });
if (!verify(null, readFileSync(archive), key, canonical)) {
  throw new Error('Official Ardia Sparkle signature failed verification');
}
