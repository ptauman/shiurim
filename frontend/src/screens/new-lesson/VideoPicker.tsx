import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import CloudDownloadIcon from '@mui/icons-material/CloudDownload'
import FolderOpenIcon from '@mui/icons-material/FolderOpen'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import CircularProgress from '@mui/material/CircularProgress'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useEffect, useRef, useState } from 'react'
import { formatSize } from '../../lessons/naming'
import { DriveDialog } from './DriveDialog'
import type { NewLesson } from './useNewLesson'

export function VideoPicker({ form }: { form: NewLesson }) {
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [driveOpen, setDriveOpen] = useState(false)
  const locked = Boolean(form.sending) || form.looking

  // A file that is dropped beside the box must not replace the page.
  useEffect(() => {
    const ignore = (event: DragEvent) => event.preventDefault()
    addEventListener('dragover', ignore)
    addEventListener('drop', ignore)
    return () => { removeEventListener('dragover', ignore); removeEventListener('drop', ignore) }
  }, [])

  return (
    <Stack id="dropZone" spacing={1.5}
      onDragOver={event => { event.preventDefault(); setDragging(true) }}
      onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); form.chooseFiles(event.dataTransfer.files) }}
      sx={{ flex: 1, justifyContent: 'center', p: 2, border: '2px dashed', borderColor: dragging ? 'primary.main' : '#a9bdb5',
            borderRadius: 2, bgcolor: dragging ? '#deeee4' : '#f7faf8' }}>
      <Button id="chooseFile" size="large" fullWidth variant="outlined" startIcon={<FolderOpenIcon />} disabled={locked}
        onClick={() => input.current?.click()}>מהמחשב</Button>
      <Button id="chooseDrive" size="large" fullWidth variant="outlined" startIcon={<CloudDownloadIcon />} disabled={locked}
        onClick={() => setDriveOpen(true)}>מגוגל דרייב</Button>
      <input ref={input} id="fileInput" type="file" hidden accept="video/*,.mkv,.mts,.m2ts,.mxf"
        onChange={event => { form.chooseFiles(event.target.files); event.target.value = '' }} />

      <Box id="fileName" sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
        {form.looking ? (
          <><CircularProgress size={20} /><Typography>מחפש את הסרטון בדרייב…</Typography></>
        ) : form.video ? (
          <>
            <CheckCircleIcon color="success" aria-hidden />
            <Typography sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>
              <bdi>{form.video.name}</bdi> · <bdi>{formatSize(form.video.size)}</bdi>
            </Typography>
          </>
        ) : <Typography color="text.secondary">אפשר גם לגרור את הסרטון לכאן</Typography>}
      </Box>
      {driveOpen && <DriveDialog onClose={() => setDriveOpen(false)} onFind={link => { setDriveOpen(false); void form.findInDrive(link) }} />}
    </Stack>
  )
}
