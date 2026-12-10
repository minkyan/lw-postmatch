# Shared taxonomy and small helpers for the match report.
# Pure python 3.4, no game imports, so this can also be rendered offline.

# ---------------------------------------------------------------- roles
# One primary role per unit. Order is the stacking order in the army chart.
ROLES = [
    ('infantry',   'Infantry',   '#4f9fd6'),
    ('mechanical', 'Mechanical', '#deb062'),
    ('vehicles',   'Vehicles',   '#5cc28b'),
    ('synths',     'Synths',     '#b07fe0'),
    ('air',        'Air',        '#79c4e0'),
    ('support',    'Support',    '#9ac46f'),
    ('defence',    'Defence',    '#e0645c'),
]
ROLE_KEYS = [r[0] for r in ROLES]
ROLE_INDEX = dict((k, i) for i, k in enumerate(ROLE_KEYS))
ROLE_NAME = dict((r[0], r[1]) for r in ROLES)
ROLE_COLOR = dict((r[0], r[2]) for r in ROLES)

# Cost weights. Lambda Wars has three currencies; the report counts all three
# by default so scrap and power investment shows up in the army value.
COST_WEIGHTS = {
    'requisition': 1.0,
    'scrap': 1.0,
    'power': 1.0,
}

# APM tuning (shared by the collector and the report text).
APM_DEDUPE_SEC = 1.0
APM_MOVE_EPS = 64.0
APM_STAND_EPS = 24.0
# Selection changes are counted as APM too. The same selection re-selected
# within this window is raw APM only (control-group/selection spam).
APM_SELECT_DEDUPE_SEC = 1.0
# Ignore duplicate selectionchanged events for the same signature this close
# together (client and listen server can both report the same change).
APM_SELECT_EVENT_SEC = 0.1

# ---------------------------------------------------------------- classifier
# Name patterns, checked in this order. Roles are mutually exclusive.
AIR_PAT = (
    'gunship', 'dropship', 'helicopter', 'scanner', 'clawscanner', 'airboat_fly',
)
SYNTH_PAT = (
    'strider', 'hunter', 'crab_synth', 'mortar_synth', 'stalker',
    'gonarch', 'gargantua', 'voltigore',
)
MECH_PAT = (
    'manhack', 'rollermine', 'dog', 'snark', 'shockroach', 'combine_mine', 'mine',
)
VEHICLE_PAT = (
    'jeep', 'airboat', 'apc', 'tank', 'buggy', 'truck', 'car',
)
SUPPORT_PAT = (
    'builder', 'engineer', 'medic', 'salvager', 'worker', 'helper', 'citizen',
)
# Only defensive structures are part of the taxonomy. Every other structure is
# still counted in the match totals, but is not drawn on the army chart.
DEFENCE_PAT = (
    'turret', 'sentry', 'bunker', 'barricade', 'cannon', 'mortar', 'spire',
    'shield', 'trap', 'mine', 'wall', 'tower', 'garrison', 'fortress',
)


def classify(name, hints=None, building=False):
    """Return a role key, or None for non-defensive structures."""
    n = (name or '').lower()
    h = hints or ()
    if building:
        for p in DEFENCE_PAT:
            if p in n:
                return 'defence'
        return None
    for p in AIR_PAT:
        if p in n:
            return 'air'
    for p in SYNTH_PAT:
        if p in n:
            return 'synths'
    for p in MECH_PAT:
        if p in n:
            return 'mechanical'
    for p in VEHICLE_PAT:
        if p in n:
            return 'vehicles'
    for p in SUPPORT_PAT:
        if p in n:
            return 'support'
    if 'sai_unit_builder' in h or 'sai_unit_salvager' in h:
        return 'support'
    return 'infantry'


# ---------------------------------------------------------------- labels
_TOKEN = {
    'smg1': 'SMG', 'ar2': 'AR2', 'rpg': 'RPG', 'hq': 'HQ', 'vt': 'VT',
    'apc': 'APC', 'aa': 'AA', 'mg': 'MG', 'sai': 'SAI', 'cp': 'CP',
}


def pretty_name(name):
    """unit_rebel_partisan_molotov -> Rebel Partisan Molotov"""
    s = str(name or '').strip()
    for pre in ('unit_', 'build_', 'weapon_'):
        if s.startswith(pre):
            s = s[len(pre):]
    parts = []
    for p in s.split('_'):
        if not p:
            continue
        q = _TOKEN.get(p.lower())
        if q:
            parts.append(q)
        elif p.isdigit():
            parts.append(p)
        else:
            parts.append(p[:1].upper() + p[1:])
    out = ' '.join(parts)
    return out or str(name or '?')


def faction_name(f):
    f = str(f or '').lower()
    if f == 'rebels':
        return 'Rebels'
    if f == 'combine':
        return 'Combine'
    if f == 'xen' or f.startswith('xen'):
        return 'Xen'
    if not f:
        return 'Unknown'
    return f[:1].upper() + f[1:]


def mode_name(m):
    m = str(m or '').lower()
    names = {
        'annihilation': 'Annihilation',
        'destroyhq': 'Destroy HQ',
        'capturetheflag': 'Capture The Flag',
        'overrun': 'Overrun',
        'standoff': 'Standoff',
        'sandbox': 'Sandbox',
    }
    return names.get(m, pretty_name(m))


def gamerules_mode_name(gr):
    """Return the active gamerules name, lower-case, or ''."""
    if gr is None:
        return ''
    try:
        return str(gr.info.name).lower()
    except Exception:
        pass
    try:
        return str(getattr(gr, 'mode', '') or '').lower()
    except Exception:
        return ''


def is_annihilation(gr):
    return gamerules_mode_name(gr) == 'annihilation'


def replay_active(max_age=10.0):
    """True while lw_replay has a trace loaded in this game process.

    The replay mod writes lw_replay_state_<pid>.json every tick. Replays run on
    the same annihilation map as a real match, so the mode alone is not enough
    to keep the post-game report out of a replay.
    """
    try:
        import json
        import os
        import time
        path = os.path.join(os.getcwd(), 'lw_replay_state_%d.json' % os.getpid())
        with open(path) as f:
            st = json.load(f)
        if not st.get('loaded'):
            return False
        try:
            age = time.time() - float(st.get('stamp') or 0.0)
        except Exception:
            age = 9999.0
        return age <= max_age
    except Exception:
        return False


# ---------------------------------------------------------------- numbers
def fmt_time(sec):
    try:
        sec = int(max(0, float(sec)))
    except Exception:
        sec = 0
    return '%d:%02d' % (sec // 60, sec % 60)


def fmt_num(v):
    try:
        v = float(v)
    except Exception:
        return '0'
    neg = v < 0
    v = abs(v)
    if v >= 1000000:
        s = '%.1fm' % (v / 1000000.0)
    elif v >= 10000:
        s = '%.0fk' % (v / 1000.0)
    elif v >= 1000:
        s = '%.1fk' % (v / 1000.0)
    else:
        s = '%d' % int(round(v))
    return ('-' + s) if neg else s


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def mix_white(hexcolor, amount):
    """Lighten a #rrggbb colour toward white by amount (0..1)."""
    try:
        h = hexcolor.lstrip('#')
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
    except Exception:
        return '#cf880d'
    r = int(r + (255 - r) * amount)
    g = int(g + (255 - g) * amount)
    b = int(b + (255 - b) * amount)
    return '#%02x%02x%02x' % (r, g, b)


def luminance(hexcolor):
    try:
        h = hexcolor.lstrip('#')
        r = int(h[0:2], 16) / 255.0
        g = int(h[2:4], 16) / 255.0
        b = int(h[4:6], 16) / 255.0
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    except Exception:
        return 0.0


def readable(hexcolor, minimum=0.42):
    """Make a player colour readable on the dark panel."""
    if luminance(hexcolor) < minimum:
        return mix_white(hexcolor, 0.45)
    return hexcolor
