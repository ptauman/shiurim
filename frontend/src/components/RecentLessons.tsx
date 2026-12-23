import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import List from '@mui/material/List'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemText from '@mui/material/ListItemText'
import Typography from '@mui/material/Typography'
import type { Lesson } from '../api/types'
import { STATUS_COLOR } from './statusColor'

interface Props {
  lessons: Lesson[]
  onOpen: (id: number) => void
  onClose: () => void
}

export function RecentLessons({ lessons, onOpen, onClose }: Props) {
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>שיעורים אחרונים</DialogTitle>
      <DialogContent dividers sx={{ p: 0 }}>
        {lessons.length ? (
          <List id="lessonList" disablePadding>
            {lessons.map(lesson => (
              <ListItemButton key={lesson.id} component="button" divider onClick={() => onOpen(lesson.id)}
                sx={{ width: '100%', gap: 1.5, textAlign: 'start' }}>
                <ListItemText primary={lesson.title} sx={{ overflowWrap: 'anywhere' }} />
                <Chip size="small" variant="outlined" color={STATUS_COLOR[lesson.status]} label={lesson.status_label} />
              </ListItemButton>
            ))}
          </List>
        ) : <Typography color="text.secondary" sx={{ p: 3 }}>עוד אין שיעורים.</Typography>}
      </DialogContent>
      <DialogActions><Button id="closeRecent" size="large" onClick={onClose}>סגירה</Button></DialogActions>
    </Dialog>
  )
}
