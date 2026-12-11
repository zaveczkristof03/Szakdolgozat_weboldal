/**
 * Advanced Compare – legfeljebb 4 adatbázis összehasonlítása.
 *
 * A sorok listája itt van, nem a komponensben, így a CSV-export és a táblázat
 * ugyanazt használja, és tesztelhető.
 */
import type { Lang, Text } from '../i18n/lang.ts'
import type { ECGDatabase } from './types.ts'
import { formatNumber, hasText } from './format.ts'
import { annotationRules } from './matching.ts'

export const MAX_COMPARE_DATASETS = 4

export function toggleCompareSelection(current: number[], datasetId: number): { ids: number[]; limitReached: boolean } {
  if (current.includes(datasetId)) return { ids: current.filter((id) => id !== datasetId), limitReached: false }
  if (current.length >= MAX_COMPARE_DATASETS) return { ids: current, limitReached: true }
  return { ids: [...current, datasetId], limitReached: false }
}

export type ComparisonRow = {
  group: Text
  label: Text
  value: (db: ECGDatabase, lang: Lang) => string | null
  /** Kulcsfontosságú eltérés: a kutatási alkalmasságot közvetlenül befolyásolja. */
  key?: boolean
}

const optionalNumber = (value: number | null, lang: Lang, unit = '') => (value === null ? null : `${formatNumber(value, lang)}${unit}`)

/** Felvételi hossz másodpercben: „10 s” vagy „9–61 s”; ha bármelyik határ hiányzik, nincs érték. */
export function durationRange(db: ECGDatabase, lang: Lang): string | null {
  if (db.duration_min_s === null || db.duration_max_s === null) return null
  const min = formatNumber(db.duration_min_s, lang)
  const max = formatNumber(db.duration_max_s, lang)
  return min === max ? `${min} s` : `${min}–${max} s`
}

export const comparisonRows: ComparisonRow[] = [
  { group: { hu: 'Azonosítás', en: 'Identification' }, label: { hu: 'Rövid név', en: 'Short name' }, value: (db) => db.short_name },
  { group: { hu: 'Azonosítás', en: 'Identification' }, label: { hu: 'Verzió', en: 'Version' }, value: (db) => db.version },
  { group: { hu: 'Azonosítás', en: 'Identification' }, label: { hu: 'DOI', en: 'DOI' }, value: (db) => db.doi },
  { group: { hu: 'Azonosítás', en: 'Identification' }, label: { hu: 'Forrásazonosító', en: 'Source database ID' }, value: (db) => db.source_database_id },
  { group: { hu: 'Méret', en: 'Dataset size' }, label: { hu: 'Rekordszám', en: 'Records' }, value: (db, lang) => optionalNumber(db.records, lang), key: true },
  { group: { hu: 'Méret', en: 'Dataset size' }, label: { hu: 'Személyszám', en: 'Subject count' }, value: (db, lang) => optionalNumber(db.subject_count, lang), key: true },
  { group: { hu: 'Méret', en: 'Dataset size' }, label: { hu: 'Rekordleírás', en: 'Record description' }, value: (db) => db.records_label },
  { group: { hu: 'Jelstruktúra', en: 'Signal structure' }, label: { hu: 'Mintavételezés', en: 'Sampling frequency' }, value: (db, lang) => optionalNumber(db.frequency, lang, ' Hz'), key: true },
  { group: { hu: 'Jelstruktúra', en: 'Signal structure' }, label: { hu: 'EKG-elvezetések száma', en: 'Number of ECG leads' }, value: (db, lang) => optionalNumber(db.leads, lang), key: true },
  { group: { hu: 'Jelstruktúra', en: 'Signal structure' }, label: { hu: 'Jelcsatornák száma', en: 'Signal channels' }, value: (db, lang) => optionalNumber(db.signal_channels, lang) },
  { group: { hu: 'Jelstruktúra', en: 'Signal structure' }, label: { hu: 'Felvételi hossz', en: 'Recording length' }, value: (db, lang) => durationRange(db, lang), key: true },
  { group: { hu: 'Jelstruktúra', en: 'Signal structure' }, label: { hu: 'Felvételi időtartam (leírás)', en: 'Recording duration (description)' }, value: (db) => db.duration },
  { group: { hu: 'Annotációk', en: 'Annotations' }, label: { hu: 'Annotációtípusok', en: 'Annotation types' }, value: (db, lang) => (db.annotation_types.length ? db.annotation_types.map((type) => annotationRules[type].label[lang]).join(', ') : null), key: true },
  { group: { hu: 'Annotációk', en: 'Annotations' }, label: { hu: 'Annotációk leírása', en: 'Annotation description' }, value: (db) => db.annotations },
  { group: { hu: 'Technikai adatok', en: 'Technical' }, label: { hu: 'Fájlformátum', en: 'File format' }, value: (db) => db.file_format, key: true },
  { group: { hu: 'Hozzáférés', en: 'Access & reuse' }, label: { hu: 'Licenc', en: 'License' }, value: (db) => db.license, key: true },
  { group: { hu: 'Hozzáférés', en: 'Access & reuse' }, label: { hu: 'Hozzáférési feltételek', en: 'Access conditions' }, value: (db) => db.access_conditions },
  { group: { hu: 'Forrás és ellenőrzés', en: 'Source & verification' }, label: { hu: 'Utolsó ellenőrzés', en: 'Last verified' }, value: (db) => db.last_verified },
  { group: { hu: 'Forrás és ellenőrzés', en: 'Source & verification' }, label: { hu: 'Hivatalos forrás', en: 'Official source URL' }, value: (db) => db.source_url || null },
  { group: { hu: 'Forrás és ellenőrzés', en: 'Source & verification' }, label: { hu: 'Eredetforrás', en: 'Provenance URL' }, value: (db) => db.provenance_url },
  { group: { hu: 'Megjelenítés', en: 'Visualization' }, label: { hu: 'LightWAVE-azonosító', en: 'LightWAVE database ID' }, value: (db) => db.lightwave_database_id },
]

const isMissing = (value: string | null) => !hasText(value)

/**
 * Egy sor állapota:
 * - `same`: minden érték megvan, és mind azonos;
 * - `different`: legalább két MEGLÉVŐ érték eltér egymástól;
 * - `incomparable`: valamelyik érték hiányzik, a meglévők pedig nem térnek el –
 *   ilyenkor nem tudjuk, azonos-e, ezért nem jelöljük sem azonosnak, sem eltérőnek.
 */
export type RowStatus = 'same' | 'different' | 'incomparable'
export type EvaluatedRow = ComparisonRow & { values: Array<string | null>; status: RowStatus; different: boolean; missing: boolean }

export function rowStatus(values: Array<string | null>): RowStatus {
  const present = values.filter((value) => !isMissing(value)).map((value) => String(value).trim().toLocaleLowerCase())
  if (new Set(present).size > 1) return 'different'
  return present.length === values.length ? 'same' : 'incomparable'
}

export function evaluateComparison(databases: ECGDatabase[], options: { differencesOnly: boolean; showMissing: boolean }, lang: Lang = 'hu'): EvaluatedRow[] {
  return comparisonRows
    .map((row) => {
      const values = databases.map((db) => row.value(db, lang))
      const status = rowStatus(values)
      return { ...row, values, status, different: status === 'different', missing: values.some(isMissing) }
    })
    .filter((row) => (!options.differencesOnly || row.different) && (options.showMissing || !row.missing))
}
