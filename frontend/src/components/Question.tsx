import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { createContext, useContext, useState, type ReactNode } from 'react'

interface Question {
  text: string
  yes: string          // buttons say what they do: "OK / cancel" is confusing when the question is about cancelling
  no: string
  dangerous?: boolean
  note?: string        // label of an optional text field
}

/** null: the person did not agree (the "no" button or Esc). Otherwise the note, usually ''. */
type Ask = (question: Question) => Promise<string | null>

const QuestionContext = createContext<Ask>(async () => null)
export const useQuestion = () => useContext(QuestionContext)

export function QuestionProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState<(Question & { answer: (note: string | null) => void }) | null>(null)
  const [note, setNote] = useState('')

  const ask: Ask = question =>
    new Promise(resolve => {
      setNote('')
      setOpen({ ...question, answer: answered => { setOpen(null); resolve(answered) } })
    })

  return (
    <QuestionContext value={ask}>
      {children}
      {open && (
        <Dialog open id="question" onClose={() => open.answer(null)} maxWidth="sm" fullWidth>
          <DialogContent>
            <Typography sx={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere', fontSize: '1.1rem' }}>{open.text}</Typography>
            {open.note && (
              <TextField label={open.note} value={note} onChange={event => setNote(event.target.value)} fullWidth sx={{ mt: 3 }} />
            )}
          </DialogContent>
          <DialogActions sx={{ p: 3, pt: 1, gap: 1 }}>
            <Button id="questionYes" size="large" fullWidth variant={open.dangerous ? 'outlined' : 'contained'}
              color={open.dangerous ? 'error' : 'primary'} onClick={() => open.answer(note)}>{open.yes}</Button>
            <Button id="questionNo" size="large" fullWidth variant="outlined" autoFocus={!open.note}
              onClick={() => open.answer(null)}>{open.no}</Button>
          </DialogActions>
        </Dialog>
      )}
    </QuestionContext>
  )
}
