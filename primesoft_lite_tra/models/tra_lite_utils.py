"""Helpers that read the provider's JSON without depending on its exact key names.

The Postman collection of the TRA Simon API has no example responses, so every reader
here accepts several spellings of a key (case and underscores are ignored) and the raw
response is always stored on the record. Once real responses are known, tighten the key
lists in tra_lite_receipt.py, tra_lite_zreport.py and tra_lite_periodic.py.
"""
import re

SUCCESS_WORDS = {'success', 'successful', 'ok', 'true', 'issued', 'completed', '200', '0'}
FAILURE_WORDS = {'error', 'fail', 'failed', 'failure', 'false', 'rejected', 'invalid'}

TEXT_REPLACEMENTS = {'&': ' and ', '<': ' ', '>': ' ', '"': ' ', "'": ' '}


def _norm(key):
    return re.sub(r'[^a-z0-9]', '', str(key).lower())


def pick(data, *keys, default=None):
    """Return the first non-empty value found under any of keys.

    Looks at the top level first, then inside nested objects (not lists) up to three
    levels deep. Key matching ignores case, underscores and dashes.
    """
    wanted = [_norm(k) for k in keys]
    level = [data]
    for _depth in range(3):
        following = []
        for node in level:
            if not isinstance(node, dict):
                continue
            normalized = {_norm(k): v for k, v in node.items()}
            for key in wanted:
                if key in normalized and normalized[key] not in (None, ''):
                    return normalized[key]
            following.extend(v for v in node.values() if isinstance(v, dict))
        level = following
    return default


def extract_records(data):
    """Turn a list response, or an object wrapping a list, into a list of dicts."""
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if not isinstance(data, dict):
        return []
    for key in ('data', 'content', 'invoices', 'items', 'results', 'result', 'reports',
                'zreports', 'records', 'rows'):
        for real_key, value in data.items():
            if _norm(real_key) == key:
                if isinstance(value, list):
                    return [row for row in value if isinstance(row, dict)]
                if isinstance(value, dict):
                    return extract_records(value) or [value]
    for value in data.values():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return [row for row in value if isinstance(row, dict)]
    return []


def to_float(value):
    if value in (None, ''):
        return 0.0
    try:
        return float(str(value).replace(',', '').strip())
    except ValueError:
        return 0.0


def outcome(data):
    """True or False when the response says so explicitly, None when it does not."""
    if not isinstance(data, dict):
        return None
    if pick(data, 'error', 'errors', 'errorMessage') not in (None, '', [], {}):
        return False
    for key in ('success', 'status', 'result', 'ok'):
        value = pick(data, key)
        if value is None:
            continue
        if isinstance(value, bool):
            return value
        word = str(value).strip().lower()
        if word in SUCCESS_WORDS:
            return True
        if word in FAILURE_WORDS:
            return False
    return None


def clean_text(value, default=''):
    """Single-line text without characters that break fiscal XML on the provider side."""
    value = value or ''
    for char, replacement in TEXT_REPLACEMENTS.items():
        value = value.replace(char, replacement)
    return re.sub(r'\s+', ' ', value).strip() or default


def normalize_phone(value):
    """Mobile numbers as 0XXXXXXXXX."""
    digits = re.sub(r'\D', '', value or '')
    if digits.startswith('255') and len(digits) == 12:
        digits = '0' + digits[3:]
    elif len(digits) == 9:
        digits = '0' + digits
    return digits


def format_tin(tin):
    """150145147 -> 150-145-147, the way the Postman example writes it."""
    digits = re.sub(r'\D', '', tin or '')
    if len(digits) == 9:
        return '%s-%s-%s' % (digits[:3], digits[3:6], digits[6:])
    return tin or ''
