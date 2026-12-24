// What the Python server answers (app/web/server.py). Only the fields the page uses.

export type Kind = 'daf' | 'chumash' | 'sfat' | 'other'
export type Language = 'he' | 'yi'
export type LessonStatus = 'queued' | 'working' | 'scheduled' | 'attention' | 'done' | 'cancelling' | 'cancelled'
export type StepState = 'pending' | 'running' | 'done' | 'failed' | 'uncertain' | 'waiting' | 'skipped'

export interface Step {
  key: string
  label: string
  state: StepState
  state_label: string
  percent: number | null
  detail: string
  receipt: string
}

export interface Lesson {
  id: number
  title: string
  detail: string
  note: string
  kind: Kind
  language: Language
  tractate: string
  kolhalashon_folder: string
  status: LessonStatus
  status_label: string
  files_deleted: number
  delivery_started: boolean
  steps: Step[]
  events: { at: string; text: string }[]
}

export interface DriveImport {
  title: string
  percent: number
  active: boolean
  error: string
  lesson_id: number | null
}

export interface ServerState {
  opening: { kind: Kind; language: Language }     // what the form opens on, by day and hour
  today: { day: string; parsha: string; tractate: string }
  tractates: string[]
  kinds: Record<Kind, string>
  kolhalashon_folders: { roots: Record<Language, string>; other_defaults: Record<Language, string> }
  simulation: boolean
  drive_import: DriveImport | null
  lessons: Lesson[]
}

export interface LessonFields {
  kind: Kind
  language: Language
  detail: string
  title: string
  note: string
  tractate: string
  kolhalashon_folder: string
  day: string
}

export interface NewLessonRequest extends LessonFields {
  original_name: string
  modified: number | string
  size: number
  skip: string[]
  force?: boolean
  drive_id?: string
}

export interface PlannedStep {
  key: string
  label: string
}

export interface Duplicate {
  id: number
  title: string
  status: string
  sent: string[]
}
