// The virtual project contains exactly one absolute path, /main.gen.
import { sha256 } from '@noble/hashes/sha256';
import { bytesToHex } from '@noble/hashes/utils';

export function readFileSync() {
  throw new Error('Imports require the Genesis CLI. The playground accepts one file.');
}
export function resolve(...parts) {
  const segments = [];
  for (const s of parts.join('/').split('/')) {
    if (s === '..') segments.pop();
    else if (s && s !== '.') segments.push(s);
  }
  return '/' + segments.join('/');
}
export function dirname(file) {
  return file.slice(0, file.lastIndexOf('/')) || '/';
}
export function basename(file, suffix = '') {
  const name = file.slice(file.lastIndexOf('/') + 1);
  return suffix && name.endsWith(suffix) ? name.slice(0, -suffix.length) : name;
}
export function extname(file) {
  const name = basename(file);
  const dot = name.lastIndexOf('.');
  return dot <= 0 ? '' : name.slice(dot);
}
export function createHash(algorithm) {
  if (algorithm !== 'sha256') throw Error('Only SHA-256 is available');
  const digest = sha256.create();
  return {
    update(text) { digest.update(text); return this; },
    digest(format) {
      if (format !== 'hex') throw Error('Only hexadecimal digests are available');
      return bytesToHex(digest.digest());
    },
  };
}
