import createCache from '@emotion/cache'
import { CacheProvider } from '@emotion/react'
import CssBaseline from '@mui/material/CssBaseline'
import { ThemeProvider } from '@mui/material/styles'
import rtlPlugin from '@mui/stylis-plugin-rtl'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { prefixer } from 'stylis'
import App from './App'
import { QuestionProvider } from './components/Question'
import { theme } from './theme'

// MUI writes its styles for left-to-right pages; this plugin mirrors them for Hebrew.
const rtlCache = createCache({ key: 'rtl', stylisPlugins: [prefixer, rtlPlugin] })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <CacheProvider value={rtlCache}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <QuestionProvider>
          <App />
        </QuestionProvider>
      </ThemeProvider>
    </CacheProvider>
  </StrictMode>,
)
