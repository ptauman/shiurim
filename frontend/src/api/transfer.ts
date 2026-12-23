// The two ways a video reaches the server: sent from this computer, or downloaded from Google Drive by the server.
import { api } from './client'
import type { NewLessonRequest } from './types'

export interface Transfer {
  finished: Promise<number>       // the id of the new lesson
  cancel: () => void
}

/** percent = null: everything arrived and it is being saved. From then on the lesson itself is cancelled. */
export function uploadVideo(file: File, lesson: NewLessonRequest, onProgress: (percent: number | null) => void): Transfer {
  const request = new XMLHttpRequest()        // fetch() cannot report upload progress
  const finished = new Promise<number>((resolve, reject) => {
    request.open('POST', '/api/lessons')
    request.setRequestHeader('X-Shiur', '1')
    request.setRequestHeader('X-Lesson', encodeURIComponent(JSON.stringify(lesson)))
    request.upload.onprogress = event => {
      if (!event.lengthComputable) return
      const percent = Math.floor((event.loaded / event.total) * 100)
      onProgress(percent < 100 ? percent : null)
    }
    request.onload = () => {
      let answer: { id?: number; error?: string } = {}
      try { answer = JSON.parse(request.responseText) } catch { /* not JSON */ }
      if (request.status >= 200 && request.status < 300 && answer.id) resolve(answer.id)
      else reject(new Error(answer.error || `השרת לא קלט את הסרטון (${request.status})`))
    }
    request.onerror = () => reject(new Error('העברת הסרטון נקטעה. בדקו ברשימה אם השיעור נקלט לפני ניסיון נוסף.'))
    request.onabort = () => reject(new Error('ההעברה בוטלה ושום דבר לא נשלח. אפשר להתחיל מחדש.'))
    request.send(file)
  })
  return { finished, cancel: () => request.abort() }
}

/** The server downloads by itself: closing the page does not stop it, and a page that is opened again can follow it. */
export async function followImport(onProgress: (percent: number, title: string) => void): Promise<number> {
  while (true) {
    const answer = await api.state().catch(() => null)
    const now = answer?.drive_import
    if (answer && !now) throw new Error('ההורדה מדרייב נעצרה כי השרת הופעל מחדש. אפשר להתחיל אותה שוב.')
    if (now?.lesson_id) return now.lesson_id
    if (now && !now.active) throw new Error(now.error)
    if (now) onProgress(now.percent, now.title)
    await new Promise(resolve => setTimeout(resolve, 1000))
  }
}
