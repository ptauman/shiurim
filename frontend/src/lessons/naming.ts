// Texts about a lesson that has not been sent yet: what has to be filled in, and the title that is suggested.
import type { Kind, ServerState } from '../api/types'

export const cleanTitle = (title: string) => title.trim().replace(/\s+/g, ' ').replace(/["״]/g, "''")
export const isDaily = (kind: Kind) => kind === 'daf' || kind === 'chumash'

/** The detail field of each kind. "other" has none. */
export const DETAIL: Partial<Record<Kind, { label: string; example: string; missing: string }>> = {
  daf: { label: 'דף או טווח דפים', example: 'למשל כ״ג-כ״ה', missing: 'יש להזין דף או טווח דפים.' },
  chumash: { label: 'חלק בפרשה', example: 'למשל רביעי', missing: 'יש להזין את החלק בפרשה.' },
  sfat: {
    label: 'שנת הקטע בשפת אמת',
    example: 'למשל תרנ״ח',
    missing: 'יש להזין את שנת הקטע בשפת אמת (למשל תרנ״ח).',
  },
}

export function suggestedTitle(kind: Kind, detail: string, tractate: string, today: ServerState['today']) {
  const parsha = today.parsha ? `פרשת ${today.parsha}` : ''       // none in a holiday week
  switch (kind) {
    case 'daf': return cleanTitle(`דף היומי מסכת ${tractate} דף ${detail} יידיש`)
    case 'chumash': return cleanTitle(`חומש רשי ${parsha} ${detail} יידיש`)
    case 'sfat': return cleanTitle(`שפת אמת ${parsha}`)
    case 'other': return ''
  }
}

export const formatDay = (day: string) => day.split('-').reverse().join('.')
export const formatSize = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} ג״ב` : `${Math.max(1, Math.round(bytes / 1e6))} מ״ב`)
