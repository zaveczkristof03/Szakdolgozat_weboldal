/**
 * Az adatmodell TypeScript-típusai.
 *
 * Az ECGDatabase pontosan a backend /datasets válaszának egy elemét írja le.
 * Ha egy érték nincs igazolva, `null` – a felület ilyenkor "Not recorded"-et ír,
 * és SOHA nem helyettesíti kitalált értékkel (pl. 0 rekord vagy 250 Hz).
 *
 * Fontos: `records` = rekordok (felvételek) száma, `subject_count` = személyek száma;
 * `leads` = EKG-elvezetések száma, `signal_channels` = a fejlécben lévő összes jel
 * (EKG mellett pl. légzés vagy vérnyomás is). Egyik párt sem szabad összekeverni.
 */
export type AnnotationType = 'beat' | 'rhythm' | 'st' | 'waveform' | 'diagnostic' | 'signal-quality'

export const ANNOTATION_TYPES: AnnotationType[] = ['beat', 'rhythm', 'st', 'waveform', 'diagnostic', 'signal-quality']

export type ECGDatabase = {
  id: number
  name: string
  short_name: string | null
  records: number | null
  records_label: string | null
  subject_count: number | null
  frequency: number | null
  leads: number | null
  signal_channels: number | null
  category: string
  duration: string | null
  duration_min_s: number | null
  duration_max_s: number | null
  annotations: string | null
  file_format: string | null
  version: string | null
  doi: string | null
  source_database_id: string | null
  source_url: string
  provenance_url: string | null
  license: string | null
  access_conditions: string | null
  lightwave_database_id: string | null
  last_verified: string | null
  description: string
  /** Strukturált annotációtípusok (rögzített szótárból). Üres lista = nincs besorolva. */
  annotation_types: AnnotationType[]
}
