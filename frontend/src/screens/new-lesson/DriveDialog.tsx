import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { useState } from 'react'

export function DriveDialog({ onFind, onClose }: { onFind: (link: string) => void; onClose: () => void }) {
  const [link, setLink] = useState('')
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>סרטון מגוגל דרייב</DialogTitle>
      <DialogContent>
        <Typography sx={{ mb: 2 }}>בגוגל דרייב: לחיצה ימנית על הסרטון ← שיתוף ← העתקת הקישור. אחר כך מדביקים אותו כאן.</Typography>
        <TextField id="driveLink" autoFocus fullWidth label="הקישור לסרטון" value={link}
          slotProps={{ htmlInput: { dir: 'ltr', autoComplete: 'off' } }}
          onChange={event => setLink(event.target.value)}
          onPaste={event => { event.preventDefault(); onFind(event.clipboardData.getData('text')) }}
          onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); onFind(link) } }} />
      </DialogContent>
      <DialogActions sx={{ p: 3, pt: 1, gap: 1 }}>
        <Button id="findDrive" size="large" variant="contained" onClick={() => onFind(link)}>חיפוש הסרטון</Button>
        <Button size="large" onClick={onClose}>ביטול</Button>
      </DialogActions>
    </Dialog>
  )
}
