// What a person can do with a lesson that is already on the server, with the question before each action.
import { api, type LessonAction, type StepAction } from '../../api/client'
import type { Lesson, Step } from '../../api/types'
import { useQuestion } from '../../components/Question'
import { alreadySent, shortName } from '../../lessons/progress'

interface Page {
  refresh: () => Promise<void>
  tell: (id: number, problem: string | null) => void
  close: (id: number) => void
}

function cancelQuestion(lesson: Lesson) {
  const { sent, maybe } = alreadySent(lesson)
  return `לבטל את השיעור "${lesson.title}"?` +
    (sent ? `\n\nכבר נשלח, ולא יימחק:\n${sent}` : '') +
    (maybe ? `\n\nבאמצע שליחה, וייתכן שכבר יצא:\n${maybe}` : '') +
    (sent || maybe ? '' : '\n\nעוד לא נשלח כלום.') +
    '\n\nאחרי הביטול אפשר להמשיך אותו או להתחיל אותו מחדש.'
}

function restartQuestion(lesson: Lesson) {
  const { sent, maybe } = alreadySent(lesson)
  if (!sent && !maybe) return `להתחיל את "${lesson.title}" מחדש מההתחלה?\n\nעוד לא נשלח ממנו כלום.`
  return `להתחיל את "${lesson.title}" מחדש מההתחלה?` +
    (sent ? `\n\nשימו לב! זה כבר נשלח, ויישלח פעם שנייה:\n${sent}` : '') +
    (maybe ? `\n\nלא ברור אם זה נשלח. צריך לבדוק קודם:\n${maybe}` : '') +
    '\n\nכדי לשלוח רק את מה שחסר, בוחרים "המשך מאיפה שנעצר" או "לנסות שוב" ליד השלב.'
}

export function useLessonActions({ refresh, tell, close }: Page) {
  const ask = useQuestion()

  async function run(lesson: Lesson, work: () => Promise<unknown>) {
    try {
      await work()
      tell(lesson.id, null)
      await refresh()
      return true
    } catch (error) {
      tell(lesson.id, (error as Error).message)
      return false
    }
  }

  const lessonAction = (lesson: Lesson, action: LessonAction) => run(lesson, () => api.lessonAction(lesson.id, action))
  const stepAction = (lesson: Lesson, step: Step, action: StepAction, note?: string) =>
    run(lesson, () => api.stepAction(lesson.id, step.key, action, note))

  return {
    async cancel(lesson: Lesson) {
      const answer = await ask({ text: cancelQuestion(lesson), yes: 'כן, לבטל את השיעור', no: 'לא, להמשיך כרגיל', dangerous: true })
      if (answer !== null) await lessonAction(lesson, 'cancel')
    },
    resume: (lesson: Lesson) => lessonAction(lesson, 'resume'),
    async restart(lesson: Lesson) {
      const { sent, maybe } = alreadySent(lesson)
      const answer = await ask({ text: restartQuestion(lesson), yes: 'כן, להתחיל מחדש', no: 'לא', dangerous: Boolean(sent || maybe) })
      if (answer !== null) await lessonAction(lesson, 'restart')
    },
    async deleteFiles(lesson: Lesson) {
      const answer = await ask({
        text: `למחוק את קובצי הווידאו של "${lesson.title}"? לא יהיה אפשר להמשיך אותו או להתחיל אותו מחדש.`,
        yes: 'כן, למחוק', no: 'לא', dangerous: true,
      })
      if (answer !== null) await lessonAction(lesson, 'delete-files')
    },
    async deleteLesson(lesson: Lesson) {
      const answer = await ask({
        text: `למחוק את "${lesson.title}" מהרשימה ואת כל הקבצים שלו? מה שכבר נשלח לא יימחק.`,
        yes: 'כן, למחוק', no: 'לא', dangerous: true,
      })
      if (answer !== null && await lessonAction(lesson, 'delete')) close(lesson.id)
    },
    async retry(lesson: Lesson, step: Step) {
      if (step.state === 'skipped') {
        const text = `השלב הזה סומן שלא יבוצע:\n• ${shortName(step, true)}\n\nלבצע אותו בכל זאת?`
        if (await ask({ text, yes: 'כן, לבצע', no: 'לא', dangerous: true }) === null) return
      }
      await stepAction(lesson, step, 'retry')
    },
    async markDone(lesson: Lesson, step: Step) {
      const note = await ask({
        text: `לסמן שזה כבר בוצע?\n• ${shortName(step, true)}`,
        yes: 'כן, בוצע', no: 'לא', note: 'מה נבדק (לא חובה)',
      })
      if (note !== null) await stepAction(lesson, step, 'mark-done', note)
    },
    skip: (lesson: Lesson, step: Step) => stepAction(lesson, step, 'skip'),
    edit: (lesson: Lesson, fields: Parameters<typeof api.editLesson>[1]) => run(lesson, () => api.editLesson(lesson.id, fields)),
  }
}

export type LessonActions = ReturnType<typeof useLessonActions>
