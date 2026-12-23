import { createPublicKey, verify } from 'node:crypto';
import { lstatSync, readFileSync } from 'node:fs';

const [path, archiveSignature] = process.argv.slice(2);
const archive = archiveSignature !== undefined;
const limit = archive ? 512 * 1024 * 1024 : 4_000_000;
const file = path && lstatSync(path);
if (!file || !file.isFile() || file.size === 0 || file.size > limit) throw new Error('Invalid signed update file');

const data = readFileSync(path);
let signature = archiveSignature;
let signed = data;
if (!archive) {
  const marker = Buffer.from('<!-- sparkle-signatures:\n');
  const offset = data.lastIndexOf(marker);
  const match = /^<!-- sparkle-signatures:\nedSignature: ([A-Za-z0-9+/]{86}==)\nlength: ([0-9]+)\n-->\n?$/
    .exec(data.subarray(offset).toString('utf8'));
  if (offset < 1 || !match || Number(match[2]) !== offset) {
    throw new Error('Invalid Sparkle feed signature block');
  }
  signature = match[1];
  signed = data.subarray(0, offset);
}

const decoded = Buffer.from(signature, 'base64');
const publicKey = Buffer.from('JwJT4FYAaLK0aGrghZkM7UKJTd0WpKoxFubJLXuuL+8=', 'base64');
const der = Buffer.concat([Buffer.from('302a300506032b6570032100', 'hex'), publicKey]);
const key = createPublicKey({ key: der, format: 'der', type: 'spki' });
if (decoded.length !== 64 || decoded.toString('base64') !== signature || !verify(null, signed, key, decoded)) {
  throw new Error('Custom Sparkle signature verification failed');
}
