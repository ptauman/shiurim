import HistoryIcon from '@mui/icons-material/History'
import MenuBookIcon from '@mui/icons-material/MenuBook'
import AppBar from '@mui/material/AppBar'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'

interface Props {
  simulation: boolean
  stopped: boolean
  onRecent: () => void
  onStop: () => void
}

const BUTTON = { color: '#cfe0da', borderColor: '#4d756d', flex: 'none' }

export function Header({ simulation, stopped, onRecent, onStop }: Props) {
  return (
    <AppBar position="static" elevation={0} sx={{ bgcolor: '#103c36', border: 0 }}>
      <Toolbar variant="dense" sx={{ gap: 1.5, minHeight: 56, flexWrap: 'wrap' }}>
        <MenuBookIcon aria-hidden />
        <Typography sx={{ flexGrow: 1, fontWeight: 600 }}>שיעורי מורינו הגה״ח ר׳ דניאל חיים אלתר שליט״א</Typography>
        {simulation && <Chip id="simulationBanner" color="warning" label="מצב הדמיה: שום דבר לא נשלח באמת" />}
        <Button id="recentLessons" variant="outlined" startIcon={<HistoryIcon />} onClick={onRecent} disabled={stopped} sx={BUTTON}>שיעורים אחרונים</Button>
        <Button id="stopServer" variant="outlined" onClick={onStop} disabled={stopped} sx={BUTTON}>כיבוי השרת</Button>
      </Toolbar>
    </AppBar>
  )
}
