import { useEffect, useState } from 'react'
import { apiJson } from './api.js'
import { EMAIL, Input, PasswordMeter } from './AuthScreens.jsx'
import Icon from './icons.jsx'
import PlateFormatEditor from './PlateFormatEditor.jsx'

const MIN_PASSWORD = 8
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const when = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : 'Never')

function PlatesSection({ user, settings, onSaved }) {
  const [plates, setPlates] = useState(settings.plates)
  const [state, setState] = useState({ busy: false, error: '', saved: false })
  const admin = user.role === 'admin'
  const dirty = !same(plates, settings.plates)
  const ready = plates.templates.length > 0 || plates.allow_any

  async function save() {
    setState({ busy: true, error: '', saved: false })
    try {
      const { plates: saved } = await apiJson('/api/settings', { method: 'PUT', json: { plates } })
      onSaved({ ...settings, plates: saved })
      setPlates(saved)
      setState({ busy: false, error: '', saved: true })
    } catch (err) {
      setState({ busy: false, error: err.message, saved: false })
    }
  }

  return (
    <section className="settings-section">
      <header>
        <h2 className="settings-title"><Icon name="plate" size={18} /> Number plate formats</h2>
        <p className="hint">Readings that fit none of these are ignored. Changes apply to scanning right away, also on screens that are running.</p>
      </header>
      {!admin && <p className="notice">Only administrators can change the formats.</p>}
      <PlateFormatEditor value={plates} presets={settings.presets} onChange={(next) => { setPlates(next); setState((s) => ({ ...s, saved: false })) }}
        readOnly={!admin} />
      {admin && <div className="save-bar">
        {state.error && <p className="error inline" role="alert">{state.error}</p>}
        {state.saved && !dirty && <p className="saved-note" role="status"><Icon name="check" size={14} /> Saved</p>}
        <span className="spacer" />
        <button className="ghost" disabled={!dirty || state.busy} onClick={() => setPlates(settings.plates)}>Undo changes</button>
        <button className="primary" disabled={!dirty || !ready || state.busy} onClick={save}>
          {state.busy ? <span className="spinner tiny" aria-hidden="true" /> : <Icon name="check" size={15} />} Save formats
        </button>
      </div>}
    </section>
  )
}

function EmailForm({ user, onUser }) {
  const [email, setEmail] = useState(user.email ?? '')
  const [password, setPassword] = useState('')
  const [state, setState] = useState({ busy: false, error: '', done: false })
  const changed = email.trim().toLowerCase() !== (user.email ?? '')
  const ready = changed && EMAIL.test(email.trim()) && password

  async function submit(e) {
    e.preventDefault()
    setState({ busy: true, error: '', done: false })
    try {
      const { user: updated } = await apiJson('/api/auth/email', { method: 'POST', json: { email: email.trim(), password } })
      onUser(updated)
      setEmail(updated.email)
      setPassword('')
      setState({ busy: false, error: '', done: true })
    } catch (err) {
      setState({ busy: false, error: err.message, done: false })
    }
  }

  return (
    <form className="settings-form" onSubmit={submit}>
      <h3>Email</h3>
      <label className="form-field"><span>Email address</span>
        <Input type="email" icon="mail" value={email} autoComplete="email" placeholder="name@example.com"
          onChange={(e) => { setEmail(e.target.value); setState((s) => ({ ...s, done: false })) }} />
        {email && !EMAIL.test(email.trim()) && <span className="field-hint">Enter a valid email, like name@example.com.</span>}</label>
      {changed && <label className="form-field"><span>Your password, to confirm</span>
        <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>}
      {state.error && <p className="error inline" role="alert">{state.error}</p>}
      {state.done && <p className="saved-note" role="status"><Icon name="check" size={14} /> Email saved. Sign in with it or your user name.</p>}
      <div><button className="primary" disabled={!ready || state.busy}>Save email</button></div>
    </form>
  )
}

function AccountSection({ user, onUser }) {
  const [form, setForm] = useState({ current: '', new: '', confirm: '' })
  const [state, setState] = useState({ busy: false, error: '', done: false })
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setState({ ...state, done: false }) }
  const ready = form.current && form.new.length >= MIN_PASSWORD && form.new === form.confirm

  async function submit(e) {
    e.preventDefault()
    setState({ busy: true, error: '', done: false })
    try {
      await apiJson('/api/auth/password', { method: 'POST', json: { current: form.current, new: form.new } })
      setForm({ current: '', new: '', confirm: '' })
      setState({ busy: false, error: '', done: true })
    } catch (err) {
      setState({ busy: false, error: err.message, done: false })
    }
  }

  return (
    <section className="settings-section">
      <header>
        <h2 className="settings-title"><Icon name="user" size={18} /> Account</h2>
      </header>
      <dl className="summary">
        <dt>User name</dt><dd>{user.username}</dd>
        <dt>Email</dt><dd>{user.email || <span className="dim">Not set</span>}</dd>
        <dt>Role</dt><dd><span className={`role ${user.role}`}>{user.role}</span></dd>
        <dt>Member since</dt><dd>{when(user.created_at)}</dd>
      </dl>
      <EmailForm user={user} onUser={onUser} />
      <form className="settings-form" onSubmit={submit}>
        <h3>Change password</h3>
        <label className="form-field"><span>Current password</span>
          <Input type="password" autoComplete="current-password" value={form.current} onChange={set('current')} /></label>
        <label className="form-field"><span>New password</span>
          <Input type="password" autoComplete="new-password" value={form.new} onChange={set('new')} />
          {form.new && form.new.length < MIN_PASSWORD && <span className="field-hint">At least {MIN_PASSWORD} characters.</span>}</label>
        <PasswordMeter password={form.new} />
        <label className="form-field"><span>Confirm new password</span>
          <Input type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} />
          {form.confirm && form.confirm !== form.new && <span className="field-hint">The passwords don't match.</span>}</label>
        {state.error && <p className="error inline" role="alert">{state.error}</p>}
        {state.done && <p className="saved-note" role="status"><Icon name="check" size={14} /> Password changed. Other browsers were signed out.</p>}
        <div><button className="primary" disabled={!ready || state.busy}>Change password</button></div>
      </form>
    </section>
  )
}

function UserRow({ person, me, onChanged, onDeleted, onError }) {
  const [mode, setMode] = useState(null) // null | 'password' | 'delete'
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const self = person.id === me.id

  async function run(action) {
    setBusy(true)
    onError('')
    try {
      await action()
      setMode(null)
      setPassword('')
    } catch (err) {
      onError(err.message)
    } finally {
      setBusy(false)
    }
  }
  const change = (json) => run(async () => onChanged(await apiJson(`/api/users/${person.id}`, { method: 'PATCH', json })))
  const remove = () => run(async () => {
    await apiJson(`/api/users/${person.id}`, { method: 'DELETE' })
    onDeleted(person.id)
  })

  return (
    <li className={`user-row${mode === 'delete' ? ' danger' : ''}`}>
      <span className="avatar" aria-hidden="true">{person.username[0].toUpperCase()}</span>
      <div className="user-main">
        <strong>{person.username}{self && <span className="hint small"> (you)</span>}</strong>
        <span className="user-email">{person.email || 'No email'}</span>
        <span className="hint small">Last sign-in: {when(person.last_login)}</span>
      </div>
      <select value={person.role} disabled={busy || self} aria-label={`Role of ${person.username}`}
        title={self ? "You can't change your own role" : 'Role'} onChange={(e) => change({ role: e.target.value })}>
        <option value="operator">Operator</option>
        <option value="admin">Administrator</option>
      </select>
      {!self && mode === null && <div className="user-actions">
        <button className="ghost small" onClick={() => setMode('password')} title="Set a new password"><Icon name="key" size={14} /></button>
        <button className="ghost small danger-text" onClick={() => setMode('delete')} title="Delete user"><Icon name="trash" size={14} /></button>
      </div>}
      {mode === 'password' && <div className="user-inline">
        <Input type="password" placeholder="New password" autoFocus value={password} autoComplete="new-password"
          onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && setMode(null)} />
        <button className="small primary" disabled={busy || password.length < MIN_PASSWORD} onClick={() => change({ password })}>Set</button>
        <button className="small ghost" onClick={() => setMode(null)}>Cancel</button>
      </div>}
      {mode === 'delete' && <div className="user-inline">
        <span>Delete {person.username}?</span>
        <button className="small danger" disabled={busy} onClick={remove}>Delete</button>
        <button className="small ghost" onClick={() => setMode(null)}>Cancel</button>
      </div>}
    </li>
  )
}

function UsersSection({ me }) {
  const [users, setUsers] = useState(null)
  const [error, setError] = useState('')
  const [form, setForm] = useState({ username: '', email: '', password: '', role: 'operator' })
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    apiJson('/api/users').then(setUsers, (err) => setError(err.message))
  }, [])

  async function add(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const user = await apiJson('/api/users', { method: 'POST', json: form })
      setUsers((old) => [...old, user])
      setForm({ username: '', email: '', password: '', role: 'operator' })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="settings-section">
      <header>
        <h2 className="settings-title"><Icon name="users" size={18} /> Users</h2>
        <p className="hint">Operators scan, review and export. Administrators also manage users and settings.
          A changed role or password signs that user out everywhere.</p>
      </header>
      {error && <p className="error inline" role="alert">{error}</p>}
      {users === null ? <span className="spinner" aria-label="Loading" />
        : <ul className="user-list">
          {users.map((person) => (
            <UserRow key={person.id} person={person} me={me} onError={setError}
              onChanged={(user) => setUsers((old) => old.map((u) => (u.id === user.id ? user : u)))}
              onDeleted={(id) => setUsers((old) => old.filter((u) => u.id !== id))} />
          ))}
        </ul>}
      <form className="add-user" onSubmit={add}>
        <h3>Add a user</h3>
        <div className="add-user-row">
          <input placeholder="User name" value={form.username} autoComplete="off" aria-label="New user name"
            onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <input type="email" placeholder="Email" value={form.email} autoComplete="off" aria-label="New user email"
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <Input type="password" placeholder="Password (8+ characters)" value={form.password} autoComplete="new-password"
            aria-label="New user password" onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <select value={form.role} aria-label="New user role" onChange={(e) => setForm({ ...form, role: e.target.value })}>
            <option value="operator">Operator</option>
            <option value="admin">Administrator</option>
          </select>
          <button className="primary" disabled={busy || form.username.length < 3 || !EMAIL.test(form.email.trim()) || form.password.length < MIN_PASSWORD}>
            <Icon name="plus" size={14} /> Add
          </button>
        </div>
      </form>
    </section>
  )
}

/** Full-page settings, over the scanner (which keeps running underneath). */
export default function Settings({ user, settings, onSettings, onUser, onClose }) {
  const sections = [
    ['plates', 'Plate formats', 'plate'],
    ['account', 'Account', 'user'],
    ...(user.role === 'admin' ? [['users', 'Users', 'users']] : []),
  ]
  const [section, setSection] = useState('plates')

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="settings-backdrop" onClick={onClose}>
      <div className="settings-page" role="dialog" aria-modal="true" aria-label="Settings" onClick={(e) => e.stopPropagation()}>
        <nav className="settings-nav">
          <h2 className="settings-heading"><Icon name="settings" size={16} /> Settings</h2>
          {sections.map(([id, label, icon]) => (
            <button key={id} className={section === id ? 'on' : ''} aria-current={section === id ? 'page' : undefined}
              onClick={() => setSection(id)}>
              <Icon name={icon} size={16} /> {label}
            </button>
          ))}
          <span className="spacer" />
          <p className="hint small">Scanning carries on while Settings is open.</p>
        </nav>
        <div className="settings-content" key={section}>
          <button className="ghost icon settings-close" onClick={onClose} title="Close (Esc)" aria-label="Close settings">
            <Icon name="close" size={18} />
          </button>
          {section === 'plates' && <PlatesSection user={user} settings={settings} onSaved={onSettings} />}
          {section === 'account' && <AccountSection user={user} onUser={onUser} />}
          {section === 'users' && <UsersSection me={user} />}
        </div>
      </div>
    </div>
  )
}
