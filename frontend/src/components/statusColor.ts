import type { LessonStatus } from '../api/types'

export const STATUS_COLOR: Record<LessonStatus, 'default' | 'primary' | 'success' | 'warning' | 'error'> = {
  queued: 'default',
  working: 'primary',
  scheduled: 'warning',
  attention: 'error',
  done: 'success',
  cancelling: 'warning',
  cancelled: 'default',
}
