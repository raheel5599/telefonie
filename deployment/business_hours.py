"""Validated business hours and deterministic, per-call Asterisk programs."""
import datetime
import hashlib
import json
import re
from zoneinfo import ZoneInfo
from route_targets import normalize_target, dial_app, RING_SECONDS

TZ = ZoneInfo('Europe/Berlin')
DAY_NAMES = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')

def easter_sunday(year):
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return datetime.date(year, month, day)

def hesse_holidays(year):
    """Statutory public holidays in Hesse (Hessisches Feiertagsgesetz) for one year."""
    easter = easter_sunday(year)
    days = [
        (datetime.date(year, 1, 1), 'Neujahr'),
        (easter - datetime.timedelta(days=2), 'Karfreitag'),
        (easter, 'Ostersonntag'),
        (easter + datetime.timedelta(days=1), 'Ostermontag'),
        (datetime.date(year, 5, 1), 'Tag der Arbeit'),
        (easter + datetime.timedelta(days=39), 'Christi Himmelfahrt'),
        (easter + datetime.timedelta(days=49), 'Pfingstsonntag'),
        (easter + datetime.timedelta(days=50), 'Pfingstmontag'),
        (easter + datetime.timedelta(days=60), 'Fronleichnam'),
        (datetime.date(year, 10, 3), 'Tag der Deutschen Einheit'),
        (datetime.date(year, 12, 25), '1. Weihnachtstag'),
        (datetime.date(year, 12, 26), '2. Weihnachtstag'),
    ]
    return sorted(days)

def holiday_name(day):
    return next((name for date, name in hesse_holidays(day.year) if date == day), None)

def upcoming_holidays(today, count=3):
    days = [(d, n) for year in (today.year, today.year + 1) for d, n in hesse_holidays(year) if d >= today]
    return [{'date': d.isoformat(), 'name': n} for d, n in days[:count]]

def default_profile():
    return {'enabled': False, 'closedDate': None,
            'week': [{'enabled': i < 5, 'start': '09:00', 'end': '17:00'} for i in range(7)]}

def validate_profile(raw):
    if not isinstance(raw, dict) or type(raw.get('enabled')) is not bool:
        raise ValueError('Ungültiger Öffnungszeiten-Plan.')
    week = raw.get('week')
    if not isinstance(week, list) or len(week) != 7:
        raise ValueError('Der Wochenplan muss sieben Tage enthalten.')
    clean = []
    for entry in week:
        if not isinstance(entry, dict) or type(entry.get('enabled')) is not bool:
            raise ValueError('Ungültiger Wochentag.')
        start, end = entry.get('start'), entry.get('end')
        if not all(isinstance(v, str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', v) for v in (start, end)):
            raise ValueError('Bitte gültige Uhrzeiten eingeben.')
        if start >= end:
            raise ValueError('Die Endzeit muss nach der Startzeit liegen. Nachtzeiten bitte auf zwei Tage aufteilen.')
        clean.append({'enabled': entry['enabled'], 'start': start, 'end': end})
    closed = raw.get('closedDate')
    if closed is not None:
        if not isinstance(closed, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', closed):
            raise ValueError('Ungültiges Schließdatum.')
        datetime.date.fromisoformat(closed)
    holidays = raw.get('holidays', False)
    if type(holidays) is not bool:
        raise ValueError('Ungültige Feiertagseinstellung.')
    profile = {'enabled': raw['enabled'], 'closedDate': closed, 'week': clean}
    fallback = raw.get('fallback')
    if fallback is not None:
        if not isinstance(fallback, dict) or set(fallback) != {'target', 'after'} or fallback['after'] not in RING_SECONDS or type(fallback['after']) is not int:
            raise ValueError('Ungültige Weiterleitung bei Nichtmelden.')
        profile['fallback'] = {'target': normalize_target(fallback['target']), 'after': fallback['after']}
    # Only stored when switched on, so existing plans keep their exact dialplan and revision.
    if holidays:
        profile['holidays'] = True
    return profile

def all_profiles(raw, lines):
    if not isinstance(raw, dict) or any(k not in lines for k in raw):
        raise ValueError('Ungültige Firmenprofile.')
    return {line: validate_profile(raw.get(line, default_profile())) for line in lines}

def is_open(profile, instant=None):
    local = (instant or datetime.datetime.now(datetime.timezone.utc)).astimezone(TZ)
    if profile['closedDate'] == local.date().isoformat():
        return False
    if profile.get('holidays') and holiday_name(local.date()):
        return False
    if not profile['enabled']:
        return True
    day = profile['week'][local.weekday()]
    time = local.strftime('%H:%M')
    return day['enabled'] and day['start'] <= time < day['end']

def preceding_minute(end):
    hour, minute = map(int, end.split(':'))
    value = hour * 60 + minute - 1
    return f'{value // 60:02d}:{value % 60:02d}'

def compile_program(line, extension, profile, sound_index, today=None):
    profile = validate_profile(profile)
    extension = normalize_target(extension)
    if not re.fullmatch(r'\+49\d{7,13}', line) or sound_index not in (1, 2, 3):
        raise ValueError('Ungültiges Rufziel.')
    holidays = profile.get('holidays', False)
    fallback = profile.get('fallback')
    if fallback and fallback['target'] == extension:
        raise ValueError('Das Ausweichziel muss sich vom Rufziel unterscheiden.')
    if not profile['enabled'] and not profile['closedDate'] and not holidays and not fallback:
        return dial_app(extension), None, []
    identity = [line, extension, profile]
    holiday_dates = []
    if holidays:
        year = (today or datetime.datetime.now(datetime.timezone.utc).astimezone(TZ).date()).year
        holiday_dates = [d for y in (year, year + 1) for d, _ in hesse_holidays(y)]
        # The covered years are part of the context name: a new year yields a new context
        # instead of an in-place change that the minute check would treat as foreign.
        identity.append([year, year + 1])
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:12]
    context = 'tariq-hours-' + digest
    program = ['NoOp(TARIQ-Web-Hours)']
    if profile['closedDate']:
        dollar = chr(36)
        program.append('GotoIf(' + dollar + '[' + dollar + '{STRFTIME(' + dollar + '{EPOCH},Europe/Berlin,%Y%m%d)}=' + profile['closedDate'].replace('-', '') + ']?CLOSED)')
    for day in holiday_dates:
        dollar = chr(36)
        program.append('GotoIf(' + dollar + '[' + dollar + '{STRFTIME(' + dollar + '{EPOCH},Europe/Berlin,%Y%m%d)}=' + day.strftime('%Y%m%d') + ']?CLOSED)')
    if profile['enabled']:
        for index, day in enumerate(profile['week']):
            if day['enabled']:
                program.append('GotoIfTime(' + day['start'] + '-' + preceding_minute(day['end']) +
                               ',' + DAY_NAMES[index] + ',*,*,Europe/Berlin?OPEN)')
    else:
        program.append('Goto(OPEN)')
    closed_priority = len(program) + 1
    program.extend(['Answer()', 'Wait(1)', f'Playback(custom/tariq-closed-{sound_index})', 'Hangup()'])
    open_priority = len(program) + 1
    if fallback:
        # Busy, unavailable or not answered within the ring time: ring the fallback.
        # An answered call never reaches the second Dial.
        dollar = chr(36)
        program.extend([dial_app(extension, fallback['after']),
                        'GotoIf(' + dollar + '[' + dollar + '{DIALSTATUS}=ANSWER]?' + str(open_priority + 3) + ')',
                        dial_app(fallback['target']), 'Return()'])
    else:
        program.extend([dial_app(extension), 'Return()'])
    program = [value.replace('?CLOSED)', '?' + str(closed_priority) + ')')
                    .replace('?OPEN)', '?' + str(open_priority) + ')')
                    .replace('Goto(OPEN)', 'Goto(' + str(open_priority) + ')') for value in program]
    return f'Gosub({context},{line},1)', context, program
