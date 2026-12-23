import AddIcon from '@mui/icons-material/Add'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import CircularProgress from '@mui/material/CircularProgress'
import Container from '@mui/material/Container'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useEffect, useRef, useState } from 'react'
import { api } from './api/client'
import type { ServerState } from './api/types'
import { Header } from './components/Header'
import { useQuestion } from './components/Question'
import { RecentLessons } from './components/RecentLessons'
import { useServerState } from './hooks/useServerState'
import { isActive } from './lessons/progress'
import { NewLessonScreen } from './screens/new-lesson/NewLessonScreen'
import { useNewLesson } from './screens/new-lesson/useNewLesson'
import { Tracking } from './screens/tracking/Tracking'
import { useLessonActions } from './screens/tracking/useLessonActions'

export default function App() {
  const { state, offline, stopped, refresh, stop } = useServerState()
  const ask = useQuestion()
  const [problem, setProblem] = useState('')
  const [recentOpen, setRecentOpen] = useState(false)

  async function stopServer() {
    const busy = state?.lessons.some(lesson => ['working', 'cancelling', 'queued'].includes(lesson.status)) || state?.drive_import?.active
    const answer = await ask({
      text: busy
        ? 'יש שיעור באמצע עבודה. הכיבוי יבטל את כל השיעורים שבתהליך וימחק את הקבצים שלהם מהשרת, ויהיה צריך להכניס אותם מחדש.\n(הסרטונים המקוריים שלכם לא נמחקים.)\n\nלכבות את השרת בכל זאת?'
        : 'לכבות את השרת? עד שיופעל שוב לא יהיה אפשר לשלוח שיעורים.',
      yes: 'כן, לכבות', no: 'לא', dangerous: true,
    })
    if (answer === null) return
    try {
      await api.stopServer()
      stop()
    } catch (error) {
      setProblem((error as Error).message)
    }
  }

  // On a computer the page is exactly as high as the window. If a small window is too low for a screen, only its middle
  // scrolls, and the main buttons stay in sight.
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: { md: '100dvh' } }}>
      <Header simulation={Boolean(state?.simulation)} stopped={stopped} onStop={stopServer} onRecent={() => setRecentOpen(true)} />
      <Container maxWidth="lg" component="main" sx={{ py: 1, flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
        {stopped && <Alert id="offlineBanner" severity="info">השרת כבוי. להפעלה: "הפעלת הפצת שיעורים" בשולחן העבודה. אפשר לסגור את הדף.</Alert>}
        {!stopped && offline && <Alert id="offlineBanner" severity="error">אין חיבור לשרת. הדף ינסה להתחבר שוב.</Alert>}
        {problem && <Alert severity="error" onClose={() => setProblem('')}>{problem}</Alert>}
        {!stopped && (state
          ? <Screens state={state} refresh={refresh} recentOpen={recentOpen} closeRecent={() => setRecentOpen(false)} />
          : !offline && <CircularProgress sx={{ alignSelf: 'center' }} />)}
      </Container>
    </Box>
  )
}

interface ScreensProps {
  state: ServerState
  refresh: () => Promise<void>
  recentOpen: boolean
  closeRecent: () => void
}

/** One screen at a time: the new-lesson form, or following the lessons. */
function Screens({ state, refresh, recentOpen, closeRecent }: ScreensProps) {
  const active = state.lessons.filter(isActive)
  const [screen, setScreen] = useState<'form' | 'tracking'>(active.length && !state.drive_import?.active ? 'tracking' : 'form')
  const [problems, setProblems] = useState<Record<number, string>>({})
  // Lessons on the tracking screen. Those in process are always there, and they stay after they end so the result is seen.
  const [openIds, setOpenIds] = useState<number[]>([])
  const activeIds = active.map(lesson => lesson.id).join()
  useEffect(() => {
    if (activeIds) setOpenIds(ids => [...new Set([...ids, ...activeIds.split(',').map(Number)])])
  }, [activeIds])

  const close = (id: number) => setOpenIds(ids => ids.filter(open => open !== id))
  const tell = (id: number, problem: string | null) => setProblems(now => {
    const { [id]: _, ...others } = now
    return problem ? { ...others, [id]: problem } : others
  })
  function open(id: number) {
    setOpenIds([id])
    setScreen('tracking')
    closeRecent()
  }

  const lessonsNow = useRef(state.lessons)
  lessonsNow.current = state.lessons
  const form = useNewLesson(state, async id => {
    const finished = lessonsNow.current.filter(lesson => lesson.status === 'done' || lesson.status === 'cancelled').map(lesson => lesson.id)
    setOpenIds(ids => [...ids.filter(open => !finished.includes(open)), id])
    await refresh()             // before the button is enabled again, so a double click cannot send twice
    setScreen('tracking')
  })
  const actions = useLessonActions({ refresh, tell, close })

  const shown = state.lessons.filter(lesson => openIds.includes(lesson.id) || isActive(lesson))
  return (
    <>
      {screen === 'form' || !shown.length ? (
        <NewLessonScreen form={form} state={state} another={active.length > 0} attention={state.lessons.find(lesson => lesson.status === 'attention')}
          onBack={() => { form.clear(); setScreen('tracking') }} onOpen={open} />
      ) : (
        <>
          <Stack direction="row" spacing={2} sx={{ alignItems: 'center', flex: 'none' }}>
            <Typography variant="h1">{active.length ? 'בתהליך' : 'תוצאות'}</Typography>
            <Typography id="keepOriginal" color="text.secondary" sx={{ flex: 1 }}>
              {active.length > 0 && 'כדאי לשמור את הסרטון המקורי עד שכתוב "ההפצה הושלמה".'}
            </Typography>
            <Button id="addLesson" size="large" variant="contained" startIcon={<AddIcon />} sx={{ flex: 'none' }} onClick={() => setScreen('form')}>
              הוספת שיעור חדש
            </Button>
          </Stack>
          <Tracking lessons={shown} state={state} problems={problems} actions={actions} onClose={close} />
        </>
      )}
      {recentOpen && <RecentLessons lessons={state.lessons} onOpen={open} onClose={closeRecent} />}
    </>
  )
}
