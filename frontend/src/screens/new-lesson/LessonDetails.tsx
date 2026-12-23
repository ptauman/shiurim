import Button from '@mui/material/Button'
import MenuItem from '@mui/material/MenuItem'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import { useState } from 'react'
import type { Kind, Language, ServerState } from '../../api/types'
import { cleanTitle, DETAIL, isDaily } from '../../lessons/naming'
import type { NewLesson } from './useNewLesson'

const SELECTED = { '&.Mui-selected, &.Mui-selected:hover': { bgcolor: 'primary.main', color: 'primary.contrastText' } }

export function LessonDetails({ form, state }: { form: NewLesson; state: ServerState }) {
  const [noteOpen, setNoteOpen] = useState(false)
  const { kind } = form.draft
  const detail = DETAIL[kind]
  const locked = Boolean(form.sending)

  return (
    <Stack spacing={1.5}>
      <ToggleButtonGroup id="kinds" exclusive fullWidth value={kind} disabled={locked} aria-label="סוג השיעור"
        onChange={(_, value: Kind | null) => { if (value) form.changeKind(value) }}>
        {Object.entries(state.kinds).map(([key, name]) => (
          <ToggleButton key={key} value={key} data-kind={key} sx={{ ...SELECTED, minHeight: 48, fontSize: '1rem', lineHeight: 1.2, px: 0.5 }}>{name}</ToggleButton>
        ))}
      </ToggleButtonGroup>

      {/* The language decides where the lesson goes, and it does not always show in the title: never hidden. */}
      {!isDaily(kind) && (
        <ToggleButtonGroup id="language" exclusive fullWidth value={form.language} disabled={locked} aria-label="שפה"
          onChange={(_, value: Language | null) => { if (value) form.change({ language: value }) }}>
          <ToggleButton value="he" sx={{ ...SELECTED, py: 0.75 }}>עברית</ToggleButton>
          <ToggleButton value="yi" sx={{ ...SELECTED, py: 0.75 }}>יידיש</ToggleButton>
        </ToggleButtonGroup>
      )}

      {detail && (
        <Stack direction="row" spacing={1.5}>
          {kind === 'daf' && (
            <TextField id="tractate" select fullWidth label="מסכת" value={form.tractate} disabled={locked}
              onChange={event => form.change({ tractate: event.target.value })}>
              {state.tractates.map(name => <MenuItem key={name} value={name}>{name}</MenuItem>)}
            </TextField>
          )}
          <TextField id="detail" fullWidth label={detail.label} placeholder={detail.example} value={form.draft.detail}
            disabled={locked} autoComplete="off" onChange={event => form.change({ detail: event.target.value })} />
        </Stack>
      )}

      <TextField id="title" fullWidth label="שם השיעור" value={form.title} disabled={locked} autoComplete="off"
        onChange={event => form.change({ title: event.target.value })}
        onBlur={() => { if (form.draft.title !== null) form.change({ title: cleanTitle(form.draft.title) }) }}
        slotProps={{ input: { endAdornment: form.draft.title !== null && kind !== 'other' && (
          <Button id="resetTitle" size="small" sx={{ flex: 'none' }} onClick={() => form.change({ title: null })}>חזרה לשם המוצע</Button>
        ) } }} />

      {kind === 'other' && (
        <TextField id="khlFolder" fullWidth label="תיקייה בקול הלשון" value={form.folder} disabled={locked} autoComplete="off"
          helperText={`בתוך "${state.kolhalashon_folders.roots[form.language]}"`}
          onChange={event => form.change({ folder: event.target.value })} />
      )}

      {noteOpen || form.draft.note ? (
        <TextField id="note" fullWidth multiline minRows={2} label="הערה" value={form.draft.note} disabled={locked}
          slotProps={{ htmlInput: { maxLength: 1000 } }} onChange={event => form.change({ note: event.target.value })} />
      ) : <Button size="small" sx={{ alignSelf: 'flex-start' }} disabled={locked} onClick={() => setNoteOpen(true)}>+ הוספת הערה</Button>}
    </Stack>
  )
}
