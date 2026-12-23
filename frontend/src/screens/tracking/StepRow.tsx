import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import ErrorIcon from '@mui/icons-material/Error'
import RemoveCircleOutlineIcon from '@mui/icons-material/RemoveCircleOutlined'
import ScheduleIcon from '@mui/icons-material/Schedule'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import CircularProgress from '@mui/material/CircularProgress'
import LinearProgress from '@mui/material/LinearProgress'
import Link from '@mui/material/Link'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'
import type { Lesson, Step, StepState } from '../../api/types'
import { linkIn, needsPerson, shortName } from '../../lessons/progress'
import type { LessonActions } from './useLessonActions'

const ICONS: Record<StepState, ReactNode> = {
  done: <CheckCircleIcon color="success" />,
  running: <CircularProgress size={22} />,
  pending: <ScheduleIcon color="disabled" />,
  waiting: <ScheduleIcon color="warning" />,
  failed: <ErrorIcon color="error" />,
  uncertain: <ErrorIcon color="error" />,
  skipped: <RemoveCircleOutlineIcon color="disabled" />,
}

/** Text from the server, with its addresses as links. */
const withLinks = (text: string) => text.split(/(https?:\/\/\S+)/).map((part, index) =>
  index % 2 ? <Link key={index} href={part} target="_blank" rel="noreferrer" dir="ltr">{part}</Link> : part)

interface Props {
  lesson: Lesson
  step: Step
  groups: boolean
  actions: LessonActions
}

export function StepRow({ lesson, step, groups, actions }: Props) {
  const link = linkIn(step)
  const problem = needsPerson(step)
  const canRetry = !lesson.files_deleted && (problem || step.state === 'waiting')
  const canUndoSkip = !lesson.files_deleted && step.state === 'skipped'
  const canSettle = step.key !== 'convert' && (problem || step.state === 'waiting')

  return (
    <Box component="li" data-key={step.key} data-state={step.state} title={step.label}
      sx={{ display: 'flex', gap: 1.5, py: 0.75, borderTop: 1, borderColor: 'divider', breakInside: 'avoid' }}>
      <Box sx={{ width: 28, height: 28, flex: 'none', display: 'flex', alignItems: 'center' }} aria-hidden>{ICONS[step.state]}</Box>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Stack direction="row" spacing={1} sx={{ justifyContent: 'space-between', alignItems: 'baseline' }}>
          <Typography sx={{ fontWeight: step.state === 'running' || problem ? 600 : 400, color: step.state === 'skipped' ? 'text.secondary' : undefined }}>
            {shortName(step, groups)}
          </Typography>
          {link ? <Link href={link} target="_blank" rel="noreferrer" sx={{ flex: 'none' }}>פתיחה באתר</Link> : (
            <Typography color={problem ? 'error' : 'text.secondary'} sx={{ flex: problem ? undefined : 'none', textAlign: 'end' }}>
              {canUndoSkip && <Button size="small" sx={{ py: 0, mx: 1, verticalAlign: 'baseline' }} onClick={() => actions.retry(lesson, step)}>לבצע בכל זאת</Button>}
              {step.state === 'running' && step.percent !== null ? `${step.percent}%` : step.state_label}
            </Typography>
          )}
        </Stack>
        {step.state === 'running' && (
          <LinearProgress aria-label={shortName(step, groups)} variant={step.percent === null ? 'indeterminate' : 'determinate'} value={step.percent ?? 0}
            sx={{ mt: 0.75, height: 8, borderRadius: 4 }} />
        )}
        {step.state !== 'done' && step.detail && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, overflowWrap: 'anywhere' }}>{withLinks(step.detail)}</Typography>
        )}
        {(canRetry || canSettle) && (
          <Stack direction="row" spacing={1} sx={{ mt: 1, flexWrap: 'wrap', rowGap: 1 }}>
            {canSettle && <Button size="small" variant="outlined" onClick={() => actions.markDone(lesson, step)}>בוצע ידנית</Button>}
            {canRetry && <Button size="small" variant="outlined" onClick={() => actions.retry(lesson, step)}>{step.state === 'waiting' ? 'לנסות עכשיו' : 'לנסות שוב'}</Button>}
            {canSettle && <Button size="small" onClick={() => actions.skip(lesson, step)}>דילוג</Button>}
          </Stack>
        )}
      </Box>
    </Box>
  )
}
