import Alert from '@mui/material/Alert'
import Avatar from '@mui/material/Avatar'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import LinearProgress from '@mui/material/LinearProgress'
import Paper from '@mui/material/Paper'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'
import type { Lesson, ServerState } from '../../api/types'
import { formatDay } from '../../lessons/naming'
import { Destinations } from './Destinations'
import { LessonDetails } from './LessonDetails'
import type { NewLesson } from './useNewLesson'
import { VideoPicker } from './VideoPicker'

function NumberedPart({ number, title, hint, children }: { number: number; title: string; hint?: string; children: ReactNode }) {
  return (
    <Paper component="section" sx={{ p: 2, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.5 }}>
        <Avatar sx={{ width: 30, height: 30, bgcolor: 'primary.main', fontSize: '1rem', fontWeight: 600 }}>{number}</Avatar>
        <Typography variant="h2">{title}</Typography>
        {hint && <Typography variant="body2" color="text.secondary">{hint}</Typography>}
      </Stack>
      {children}
    </Paper>
  )
}

interface Props {
  form: NewLesson
  state: ServerState
  another: boolean            // a lesson is in process, and this one is added beside it
  attention?: Lesson          // a lesson that waits for a person
  onBack: () => void
  onOpen: (id: number) => void
}

/** The three parts stand side by side, and the button is always in sight: no scrolling (see Page in App.tsx). */
export function NewLessonScreen({ form, state, another, attention, onBack, onOpen }: Props) {
  const { today } = state
  const { sending } = form
  return (
    <Stack component="form" id="newLesson" noValidate spacing={1.5} sx={{ flex: 1, minHeight: 0 }}
      onSubmit={event => { event.preventDefault(); form.send() }}>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <Typography variant="h1" id="formTitle">{another ? 'הוספת שיעור נוסף' : 'שיעור חדש'}</Typography>
        <Typography color="text.secondary">
          {formatDay(today.day)}{today.parsha && ` · פרשת ${today.parsha}`} · דף יומי במסכת {today.tractate}
        </Typography>
        {another && !sending && (
          <Alert id="anotherLesson" severity="info" sx={{ flex: 1 }} action={<Button id="cancelAdding" color="inherit" onClick={onBack}>חזרה בלי להוסיף</Button>}>
            השיעור שבתהליך ממשיך כרגיל.
          </Alert>
        )}
      </Stack>
      {!another && attention && (
        <Alert id="attentionLesson" severity="warning" action={<Button color="inherit" onClick={() => onOpen(attention.id)}>לטיפול</Button>}>
          השיעור "{attention.title}" דורש טיפול.
        </Alert>
      )}

      <Box sx={{ minHeight: 0, overflowY: { md: 'auto' }, display: 'grid', gap: 1.5,
        gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 1fr) minmax(0, 1.5fr) minmax(0, 1.4fr)' } }}>
        <NumberedPart number={1} title="איזה סרטון?"><VideoPicker form={form} /></NumberedPart>
        <NumberedPart number={2} title="איזה שיעור?"><LessonDetails form={form} state={state} /></NumberedPart>
        <NumberedPart number={3} title="לאן לשלוח?" hint="לא מסומן = לא יישלח"><Destinations form={form} /></NumberedPart>
      </Box>

      {form.message && <Alert id="formMessage" severity="error">{form.message}</Alert>}
      {sending ? (
        <Paper id="uploadProgress" sx={{ px: 2, py: 1, minHeight: 52, display: 'flex', gap: 2, alignItems: 'center' }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography aria-live="polite" noWrap>{sending.text}{sending.percent !== null && ` · ${sending.percent}%`}</Typography>
            <LinearProgress aria-label={sending.text} variant={sending.percent === null ? 'indeterminate' : 'determinate'} value={sending.percent ?? 0}
              sx={{ mt: 0.5, height: 8, borderRadius: 4 }} />
          </Box>
          {sending.cancel && <Button id="cancelUpload" color="error" variant="outlined" sx={{ flex: 'none' }} onClick={sending.cancel}>ביטול ההעברה</Button>}
        </Paper>
      ) : (
        <Button id="send" type="submit" variant="contained" size="large" fullWidth disabled={form.looking} sx={{ flex: 'none' }}>שליחת השיעור</Button>
      )}
    </Stack>
  )
}
