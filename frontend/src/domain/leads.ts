/**
 * Elvezetéstérkép: a felvett jelnevekből megmutatja, mely elektródák vesznek részt.
 *
 * Csak a forrás fejlécében szereplő jelneveket használjuk. Egy név csak akkor
 * kerül a térképre, ha egyértelműen egy szabványos elvezetés (pl. „II”, „MLII”,
 * „V5”). Az olyan általános nevek, mint „ECG1”, nem mondják meg, hová került az
 * elektróda: ezeket „nem azonosítható” listában mutatjuk, és nem találgatunk.
 *
 * Fontos korlát: a térkép a szabványos (nyugalmi, 12-elvezetéses) elektródahelyeket
 * rajzolja. A módosított elvezetéseknél (MLII, MV1 stb., Holter- vagy Mason–Likar-
 * elrendezés) az elektródák valójában a törzsön vannak, és a pontos helyük
 * felvételenként eltérhet; ezeket a térkép csak a NÉVLEGES megfelelőjükkel jelöli,
 * és külön listában (`modified`) jelezzük, hogy a valós elhelyezés más.
 */

export type Electrode = 'RA' | 'LA' | 'LL' | 'V1' | 'V2' | 'V3' | 'V4' | 'V5' | 'V6'

export const ELECTRODES: Electrode[] = ['RA', 'LA', 'LL', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6']

// Végtagi elvezetések: melyik két (vagy három) elektróda adja a jelet.
const LIMB: Record<string, Electrode[]> = {
  I: ['RA', 'LA'],
  II: ['RA', 'LL'],
  III: ['LA', 'LL'],
  AVR: ['RA', 'LA', 'LL'],
  AVL: ['RA', 'LA', 'LL'],
  AVF: ['RA', 'LA', 'LL'],
}

// Azonos jelentésű nevek: módosított (Holter) és európai jelölések.
const ALIASES: Record<string, string> = {
  MLI: 'I', MLII: 'II', ML2: 'II', MLIII: 'III', ML3: 'III',
  D1: 'I', D2: 'II', D3: 'III', DI: 'I', DII: 'II', DIII: 'III',
}

export type LeadMap = {
  active: Set<Electrode>
  /** A felismert elvezetések szabványos nevei (pl. „MLII” → „II”). */
  leads: Set<string>
  mapped: string[]
  /** Módosított (pl. Holter, Mason–Likar) elvezetések: a térkép csak a névleges helyet mutatja. */
  modified: string[]
  unmapped: string[]
}

/** Módosított elvezetés-e a név (ML…, MV…): ezeknél az elektródák a törzsön vannak. */
export function isModifiedLead(name: string): boolean {
  const key = name.trim().toUpperCase().replace(/[\s_-]/g, '')
  return /^ML(I{1,3}|[23])$/.test(key) || /^MV[1-6]$/.test(key)
}

export function canonicalLead(name: string): string | null {
  const key = name.trim().toUpperCase().replace(/[\s_-]/g, '')
  const base = ALIASES[key] ?? key
  if (base in LIMB) return base
  // Mellkasi elvezetés (V1–V6) és módosított változata (MV1–MV6).
  const chest = /^M?V([1-6])$/.exec(base)
  return chest ? `V${chest[1]}` : null
}

export function mapLeads(signalNames: string[]): LeadMap {
  const active = new Set<Electrode>()
  const leads = new Set<string>()
  const mapped: string[] = []
  const modified: string[] = []
  const unmapped: string[] = []
  for (const name of signalNames) {
    const lead = canonicalLead(name)
    if (!lead) {
      unmapped.push(name)
      continue
    }
    mapped.push(name)
    if (isModifiedLead(name)) modified.push(name)
    leads.add(lead)
    for (const electrode of LIMB[lead] ?? [lead as Electrode]) active.add(electrode)
  }
  return { active, leads, mapped, modified, unmapped }
}
