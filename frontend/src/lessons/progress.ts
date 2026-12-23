// Texts about lessons that are already on the server: short step names, what was sent, and why a lesson is waiting.
import type { Lesson, LessonStatus, Step } from '../api/types'

const ACTIVE: LessonStatus[] = ['working', 'queued', 'scheduled', 'cancelling']
export const isActive = (lesson: Lesson) => ACTIVE.includes(lesson.status)
export const isRunning = (lesson: Lesson) => lesson.status === 'working' || lesson.status === 'cancelling'

const SHORT_NAMES: Record<string, string> = {
  convert: 'הכנת הקבצים',
  drive_archive: 'גוגל דרייב: מקור לארכיון',
  drive_lesson: 'גוגל דרייב: תיקיית השיעורים',
  youtube: 'יוטיוב',
  kolhalashon: 'קול הלשון',
  kolhalashon_link: 'קול הלשון: קישור לשיעור',
  email: 'מייל סיכום',
}

/** The server's label is long ("וואטסאפ · שמע לקבוצת ..."). groups: tell the WhatsApp groups apart when there are two. */
export function shortName(step: { key: string; label: string }, groups = false) {
  const whatsapp = step.key.match(/^whatsapp_([a-z]+)_(audio|video)$/)
  if (!whatsapp) return SHORT_NAMES[step.key] ?? step.label
  const group = step.label.split('לקבוצת ')[1]
  return `וואטסאפ: ${whatsapp[2] === 'audio' ? 'שמע' : 'וידאו'}${groups && group ? ` · ${group}` : ''}`
}

export const hasSeveralGroups = (steps: { key: string }[]) =>
  new Set(steps.map(step => step.key.match(/^whatsapp_([a-z]+)_/)?.[1]).filter(Boolean)).size > 1

export const needsPerson = (step: Step) => step.state === 'failed' || step.state === 'uncertain'
export const linkIn = (step: Step) => (step.state === 'done' ? step.receipt.match(/https?:\/\/\S+/)?.[0] : undefined)

export function countDone(lesson: Lesson) {
  const wanted = lesson.steps.filter(step => step.state !== 'skipped')
  return { done: wanted.filter(step => step.state === 'done').length, all: wanted.length }
}

/** What may already have reached people, for the warnings before cancelling and before starting again. */
export function alreadySent(lesson: Lesson) {
  const deliveries = lesson.steps.filter(step => !['convert', 'email', 'kolhalashon_link'].includes(step.key))
  const groups = hasSeveralGroups(lesson.steps)
  const names = (...states: Step['state'][]) =>
    deliveries.filter(step => states.includes(step.state)).map(step => `• ${shortName(step, groups)}`).join('\n')
  return { sent: names('done'), maybe: names('running', 'uncertain') }
}

/** Why a queued lesson does not move: one conversion at a time, and one delivery at a time (app/worker/runner.py). */
export function waitingFor(lesson: Lesson, lessons: Lesson[]) {
  if (lesson.status !== 'queued') return ''
  const converting = lesson.steps.some(step => step.key === 'convert' && step.state === 'pending')
  for (const other of lessons) {
    const step = other.id !== lesson.id && other.steps.find(step => step.state === 'running')
    if (step && (step.key === 'convert') === converting) {
      return `ממתין לתורו, אחרי "${other.title}" (${shortName(step)})`
    }
  }
  return ''
}

/** Lessons that need a person first, then in the order they were added. */
export const byUrgency = (a: Lesson, b: Lesson) =>
  Number(b.status === 'attention') - Number(a.status === 'attention') || a.id - b.id
