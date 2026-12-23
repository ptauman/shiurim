import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import MenuItem from '@mui/material/MenuItem'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import { useState } from 'react'
import type { Kind, Language, Lesson, ServerState } from '../../api/types'
import { cleanTitle } from '../../lessons/naming'

interface Props {
  lesson: Lesson
  state: ServerState
  onSave: (fields: ReturnType<typeof editable>) => Promise<boolean>
  onClose: () => void
}

const editable = ({ title, detail, note, kind, language, tractate, kolhalashon_folder }: Lesson) =>
  ({ title, detail, note, kind, language, tractate, kolhalashon_folder })

export function EditDialog({ lesson, state, onSave, onClose }: Props) {
  const [fields, setFields] = useState(() => editable(lesson))
  const change = (changes: Partial<typeof fields>) => setFields({ ...fields, ...changes })
  const locked = lesson.delivery_started      // kind, language and tractate decide the route

  async function save() {
    await onSave({ ...fields, title: cleanTitle(fields.title) })
    onClose()               // a refusal is shown in the lesson's card
  }

  return (
    <Dialog open id="editBox" onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>שינוי פרטים</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField id="editTitle" label="שם השיעור" value={fields.title} onChange={event => change({ title: event.target.value })} />
          <TextField id="editDetail" label="פירוט" value={fields.detail} onChange={event => change({ detail: event.target.value })} />
          <TextField id="editKind" select label="סוג" value={fields.kind} disabled={locked}
            helperText={locked ? 'השליחה כבר התחילה, ולכן אי אפשר לשנות סוג, שפה ומסכת.' : undefined}
            onChange={event => change({ kind: event.target.value as Kind })}>
            {Object.entries(state.kinds).map(([key, name]) => <MenuItem key={key} value={key}>{name}</MenuItem>)}
          </TextField>
          <TextField id="editLanguage" select label="שפה" value={fields.language} disabled={locked}
            onChange={event => change({ language: event.target.value as Language })}>
            <MenuItem value="he">עברית</MenuItem>
            <MenuItem value="yi">יידיש</MenuItem>
          </TextField>
          <TextField id="editTractate" select label="מסכת" value={state.tractates.includes(fields.tractate) ? fields.tractate : ''} disabled={locked}
            onChange={event => change({ tractate: event.target.value })}>
            {state.tractates.map(name => <MenuItem key={name} value={name}>{name}</MenuItem>)}
          </TextField>
          {fields.kind === 'other' && (
            <TextField id="editKhlFolder" label="תיקייה בקול הלשון" value={fields.kolhalashon_folder}
              onChange={event => change({ kolhalashon_folder: event.target.value })} />
          )}
          <TextField id="editNote" label="הערה" multiline minRows={2} value={fields.note}
            slotProps={{ htmlInput: { maxLength: 1000 } }} onChange={event => change({ note: event.target.value })} />
        </Stack>
      </DialogContent>
      <DialogActions sx={{ p: 3, pt: 1, gap: 1 }}>
        <Button id="saveEdit" size="large" variant="contained" onClick={save}>שמירה</Button>
        <Button id="cancelEdit" size="large" onClick={onClose}>ביטול</Button>
      </DialogActions>
    </Dialog>
  )
}
