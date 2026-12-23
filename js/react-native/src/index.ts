import { createPackProvider, decodeBase64, type PackProvider } from '@carr-engineering/shenzhen-strokes-core';

export * from '@carr-engineering/shenzhen-strokes-core';
export { HanziView, type HanziViewHandle, type HanziViewProps, type LoadState } from './HanziView.js';

/** A provider for `@carr-engineering/shenzhen-strokes-data/base64`; the text is decoded on first use. */
export function createStrokesProvider(base64: string | (() => Promise<{ default: string }>), keep?: number): PackProvider {
  return createPackProvider({ keep, bytes: async () => decodeBase64(typeof base64 === 'string' ? base64 : (await base64()).default) });
}
