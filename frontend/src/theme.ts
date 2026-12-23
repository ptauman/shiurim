import { createTheme } from '@mui/material/styles'

// One green for the main action. Red only for cancelling and for problems.
export const theme = createTheme({
  direction: 'rtl',
  palette: {
    primary: { main: '#0f6e56', dark: '#0b5342', contrastText: '#fff' },
    error: { main: '#a63a2e' },
    warning: { main: '#9a6200' },
    success: { main: '#0f6e56' },
    background: { default: '#f4f5ef', paper: '#fff' },
    text: { primary: '#173e38', secondary: '#4f6761' },
  },
  shape: { borderRadius: 10 },
  typography: {
    fontFamily: '"Segoe UI", Arial, sans-serif',
    fontSize: 16,
    button: { textTransform: 'none', fontWeight: 600 },
    h1: { fontSize: '1.4rem', fontWeight: 600 },
    h2: { fontSize: '1.1rem', fontWeight: 600 },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { sizeLarge: { minHeight: 48, fontSize: '1.1rem' } } },
    MuiTextField: { defaultProps: { size: 'small' } },
    MuiAlert: { styleOverrides: { root: { paddingTop: 2, paddingBottom: 2, alignItems: 'center' }, action: { paddingTop: 0 } } },
    MuiPaper: { defaultProps: { variant: 'outlined' } },
  },
})
