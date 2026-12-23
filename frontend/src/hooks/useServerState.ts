import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ServerState } from '../api/types'

const EVERY_MS = 2000

/** The server's state, asked again every two seconds until stop(). */
export function useServerState() {
  const [state, setState] = useState<ServerState | null>(null)
  const [offline, setOffline] = useState(false)
  const [stopped, setStopped] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setState(await api.state())
      setOffline(false)
    } catch {
      setOffline(true)
    }
  }, [])

  useEffect(() => {
    if (stopped) return
    void refresh()
    const timer = setInterval(refresh, EVERY_MS)
    return () => clearInterval(timer)
  }, [refresh, stopped])

  return { state, offline, stopped, refresh, stop: () => setStopped(true) }
}
