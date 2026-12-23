import { createPackProvider, decodeBase64, type PackProvider } from '@hanzi-animator/core';

export * from '@hanzi-animator/core';
export { HanziView, type HanziViewHandle, type HanziViewProps, type LoadState } from './HanziView.js';

/** A provider for `@hanzi-animator/strokes/base64`; the text is decoded on first use. */
export function createStrokesProvider(base64: string | (() => Promise<{ default: string }>), keep?: number): PackProvider {
  return createPackProvider({ keep, bytes: async () => decodeBase64(typeof base64 === 'string' ? base64 : (await base64()).default) });
}
