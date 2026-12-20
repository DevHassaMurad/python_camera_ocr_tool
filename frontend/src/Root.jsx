import { useCallback, useEffect, useState } from 'react'
import { api, apiJson, onSignedOut, refreshSession } from './api.js'
import App from './App.jsx'
import { Loading, Login, Onboarding, ServerProblem } from './AuthScreens.jsx'
import Settings from './Settings.jsx'

// Renew the sign-in well before the access token expires, so videos and scanners never hit a 401
const RENEW_EVERY = 10 * 60 * 1000

/** Onboarding on first run, then sign-in, then the scanner. */
export default function Root() {
  const [state, setState] = useState({ phase: 'loading' })
  const [settingsOpen, setSettingsOpen] = useState(false)

  const enter = useCallback(async (user) => {
    try {
      const settings = await apiJson('/api/settings')
      setState({ phase: 'app', user, settings })
    } catch (err) {
      setState({ phase: 'problem', message: err.message })
    }
  }, [])

  const boot = useCallback(async () => {
    setState({ phase: 'loading' })
    // Opened from the link in a password reset email: ?reset=<token>
    const resetToken = new URLSearchParams(location.search).get('reset')
    if (resetToken) history.replaceState(null, '', location.pathname)
    try {
      let status = await apiJson('/api/auth/status')
      if (status.setup_needed) return setState({ phase: 'setup', presets: status.presets })
      if (resetToken) return setState({ phase: 'login', resetToken })
      if (!status.user && await refreshSession()) status = await apiJson('/api/auth/status')
      if (status.user) return enter(status.user)
      setState({ phase: 'login' })
    } catch (err) {
      setState({ phase: 'problem', message: err.message })
    }
  }, [enter])

  useEffect(() => { boot() }, [boot])

  useEffect(() => onSignedOut(() => {
    setSettingsOpen(false)
    setState({ phase: 'login', notice: 'Your session ended. Sign in again.' })
  }), [])

  const signedIn = state.phase === 'app'
  useEffect(() => {
    if (!signedIn) return
    const timer = setInterval(async () => {
      if (!(await refreshSession())) dispatchEvent(new Event('plate-scanner:signed-out'))
    }, RENEW_EVERY)
    return () => clearInterval(timer)
  }, [signedIn])

  async function signOut() {
    await api('/api/auth/logout', { method: 'POST' }).catch(() => {})
    setSettingsOpen(false)
    setState({ phase: 'login', notice: 'You signed out.' })
  }

  switch (state.phase) {
    case 'loading': return <Loading />
    case 'problem': return <ServerProblem message={state.message} onRetry={boot} />
    case 'setup': return <Onboarding presets={state.presets} onDone={enter} />
    case 'login': return <Login notice={state.notice} resetToken={state.resetToken} onSignedIn={enter} />
    default: return <>
      <App user={state.user} plates={state.settings.plates} onSignOut={signOut} onOpenSettings={() => setSettingsOpen(true)} />
      {settingsOpen && <Settings user={state.user} settings={state.settings} onClose={() => setSettingsOpen(false)}
        onSettings={(settings) => setState((old) => ({ ...old, settings }))}
        onUser={(user) => setState((old) => ({ ...old, user }))} />}
    </>
  }
}
