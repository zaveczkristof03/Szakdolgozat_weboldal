/**
 * Az annotációtípus-szűrő szabályai (katalógus oldal).
 *
 * Hogyan működik? Minden adatbázishoz a katalógusban kézzel, a leírólap alapján
 * rögzített annotációtípus-lista (`annotation_types`) tartozik, rögzített szótárból.
 * A szűrő CSAK ezt a listát nézi, szabad szöveget nem. Így egy „no rhythm
 * annotations” leírás nem ad téves találatot, és az eltérő megnevezések (pl.
 * „beat labels”, „QRS annotations”) is ugyanarra a típusra képeződnek le –
 * ezt a besoroláskor kell eldönteni, nem kereséskor.
 * (Korábban kulcsszavas keresés volt az `annotations` szövegben; ennek hibáit a
 * tesztek őrzik: lásd research.test.ts.)
 */
import type { Text } from '../i18n/lang.ts'
import type { AnnotationType, ECGDatabase } from './types.ts'

export type AnnotationFocus = 'any' | AnnotationType

/** Kisbetű, a kötőjel és több szóköz egyetlen szóközzé válik: "Signal-quality" → "signal quality". */
export const normalizeTerm = (value: string): string =>
  value.toLocaleLowerCase().replace(/[-_/]+/g, ' ').replace(/\s+/g, ' ').trim()

export const annotationRules: Record<AnnotationType, { label: Text }> = {
  beat: { label: { hu: 'Szívütés-annotáció', en: 'Beat annotations' } },
  rhythm: { label: { hu: 'Ritmusannotáció', en: 'Rhythm annotations' } },
  st: { label: { hu: 'ST-annotáció', en: 'ST annotations' } },
  waveform: { label: { hu: 'Hullámhatárok (delineáció)', en: 'Waveform delineation' } },
  diagnostic: { label: { hu: 'Diagnosztikai címkék', en: 'Diagnostic labels' } },
  'signal-quality': { label: { hu: 'Jelminőség / zaj', en: 'Signal quality / noise' } },
}

/** Az annotációszűrő CSAK a strukturált listát nézi: a kategória vagy a leírás nem bizonyítja, hogy van annotáció. */
export function matchesAnnotation(db: ECGDatabase, annotation: AnnotationFocus): boolean {
  if (annotation === 'any') return true
  return db.annotation_types.includes(annotation)
}
