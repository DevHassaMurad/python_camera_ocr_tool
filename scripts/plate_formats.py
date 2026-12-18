"""Number plate formats: which registrations the scanner accepts, and how they are written.

A format is a template: A is a letter, 9 a digit, ? either; spaces and dashes are separators that
only affect how a plate is shown. "AA99 AAA" is the UK format, so "AB12CDE" is shown "AB12 CDE".

OCR often confuses letters and digits that look alike (O and 0, S and 5...). A reading is fixed
position by position from what the template expects there. Frontend copy: frontend/src/plateFormat.js
"""
import re
import threading

# What a misread character probably was, where the template wants a letter or a digit
TO_LETTER = {'0': 'O', '1': 'I', '2': 'Z', '3': 'J', '4': 'A', '5': 'S', '6': 'G', '7': 'T', '8': 'B'}
TO_DIGIT = {'O': '0', 'Q': '0', 'D': '0', 'I': '1', 'L': '1', 'Z': '2', 'J': '3', 'A': '4',
            'S': '5', 'G': '6', 'T': '7', 'B': '8'}

TEMPLATE = re.compile(r'[A9?]+(?:[ -][A9?]+)*')
MAX_SLOTS = 12

PRESETS = [
    {'id': 'uk', 'name': 'United Kingdom', 'example': 'AB12 CDE', 'templates': ['AA99 AAA']},
    {'id': 'pk', 'name': 'Pakistan', 'example': 'LEA-1234',
     'templates': ['AAA-9999', 'AAA-999', 'AA-9999', 'AA-999']},
    {'id': 'in', 'name': 'India', 'example': 'MH 12 AB 1234',
     'templates': ['AA 99 AA 9999', 'AA 99 A 9999']},
    {'id': 'ae', 'name': 'United Arab Emirates', 'example': 'A 12345',
     'templates': ['A 99999', 'AA 99999', 'A 9999', 'AA 9999']},
    {'id': 'de', 'name': 'Germany', 'example': 'B-AB 1234',
     'templates': ['A-AA 9999', 'AA-AA 9999', 'AAA-AA 999', 'AA-A 9999']},
    {'id': 'fr', 'name': 'France / Italy', 'example': 'AB-123-CD', 'templates': ['AA-999-AA']},
    {'id': 'nl', 'name': 'Netherlands', 'example': 'AB-123-C', 'templates': ['AA-999-A', 'A-999-AA', '99-AAA-9']},
]
DEFAULT = {'templates': ['AA99 AAA'], 'allow_any': False}

_active = dict(DEFAULT)
_lock = threading.Lock()


def slots(template):
    return [c for c in template if c in 'A9?']


def check_template(template):
    """An error message, or None if the template is usable."""
    if not isinstance(template, str) or not TEMPLATE.fullmatch(template):
        return 'Use A for a letter, 9 for a digit, ? for either, and spaces or dashes between groups.'
    if not 2 <= len(slots(template)) <= MAX_SLOTS:
        return f'A plate has 2 to {MAX_SLOTS} characters.'
    return None


def clean(settings):
    """Validated plate settings, or ValueError."""
    if not isinstance(settings, dict):
        raise ValueError('Expected an object.')
    templates = settings.get('templates')
    if not isinstance(templates, list) or len(templates) > 40:
        raise ValueError('Choose up to 40 formats.')
    templates = list(dict.fromkeys(t.strip().upper() for t in templates if isinstance(t, str)))
    for template in templates:
        error = check_template(template)
        if error:
            raise ValueError(f'{template or "(empty)"}: {error}')
    allow_any = bool(settings.get('allow_any'))
    if not templates and not allow_any:
        raise ValueError('Choose at least one plate format, or accept any plate.')
    return {'templates': templates, 'allow_any': allow_any}


def set_active(settings):
    global _active
    settings = clean(settings)
    with _lock:
        _active = settings
    return settings


def active():
    return _active


def fit(text, template, strict=False):
    """(fixed text, number of fixes) if the reading can be this template, else None.

    strict: only O for 0 in digit positions, for readers that rarely confuse anything else.
    """
    wanted = slots(template)
    if len(text) != len(wanted):
        return None
    to_letter, to_digit = ({}, {'O': '0'}) if strict else (TO_LETTER, TO_DIGIT)
    fixed, fixes = [], 0
    for char, kind in zip(text, wanted):
        if kind == 'A' and not char.isalpha():
            if char not in to_letter:
                return None
            char, fixes = to_letter[char], fixes + 1
        elif kind == '9' and not char.isdigit():
            if char not in to_digit:
                return None
            char, fixes = to_digit[char], fixes + 1
        fixed.append(char)
    return ''.join(fixed), fixes


def match(text, settings=None, strict=False):
    """The registration a reading stands for, without separators, or None if no format fits.

    The format needing the fewest fixes wins; ties go to the one listed first.
    """
    settings = settings or _active
    text = re.sub(r'[^A-Z0-9]', '', (text or '').upper())
    best = None
    for template in settings['templates']:
        result = fit(text, template, strict)
        if result and (best is None or result[1] < best[1]):
            best = result
    if best:
        return best[0]
    if settings['allow_any'] and 2 <= len(text) <= MAX_SLOTS:
        return text
    return None


def display(plate, settings=None):
    """A registration written the way its format shows it, e.g. AB12CDE -> AB12 CDE."""
    settings = settings or _active
    for template in settings['templates']:
        result = fit(plate, template)
        if result and result[1] == 0:
            chars = iter(plate)
            return ''.join(next(chars) if c in 'A9?' else c for c in template)
    return plate


def describe(settings=None):
    """The accepted formats in words, for prompts and messages."""
    settings = settings or _active
    shown = ', '.join(settings['templates'])
    if settings['allow_any']:
        return f'{shown} or any other plate' if shown else 'any plate'
    return shown
