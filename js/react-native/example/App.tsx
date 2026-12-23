import { useEffect, useRef, useState } from 'react';
import { createPackProvider, HanziView, type HanziViewHandle } from '@carr-engineering/shenzhen-strokes-react-native';

// In an app: createStrokesProvider(() => import('@carr-engineering/shenzhen-strokes-data/base64')). In a browser the file is fetched instead.
const provider = createPackProvider({ url: '../../strokes/strokes.hzp' });

const request = () => {
  const values = new URLSearchParams(location.hash.slice(1));
  return { character: values.get('c') || '永', mode: values.get('mode') === 'quiz' ? 'quiz' as const : 'play' as const };
};

/** One character that plays or takes strokes, for the demo site. */
export function App() {
  const [now, setNow] = useState(request), [size, setSize] = useState(innerWidth);
  const view = useRef<HanziViewHandle>(null);
  useEffect(() => {
    const change = () => { const next = request(); setNow(next); if (next.mode === 'quiz') view.current?.startQuiz(); else view.current?.play(); };
    const resize = () => setSize(innerWidth);
    addEventListener('hashchange', change); addEventListener('resize', resize);
    return () => { removeEventListener('hashchange', change); removeEventListener('resize', resize); };
  }, []);
  return <HanziView ref={view} character={now.character} provider={provider} size={size} start={now.mode} />;
}
