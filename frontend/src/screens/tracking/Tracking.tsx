import CloseIcon from '@mui/icons-material/Close'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import Accordion from '@mui/material/Accordion'
import AccordionDetails from '@mui/material/AccordionDetails'
import AccordionSummary from '@mui/material/AccordionSummary'
import Box from '@mui/material/Box'
import Chip from '@mui/material/Chip'
import IconButton from '@mui/material/IconButton'
import LinearProgress from '@mui/material/LinearProgress'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import useMediaQuery from '@mui/material/useMediaQuery'
import { useState } from 'react'
import type { Lesson, ServerState } from '../../api/types'
import { STATUS_COLOR } from '../../components/statusColor'
import { byUrgency, countDone, isActive, waitingFor } from '../../lessons/progress'
import { LessonDetails } from './LessonDetails'
import type { LessonActions } from './useLessonActions'


interface Props {
  lessons: Lesson[]
  state: ServerState
  problems: Record<number, string>
  actions: LessonActions
  onClose: (id: number) => void
}

function StatusChip({ lesson }: { lesson: Lesson }) {
  const { done, all } = countDone(lesson)
  const counted = isActive(lesson) && all > 0
  return <Chip data-part="status" color={STATUS_COLOR[lesson.status]} sx={{ flex: 'none' }}
    variant={lesson.status === 'queued' || lesson.status === 'cancelled' ? 'outlined' : 'filled'}
    label={lesson.status_label + (counted ? ` · ${done} מתוך ${all}` : '')} />
}

export function Tracking({ lessons, state, problems, actions, onClose }: Props) {
  const sorted = [...lessons].sort(byUrgency)
  // More lessons than this are shown as short rows, and one of them is open. A low window has no room for two cards.
  const fullCards = useMediaQuery('(max-height: 760px)') ? 1 : 2
  // undefined: nobody chose yet, so the first row is open. null: the open row was closed.
  const [openRow, setOpenRow] = useState<number | null>()
  const open = openRow === undefined ? sorted[0]?.id : openRow

  const waiting = (lesson: Lesson) => {
    const text = waitingFor(lesson, state.lessons)
    return text && <Typography data-part="waiting" variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>{text}</Typography>
  }
  const details = (lesson: Lesson, columns: number) =>
    <LessonDetails lesson={lesson} state={state} message={problems[lesson.id]} columns={columns} actions={actions} />

  if (sorted.length > fullCards) {
    return (
      <Box id="journeys" sx={{ minHeight: 0, overflowY: { md: 'auto' } }}>
        {sorted.map(lesson => {
          const { done, all } = countDone(lesson)
          return (
            <Accordion key={lesson.id} className="lesson" data-id={lesson.id} disableGutters expanded={open === lesson.id}
              onChange={(_, expanded) => setOpenRow(expanded ? lesson.id : null)} slotProps={{ transition: { unmountOnExit: true } }}>
              <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ '& .MuiAccordionSummary-content': { my: 0.5 } }}>
                <Box sx={{ flex: 1, minWidth: 0, pe: 2 }}>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                    <Typography data-part="title" noWrap title={lesson.title} sx={{ fontWeight: 600 }}>{lesson.title}</Typography>
                    <Box sx={{ flex: 1, minWidth: 0 }}>{waiting(lesson)}</Box>
                    <StatusChip lesson={lesson} />
                  </Stack>
                  {isActive(lesson) && <LinearProgress aria-label={`התקדמות: ${lesson.title}`} variant="determinate" value={(done / Math.max(all, 1)) * 100}
                    sx={{ mt: 0.5, height: 6, borderRadius: 3 }} />}
                </Box>
              </AccordionSummary>
              <AccordionDetails sx={{ pt: 0, pb: 1 }}>{details(lesson, 2)}</AccordionDetails>
            </Accordion>
          )
        })}
      </Box>
    )
  }
  return (
    <Box id="journeys" sx={{ minHeight: 0, display: 'grid', gap: 2, alignItems: 'start', gridTemplateRows: { md: 'minmax(0, auto)' },
      gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: `repeat(${sorted.length}, minmax(0, 1fr))` } }}>
      {sorted.map(lesson => (
        <Paper key={lesson.id} component="section" className="lesson" data-id={lesson.id}
          sx={{ p: 2, minWidth: 0, maxHeight: { md: '100%' }, display: 'flex', flexDirection: 'column' }}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1, flex: 'none' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography data-part="title" variant="h2" sx={{ overflowWrap: 'anywhere' }}>{lesson.title}</Typography>
              {waiting(lesson)}
            </Box>
            <StatusChip lesson={lesson} />
            {!isActive(lesson) && <IconButton data-part="close" size="small" aria-label="סגירה" onClick={() => onClose(lesson.id)}><CloseIcon /></IconButton>}
          </Stack>
          {details(lesson, sorted.length === 1 ? 2 : 1)}
        </Paper>
      ))}
    </Box>
  )
}
