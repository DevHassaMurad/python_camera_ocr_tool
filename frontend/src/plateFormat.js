/**
 * Number plate formats, as in scripts/plate_formats.py (keep the two in step).
 * A template: A is a letter, 9 a digit, ? either; spaces and dashes only change how a plate is shown.
 */
const TO_LETTER = { 0: 'O', 1: 'I', 2: 'Z', 3: 'J', 4: 'A', 5: 'S', 6: 'G', 7: 'T', 8: 'B' }
const TO_DIGIT = { O: '0', Q: '0', D: '0', I: '1', L: '1', Z: '2', J: '3', A: '4', S: '5', G: '6', T: '7', B: '8' }
const TEMPLATE = /^[A9?]+(?:[ -][A9?]+)*$/
export const MAX_SLOTS = 12

const slots = (template) => [...template].filter((c) => 'A9?'.includes(c))
const isLetter = (c) => c >= 'A' && c <= 'Z'
const isDigit = (c) => c >= '0' && c <= '9'
export const compact = (text) => (text ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '')

/** An error message, or '' if the template is usable. */
export function checkTemplate(template) {
  if (!TEMPLATE.test(template)) return 'Use A for a letter, 9 for a digit, ? for either, with single spaces or dashes between groups.'
  const n = slots(template).length
  if (n < 2 || n > MAX_SLOTS) return `A plate has 2 to ${MAX_SLOTS} characters.`
  return ''
}

/** [fixed text, number of fixes] if the reading can be this template, else null. */
export function fit(text, template) {
  const wanted = slots(template)
  if (text.length !== wanted.length) return null
  let fixes = 0
  let fixed = ''
  for (let i = 0; i < text.length; i++) {
    let char = text[i]
    if (wanted[i] === 'A' && !isLetter(char)) {
      if (!TO_LETTER[char]) return null
      char = TO_LETTER[char]
      fixes++
    } else if (wanted[i] === '9' && !isDigit(char)) {
      if (!TO_DIGIT[char]) return null
      char = TO_DIGIT[char]
      fixes++
    }
    fixed += char
  }
  return [fixed, fixes]
}

/** What the scanner makes of a reading: { plate, template, fixes } or null when it is not accepted. */
export function match(text, settings) {
  const clean = compact(text)
  let best = null
  for (const template of settings.templates) {
    const result = fit(clean, template)
    if (result && (!best || result[1] < best.fixes)) best = { plate: result[0], template, fixes: result[1] }
  }
  if (best) return best
  if (settings.allow_any && clean.length >= 2 && clean.length <= MAX_SLOTS) return { plate: clean, template: null, fixes: 0 }
  return null
}

/** Is a typed registration exactly in one of the formats (nothing guessed)? */
export function isValid(text, settings) {
  const clean = compact(text)
  if (settings.templates.some((template) => fit(clean, template)?.[1] === 0)) return true
  return settings.allow_any && clean.length >= 2 && clean.length <= MAX_SLOTS
}

/** A registration written the way its format shows it, e.g. AB12CDE -> AB12 CDE. */
export function display(plate, settings) {
  if (!plate) return plate
  for (const template of settings?.templates ?? []) {
    if (fit(plate, template)?.[1] === 0) {
      let i = 0
      return [...template].map((c) => ('A9?'.includes(c) ? plate[i++] : c)).join('')
    }
  }
  return plate
}

/** An example registration for a template, e.g. AA99 AAA -> AB12 CDE. */
export function example(template) {
  const letters = 'ABCDEFGHJKLMNPRSTUVWXYZ'
  const digits = '1234567890'
  let l = 0
  let d = 0
  return [...template].map((c) => (c === 'A' ? letters[l++ % letters.length] : c === '9' ? digits[d++ % 10]
    : c === '?' ? (l + d) % 2 ? digits[d++ % 10] : letters[l++ % letters.length] : c)).join('')
}

export function describe(settings) {
  const shown = settings.templates.join(' or ')
  if (settings.allow_any) return shown ? `${shown}, or any other plate` : 'any plate'
  return shown
}
