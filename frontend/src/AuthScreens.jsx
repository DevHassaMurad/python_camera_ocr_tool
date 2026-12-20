import { useEffect, useRef, useState } from 'react'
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

const HIGHLIGHTS = [
  ['16', 'cameras at once'],
  ['8 ms', 'per plate read'],
  ['CSV', 'shift reports'],
]

/** A pair of lights driving along a path; scale grows (towards you) or shrinks (away). */
function Car({ path, color, dur, begin, from, to }) {
  return (
    <g opacity="0">
      <animateMotion path={path} dur={dur} begin={begin} repeatCount="indefinite" />
      <animateTransform attributeName="transform" type="scale" additive="sum" from={from} to={to} dur={dur} begin={begin} repeatCount="indefinite" />
      <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.85;1" dur={dur} begin={begin} repeatCount="indefinite" />
      <circle cx="-9" cy="0" r="4" fill={color} filter="url(#glow)" />
      <circle cx="9" cy="0" r="4" fill={color} filter="url(#glow)" />
    </g>
  )
}

/** Decorative: a highway at night. Lane lines rush past, cars come and go, a plate is read. */
function NightRoad() {
  // Vanishing point (500, 430); lanes fan out to the bottom edge
  const toward = ['M486 432 L300 1000', 'M494 432 L470 1000']
  const away = ['M690 1000 L512 432', 'M860 1000 L520 432']
  return (
    <div className="night" aria-hidden="true">
      <svg className="night-svg" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMax slice">
        <defs>
          <radialGradient id="sky" cx="50%" cy="43%" r="60%">
            <stop offset="0" stopColor="#f6c915" stopOpacity=".22" />
            <stop offset=".25" stopColor="#ff8a3d" stopOpacity=".08" />
            <stop offset="1" stopColor="#000" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="asphalt" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#1a2030" />
            <stop offset="1" stopColor="#0b0e13" />
          </linearGradient>
          <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0" />
            <stop offset=".12" stopColor="#fff" stopOpacity="1" />
          </linearGradient>
          <mask id="roadfade"><rect x="0" y="430" width="1000" height="570" fill="url(#fade)" /></mask>
          <filter id="glow" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="3.2" /></filter>
        </defs>
        <rect width="1000" height="1000" fill="url(#sky)" />
        {/* distant city lights */}
        <g opacity=".7">
          {Array.from({ length: 34 }, (_, i) => (
            <rect key={i} x={120 + i * 23 + (i % 3) * 5} y={424 - (i % 5) * 3 - (i % 2) * 4} width="2" height={3 + (i % 4)}
              fill={i % 4 ? '#ffd27a' : '#9fd4ff'} opacity={0.25 + (i % 5) * 0.1} />
          ))}
        </g>
        <g mask="url(#roadfade)">
          <polygon points="478,432 522,432 1180,1000 -180,1000" fill="url(#asphalt)" />
          <line x1="478" y1="432" x2="-180" y2="1000" stroke="#ffffff40" strokeWidth="5" />
          <line x1="522" y1="432" x2="1180" y2="1000" stroke="#ffffff40" strokeWidth="5" />
          {/* lane dividers; dashes move towards you */}
          {['M492 432 L190 1000', 'M500 432 L500 1000', 'M508 432 L810 1000'].map((d, i) => (
            <path key={d} d={d} stroke={i === 1 ? '#f6c915aa' : '#e8ecf1aa'} strokeWidth={i === 1 ? 5 : 4}
              strokeDasharray={i === 1 ? 'none' : '34 46'} className={i === 1 ? '' : 'dash'} />
          ))}
          {toward.map((path, i) => <Car key={path} path={path} color="#fff4cf" dur={`${2.6 + i * 0.7}s`} begin={`${-i * 1.3}s`} from="0.25" to="2.4" />)}
          {away.map((path, i) => <Car key={path} path={path} color="#ff3b3b" dur={`${3.4 + i * 0.6}s`} begin={`${-i * 1.7}s`} from="2" to="0.2" />)}
        </g>
      </svg>
      <div className="hud">
        <span className="hud-box">
          <span className="plate hero-plate">LEA 1234</span>
          <i className="sweep" />
        </span>
        <span className="hud-tag"><span className="dot ready" /> CAM 03 · read <b>LEA-1234</b> · 98%</span>
      </div>
    </div>
  )
}

/** One box per digit, like GitHub's: typing moves on, Backspace moves back, pasting fills them all. */
export function CodeInput({ length = 6, value, onChange, onComplete, disabled, invalid }) {
  const refs = useRef([])
  const digits = Array.from({ length }, (_, i) => value[i] ?? '')
  const focus = (i) => refs.current[Math.max(0, Math.min(length - 1, i))]?.focus()

  function put(i, text) {
    const clean = text.replace(/\D/g, '')
    if (!clean) return
    const next = (value.slice(0, i) + clean).slice(0, length)
    onChange(next)
    if (next.length === length) onComplete?.(next)
    else focus(next.length)
  }

  function keyDown(i, e) {
    if (e.key === 'Backspace') {
      e.preventDefault()
      if (digits[i]) onChange(value.slice(0, i))
      else if (i > 0) {
        onChange(value.slice(0, i - 1))
        focus(i - 1)
      }
    } else if (e.key === 'ArrowLeft') focus(i - 1)
    else if (e.key === 'ArrowRight') focus(i + 1)
  }

  return (
    <div className={`code-input${invalid ? ' invalid' : ''}`} role="group" aria-label="Verification code">
      {digits.map((digit, i) => (
        <input key={i} ref={(el) => (refs.current[i] = el)} value={digit} disabled={disabled}
          inputMode="numeric" autoComplete={i === 0 ? 'one-time-code' : 'off'} maxLength={1}
          aria-label={`Digit ${i + 1}`} className={digit ? 'filled' : ''}
          onFocus={(e) => { e.target.select(); if (i > value.length) focus(value.length) }}
          onChange={(e) => put(i, e.target.value.slice(-1))}
          onKeyDown={(e) => keyDown(i, e)}
          onPaste={(e) => { e.preventDefault(); put(0, e.clipboardData.getData('text')) }} />
      ))}
    </div>
  )
}

const RESEND_AFTER = 30

/** Forgot password: email, then the emailed code (or the emailed link), then a new password. */
function ResetFlow({ initialEmail = '', linkToken, onDone, onCancel }) {
  const [step, setStep] = useState(linkToken ? 'checking' : 'email')
  const [email, setEmail] = useState(initialEmail.includes('@') ? initialEmail : '')
  const [code, setCode] = useState('')
  const [pass, setPass] = useState({ token: '', username: '' })
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [wait, setWait] = useState(0)
  const [shake, setShake] = useState(0)

  useEffect(() => {
    if (wait <= 0) return
    const timer = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(timer)
  }, [wait])

  useEffect(() => {
    if (!linkToken) return
    apiJson('/api/auth/reset/verify', { method: 'POST', json: { token: linkToken } })
      .then((r) => { setPass({ token: r.reset_token, username: r.username }); setEmail(r.email); setStep('password') },
        (err) => { setError(err.message); setStep('email') })
  }, [linkToken])

  async function run(action) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (err) {
      setError(err.message)
      setShake((n) => n + 1)
    } finally {
      setBusy(false)
    }
  }

  const send = (e) => {
    e?.preventDefault()
    return run(async () => {
      await apiJson('/api/auth/forgot', { method: 'POST', json: { email: email.trim() } })
      setStep('code')
      setCode('')
      setWait(RESEND_AFTER)
    })
  }

  const verify = (value = code) => run(async () => {
    try {
      const r = await apiJson('/api/auth/reset/verify', { method: 'POST', json: { email: email.trim(), code: value } })
      setPass({ token: r.reset_token, username: r.username })
      setStep('password')
    } catch (err) {
      setCode('')
      throw err
    }
  })

  const save = (e) => {
    e.preventDefault()
    return run(async () => {
      const { user } = await apiJson('/api/auth/reset', { method: 'POST', json: { reset_token: pass.token, password } })
      onDone(user)
    })
  }

  const emailOk = EMAIL.test(email.trim())
  const passwordOk = password.length >= MIN_PASSWORD && password === confirm
  const masked = email.replace(/^(.)(.*)(@.*)$/, (_, a, b, c) => a + '•'.repeat(Math.min(b.length, 6)) + c)

  return (
    <div className={`login-form reset${shake ? ' shake' : ''}`} key={`${step}-${shake}`}>
      <button type="button" className="ghost back-link" onClick={onCancel}><Icon name="arrowLeft" size={15} /> Back to sign in</button>

      {step === 'checking' && <div className="login-head"><span className="spinner" aria-label="Checking the link" /><h2>Checking your link…</h2></div>}

      {step === 'email' && <form className="reset-step" onSubmit={send} noValidate>
        <div className="login-head">
          <span className="login-badge"><Icon name="mail" size={18} /></span>
          <h2>Reset your password</h2>
          <p>Enter your account's email. We'll send a 6-digit code and a reset link.</p>
        </div>
        <Field label="Email" icon="mail" type="email" value={email} autoComplete="email" autoFocus placeholder="name@example.com"
          onChange={(e) => setEmail(e.target.value)} />
        {error && <p className="error inline" role="alert">{error}</p>}
        <button className="primary block" disabled={busy || !emailOk}>
          {busy ? <><span className="spinner tiny" aria-hidden="true" /> Sending…</> : <>Send code <Icon name="arrowRight" size={16} /></>}
        </button>
      </form>}

      {step === 'code' && <div className="reset-step">
        <div className="login-head">
          <span className="login-badge"><Icon name="key" size={18} /></span>
          <h2>Check your email</h2>
          <p>If <b>{masked}</b> has an account, a 6-digit code is on its way. Enter it below, or open the link in the email.</p>
        </div>
        <CodeInput value={code} onChange={(v) => { setCode(v); setError('') }} onComplete={verify} disabled={busy} invalid={!!error} />
        {error && <p className="error inline" role="alert">{error}</p>}
        <button className="primary block" disabled={busy || code.length !== 6} onClick={() => verify()}>
          {busy ? <><span className="spinner tiny" aria-hidden="true" /> Checking…</> : <>Verify code <Icon name="arrowRight" size={16} /></>}
        </button>
        <p className="login-foot">
          Didn't get it? Check spam, or{' '}
          <button type="button" className="link" disabled={busy || wait > 0} onClick={() => send()}>
            {wait > 0 ? `resend in ${wait}s` : 'send a new code'}
          </button>
          {' · '}
          <button type="button" className="link" onClick={() => { setStep('email'); setError('') }}>change email</button>
        </p>
      </div>}

      {step === 'password' && <form className="reset-step" onSubmit={save} noValidate>
        <div className="login-head">
          <span className="login-badge ok"><Icon name="check" size={18} /></span>
          <h2>Choose a new password</h2>
          <p>For <b>{pass.username}</b>. Your other sessions will be signed out.</p>
        </div>
        <Field label="New password" icon="key" type="password" value={password} autoComplete="new-password" autoFocus
          error={password && password.length < MIN_PASSWORD ? `At least ${MIN_PASSWORD} characters.` : ''}
          onChange={(e) => setPassword(e.target.value)} />
        <PasswordMeter password={password} />
        <Field label="Confirm new password" icon="key" type="password" value={confirm} autoComplete="new-password"
          error={confirm && confirm !== password ? "The passwords don't match." : ''} onChange={(e) => setConfirm(e.target.value)} />
        {error && <p className="error inline" role="alert">{error}</p>}
        <button className="primary block" disabled={busy || !passwordOk}>
          {busy ? <><span className="spinner tiny" aria-hidden="true" /> Saving…</> : <>Save and sign in <Icon name="arrowRight" size={16} /></>}
        </button>
      </form>}
    </div>
  )
}

export function Login({ notice, resetToken, onSignedIn }) {
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [shake, setShake] = useState(0)
  const [resetting, setResetting] = useState(!!resetToken)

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
        <NightRoad />
        <div className="auth-brand"><span className="logo" aria-hidden="true">AB12</span>
          <div><strong>Plate Scanner</strong><span>Automatic number plate recognition</span></div>
        </div>
        <div className="hero-copy">
          <h1>Every plate,<br /><span className="accent">every lane.</span></h1>
          <p>Live cameras and recordings, read in real time, even from far highway angles and in harsh light.</p>
        </div>
        <ul className="hero-highlights">
          {HIGHLIGHTS.map(([figure, label]) => <li key={label}><strong>{figure}</strong><span>{label}</span></li>)}
        </ul>
      </aside>

      <main className="login-main">
        {resetting
          ? <ResetFlow initialEmail={login} linkToken={resetToken} onDone={onSignedIn} onCancel={() => setResetting(false)} />
          : <form className={`login-form${shake ? ' shake' : ''}`} key={shake} onSubmit={submit} noValidate>
            <div className="login-head">
              <span className="login-badge"><Icon name="lock" size={18} /></span>
              <h2>Welcome back</h2>
              <p>Sign in with your email or user name.</p>
            </div>
            {notice && !error && <p className="notice" role="status">{notice}</p>}
            <Field label="Email or user name" icon="user" value={login} autoComplete="username" autoFocus
              placeholder="name@example.com" onChange={(e) => setLogin(e.target.value)} />
            <div className="password-row">
              <Field label="Password" icon="key" type="password" value={password} autoComplete="current-password"
                placeholder="Your password" onChange={(e) => setPassword(e.target.value)} />
              <button type="button" className="link forgot" onClick={() => setResetting(true)}>Forgot password?</button>
            </div>
            {error && <p className="error inline" role="alert">{error}</p>}
            <button className="primary block" disabled={busy || !login.trim() || !password}>
              {busy ? <><span className="spinner tiny" aria-hidden="true" /> Signing in…</> : <>Sign in <Icon name="arrowRight" size={16} /></>}
            </button>
            <p className="login-foot">No account? Ask an administrator to add you in Settings → Users.</p>
          </form>}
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
