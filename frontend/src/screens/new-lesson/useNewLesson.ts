// Everything the new-lesson form knows and does. The components next to this file only show it.
import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { followImport, uploadVideo } from '../../api/transfer'
import type { Kind, Language, LessonFields, NewLessonRequest, PlannedStep, ServerState } from '../../api/types'
import { useQuestion } from '../../components/Question'
import { cleanTitle, DETAIL, isDaily, suggestedTitle } from '../../lessons/naming'

export interface Video {
  name: string
  size: number
  file?: File             // chosen on this computer
  driveId?: string        // or found in Google Drive
}

export interface Sending {
  text: string
  percent: number | null
  cancel?: () => void
}

const EMPTY = {
  detail: '',
  note: '',
  // null: not changed by hand, so the suggestion is shown (and follows the date and the other fields)
  kind: null as Kind | null,
  language: null as Language | null,
  title: null as string | null,
  tractate: null as string | null,
  folder: null as string | null,
}

/** The same delivery in another kind of lesson: only the WhatsApp group in the key is different (plan.same_delivery). */
const sameDelivery = (key: string) => key.replace(/^whatsapp_[a-z]+_/, 'whatsapp_')

export function useNewLesson(state: ServerState, onAdded: (id: number) => Promise<void>) {
  const ask = useQuestion()
  const [draft, setDraft] = useState(EMPTY)
  const [opening, setOpening] = useState(state.opening)     // what the form opened on
  const [video, setVideo] = useState<Video | null>(null)
  const [looking, setLooking] = useState(false)
  const [steps, setSteps] = useState<PlannedStep[]>([])
  const [choices, setChoices] = useState<Record<string, boolean>>({})     // only the boxes that were touched
  const [sending, setSending] = useState<Sending | null>(null)
  const [message, setMessage] = useState('')
  const busy = useRef(false)      // a double click arrives before "sending" is shown

  const kind = draft.kind ?? opening.kind
  const language: Language = isDaily(kind) ? 'yi' : draft.language ?? (kind === opening.kind ? opening.language : 'he')
  const tractate = draft.tractate ?? state.today.tractate
  const title = draft.title ?? suggestedTitle(kind, draft.detail, tractate, state.today)
  const folder = draft.folder ?? state.kolhalashon_folders.other_defaults[language]
  const fields: LessonFields = {
    kind, language, tractate,
    detail: draft.detail.trim(),
    title: cleanTitle(title),
    note: draft.note.trim(),
    kolhalashon_folder: kind === 'other' ? folder.trim() : '',
    day: state.today.day,
  }

  // ── where it will be sent ──────────────────────────────────────────────
  const size = video?.size ?? 0
  const question = JSON.stringify([fields, size])
  useEffect(() => {
    let current = true
    const timer = setTimeout(() => {
      api.preview(fields, size).then(answer => { if (current) setSteps(answer.steps) }, () => { /* only a hint */ })
    }, 300)
    return () => { current = false; clearTimeout(timer) }
    // "question" holds all the values that the effect reads
  }, [question])     // eslint-disable-line react-hooks/exhaustive-deps

  /** A box that was unticked stays so when the kind of lesson changes, so nothing goes out by surprise. */
  function isChosen(key: string) {
    if (key in choices) return choices[key]
    return !Object.entries(choices).some(([other, chosen]) => !chosen && sameDelivery(other) === sameDelivery(key))
  }
  const destinations = steps.filter(step => step.key !== 'convert')

  function choose(key: string, chosen: boolean) {
    // Remember all the boxes as they are seen, so that this click changes only this one.
    setChoices({ ...choices, ...Object.fromEntries(destinations.map(step => [step.key, isChosen(step.key)])), [key]: chosen })
    setMessage('')
  }

  function change(changes: Partial<typeof EMPTY>) {
    setDraft(now => ({ ...now, ...changes }))
    setMessage('')            // it spoke about what was there before
  }

  // The page stays open for days: a form that nobody touched follows the clock, and one that was touched stays as it is.
  const untouched = draft === EMPTY && !video && !looking && !sending && !Object.keys(choices).length
  useEffect(() => {
    if (!untouched) return
    const now = state.opening
    if (now.kind !== opening.kind || now.language !== opening.language) setOpening(now)
  }, [state.opening, untouched, opening])

  // ── a new day while the form is open ───────────────────────────────────
  const day = useRef(state.today.day)
  useEffect(() => {
    if (day.current === state.today.day) return
    day.current = state.today.day
    if (video || draft.detail) setMessage('התאריך התחלף. כדאי לבדוק את המסכת ואת שם השיעור לפני השליחה.')
  }, [state.today.day, video, draft.detail])

  // ── the video ──────────────────────────────────────────────────────────
  function chooseFiles(files: FileList | null) {
    if (sending || looking || !files?.length) return
    if (files.length !== 1 || !files[0].size) return setMessage('יש לבחור קובץ סרטון אחד שאינו ריק.')
    setVideo({ name: files[0].name, size: files[0].size, file: files[0] })
    setMessage('')
  }

  async function findInDrive(link: string) {
    if (sending || looking) return
    if (!link.trim()) return setMessage('צריך להדביק את הקישור לסרטון מגוגל דרייב.')
    setLooking(true)
    setVideo(null)
    setMessage('')
    try {
      const found = await api.lookInDrive(link.trim())
      setVideo({ name: found.name, size: found.size, driveId: found.drive_id })
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      setLooking(false)
    }
  }

  // ── sending ────────────────────────────────────────────────────────────
  function clear() {
    setDraft(EMPTY)
    setVideo(null)
    setChoices({})            // the next lesson starts with everything ticked
    setMessage('')
  }

  async function confirmDuplicates(lesson: NewLessonRequest) {
    const { duplicates } = await api.checkLesson(lesson)      // everything that can be refused, before gigabytes move
    if (!duplicates.length) return lesson
    const list = duplicates.map(item => `${item.title} — ${item.status}`).join('\n')
    const sent = [...new Set(duplicates.flatMap(item => item.sent))].map(text => '• ' + text).join('\n')
    const answer = await ask({
      text: `הסרטון הזה כבר נקלט:\n${list}` +
        (sent ? `\n\nשימו לב! זה כבר נשלח (או שאולי נשלח), ויישלח פעם שנייה:\n${sent}` : '') +
        '\n\nלקלוט אותו שוב כשיעור חדש?',
      yes: 'כן, לקלוט שוב', no: 'לא', dangerous: true,
    })
    return answer === null ? null : { ...lesson, force: true }
  }

  const askToStop = (text: string, stop: () => void) => async () => {
    if (await ask({ text, yes: 'כן, לבטל', no: 'לא, להמשיך', dangerous: true }) !== null) stop()
  }

  function followDownload() {
    const cancel = askToStop('לבטל את ההורדה מדרייב? שום דבר עוד לא נשלח.', () => void api.cancelImport().catch(() => {}))
    return followImport((percent, name) => setSending({ text: `מוריד מדרייב · ${name}`, percent, cancel }))
  }

  /** Shows progress while work() brings the video, and then opens the new lesson. */
  async function transfer(work: () => Promise<number | null>) {
    if (busy.current) return
    busy.current = true
    setSending({ text: 'בודק…', percent: null })
    try {
      const id = await work()
      if (id === null) return
      clear()
      await onAdded(id)
    } catch (error) {
      setMessage((error as Error).message)
    } finally {
      busy.current = false
      setSending(null)
    }
  }

  function send() {
    if (!video) return setMessage('קודם צריך לבחור סרטון.')
    const detail = DETAIL[kind]
    if (detail && !fields.detail) return setMessage(detail.missing)
    setMessage('')
    void transfer(async () => {
      const lesson = await confirmDuplicates({
        ...fields, original_name: video.name, size: video.size,
        modified: video.file ? video.file.lastModified : `drive:${video.driveId}`,
        skip: destinations.map(step => step.key).filter(key => !isChosen(key)),
      })
      if (!lesson) return null
      if (video.driveId) {
        await api.importFromDrive({ ...lesson, drive_id: video.driveId })
        return followDownload()
      }
      const upload = uploadVideo(video.file!, lesson, percent => setSending(
        percent === null ? { text: 'שומר…', percent } : { text: 'מעביר את הסרטון', percent, cancel }))
      const cancel = askToStop('לבטל את העברת הסרטון? שום דבר עוד לא נשלח.', upload.cancel)
      return upload.finished
    })
  }

  // The page was opened again while the server is downloading.
  const resumed = useRef(false)
  useEffect(() => {
    if (resumed.current) return
    resumed.current = true
    if (state.drive_import?.active) void transfer(followDownload)
  }, [])     // eslint-disable-line react-hooks/exhaustive-deps

  // Leaving the page would cut an upload. A download from Drive goes on without the page.
  const uploading = Boolean(sending && video?.file)
  useEffect(() => {
    if (!uploading) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    addEventListener('beforeunload', warn)
    return () => removeEventListener('beforeunload', warn)
  }, [uploading])

  return {
    draft, kind, fields, title, tractate, folder, language, video, looking, destinations, sending, message,
    started: Boolean(video || looking || draft.detail.trim() || draft.title !== null),
    change,
    changeKind: (kind: Kind) => change({ kind, detail: '', title: null, folder: null }),
    isChosen, choose, chooseFiles, findInDrive, send, clear,
  }
}

export type NewLesson = ReturnType<typeof useNewLesson>
