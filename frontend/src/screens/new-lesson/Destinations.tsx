import Checkbox from '@mui/material/Checkbox'
import FormControlLabel from '@mui/material/FormControlLabel'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { hasSeveralGroups, shortName } from '../../lessons/progress'
import type { NewLesson } from './useNewLesson'

export function Destinations({ form }: { form: NewLesson }) {
  const groups = hasSeveralGroups(form.destinations)
  return (
    <Stack id="routePreview">
      {form.destinations.map(step => {
        const chosen = form.isChosen(step.key)
        return (
          <FormControlLabel key={step.key} data-key={step.key} title={step.label} disabled={Boolean(form.sending)} sx={{ m: 0 }}
            control={<Checkbox checked={chosen} sx={{ p: 0.5 }} onChange={event => form.choose(step.key, event.target.checked)} />}
            label={<>
              <Typography component="span" sx={chosen ? undefined : { textDecoration: 'line-through', color: 'text.secondary' }}>
                {shortName(step, groups)}
              </Typography>
              {!chosen && <Typography component="span" color="error" sx={{ fontWeight: 600 }}> לא יישלח</Typography>}
            </>} />
        )
      })}
    </Stack>
  )
}
