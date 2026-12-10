# Server side match report collector and transport.
# Python 3.4, no f-strings. Connects to core signals, builds one compact
# report at endgame, writes lw_report.json and sends it to human clients
# in reliable usermessage chunks (a single usermessage is limited to ~255 bytes).

import base64
import json
import os
import time
import traceback
import zlib

from . import model

CWD = os.getcwd()
LOG = os.path.join(CWD, 'lw_postmatch.log')
REPORT = os.path.join(CWD, 'lw_report.json')
ARCHIVE = os.path.join(CWD, 'lw_reports')

CHUNK = 170
SAMPLE_DT = 5.0
MAX_POINTS = 140
# Keep the ended match in intermission while the report is on screen. The game
# modes call ChangeToGamelobby() once intermissionendtime passes, which would
# disconnect an offline/listen client before it can read the report.
HOLD_SECONDS = 3600.0

# APM tuning. "Effective" drops redundant/meaningless commands:
#  - the same selection ordering the same target/ground point again within
#    APM_DEDUPE_SEC, or a new ground point closer than APM_MOVE_EPS to the last
#  - a move order within APM_STAND_EPS of a selected unit's current position
# Friendly-target right-clicks are not counted as orders; the ability that
# completes from them is counted instead (so a cast is one action, not two).
APM_DEDUPE_SEC = model.APM_DEDUPE_SEC
APM_MOVE_EPS = model.APM_MOVE_EPS
APM_STAND_EPS = model.APM_STAND_EPS
APM_SELECT_DEDUPE_SEC = model.APM_SELECT_DEDUPE_SEC
APM_SELECT_EVENT_SEC = model.APM_SELECT_EVENT_SEC

S = {
    'active': False, 'finished': False, 't0': None, 'last_t': 0.0,
    'last_sample': -999.0, 'started_wall': None,
    'players': {}, 'team_ids': [],
    'series': {'t': [], 'army': [], 'pop': [], 'earned': [], 'apm': []},
    'last_vals': {}, 'last_cnt': {}, 'last_pop': {},
    'cp': {}, 'marks': [], 'built_seen': set(),
    'role_cache': {}, 'cost_cache': {},
    'made': {}, 'lost': {}, 'kills': {}, 'deaths': {}, 'value_killed': {},
    'b_made': {}, 'b_lost': {}, 'b_killed': {}, 'orders': {},
    'earned': {}, 'spent': {}, 'spent_cat': {},
    'apm_raw': {}, 'apm_eff': {}, 'act': {}, 'last_order': {},
    'sel_last': {}, 'sel_eff': {},
    'report': None, 'errs': 0,
}


def log(*a):
    try:
        if os.path.getsize(LOG) > 2 * 1024 * 1024:
            os.replace(LOG, LOG + '.1')
    except Exception:
        pass
    try:
        with open(LOG, 'a') as f:
            f.write('%.1f %s\n' % (time.time(), ' '.join(str(x) for x in a)))
    except Exception:
        pass


def _now():
    try:
        return float(gpGlobals.curtime)
    except Exception:
        pass
    try:
        import gamerules as _g
        return float(_g.gpGlobals.curtime)
    except Exception:
        return None


def _gr():
    try:
        import gamerules
        return gamerules.gamerules
    except Exception:
        return None


def _supported(gr=None):
    """The report is only collected for annihilation matches."""
    if gr is None:
        gr = _gr()
    return model.is_annihilation(gr) and not model.replay_active()


def _int(v, d=0):
    try:
        return int(v)
    except Exception:
        return d


def _hexcolor(c):
    try:
        return '#%02x%02x%02x' % (int(c[0]), int(c[1]), int(c[2]))
    except Exception:
        return ''


def _alive(u):
    try:
        if hasattr(u, 'IsAlive'):
            return bool(u.IsAlive())
    except Exception:
        pass
    try:
        return float(u.GetHealth()) > 0.0
    except Exception:
        pass
    try:
        return float(getattr(u, 'health', 1)) > 0.0
    except Exception:
        return True


def _hints(ui):
    out = []
    try:
        for h in (ui.sai_hint or ()):
            out.append(str(h).lower())
    except Exception:
        pass
    return out


def _is_building(u, ui=None):
    try:
        return bool(getattr(u, 'isbuilding', False))
    except Exception:
        pass
    try:
        return bool(getattr(ui, 'isbuilding', False))
    except Exception:
        return False


def _role(name, ui, building):
    key = ('B|' if building else 'U|') + str(name)
    cache = S['role_cache']
    if key in cache:
        return cache[key]
    role = model.classify(name, _hints(ui), building)
    cache[key] = role
    return role


def _cost(ui):
    name = getattr(ui, 'name', '?')
    cache = S['cost_cache']
    if name in cache:
        return cache[name]
    req = scrap = power = 0.0
    try:
        for cset in (ui.costs or []):
            for ent in cset:
                try:
                    k, v = ent[0], float(ent[1])
                except Exception:
                    continue
                if k == 'requisition':
                    req += v
                elif k == 'scrap':
                    scrap += v
                elif k == 'power':
                    power += v
    except Exception:
        pass
    val = (req * model.COST_WEIGHTS['requisition'] +
           scrap * model.COST_WEIGHTS['scrap'] +
           power * model.COST_WEIGHTS['power'])
    cache[name] = val
    return val


def _unit_name(u):
    try:
        return str(u.unitinfo.name)
    except Exception:
        return ''


def _owner(u):
    try:
        return _int(u.GetOwnerNumber())
    except Exception:
        return 0


def _is_noise(name):
    n = str(name or '')
    return (not n) or ('dummy' in n) or n.startswith('control_point')


# ---------------------------------------------------------------- APM helpers

def _entindex(e):
    try:
        return int(e.entindex())
    except Exception:
        return 0


def _vxy(v):
    try:
        return (float(v.x), float(v.y))
    except Exception:
        return None


def _d2(a, b):
    if not a or not b:
        return 1e18
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    return dx * dx + dy * dy


def _selection(player):
    try:
        return list(player.GetSelection())
    except Exception:
        return []


def _sel_sig(sel):
    ids = []
    n = 0
    for u in sel:
        n += 1
        if n > 60:
            break
        i = _entindex(u)
        if i:
            ids.append(i)
    ids.sort()
    return tuple(ids)


def _order_mouse(player):
    for fn in ('GetMouseDataRightPressed', 'GetMouseData'):
        try:
            d = getattr(player, fn)()
            if d is not None:
                return d
        except Exception:
            pass
    return None


def _near_selected(sel, pos):
    if pos is None:
        return False
    e2 = APM_STAND_EPS * APM_STAND_EPS
    n = 0
    for u in sel:
        n += 1
        if n > 40:
            break
        try:
            o = u.GetAbsOrigin()
            if _d2((o.x, o.y), pos) <= e2:
                return True
        except Exception:
            pass
    return False


def _bump(o, cat, effective):
    """Count one raw action (and optionally one effective action)."""
    if o <= 1:
        return
    S['apm_raw'][o] = S['apm_raw'].get(o, 0) + 1
    a = S['act'].setdefault(o, {})
    r = a.get(cat)
    if r is None:
        r = [0, 0]
        a[cat] = r
    r[0] += 1
    if effective:
        S['apm_eff'][o] = S['apm_eff'].get(o, 0) + 1
        r[1] += 1


# ---------------------------------------------------------------- state

def _reset(t):
    S['active'] = True
    S['finished'] = False
    S['t0'] = t
    S['last_t'] = t
    S['last_sample'] = -999.0
    S['started_wall'] = time.strftime('%Y-%m-%d %H:%M')
    S['players'] = {}
    S['team_ids'] = []
    S['series'] = {'t': [], 'army': [], 'pop': [], 'earned': [], 'apm': []}
    S['last_vals'] = {}
    S['last_cnt'] = {}
    S['last_pop'] = {}
    S['cp'] = {}
    S['marks'] = []
    S['built_seen'] = set()
    S['made'] = {}
    S['lost'] = {}
    S['kills'] = {}
    S['deaths'] = {}
    S['value_killed'] = {}
    S['b_made'] = {}
    S['b_lost'] = {}
    S['b_killed'] = {}
    S['orders'] = {}
    S['earned'] = {}
    S['spent'] = {}
    S['spent_cat'] = {}
    S['apm_raw'] = {}
    S['apm_eff'] = {}
    S['act'] = {}
    S['last_order'] = {}
    S['sel_last'] = {}
    S['sel_eff'] = {}
    S['report'] = None
    log('match tracking started at t=%.1f' % t)


def _sync_players():
    gr = _gr()
    if gr is None:
        return
    try:
        gp = list(gr.gameplayers)
    except Exception:
        return
    changed = False
    entries = []
    for d in gp:
        try:
            o = _int(d.get('ownernumber'))
            if o <= 1:
                continue
            team = _int(d.get('team'), -1)
            entries.append((d, o, team))
        except Exception:
            pass
    # In Lambda Wars, teams 0/1 are unassigned/spectator and real teams are >= 2.
    # If a build only uses 0/1, fall back to one team per owner so the report is not empty.
    real_teams = any(t >= 2 for (_d, _o, t) in entries)
    for d, o, team in entries:
        try:
            if team < 0:
                team = o
            if team in (0, 1):
                if real_teams:
                    continue
                team = o
            meta = S['players'].get(o)
            if meta is None:
                meta = {}
                S['players'][o] = meta
                changed = True
            name = str(d.get('playername') or ('Player %d' % o))
            try:
                name = name.encode('ascii', 'replace').decode('ascii')
            except Exception:
                pass
            meta['name'] = name
            meta['team'] = team
            meta['faction'] = str(d.get('faction') or '')
            meta['cpu'] = bool(d.get('iscpu'))
            meta['color'] = _hexcolor(d.get('color'))
            sid = str(d.get('steamid') or '')
            meta['steamid'] = sid if (sid.isdigit() and sid != '0') else ''
        except Exception:
            pass
    ids = sorted(set(m['team'] for m in S['players'].values()))
    if ids != S['team_ids']:
        S['team_ids'] = ids
        changed = True
    if changed:
        log('players:', ', '.join('%d:%s(t%d)' % (o, m['name'], m['team'])
                                  for o, m in sorted(S['players'].items())))


def _live():
    return bool(S['active']) and not bool(S['finished'])


def _counter(d, o):
    v = d.get(o)
    if v is None:
        v = {}
        d[o] = v
    return v


def _add(d, o, amount):
    d[o] = d.get(o, 0) + amount


# ---------------------------------------------------------------- signals

def on_start_game(*a, **kw):
    try:
        t = _now()
        if t is None:
            return
        _reset(t)
        gr = _gr()
        if not _supported(gr):
            S['active'] = False
            # A replay can be loaded over an annihilation map. Leave the match
            # pending so tracking can start if the replay is unloaded; other
            # modes are not supported at all.
            S['finished'] = not model.is_annihilation(gr)
            log('not tracking: mode=%s replay=%s'
                % (model.gamerules_mode_name(gr) or '?', model.replay_active()))
            return
        _sync_players()
    except Exception:
        log('startgame failed', traceback.format_exc().splitlines()[-1])


def on_resource_collected(owner=None, type=None, amount=None, *a, **kw):
    try:
        if not _live():
            return
        o = _int(owner)
        if o <= 1 or not type:
            return
        e = _counter(S['earned'], o)
        e[str(type)] = e.get(str(type), 0.0) + float(amount or 0)
    except Exception:
        pass


def on_resource_spent(owner=None, type=None, amount=None, resource_category=None, *a, **kw):
    try:
        if not _live():
            return
        o = _int(owner)
        if o <= 1 or not type:
            return
        t = str(type)
        amt = float(amount or 0)
        s = _counter(S['spent'], o)
        s[t] = s.get(t, 0.0) + amt
        cat = str(resource_category or 'other')
        c = S['spent_cat'].setdefault(o, {})
        cr = c.setdefault(cat, {})
        cr[t] = cr.get(t, 0.0) + amt
    except Exception:
        pass


def on_unit_spawned(unit=None, *a, **kw):
    try:
        if not _live():
            return
        if unit is None:
            return
        o = _owner(unit)
        if o <= 1:
            return
        ui = unit.unitinfo
        nm = str(ui.name)
        if _is_noise(nm) or _is_building(unit, ui):
            return
        _role(nm, ui, False)
        m = _counter(S['made'], o)
        m[nm] = m.get(nm, 0) + 1
    except Exception:
        S['errs'] += 1


def on_building_finished(building=None, *a, **kw):
    try:
        if not _live():
            return
        if building is None:
            return
        o = _owner(building)
        if o <= 1:
            return
        _add(S['b_made'], o, 1)
        nm = _unit_name(building)
        key = (o, nm)
        if key in S['built_seen']:
            return
        S['built_seen'].add(key)
        n = nm.lower()
        if any(k in n for k in ('research', 'tech', 'armory', 'specialops', 'factory', 'synth', 'energycell')):
            t = _now()
            if t is not None and len(S['marks']) < 60:
                S['marks'].append([int(t - (S['t0'] or t)), 'tech',
                                   model.pretty_name(nm), o])
    except Exception:
        S['errs'] += 1


def on_unit_killed(unit=None, dmginfo=None, *a, **kw):
    try:
        if not _live():
            return
        if unit is None:
            return
        o = _owner(unit)
        if o <= 1:
            return
        ui = unit.unitinfo
        nm = str(ui.name)
        if _is_noise(nm):
            return
        building = _is_building(unit, ui)
        # attacker (may be a unit, a building turret, or nothing)
        ao = 0
        try:
            attacker = dmginfo.GetAttacker()
        except Exception:
            attacker = None
        if attacker is not None:
            try:
                if attacker.IsUnit():
                    ao = _owner(attacker)
            except Exception:
                ao = 0
        if building:
            _add(S['b_lost'], o, 1)
            if ao > 1:
                _add(S['b_killed'], ao, 1)
        else:
            _role(nm, ui, False)
            _add(S['deaths'], o, 1)
            l = _counter(S['lost'], o)
            l[nm] = l.get(nm, 0) + 1
            if ao > 1 and ao != o:
                _add(S['kills'], ao, 1)
                S['value_killed'][ao] = S['value_killed'].get(ao, 0.0) + _cost(ui)
    except Exception:
        S['errs'] += 1
        if S['errs'] < 6:
            log('kill handler', traceback.format_exc().splitlines()[-1])


def on_order(player=None, *a, **kw):
    try:
        if not _live():
            return
        if player is None:
            return
        o = _owner(player)
        if o <= 1:
            return
        now = _now() or 0.0
        sel = _selection(player)
        if not sel:
            _bump(o, 'move', False)
            return
        data = _order_mouse(player)
        target = None
        pos = None
        if data is not None:
            try:
                target = getattr(data, 'ent', None)
            except Exception:
                target = None
            p = None
            try:
                p = getattr(data, 'groundendpos', None)
            except Exception:
                p = None
            if p is None:
                try:
                    p = getattr(data, 'endpos', None)
                except Exception:
                    p = None
            pos = _vxy(p)

        cat = 'move'
        if target is not None:
            isunit = False
            try:
                isunit = bool(target.IsUnit())
            except Exception:
                isunit = False
            if isunit:
                alive = True
                try:
                    alive = bool(target.IsAlive())
                except Exception:
                    pass
                towner = _owner(target)
                if alive and towner not in (0, o):
                    cat = 'attack'
                elif alive:
                    # Friendly building right click (rally point / repair) is a
                    # real command; friendly unit clicks are ability targets and
                    # are counted when their ability completes.
                    if bool(getattr(target, 'isbuilding', False)):
                        cat = 'move'
                    else:
                        return
                else:
                    cat = 'move'

        if cat == 'move' and pos is not None and _near_selected(sel, pos):
            # Ordering units to where they already stand is not effective.
            _bump(o, 'move', False)
            return

        tid = _entindex(target) if target is not None else 0
        sig = _sel_sig(sel)
        last = S['last_order'].get(o)
        if last is not None:
            lt, lsig, ltid, lpos = last
            if (now - lt) <= APM_DEDUPE_SEC and lsig == sig and ltid == tid:
                if tid:
                    _bump(o, cat, False)
                    return
                if pos is not None and lpos is not None and \
                        _d2(pos, lpos) <= APM_MOVE_EPS * APM_MOVE_EPS:
                    _bump(o, cat, False)
                    return
        S['last_order'][o] = (now, sig, tid, pos)
        _bump(o, cat, True)
    except Exception:
        S['errs'] += 1
        if S['errs'] < 6:
            log('order apm handler', traceback.format_exc().splitlines()[-1])


def on_selection_changed(player=None, *a, **kw):
    """Count selection changes as command APM.

    Other RTS APM counters include selection and control-group actions. The
    game fires selectionchanged on the server for client selection updates, so
    this is still server-observed. Re-selecting the same group inside
    APM_SELECT_DEDUPE_SEC is raw APM only; selecting a different group counts
    as effective APM.
    """
    try:
        if not _live() or player is None:
            return
        o = _owner(player)
        if o <= 1:
            return
        now = _now() or 0.0
        sig = _sel_sig(_selection(player))
        first = o not in S['sel_last']
        prev = S['sel_last'].get(o)
        if prev is not None and (now - prev[0]) <= APM_SELECT_EVENT_SEC and prev[1] == sig:
            return  # duplicate event (client/listen server both reported it)
        S['sel_last'][o] = (now, sig)
        if first:
            log('selection APM active for owner %d' % o)
        last = S['sel_eff'].get(o)
        effective = False
        if last is None or last[1] != sig or (now - last[0]) >= APM_SELECT_DEDUPE_SEC:
            effective = True
            S['sel_eff'][o] = (now, sig)
        _bump(o, 'select', effective)
    except Exception:
        S['errs'] += 1
        if S['errs'] < 6:
            log('selection apm handler', traceback.format_exc().splitlines()[-1])


def on_ability_completed(ability=None, *a, **kw):
    try:
        if not _live() or ability is None:
            return
        if getattr(ability, 'autocasted', False):
            return       # auto-cast is not a player action
        if getattr(ability, 'ischeat', False):
            return
        name = str(getattr(ability, 'name', '') or '')
        if name.startswith('unit_') or name.startswith('build_'):
            return       # production is counted by on_production_started
        o = _int(getattr(ability, 'ownernumber', 0))
        if o <= 1:
            try:
                o = _owner(getattr(ability, 'unit', None))
            except Exception:
                o = 0
        if o <= 1:
            try:
                o = _owner(getattr(ability, 'player', None))
            except Exception:
                o = 0
        if o > 1:
            _bump(o, 'ability', True)
    except Exception:
        S['errs'] += 1


def on_building_started(building=None, *a, **kw):
    try:
        if not _live() or building is None:
            return
        o = _owner(building)
        if o > 1:
            _bump(o, 'build', True)
    except Exception:
        S['errs'] += 1


def on_production_started(building=None, info=None, *a, **kw):
    try:
        if not _live() or building is None:
            return
        nm = str(getattr(info, 'name', '') or '')
        if not nm.startswith('unit_'):
            return       # research/upgrade abilities are counted when they complete
        o = _owner(building)
        if o > 1:
            _bump(o, 'train', True)
    except Exception:
        S['errs'] += 1


# ---------------------------------------------------------------- sampling

def _owners_in_team(tid):
    return [o for o, m in S['players'].items() if m.get('team') == tid]


def _sample(t):
    _sync_players()
    try:
        from core.units import unitlist, unitpopulationcount
    except Exception:
        return
    vals = {}
    cnts = {}
    pops = {}
    for owner in list(unitlist.keys()):
        if owner <= 1:
            continue
        a = [0.0] * len(model.ROLES)
        c = [0] * len(model.ROLES)
        for u in list(unitlist[owner]):
            try:
                if not _alive(u):
                    continue
                ui = u.unitinfo
                nm = str(ui.name)
                if _is_noise(nm):
                    continue
                b = _is_building(u, ui)
                role = _role(nm, ui, b)
                if role is None:
                    continue
                idx = model.ROLE_INDEX[role]
                a[idx] += _cost(ui)
                c[idx] += 1
            except Exception:
                S['errs'] += 1
        vals[owner] = a
        cnts[owner] = c
        try:
            pops[owner] = int(unitpopulationcount[owner])
        except Exception:
            pops[owner] = sum(c)

    army_row = []
    pop_row = []
    inc_row = []
    apm_row = []
    for tid in S['team_ids']:
        a = [0.0] * len(model.ROLES)
        pp = 0
        for o in _owners_in_team(tid):
            va = vals.get(o)
            if va:
                for k in range(len(a)):
                    a[k] += va[k]
            pp += pops.get(o, 0)
        army_row.append([int(round(x)) for x in a])
        pop_row.append(pp)
        er = []
        for res in ('requisition', 'scrap', 'power'):
            v = 0.0
            for o in _owners_in_team(tid):
                v += (S['earned'].get(o) or {}).get(res, 0.0)
            er.append(int(round(v)))
        inc_row.append(er)
        owners = _owners_in_team(tid)
        apm_row.append([sum(S['apm_raw'].get(o, 0) for o in owners),
                        sum(S['apm_eff'].get(o, 0) for o in owners)])

    ts = int(max(0.0, t - (S['t0'] or t)))
    S['series']['t'].append(ts)
    S['series']['army'].append(army_row)
    S['series']['pop'].append(pop_row)
    S['series']['earned'].append(inc_row)
    S['series']['apm'].append(apm_row)
    S['last_vals'] = vals
    S['last_cnt'] = cnts
    S['last_pop'] = pops
    S['last_sample'] = t

    _sample_control_points(t)


def _sample_control_points(t):
    try:
        from entities import entlist
    except Exception:
        return
    cur = {}
    ent = None
    n = 0
    while n < 80:
        try:
            ent = entlist.FindEntityByClassname(ent, 'control_point')
        except Exception:
            break
        if ent is None:
            break
        n += 1
        try:
            nm = str(ent.unitinfo.name)
            if _is_noise(nm):
                continue
            o = _int(ent.GetOwnerNumber())
            p = ent.GetAbsOrigin()
            key = (int(round(p.x / 64.0)), int(round(p.y / 64.0)))
            cur[key] = (o, nm)
        except Exception:
            pass
    prev = S['cp']
    for key, (o, nm) in cur.items():
        po = prev.get(key)
        if po is not None and po[0] != o and o > 1:
            tt = int(max(0.0, t - (S['t0'] or t)))
            if len(S['marks']) < 60:
                S['marks'].append([tt, 'cp', model.pretty_name(nm), o])
    S['cp'] = cur


# ---------------------------------------------------------------- finalize

def _downsample_idx(n, limit):
    if n <= limit:
        return list(range(n))
    out = [0]
    step = float(n - 1) / float(limit - 1)
    i = 1
    while i < limit - 1:
        out.append(int(round(i * step)))
        i += 1
    out.append(n - 1)
    seen = []
    last = -1
    for i in out:
        if i != last:
            seen.append(i)
            last = i
    return seen


def _shrink_points(report, limit):
    s = report.get('series') or {}
    ts = s.get('t') or []
    if len(ts) <= limit:
        return report
    idx = _downsample_idx(len(ts), limit)
    for key in ('t', 'army', 'pop', 'earned', 'apm'):
        arr = s.get(key) or []
        s[key] = [arr[i] for i in idx if i < len(arr)]
    return report


def _make_report(winners, losers):
    gr = _gr()
    t = _now()
    dur = max(0.0, (t - S['t0'])) if (t is not None and S['t0'] is not None) else 0.0
    if t is not None and (t - S['last_sample']) > 1.0:
        _sample(t)
    _sync_players()

    win_owners = set()
    win_team = None
    for d in (winners or []):
        try:
            o = _int(d.get('ownernumber'))
            win_owners.add(o)
        except Exception:
            pass
    teams_seen = set()
    for d in (winners or []):
        try:
            teams_seen.add(_int(d.get('team')))
        except Exception:
            pass
    if len(teams_seen) == 1:
        win_team = teams_seen.pop()
    if win_team is not None:
        for o, m in S['players'].items():
            if m.get('team') == win_team:
                win_owners.add(o)

    players = []
    dur_min = max(1.0, dur / 60.0)
    for o, m in sorted(S['players'].items()):
        vals = S['last_vals'].get(o) or [0.0] * len(model.ROLES)
        cnts = S['last_cnt'].get(o) or [0] * len(model.ROLES)
        made = dict(S['made'].get(o) or {})
        lost = dict(S['lost'].get(o) or {})
        types = set(made.keys()) | set(lost.keys())
        top = []
        for nm in types:
            ui = None
            role = S['role_cache'].get('U|' + nm)
            if role is None:
                role = 'infantry'
            top.append([nm, role, _int(made.get(nm)), _int(lost.get(nm))])
        top.sort(key=lambda x: (x[2], x[3]), reverse=True)
        raw = _int(S['apm_raw'].get(o))
        eff = _int(S['apm_eff'].get(o))
        act_in = S['act'].get(o) or {}
        act = {}
        for k, v in act_in.items():
            act[str(k)] = [_int(v[0]) if len(v) > 0 else 0,
                           _int(v[1]) if len(v) > 1 else 0]
        earned_d = dict(S['earned'].get(o) or {})
        spent_cat_o = dict(S['spent_cat'].get(o) or {})

        def _cat_sum(cat):
            d = spent_cat_o.get(cat) or {}
            try:
                return sum(float(v) for v in d.values())
            except Exception:
                return 0.0

        score_econ = sum(float(v) for v in earned_d.values())
        score_mil = _cat_sum('army')
        score_tech = _cat_sum('technology')
        # Same weighting as ui/menu_next/app/js/matches/charts/scores.directive.js:
        # collected resources, army spend and technology spend, each x100.
        players.append({
            'owner': o, 'name': m.get('name'), 'team': m.get('team'),
            'faction': m.get('faction'), 'color': m.get('color'),
            'cpu': bool(m.get('cpu')), 'steamid': m.get('steamid') or '',
            'kills': _int(S['kills'].get(o)), 'deaths': _int(S['deaths'].get(o)),
            'made': sum(x[2] for x in top), 'lost': sum(x[3] for x in top),
            'buildingsMade': _int(S['b_made'].get(o)),
            'buildingsLost': _int(S['b_lost'].get(o)),
            'buildingsKilled': _int(S['b_killed'].get(o)),
            'earned': earned_d,
            'spent': dict(S['spent'].get(o) or {}),
            'spentCat': spent_cat_o,
            'score': {
                'economy': int(round(score_econ * 100.0)),
                'military': int(round(score_mil * 100.0)),
                'technology': int(round(score_tech * 100.0)),
                'total': int(round((score_econ + score_mil + score_tech) * 100.0)),
            },
            'apm': int(round(raw / dur_min)),
            'eapm': int(round(eff / dur_min)),
            'actionsRaw': raw,
            'actionsEff': eff,
            'act': act,
            'armyValue': int(round(sum(vals))),
            'pop': _int(S['last_pop'].get(o)),
            'roleValue': [int(round(x)) for x in vals],
            'roleCount': [int(x) for x in cnts],
            'topUnits': top[:12],
        })

    teams = []
    for tid in S['team_ids']:
        members = [p for p in players if p.get('team') == tid]
        if not members:
            continue
        earned = {'requisition': 0.0, 'scrap': 0.0, 'power': 0.0}
        spent = {'requisition': 0.0, 'scrap': 0.0, 'power': 0.0}
        spent_cat = {}
        act = {}
        for p in members:
            for k, v in (p.get('earned') or {}).items():
                earned[k] = earned.get(k, 0.0) + float(v)
            for k, v in (p.get('spent') or {}).items():
                spent[k] = spent.get(k, 0.0) + float(v)
            sc = S['spent_cat'].get(p['owner']) or {}
            for cat, byres in sc.items():
                dst = spent_cat.setdefault(cat, {})
                for k, v in byres.items():
                    dst[k] = dst.get(k, 0.0) + float(v)
            for k, v in (p.get('act') or {}).items():
                r = act.setdefault(k, [0, 0])
                r[0] += _int(v[0])
                r[1] += _int(v[1])
        name = ' & '.join(str(p.get('name') or '?') for p in members)
        if len(name) > 46:
            name = name[:44] + '..'
        raw = sum(_int(p.get('actionsRaw')) for p in members)
        eff = sum(_int(p.get('actionsEff')) for p in members)
        score = {'economy': 0, 'military': 0, 'technology': 0, 'total': 0}
        for p in members:
            ps = p.get('score') or {}
            for k in score:
                score[k] += _int(ps.get(k))
        teams.append({
            'id': tid, 'name': name,
            'color': (members[0].get('color') if members else '') or '',
            'win': bool(tid == win_team),
            'players': [p['owner'] for p in members],
            'kills': sum(p['kills'] for p in members),
            'deaths': sum(p['deaths'] for p in members),
            'made': sum(p['made'] for p in members),
            'lost': sum(p['lost'] for p in members),
            'buildingsMade': sum(p['buildingsMade'] for p in members),
            'buildingsLost': sum(p['buildingsLost'] for p in members),
            'buildingsKilled': sum(p['buildingsKilled'] for p in members),
            'earned': earned, 'spent': spent, 'spentCat': spent_cat,
            'score': score,
            'armyValue': sum(p['armyValue'] for p in members),
            'pop': sum(p['pop'] for p in members),
            'apm': int(round(raw / dur_min)),
            'eapm': int(round(eff / dur_min)),
            'actionsRaw': raw,
            'actionsEff': eff,
            'act': act,
            'valueKilled': int(round(sum(S['value_killed'].get(p['owner'], 0.0) for p in members))),
        })

    # fallback: if the winners' team id did not match any game player entry
    # (some builds use 0/1 for teams), mark the team that contains a winner.
    if (not any(t.get('win') for t in teams)) and win_owners:
        cand = [t for t in teams if any(o in win_owners for o in (t.get('players') or []))]
        if len(cand) == 1:
            cand[0]['win'] = True
            win_team = cand[0]['id']

    # winner first in the team list (renderer draws team 0 on top)
    teams.sort(key=lambda x: (0 if x.get('win') else 1, -_int(x.get('armyValue'))))

    s = S['series']
    idx = _downsample_idx(len(s['t']), MAX_POINTS)
    final_ids = [t['id'] for t in teams]
    order = []
    for tid in final_ids:
        try:
            order.append(S['team_ids'].index(tid))
        except ValueError:
            pass

    def _reorder(rows, default):
        out = []
        for row in rows:
            out.append([row[i] if i < len(row) else default for i in order])
        return out

    series = {
        't': [s['t'][i] for i in idx],
        'army': _reorder([s['army'][i] for i in idx], [0] * len(model.ROLES)),
        'pop': _reorder([s['pop'][i] for i in idx], 0),
        'earned': _reorder([s['earned'][i] for i in idx], [0, 0, 0]),
        'apm': _reorder([s['apm'][i] for i in idx], [0, 0]),
        'teams': final_ids,
    }

    meta = {}
    for p in players:
        for u in p['topUnits']:
            meta[u[0]] = [model.pretty_name(u[0]), u[1]]

    marks = sorted(S['marks'], key=lambda x: x[0])
    # thin out dense mark lists, keep spread
    if len(marks) > 18:
        step = max(1, len(marks) // 18)
        marks = marks[::step][:18]

    mode = ''
    try:
        mode = str(gr.info.name)
    except Exception:
        pass
    gtype = 'ffa'
    try:
        gtype = str(gr.game_type or 'ffa')
    except Exception:
        pass
    level = ''
    try:
        import srcmgr
        level = str(srcmgr.levelname)
    except Exception:
        pass

    report = {
        'v': 1,
        'map': level,
        'mode': mode,
        'type': gtype,
        'duration': round(dur, 1),
        'start': S['started_wall'] or '',
        'winnerTeam': win_team,
        'result': ('win' if win_team is not None else 'draw'),
        'teams': teams,
        'players': players,
        'roles': [{'key': k, 'name': n, 'color': c} for (k, n, c) in model.ROLES],
        'meta': meta,
        'series': series,
        'marks': marks,
        'totals': {
            'players': len(players),
            'unitsMade': sum(p['made'] for p in players),
            'unitsLost': sum(p['lost'] for p in players),
            'earned': int(round(sum(sum((p.get('earned') or {}).values()) for p in players))),
        },
    }
    return report


def _write(report):
    try:
        tmp = REPORT + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(report, f, separators=(',', ':'))
        try:
            os.replace(tmp, REPORT)
        except Exception:
            try:
                os.remove(REPORT)
            except Exception:
                pass
            os.rename(tmp, REPORT)
    except Exception:
        log('write failed', traceback.format_exc().splitlines()[-1])
    try:
        if not os.path.isdir(ARCHIVE):
            os.makedirs(ARCHIVE)
        nm = '%s_%s.json' % ((report.get('map') or 'map'), time.strftime('%Y%m%d_%H%M%S'))
        with open(os.path.join(ARCHIVE, nm), 'w') as f:
            json.dump(report, f, separators=(',', ':'))
    except Exception:
        pass


def _human_players(gr):
    seen = set()
    out = []
    players = []
    # UTIL_GetPlayers includes spectators. GetRealPlayers explicitly excludes
    # them, which used to drop a player who forfeited (they are moved to
    # TEAM_SPECTATOR) from the report recipients.
    try:
        from utils import UTIL_GetPlayers
        players = list(UTIL_GetPlayers())
    except Exception:
        players = []
    if not players:
        for fn in ('GetPlayers', 'GetHumanPlayers', 'GetRealPlayers'):
            try:
                players = list(getattr(gr, fn)())
                if players:
                    break
            except Exception:
                players = []
    for pl in players:
        try:
            if hasattr(pl, 'IsConnected') and not pl.IsConnected():
                continue
            if hasattr(pl, 'IsBot') and pl.IsBot():
                continue
        except Exception:
            pass
        data = None
        try:
            data = gr.GetPlayerGameData(player=pl)
        except Exception:
            data = None
        if data is not None and data.get('iscpu'):
            continue
        key = id(pl)
        if key in seen:
            continue
        seen.add(key)
        out.append(pl)
    return out


def _players_for_owner(gr, owner):
    out = []
    for pl in _human_players(gr):
        try:
            data = gr.GetPlayerGameData(player=pl)
            if data is not None and _int(data.get('ownernumber')) == owner:
                out.append(pl)
        except Exception:
            pass
    return out


def _send(report, only_owner=None, only_player=None, show=False):
    gr = _gr()
    if gr is None:
        return
    try:
        raw = json.dumps(report, separators=(',', ':'))
        comp = base64.b64encode(zlib.compress(raw.encode('utf-8'), 9)).decode('ascii')
    except Exception:
        log('encode failed', traceback.format_exc().splitlines()[-1])
        return
    if len(comp) > CHUNK * 70:
        _shrink_points(report, 70)
        try:
            raw = json.dumps(report, separators=(',', ':'))
            comp = base64.b64encode(zlib.compress(raw.encode('utf-8'), 9)).decode('ascii')
        except Exception:
            return
    parts = [comp[i:i + CHUNK] for i in range(0, len(comp), CHUNK)]
    try:
        from core.usermessages import SendUserMessage
    except Exception:
        log('usermessages import failed')
        return
    try:
        from gameinterface import CSingleUserRecipientFilter
    except Exception:
        from core.usermessages import CSingleUserRecipientFilter
    if only_player is not None:
        targets = [only_player]
    elif only_owner is not None:
        targets = _players_for_owner(gr, only_owner)
    else:
        targets = _human_players(gr)
    sent = 0
    for pl in targets:
        try:
            for i, part in enumerate(parts):
                f = CSingleUserRecipientFilter(pl)
                f.MakeReliable()
                SendUserMessage(f, 'postmatch.part', [str(i), str(len(parts)), part])
            if show:
                f = CSingleUserRecipientFilter(pl)
                f.MakeReliable()
                SendUserMessage(f, 'postmatch.show', [])
            sent += 1
        except Exception:
            log('send failed', traceback.format_exc().splitlines()[-1])
    log('report %d bytes json, %d compressed, %d parts, sent to %d client(s), show=%s, series %d points'
        % (len(raw), len(comp), len(parts), sent, bool(show), len(report['series']['t'])))


def _is_spectator_data(data):
    if not data:
        return True
    try:
        if _int(data.get('ownernumber')) <= 1:
            return True
        if _int(data.get('team')) <= 1:
            return True
    except Exception:
        return True
    return False


def _spectator_forfeit_report(player):
    """Forfeit is a no-op for spectators in the base game. Show them a snapshot."""
    if not _live() or player is None:
        return
    gr = _gr()
    if gr is None:
        return
    data = None
    try:
        data = gr.GetPlayerGameData(player=player)
    except Exception:
        data = None
    if not _is_spectator_data(data):
        return            # a real player; PlayerDefeated sends the personal report
    try:
        rep = _make_report([], [])
        rep['result'] = 'snapshot'
        _send(rep, only_player=player, show=True)
        log('spectator snapshot sent')
    except Exception:
        log('spectator snapshot failed', traceback.format_exc())


def _install_forfeit_hook():
    try:
        from core.gamerules.base import WarsBaseGameRules
    except Exception:
        return False
    if getattr(WarsBaseGameRules, '_pm_forfeit_patched', False):
        return True
    orig = WarsBaseGameRules.ClientCommand

    def ClientCommand(self, player, args):
        try:
            if args and str(args[0]) == 'player_forfeit':
                _spectator_forfeit_report(player)
        except Exception:
            log('forfeit hook failed', traceback.format_exc().splitlines()[-1])
        return orig(self, player, args)

    WarsBaseGameRules.ClientCommand = ClientCommand
    WarsBaseGameRules._pm_forfeit_patched = True
    log('forfeit hook installed')
    return True


def on_player_defeated(ownernumber=None, *a, **kw):
    """A human left the match (forfeit, or their team was eliminated early).
    Send them a personal report immediately; the normal endgame report replaces
    it later if the match ends for everyone."""
    try:
        if not _live() or ownernumber is None:
            return
        gr = _gr()
        if gr is None:
            return
        try:
            if getattr(gr, 'gameover', False):
                return          # normal EndGame report is on its way
        except Exception:
            pass
        o = _int(ownernumber)
        if o <= 1:
            return
        data = None
        try:
            for d in gr.gameplayers:
                if _int(d.get('ownernumber')) == o:
                    data = d
                    break
        except Exception:
            data = None
        if data is None or data.get('iscpu'):
            return
        rep = _make_report([], [])
        rep['result'] = 'defeated'
        rep['outOwner'] = o
        _send(rep, only_owner=o, show=True)
        log('out-of-match report sent to owner', o, 'duration', rep.get('duration'))
    except Exception:
        log('out-of-match report failed', traceback.format_exc())


def on_prelevel_shutdown(*a, **kw):
    """Safety net for End game / Leave: no endgame signal is fired, but write
    the stats so they are not lost (and can be shown by a future menu page)."""
    try:
        if not S['active'] or S['finished']:
            return
        rep = _make_report([], [])
        rep['result'] = 'snapshot'
        S['report'] = rep
        _write(rep)
        log('pre-shutdown snapshot written, duration %.1f' % (rep.get('duration') or 0))
    except Exception:
        log('pre-shutdown snapshot failed', traceback.format_exc())


def on_end_game(gamerules=None, winners=None, losers=None, *a, **kw):
    try:
        if not _supported(gamerules):
            log('endgame ignored: mode=%s replay=%s'
                % (model.gamerules_mode_name(gamerules or _gr()) or '?', model.replay_active()))
            return
        if S.get('finished'):
            return
        if not S.get('active'):
            log('endgame ignored: collector was not tracking this match')
            return
        S['finished'] = True
        S['active'] = False
        rep = _make_report(winners, losers)
        S['report'] = rep
        _write(rep)
        log('match ended: winner team %s, duration %.1f, %d players, %d marks'
            % (rep.get('winnerTeam'), rep.get('duration'), len(rep.get('players') or []), len(rep.get('marks') or [])))
        _hold_intermission(gamerules)
        _send(rep, show=True)
    except Exception:
        log('endgame failed', traceback.format_exc())


def _hold_intermission(gr=None):
    """Keep the ended match in intermission until the report is dismissed.

    Annihilation/SquadWars/DestroyHQ call ChangeToGamelobby() from their
    CheckGameOver() as soon as intermissionendtime passes. Offline games then
    disconnect the local player, which closed the report after mp_chattime.
    """
    try:
        cur = _now()
        if cur is None:
            return
        if gr is None:
            gr = _gr()
        if gr is None:
            return
        try:
            old = float(getattr(gr, 'intermissionendtime', 0.0) or 0.0)
        except Exception:
            old = 0.0
        S['intermission_end'] = old
        gr.intermissionendtime = cur + HOLD_SECONDS
        log('intermission held for report (old %.1f, now %.1f)' % (old, gr.intermissionendtime))
    except Exception:
        log('hold intermission failed', traceback.format_exc().splitlines()[-1])


def _cmd_release(args):
    """Close button: let the normal end-of-match flow continue."""
    try:
        gr = _gr()
        cur = _now()
        if gr is None or cur is None:
            return
        gr.intermissionendtime = cur + 1.0
        log('intermission released by client')
    except Exception:
        log('release intermission failed', traceback.format_exc().splitlines()[-1])


# ---------------------------------------------------------------- tick

def tick():
    try:
        t = _now()
        if t is None:
            return
        gr = _gr()
        if gr is None:
            return
        if not _supported(gr):
            if S['active']:
                S['active'] = False
                log('tracking paused: mode=%s replay=%s'
                    % (model.gamerules_mode_name(gr) or '?', model.replay_active()))
            return
        if not getattr(gr, '_pm_forfeit_patched', False):
            _install_forfeit_hook()
        state = None
        try:
            state = gr.state
        except Exception:
            pass
        if S['last_t'] and t < S['last_t'] - 5:
            _reset(t)
            _sync_players()
        if state != 'main':
            if S['active'] and state is not None:
                S['active'] = False
                log('left main state (%s), tracking paused' % state)
            S['last_t'] = t
            return
        if (not S['active']) and (not S['finished']):
            if S['t0'] is None or t - (S['t0'] or 0) > 600:
                _reset(t)
                _sync_players()
        if not S['active']:
            return
        S['last_t'] = t
        if t - S['last_sample'] >= SAMPLE_DT:
            _sample(t)
        if S['errs'] and S['errs'] % 50 == 1:
            log('handler errors so far:', S['errs'])
    except Exception:
        S['errs'] += 1
        if S['errs'] < 6:
            log('tick failed', traceback.format_exc().splitlines()[-1])


def _msg(text):
    try:
        from srcbuiltins import Msg
        Msg('[postmatch] ' + text + '\n')
    except Exception:
        print('[postmatch] ' + text)


def _cmd_status(args):
    try:
        t = _now()
        log('status: active=%s finished=%s t0=%s now=%s players=%d teams=%s samples=%d marks=%d errs=%d'
            % (S['active'], S['finished'], S['t0'], t, len(S['players']), S['team_ids'],
               len(S['series']['t']), len(S['marks']), S['errs']))
        _msg('active=%s players=%d teams=%s samples=%d marks=%d'
             % (S['active'], len(S['players']), S['team_ids'], len(S['series']['t']), len(S['marks'])))
    except Exception:
        log('status failed', traceback.format_exc().splitlines()[-1])


def _cmd_now(args):
    if not S.get('active'):
        _msg('no match is being tracked')
        return
    try:
        rep = _make_report([], [])
        S['report'] = rep
        _write(rep)
        _send(rep)
        _msg('report built: winner=%s, %d players, %d samples'
             % (rep.get('winnerTeam'), len(rep.get('players') or []), len(rep.get('series', {}).get('t') or [])))
        log('forced report built')
    except Exception:
        log('forced report failed', traceback.format_exc())


def _cmd_snapshot(args):
    try:
        if not S['active']:
            return
        player = None
        try:
            player = UTIL_GetCommandClient()
        except Exception:
            try:
                from utils import UTIL_GetCommandClient as _gc
                player = _gc()
            except Exception:
                player = None
        if player is None:
            log('snapshot: no command client')
            return
        rep = _make_report([], [])
        rep['result'] = 'snapshot'
        _send(rep, only_player=player, show=True)
        log('snapshot sent to command client')
    except Exception:
        log('snapshot command failed', traceback.format_exc())


def start():
    try:
        from core.signals import (startgame, endgame, resourcecollected, resourcespent,
                                  unitspawned, unitkilled, buildingstarted, buildingfinished,
                                  productionstarted, abilitycompleted, post_orderunits,
                                  playerdefeated, prelevelshutdown, selectionchanged)
    except Exception:
        log('signals import failed', traceback.format_exc())
        return
    def conn(sig, fn):
        try:
            sig.connect(fn, weak=False)
        except TypeError:
            sig.connect(fn)
        except Exception:
            log('connect failed', getattr(sig, 'name', '?'), traceback.format_exc().splitlines()[-1])
    conn(startgame, on_start_game)
    conn(endgame, on_end_game)
    conn(playerdefeated, on_player_defeated)
    conn(prelevelshutdown, on_prelevel_shutdown)
    conn(resourcecollected, on_resource_collected)
    conn(resourcespent, on_resource_spent)
    conn(unitspawned, on_unit_spawned)
    conn(unitkilled, on_unit_killed)
    conn(buildingstarted, on_building_started)
    conn(buildingfinished, on_building_finished)
    conn(productionstarted, on_production_started)
    conn(abilitycompleted, on_ability_completed)
    try:
        conn(post_orderunits, on_order)
    except Exception:
        pass
    try:
        conn(selectionchanged, on_selection_changed)
    except Exception:
        pass
    try:
        from srcbuiltins import RegisterTickMethod
        RegisterTickMethod(tick, 1.0)
    except Exception:
        log('tick registration failed', traceback.format_exc().splitlines()[-1])
    try:
        from gameinterface import concommand
        concommand('lw_report_now', 'build and send the match report now (test)', 0, useweakref=False)(_cmd_now)
        concommand('postmatch_snapshot', 'send a current match snapshot to the caller', 0, useweakref=False)(_cmd_snapshot)
        concommand('postmatch_release', 'let the ended match return to the lobby', 0, useweakref=False)(_cmd_release)
        concommand('lw_report_status', 'log the match report collector state', 0, useweakref=False)(_cmd_status)
    except Exception:
        log('concommand failed', traceback.format_exc().splitlines()[-1])
    _install_forfeit_hook()
    log('server collector started')
