/** Colours and pen widths; widths are in glyph units (the box is 1024 wide). */
export interface AnimatorStyle {
  background: string; outline: string; stroke: string; radical: string; hint: string; trace: string; error: string; grid: string; showGrid: boolean;
  /** One colour per part of the character. Leave empty to colour the radical only. */
  componentColors: readonly string[];
  revealWidth: number; traceWidth: number; medianStartExtension: number;
}

export const lightComponentColors: readonly string[] = Object.freeze(['#283D32', '#3F6D50', '#9E7338', '#625C3D', '#718861', '#AE8B57']);
export const darkComponentColors: readonly string[] = Object.freeze(['#D0DBCD', '#9FC39F', '#D3AE6C', '#ACA77E', '#7FAA84', '#C2A078']);
export const defaultLightStyle: Readonly<AnimatorStyle> = Object.freeze({ background: '#FAF9F5', outline: '#283D3229', stroke: '#283D32', radical: '#3F6D50', hint: '#3F6D5094', trace: '#9E7338', error: '#B34235', grid: '#283D3229', showGrid: true, componentColors: lightComponentColors, revealWidth: 200, traceWidth: 34, medianStartExtension: 100 });
export const defaultDarkStyle: Readonly<AnimatorStyle> = Object.freeze({ ...defaultLightStyle, background: '#171C18', outline: '#D0DBCD29', stroke: '#D0DBCD', radical: '#9FC39F', hint: '#9FC39F94', trace: '#D3AE6C', error: '#EA8A7F', grid: '#D0DBCD29', componentColors: darkComponentColors });
export const defaultStyle = defaultLightStyle;

/** The colour of a stroke once it is drawn. */
export function strokeColor(style: AnimatorStyle, hasComponents: boolean, stroke: { isRadical: boolean; componentIndex: number | null }): string {
  if (hasComponents && style.componentColors.length) return style.componentColors[(stroke.componentIndex ?? -1) % style.componentColors.length] ?? style.stroke;
  return stroke.isRadical ? style.radical : style.stroke;
}
