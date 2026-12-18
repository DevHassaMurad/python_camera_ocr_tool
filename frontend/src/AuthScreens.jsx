import { useState } from 'react'
import { apiJson } from './api.js'
import Icon from './icons.jsx'
import PlateFormatEditor from './PlateFormatEditor.jsx'
import { describe } from './plateFormat.js'

const USERNAME = /^[A-Za-z0-9_.-]{3,32}$/
export const EMAIL = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/
const MIN_PASSWORD = 8

function Brand() {
  return (
    <div className="auth-brand">
      <span className="logo" aria-hidden="true">AB12</span>
      <div>
        <strong>Plate Scanner</strong>
        <span>Automatic number plate recognition</span>
      </div>
    </div>
  )
}

/** Centred card on the dark backdrop, for sign-in, onboarding and status screens. */
export function AuthShell({ wide = false, className = '', children }) {
  return (
    <div className="auth-page">
      <div className="auth-glow" aria-hidden="true" />
      <div className={`auth-card${wide ? ' wide' : ''} ${className}`}>
        <Brand />
        {children}
      </div>
    </div>
  )
}

export function Loading() {
  return <div className="auth-page"><span className="spinner" aria-label="Loading" /></div>
}

export function ServerProblem({ message, onRetry }) {
  return (
    <AuthShell>
      <div className="auth-body">
        <h1>Not ready yet</h1>
        <p className="error inline" role="alert">{message}</p>
        <p className="hint">The page tries again when you click Retry. The server keeps trying the database every 10 seconds.</p>
        <button className="primary block" onClick={onRetry}><Icon name="reset" size={15} /> Retry</button>
      </div>
    </AuthShell>
  )
}

/** A text box with an optional leading icon; password boxes get a show/hide button and a Caps Lock warning. */
export function Input({ icon, type = 'text', className = '', ...input }) {
  const [shown, setShown] = useState(false)
  const [caps, setCaps] = useState(false)
  const password = type === 'password'
  const checkCaps = (e) => setCaps(!!e.getModifierState?.('CapsLock'))
  return (
    <>
      <span className={`input-wrap${icon ? ' has-icon' : ''}${password ? ' has-toggle' : ''} ${className}`}>
        {icon && <span className="input-icon"><Icon name={icon} size={16} /></span>}
        <input {...input} type={password && shown ? 'text' : type} spellCheck={password ? false : input.spellCheck}
          onKeyDown={(e) => { if (password) checkCaps(e); input.onKeyDown?.(e) }}
          onKeyUp={password ? checkCaps : undefined} onBlur={(e) => { setCaps(false); input.onBlur?.(e) }} />
        {password && (
          <button type="button" className="reveal" onClick={() => setShown(!shown)} tabIndex={-1}
            aria-label={shown ? 'Hide password' : 'Show password'} title={shown ? 'Hide password' : 'Show password'}
            aria-pressed={shown}>
            <Icon name={shown ? 'eyeOff' : 'eye'} size={17} />
          </button>
        )}
      </span>
      {password && caps && <span className="caps-warning">Caps Lock is on</span>}
    </>
  )
}

function Field({ label, hint, error, icon, ...input }) {
  return (
    <label className="form-field">
      <span>{label}</span>
      <Input icon={icon} {...input} aria-invalid={!!error} />
      {error ? <span className="field-hint">{error}</span> : hint && <span className="hint small">{hint}</span>}
    </label>
  )
}

function strength(password) {
  let score = 0
  if (password.length >= MIN_PASSWORD) score++
  if (password.length >= 12) score++
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score++
  if (/\d/.test(password) && /[^A-Za-z0-9]/.test(password)) score++
  return score
}

export function PasswordMeter({ password }) {
  if (!password) return null
  const score = strength(password)
  const words = ['Too short', 'Weak', 'Fair', 'Good', 'Strong']
  return (
    <div className={`meter s${score}`} aria-label={`Password strength: ${words[score]}`}>
      <span className="meter-bar"><span style={{ width: `${(score / 4) * 100}%` }} /></span>
      <span className="hint small">{words[score]}</span>
    </div>
  )
}

const FEATURES = [
  ['grid', 'Many cameras at once', 'Live video walls with per-screen picture controls.'],
  ['plate', 'Your region\'s plates', 'Formats for the UK, Pakistan, India, the UAE and more, or your own.'],
  ['clock', 'Shift reports', 'Plates saved as CSV at every shift end, automatically.'],
]

/** Decorative: a plate being read, with a scan line passing over it. */
function ScanArt() {
  return (
    <div className="scan-art" aria-hidden="true">
      <div className="scan-frame">
        <span className="corner tl" /><span className="corner tr" /><span className="corner bl" /><span className="corner br" />
        <span className="plate hero-plate">LEA 1234</span>
        <span className="scan-line" />
      </div>
      <div className="scan-read">
        <span className="dot ready" /> Read <b>LEA-1234</b> <span className="dim">· 98%</span>
      </div>
    </div>
  )
}

export function Login({ notice, onSignedIn }) {
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [shake, setShake] = useState(0)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { user } = await apiJson('/api/auth/login', { method: 'POST', json: { login: login.trim(), password } })
      onSignedIn(user)
    } catch (err) {
      setError(err.message)
      setShake((n) => n + 1)
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <aside className="login-hero">
        <div className="auth-brand"><span className="logo" aria-hidden="true">AB12</span>
          <div><strong>Plate Scanner</strong><span>Automatic number plate recognition</span></div>
        </div>
        <div className="hero-copy">
          <h1>Every plate, <span className="accent">every lane.</span></h1>
          <p>Read number plates from live cameras and recordings, even from far highway angles.</p>
        </div>
        <ScanArt />
        <ul className="hero-features">
          {FEATURES.map(([icon, title, text]) => (
            <li key={title}><span className="feature-icon"><Icon name={icon} size={17} /></span>
              <span><strong>{title}</strong><span>{text}</span></span></li>
          ))}
        </ul>
      </aside>

      <main className="login-main">
        <form className={`login-form${shake ? ' shake' : ''}`} key={shake} onSubmit={submit} noValidate>
          <div className="login-head">
            <span className="login-badge"><Icon name="lock" size={18} /></span>
            <h2>Welcome back</h2>
            <p>Sign in with your email or user name.</p>
          </div>
          {notice && !error && <p className="notice" role="status">{notice}</p>}
          <Field label="Email or user name" icon="user" value={login} autoComplete="username" autoFocus
            placeholder="name@example.com" onChange={(e) => setLogin(e.target.value)} />
          <Field label="Password" icon="key" type="password" value={password} autoComplete="current-password"
            placeholder="Your password" onChange={(e) => setPassword(e.target.value)} />
          {error && <p className="error inline" role="alert">{error}</p>}
          <button className="primary block" disabled={busy || !login.trim() || !password}>
            {busy ? <><span className="spinner tiny" aria-hidden="true" /> Signing in…</> : <>Sign in <Icon name="arrowRight" size={16} /></>}
          </button>
          <p className="login-foot">Forgot your password? Ask an administrator to set a new one in Settings → Users.</p>
        </form>
      </main>
    </div>
  )
}

const STEPS = ['Welcome', 'Administrator', 'Plate format', 'Finish']

/** First run: create the administrator account and choose the plate formats. */
export function Onboarding({ presets, onDone }) {
  const [step, setStep] = useState(0)
  const [username, setUsername] = useState('admin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [plates, setPlates] = useState({ templates: [], allow_any: false })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const nameError = username && !USERNAME.test(username) ? '3 to 32 letters, digits, dots, dashes or underscores.' : ''
  const emailError = email && !EMAIL.test(email.trim()) ? 'Enter a valid email, like name@example.com.' : ''
  const passwordError = password && password.length < MIN_PASSWORD ? `At least ${MIN_PASSWORD} characters.` : ''
  const confirmError = confirm && confirm !== password ? "The passwords don't match." : ''
  const accountReady = USERNAME.test(username) && EMAIL.test(email.trim()) && password.length >= MIN_PASSWORD && confirm === password
  const platesReady = plates.templates.length > 0 || plates.allow_any
  const canNext = [true, accountReady, platesReady, true][step]

  async function finish() {
    setBusy(true)
    setError('')
    try {
      const { user } = await apiJson('/api/setup', { method: 'POST', json: { username, email: email.trim(), password, plates } })
      onDone(user)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  function next(e) {
    e.preventDefault()
    if (!canNext) return
    if (step === STEPS.length - 1) finish()
    else setStep(step + 1)
  }

  return (
    <AuthShell wide={step === 2} className="onboarding">
      <ol className="stepper" aria-label="Setup steps">
        {STEPS.map((name, i) => (
          <li key={name} className={i === step ? 'current' : i < step ? 'done' : ''} aria-current={i === step ? 'step' : undefined}>
            <span className="step-dot">{i < step ? <Icon name="check" size={12} /> : i + 1}</span>
            <span className="step-name">{name}</span>
          </li>
        ))}
      </ol>

      <form className="auth-body step-body" key={step} onSubmit={next}>
        {step === 0 && <>
          <h1>Welcome</h1>
          <p>Let's set up the scanner. It takes a minute:</p>
          <ul className="welcome-list">
            <li><Icon name="key" size={16} /><span>Create the <b>administrator</b> account, with a user name, email and password. You can add operators later.</span></li>
            <li><Icon name="plate" size={16} /><span>Choose the <b>number plate format</b> of your region, so misreads are caught and corrected.</span></li>
          </ul>
          <p className="hint">Both can be changed later in Settings.</p>
        </>}

        {step === 1 && <>
          <h1>Administrator account</h1>
          <p className="hint">Administrators manage users and settings. Operators can only scan and review.</p>
          <div className="field-pair">
            <Field label="User name" icon="user" value={username} autoComplete="username" autoFocus error={nameError}
              onChange={(e) => setUsername(e.target.value)} />
            <Field label="Email" icon="mail" type="email" value={email} autoComplete="email" placeholder="name@example.com"
              error={emailError} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <p className="hint small">Sign in later with either of them.</p>
          <Field label="Password" icon="key" type="password" value={password} autoComplete="new-password" error={passwordError}
            onChange={(e) => setPassword(e.target.value)} />
          <PasswordMeter password={password} />
          <Field label="Confirm password" icon="key" type="password" value={confirm} autoComplete="new-password" error={confirmError}
            onChange={(e) => setConfirm(e.target.value)} />
        </>}

        {step === 2 && <>
          <h1>Number plate format</h1>
          <p className="hint">Choose your region, add your own format, or both. Readings that fit no format are ignored,
            which keeps misreads out of the reports.</p>
          <PlateFormatEditor value={plates} presets={presets} onChange={setPlates} />
        </>}

        {step === 3 && <>
          <h1>Ready</h1>
          <dl className="summary">
            <dt>Administrator</dt><dd>{username.toLowerCase()}</dd>
            <dt>Email</dt><dd>{email.trim().toLowerCase()}</dd>
            <dt>Plate formats</dt><dd>{describe(plates)}</dd>
          </dl>
          {error && <p className="error inline" role="alert">{error}</p>}
        </>}

        <div className="step-actions">
          {step > 0 && <button type="button" className="ghost" onClick={() => setStep(step - 1)} disabled={busy}>
            <Icon name="arrowLeft" size={15} /> Back
          </button>}
          <span className="spacer" />
          <button className="primary" disabled={!canNext || busy}>
            {step === STEPS.length - 1 ? <>{busy ? <span className="spinner tiny" aria-hidden="true" /> : <Icon name="check" size={15} />} Start scanning</>
              : <>{step === 0 ? 'Get started' : 'Continue'} <Icon name="arrowRight" size={15} /></>}
          </button>
        </div>
      </form>
    </AuthShell>
  )
}
