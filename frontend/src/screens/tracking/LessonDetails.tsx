import MoreHorizIcon from '@mui/icons-material/MoreHoriz'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import Menu from '@mui/material/Menu'
import MenuItem from '@mui/material/MenuItem'
import Stack from '@mui/material/Stack'
import { useState } from 'react'
import type { Lesson, ServerState } from '../../api/types'
import { hasSeveralGroups, isRunning } from '../../lessons/progress'
import { EditDialog } from './EditDialog'
import { StepRow } from './StepRow'
import type { LessonActions } from './useLessonActions'

interface Props {
  lesson: Lesson
  state: ServerState
  message?: string            // why the last action was refused
  columns: number             // the steps of a wide card stand in two columns, so it fits without scrolling
  actions: LessonActions
}

/** The steps of one lesson and what can be done with it. Shown in a card, or inside a row when there are many lessons. */
export function LessonDetails({ lesson, state, message, columns, actions }: Props) {
  const [menu, setMenu] = useState<HTMLElement | null>(null)
  const [editing, setEditing] = useState(false)
  const [journal, setJournal] = useState(false)
  const groups = hasSeveralGroups(lesson.steps)
  const canStartAgain = !lesson.files_deleted && ['cancelled', 'attention'].includes(lesson.status)
  const fromMenu = (action: () => void) => () => { setMenu(null); action() }

  return (
    <>
      {message && <Alert data-part="message" severity="error" sx={{ mb: 1 }}>{message}</Alert>}
      {lesson.status === 'cancelled' && Boolean(lesson.files_deleted) && (
        <Alert severity="info" sx={{ mb: 1.5 }}>הקבצים נמחקו. כדי לשלוח את השיעור צריך להכניס את הסרטון מחדש.</Alert>
      )}

      <Box component="ol" className="steps" sx={{ m: 0, p: 0, listStyle: 'none', minHeight: 0, overflowY: { md: 'auto' }, columnCount: { xs: 1, md: columns }, columnGap: 5 }}>
        {lesson.steps.map(step => <StepRow key={step.key} lesson={lesson} step={step} groups={groups} actions={actions} />)}
      </Box>

      <Stack direction="row" spacing={1} sx={{ mt: 1, flex: 'none', flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
        {['working', 'queued', 'scheduled'].includes(lesson.status) && (
          <Button color="error" variant="outlined" onClick={() => actions.cancel(lesson)}>ביטול השיעור</Button>
        )}
        {lesson.status === 'cancelled' && !lesson.files_deleted && (
          <Button variant="contained" onClick={() => actions.resume(lesson)}>המשך מאיפה שנעצר</Button>
        )}
        {canStartAgain && <Button variant="outlined" onClick={() => actions.restart(lesson)}>התחלה מחדש מההתחלה</Button>}
        <Button startIcon={<MoreHorizIcon />} aria-haspopup="menu" onClick={event => setMenu(event.currentTarget)}>עוד פעולות</Button>
      </Stack>
      <Menu open={Boolean(menu)} anchorEl={menu} onClose={() => setMenu(null)}>
        <MenuItem onClick={fromMenu(() => setEditing(true))}>שינוי פרטים</MenuItem>
        <MenuItem onClick={fromMenu(() => setJournal(true))}>יומן</MenuItem>
        {!isRunning(lesson) && !lesson.files_deleted && (
          <MenuItem sx={{ color: 'error.main' }} onClick={fromMenu(() => void actions.deleteFiles(lesson))}>מחיקת קובצי הווידאו</MenuItem>
        )}
        {!isRunning(lesson) && (
          <MenuItem sx={{ color: 'error.main' }} onClick={fromMenu(() => void actions.deleteLesson(lesson))}>מחיקת השיעור מהרשימה</MenuItem>
        )}
      </Menu>

      {journal && (
        <Dialog open onClose={() => setJournal(false)} maxWidth="md" fullWidth>
          <DialogTitle>יומן · {lesson.title}</DialogTitle>
          <DialogContent dividers>
            <Box component="ul" data-part="events" sx={{ m: 0, overflowWrap: 'anywhere' }}>
              {lesson.events.map((event, index) => <li key={index}>{event.at.slice(11, 16)} {event.text}</li>)}
            </Box>
          </DialogContent>
          <DialogActions><Button size="large" onClick={() => setJournal(false)}>סגירה</Button></DialogActions>
        </Dialog>
      )}
      {editing && (
        <EditDialog lesson={lesson} state={state} onSave={fields => actions.edit(lesson, fields)} onClose={() => setEditing(false)} />
      )}
    </>
  )
}
