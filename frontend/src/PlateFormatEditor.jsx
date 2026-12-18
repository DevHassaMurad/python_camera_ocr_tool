import { useState } from 'react'
import Icon from './icons.jsx'
import { checkTemplate, display, example, match } from './plateFormat.js'

/**
 * Choose the plate formats the scanner accepts: country presets, own templates, or any plate.
 * value: { templates, allow_any }. Used by onboarding and Settings.
 */
export default function PlateFormatEditor({ value, presets, onChange, readOnly = false }) {
  const [custom, setCustom] = useState('')
  const [trial, setTrial] = useState('')
  const templates = value.templates
  const set = (patch) => onChange({ ...value, ...patch })
  const chosen = (preset) => preset.templates.every((t) => templates.includes(t))

  function togglePreset(preset) {
    if (chosen(preset)) set({ templates: templates.filter((t) => !preset.templates.includes(t)) })
    else set({ templates: [...templates, ...preset.templates.filter((t) => !templates.includes(t))] })
  }

  const draft = custom.trim().toUpperCase().replace(/\s+/g, ' ')
  const customError = draft ? checkTemplate(draft) || (templates.includes(draft) ? 'Already in the list.' : '') : ''
  function addCustom() {
    if (!draft || customError) return
    set({ templates: [...templates, draft] })
    setCustom('')
  }

  const result = trial.trim() ? match(trial, value) : undefined

  return (
    <div className="format-editor">
      <div className="preset-grid" role="group" aria-label="Country formats">
        {presets.map((preset) => {
          const on = chosen(preset)
          return (
            <button key={preset.id} type="button" className={`preset-card${on ? ' on' : ''}`} disabled={readOnly}
              aria-pressed={on} onClick={() => togglePreset(preset)}>
              <span className="preset-check"><Icon name="check" size={13} /></span>
              <span className="preset-name">{preset.name}</span>
              <span className="plate small">{preset.example}</span>
              <span className="preset-templates">{preset.templates.map((t) => <span key={t}>{t}</span>)}</span>
            </button>
          )
        })}
      </div>

      <div className="format-section">
        <div className="format-head">
          <h3>Accepted formats <span className="badge">{templates.length}</span></h3>
          <span className="hint small">Checked in this order when a reading fits more than one.</span>
        </div>
        {templates.length === 0
          ? <p className="hint">{value.allow_any ? 'No formats: any plate is accepted.' : 'Choose a country above or add your own format.'}</p>
          : <ul className="template-list">
            {templates.map((template) => (
              <li key={template}>
                <code>{template}</code>
                <span className="plate tiny">{example(template)}</span>
                {!readOnly && <button type="button" className="ghost icon small-icon" title="Remove"
                  aria-label={`Remove ${template}`} onClick={() => set({ templates: templates.filter((t) => t !== template) })}>
                  <Icon name="close" size={13} />
                </button>}
              </li>
            ))}
          </ul>}
        {!readOnly && <>
          <div className="custom-row">
            <input type="text" value={custom} placeholder="Own format, e.g. AAA-9999" aria-label="Own plate format"
              maxLength={24} onChange={(e) => setCustom(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addCustom())} />
            <button type="button" onClick={addCustom} disabled={!draft || !!customError}><Icon name="plus" size={14} /> Add</button>
          </div>
          {customError ? <p className="field-hint">{customError}</p>
            : <p className="hint small"><b>A</b> letter · <b>9</b> digit · <b>?</b> letter or digit · spaces and dashes are shown between groups
              {draft && !customError && <> · e.g. <span className="plate tiny">{example(draft)}</span></>}</p>}
        </>}
        <label className={`switch-row${readOnly ? ' disabled' : ''}`}>
          <input type="checkbox" checked={value.allow_any} disabled={readOnly} onChange={(e) => set({ allow_any: e.target.checked })} />
          <span className="switch" aria-hidden="true" />
          <span>
            <strong>Also accept plates in other formats</strong>
            <span className="hint small">For mixed or foreign traffic. Misreads are caught less often, because nothing is checked against a format.</span>
          </span>
        </label>
      </div>

      <div className="format-section tester">
        <h3>Try it</h3>
        <input type="text" value={trial} placeholder="Type a plate as a camera might read it, e.g. LEA1Z34" aria-label="Test a plate"
          maxLength={20} onChange={(e) => setTrial(e.target.value)} />
        {result !== undefined && (result
          ? <p className="test-result ok"><Icon name="check" size={14} /> Recorded as <span className="plate small">{display(result.plate, value)}</span>
            <span className="hint small">{result.template ? `${result.template}${result.fixes ? `, ${result.fixes} character${result.fixes > 1 ? 's' : ''} corrected` : ''}` : 'any format'}</span></p>
          : <p className="test-result bad"><Icon name="close" size={14} /> Not accepted: it fits none of the formats.</p>)}
      </div>
    </div>
  )
}
