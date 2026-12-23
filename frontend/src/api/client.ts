import type { Duplicate, LessonFields, NewLessonRequest, PlannedStep, ServerState } from './types'

// The server refuses every POST without this header, so another open web page cannot trigger actions.
const HEADERS = { 'Content-Type': 'application/json', 'X-Shiur': '1' }

async function post<Answer = unknown>(url: string, body: object = {}): Promise<Answer> {
  const response = await fetch(url, { method: 'POST', headers: HEADERS, body: JSON.stringify(body) })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.error || `שגיאה ${response.status}`)
  return data
}

export type LessonAction = 'cancel' | 'resume' | 'restart' | 'delete-files' | 'delete'
export type StepAction = 'retry' | 'mark-done' | 'skip'

export const api = {
  async state(): Promise<ServerState> {
    const response = await fetch('/api/state', { cache: 'no-store' })
    if (!response.ok) throw new Error(`שגיאה ${response.status}`)
    return response.json()
  },
  preview: (fields: LessonFields, size: number) => post<{ steps: PlannedStep[] }>('/api/preview', { ...fields, size }),
  checkLesson: (lesson: NewLessonRequest) => post<{ duplicates: Duplicate[] }>('/api/lessons/check', lesson),
  lookInDrive: (link: string) => post<{ drive_id: string; name: string; size: number }>('/api/drive/look', { link }),
  importFromDrive: (lesson: NewLessonRequest) => post('/api/drive/import', lesson),
  cancelImport: () => post('/api/drive/cancel'),
  lessonAction: (id: number, action: LessonAction) => post(`/api/lessons/${id}/${action}`),
  editLesson: (id: number, fields: Omit<LessonFields, 'day'>) => post(`/api/lessons/${id}/edit`, fields),
  stepAction: (id: number, key: string, action: StepAction, note = '') => post(`/api/lessons/${id}/steps/${key}/${action}`, { note }),
  stopServer: () => post('/api/stop'),
}
