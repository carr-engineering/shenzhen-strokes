const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

/** Plain base64 to bytes, for hosts such as React Native where a packaged file is easiest to ship as text. */
export function decodeBase64(text: string): Uint8Array {
  const value = new Int16Array(128).fill(-1);
  for (let i = 0; i < 64; i++) value[ALPHABET.charCodeAt(i)] = i;
  let end = text.length;
  while (end > 0 && text.charCodeAt(end - 1) === 61 && text.length - end < 2) end--;
  if (text.length % 4) throw new Error('Invalid base64 length');
  const out = new Uint8Array(Math.floor(end * 3 / 4));
  let bits = 0, held = 0, at = 0;
  for (let i = 0; i < end; i++) {
    const v = value[text.charCodeAt(i)] ?? -1;
    if (v < 0) throw new Error('Invalid base64 character');
    held = (held << 6) | v; bits += 6;
    if (bits >= 8) { bits -= 8; out[at++] = held >> bits; held &= (1 << bits) - 1; }
  }
  return out;
}
