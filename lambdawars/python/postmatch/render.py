# Match report renderer: HTML + inline SVG.
# Pure python 3.4, no game imports. Written for Chromium 63 (the game's CEF):
# no flex gap, no min()/clamp(), no inset, no aspect-ratio, no container queries.

import math

from . import model

PALETTE = ['#cf880d', '#4f9fd6', '#5cc28b', '#b07fe0', '#deb062', '#79c4e0', '#9ac46f', '#e0645c']


def esc(s):
    try:
        s = str(s)
    except Exception:
        s = ''
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;').replace("'", '&#39;'))


def _f(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def _i(v, d=0):
    try:
        return int(round(float(v)))
    except Exception:
        return d


def _team_list(r):
    return r.get('teams') or []


def _team_color(r, i):
    ts = _team_list(r)
    c = ''
    if 0 <= i < len(ts):
        c = ts[i].get('color') or ''
    if not c or not c.startswith('#'):
        c = PALETTE[i % len(PALETTE)]
    return model.readable(c, 0.36)


def _team_name(r, i):
    ts = _team_list(r)
    if 0 <= i < len(ts):
        return ts[i].get('name') or ('Team %d' % (i + 1))
    return 'Team %d' % (i + 1)


def _player_map(r):
    out = {}
    for p in (r.get('players') or []):
        try:
            out[int(p.get('owner'))] = p
        except Exception:
            pass
    return out


def _team_players(r, t):
    ids = t.get('players') or []
    pm = _player_map(r)
    return [pm[o] for o in ids if o in pm]


def _winner_index(r):
    ts = _team_list(r)
    for i, t in enumerate(ts):
        if t.get('win'):
            return i
    return -1


def _fmt_pct(a, b):
    b = _f(b)
    if b <= 0:
        return 0
    return int(round(100.0 * _f(a) / b))


def _sum_earned(t):
    e = t.get('earned') or {}
    return sum(_f(e.get(k)) for k in ('requisition', 'scrap', 'power'))


def _sum_spent(t):
    e = t.get('spent') or {}
    return sum(_f(e.get(k)) for k in ('requisition', 'scrap', 'power'))


# ------------------------------------------------------------------ emblems

def emblem(faction, color):
    f = str(faction or '').lower()
    c = esc(color)
    if f == 'combine':
        body = ('<polygon points="20,2 37,12 37,32 20,42 3,32 3,12" fill="none" stroke="%s" stroke-width="2.2"/>'
                '<circle cx="20" cy="22" r="5.2" fill="%s"/>'
                '<path d="M20 7 V16 M20 28 V37 M8 15 L15 19 M32 15 L25 19 M8 29 L15 25 M32 29 L25 25" '
                'fill="none" stroke="%s" stroke-width="2.2" stroke-linecap="square"/>') % (c, c, c)
    elif f == 'rebels':
        body = ('<path d="M5 39 L20 5 L35 39" fill="none" stroke="%s" stroke-width="3.4" stroke-linejoin="miter"/>'
                '<path d="M12 30 H28" fill="none" stroke="%s" stroke-width="2.2"/>') % (c, c)
    elif f.startswith('xen'):
        body = ('<circle cx="20" cy="22" r="16" fill="none" stroke="%s" stroke-width="2.2"/>'
                '<path d="M20 8 C12 16 12 28 20 36 C28 28 28 16 20 8 Z" fill="none" stroke="%s" stroke-width="2"/>'
                '<path d="M6 26 C12 20 14 20 20 22 M34 26 C28 20 26 20 20 22" fill="none" stroke="%s" stroke-width="2"/>') % (c, c, c)
    else:
        body = ('<rect x="7" y="9" width="26" height="26" transform="rotate(45 20 22)" '
                'fill="none" stroke="%s" stroke-width="2.4"/>') % c
    return ('<svg class="pm-emblem" viewBox="0 0 40 44" xmlns="http://www.w3.org/2000/svg">%s</svg>' % body)


# ------------------------------------------------------------------ common

def _tabs(tab):
    def b(key, label, on):
        return ('<button type="button" class="pm-tab%s" onclick="postgame_obj.pmTab(\'%s\')">%s</button>'
                % (' on' if on else '', key, label))
    return ('<div class="pm-tabs">%s%s</div>' %
            (b('report', 'Report', tab != 'graphs'), b('graphs', 'Graphs', tab == 'graphs')))


def _type_label(r):
    ts = _team_list(r)
    if len(ts) > 2:
        return 'FFA'
    if len(ts) == 2:
        a = len(ts[0].get('players') or [])
        b = len(ts[1].get('players') or [])
        if a and a == b:
            return '%dv%d' % (a, a)
    return str(r.get('type') or '').upper()


def _verdict(r, st):
    if r.get('result') == 'snapshot':
        return 'Match report', 'draw'
    if r.get('result') == 'defeated':
        return 'Defeated', 'lose'
    hint = (st or {}).get('result') if st else ''
    if hint == 'win':
        return 'Victory', 'win'
    if hint == 'lose':
        return 'Defeat', 'lose'
    if hint == 'defeated':
        return 'Defeated', 'lose'
    wt = r.get('winnerTeam')
    if wt is None or r.get('result') == 'draw':
        return 'Draw', 'draw'
    lo = st.get('local_owner') if st else None
    if lo:
        team = None
        for p in (r.get('players') or []):
            if _i(p.get('owner'), -1) == _i(lo, -2):
                team = _i(p.get('team'), -1)
                break
        if team == _i(wt, -2):
            return 'Victory', 'win'
        if team >= 0:
            return 'Defeat', 'lose'
    return 'Match over', 'draw'


def _head(r, st, tab):
    verdict, cls = _verdict(r, st)
    ts = _team_list(r)
    earned = sum(_sum_earned(t) for t in ts)
    kick = '%s &middot; %s &middot; %s' % (
        esc(model.mode_name(r.get('mode'))),
        esc(_type_label(r)),
        esc(str(r.get('map') or '').replace('hlw_', '').replace('_', ' ').upper()),
    )
    sub = '%s &middot; %d players &middot; %s resources earned' % (
        model.fmt_time(r.get('duration')), len(r.get('players') or []), model.fmt_num(earned))
    if r.get('result') == 'defeated':
        sub += ' &middot; you are out of this match'
    elif r.get('result') == 'snapshot':
        sub += ' &middot; current match snapshot'
    return ('<header class="pm-head"><div class="pm-head-l">'
            '<div class="pm-kick">MATCH REPORT &middot; %s</div>'
            '<h1 class="pm-verdict %s">%s</h1>'
            '<div class="pm-sub">%s</div></div>%s</header>'
            % (kick, cls, verdict, sub, _tabs(tab)))


def _foot():
    return ('<footer class="pm-foot">'
            '<button type="button" class="pm-btn" onclick="postgame_obj.pmHide()">Close</button>'
            '<button type="button" class="pm-btn primary" onclick="postgame_obj.pmClose()">Back to lobby</button>'
            '</footer>')


def _role_strip(values, counts=None):
    total = sum(_f(v) for v in (values or []))
    if total <= 0:
        return '<div class="pm-strip pm-strip-empty"></div>'
    segs = []
    for i, v in enumerate(values):
        if i >= len(model.ROLES):
            break
        v = _f(v)
        if v <= 0:
            continue
        key, name, color = model.ROLES[i]
        cnt = ''
        if counts and i < len(counts):
            cnt = ' (%d)' % _i(counts[i])
        segs.append('<i style="width:%.2f%%;background:%s" title="%s%s"></i>'
                    % (100.0 * v / total, color, name, cnt))
    return '<div class="pm-strip">%s</div>' % ''.join(segs)


def _role_legend():
    spans = ''.join('<span><i style="background:%s"></i>%s</span>' % (color, esc(name))
                    for key, name, color in model.ROLES)
    return '<div class="pm-rolekey"><b>Army composition</b>%s</div>' % spans


def _stat(v, label, cls=''):
    return '<div class="pm-stat %s"><b>%s</b><small>%s</small></div>' % (cls, v, esc(label))


def _kd_ratio(kills, deaths):
    k = _i(kills)
    d = _i(deaths)
    if d > 0:
        return '%.2f' % (float(k) / d)
    if k > 0:
        return '&infin;'
    return '0.00'


def _player_color(p):
    c = p.get('color')
    if not c:
        c = PALETTE[_i(p.get('owner')) % len(PALETTE)]
    return model.readable(c, 0.36)


def _crest(p, color, cls=''):
    sid = str(p.get('steamid') or '')
    extra = (' ' + cls) if cls else ''
    if sid.isdigit() and sid != '0' and not p.get('cpu'):
        return ('<div class="pm-crest%s" style="color:%s">'
                '<img class="pm-avatar" src="avatar://medium/%s" alt="" '
                'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'block\';">'
                '<span class="pm-avatar-fb">%s</span></div>'
                % (extra, color, sid, emblem(p.get('faction'), color)))
    return '<div class="pm-crest%s" style="color:%s">%s</div>' % (
        extra, color, emblem(p.get('faction'), color))


# ------------------------------------------------------------------ report view

def _player_row(r, p):
    name = p.get('name') or 'Player'
    fac = model.faction_name(p.get('faction'))
    cpu = '<em class="pm-cpu">CPU</em>' if p.get('cpu') else ''
    kills = _i(p.get('kills'))
    deaths = _i(p.get('deaths'))
    kd = _kd_ratio(kills, deaths)
    pc = _player_color(p)
    if p.get('apm') is None:
        apm_txt = '&mdash;'
    else:
        apm_txt = '%d / %d' % (_i(p.get('apm')), _i(p.get('eapm')))
    return (
        '<article class="pm-player" style="border-left-color:%s">'
        '%s'
        '<div class="pm-pmain">'
        '<div class="pm-pid"><div class="pm-name">%s%s</div>'
        '<div class="pm-fac">%s</div></div>'
        '<div class="pm-stats">%s%s%s%s</div>'
        '%s'
        '</div></article>'
        % (pc, _crest(p, pc),
           esc(name), cpu, esc(fac),
           _stat(kd, 'K/D (%d / %d)' % (kills, deaths)),
           _stat(model.fmt_num(p.get('armyValue')), 'army value'),
           _stat(apm_txt, 'apm / eapm'),
           _stat('%d' % _i(p.get('pop')), 'population'),
           _role_strip(p.get('roleValue'), p.get('roleCount'))))


def _team_panel(r, t, label, cls):
    players = _team_players(r, t)
    rows = ''.join(_player_row(r, p) for p in players) or '<div class="pm-none">No players</div>'
    kills = _i(t.get('kills'))
    deaths = _i(t.get('deaths'))
    kd = _kd_ratio(kills, deaths)
    foot = ('<div class="pm-team-foot">'
            '<span><b>%s</b> team K/D (%d / %d)</span>'
            '<span><b>%s</b> units made / lost</span>'
            '<span><b>%s</b> resources earned</span>'
            '</div>' % (kd, kills, deaths,
                        '%d / %d' % (_i(t.get('made')), _i(t.get('lost'))),
                        model.fmt_num(_sum_earned(t))))
    return ('<section class="pm-side %s"><div class="pm-slbl">%s</div>%s%s</section>'
            % (cls, esc(label), rows, foot))


def _ffa_view(r, st):
    ps = sorted((r.get('players') or []), key=lambda p: (_f(p.get('kills')) * 100 + _f(p.get('armyValue'))), reverse=True)
    rows = []
    for i, p in enumerate(ps):
        accent = _player_color(p)
        rows.append('<div class="pm-rankrow">'
                    '<div class="pm-rank" style="color:%s">%d</div>'
                    '%s'
                    '<div class="pm-pmain"><div class="pm-pid"><div class="pm-name">%s</div>'
                    '<div class="pm-fac">%s</div></div>'
                    '<div class="pm-stats">%s%s%s</div>%s</div></div>'
                    % (accent, i + 1, _crest(p, accent, 'sm'),
                       esc(p.get('name') or 'Player'), esc(model.faction_name(p.get('faction'))),
                       _stat('%d / %d' % (_i(p.get('kills')), _i(p.get('deaths'))), 'kills / deaths'),
                       _stat(model.fmt_num(p.get('armyValue')), 'army value'),
                       _stat('%d / %d' % (_i(p.get('apm')), _i(p.get('eapm'))), 'apm / eapm'),
                       _role_strip(p.get('roleValue'), p.get('roleCount'))))
    return ('<div class="pm-side pm-ffa-panel"><div class="pm-slbl">Players</div>%s</div>'
            % ''.join(rows))


def report_html(r, st):
    ts = _team_list(r)
    ffa = len(ts) > 2
    if ffa:
        body = _ffa_view(r, st)
    else:
        wi = _winner_index(r)
        if len(ts) == 2:
            if wi < 0:
                body = ('<div class="pm-cols">%s%s</div>' %
                        (_team_panel(r, ts[0], 'Team 1', 'draw'),
                         _team_panel(r, ts[1], 'Team 2', 'draw')))
            else:
                a, b = wi, 1 - wi
                body = ('<div class="pm-cols">%s%s</div>' %
                        (_team_panel(r, ts[a], 'Winners', 'win'),
                         _team_panel(r, ts[b], 'Losers', 'lose')))
        elif len(ts) == 1:
            body = '<div class="pm-cols one">%s</div>' % _team_panel(r, ts[0], 'Team', 'win')
        else:
            body = _ffa_view(r, st)
    return _head(r, st, 'report') + '<div class="pm-view">%s%s</div>' % (
        body, _role_legend()) + _foot()


# ------------------------------------------------------------------ charts

def _nice_step(mx, want):
    if mx <= 0:
        return 1.0
    raw = float(mx) / max(1, want)
    p = 10.0 ** int(math.floor(math.log10(max(1e-9, raw))))
    for m in (1, 2, 4, 5, 10):
        if m * p >= raw:
            return m * p
    return 10.0 * p


def _axis_top(mx, want=3):
    step = _nice_step(mx, want)
    return step, int(math.ceil(max(1e-9, mx) / step)) * step


def _series(r):
    s = r.get('series') or {}
    t = s.get('t') or []
    return (t, s.get('army') or [], s.get('pop') or [], s.get('earned') or [], s.get('teams') or [])


def _team_totals(row):
    return [sum(_f(x) for x in (v or [])) for v in (row or [])]


def _at(row, ti):
    if row and ti < len(row):
        return row[ti] or []
    return []


def _sum_row(row):
    if isinstance(row, (list, tuple)):
        return sum(_f(x) for x in row)
    return _f(row)


def _line(x1, y1, x2, y2, cls='pm-gl', w=None):
    st = ''
    if w is not None:
        st = ' stroke-width="%s"' % w
    return '<line class="%s" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"%s/>' % (cls, x1, y1, x2, y2, st)


def _text(x, y, s, anchor='middle', cls='pm-lbl', size=None):
    st = ''
    if size:
        st = ' style="font-size:%s"' % size
    return '<text class="%s" x="%.1f" y="%.1f" text-anchor="%s"%s>%s</text>' % (cls, x, y, anchor, st, esc(s))


def _svg(w, h, body, cls='pm-svg'):
    return ('<svg class="%s" viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg" '
            'preserveAspectRatio="xMidYMid meet">%s</svg>' % (cls, w, h, body))


def _time_axis(t, W, L, R, T, B):
    if not t:
        return ''
    dur = max(1.0, _f(t[-1]))
    out = []
    n = 5
    for k in range(n + 1):
        tt = dur * k / float(n)
        x = L + (tt / dur) * (W - L - R)
        out.append(_line(x, T, x, B))
        out.append(_text(x, B + 15, model.fmt_time(tt), 'middle'))
    return ''.join(out)


def _legend(used):
    if not used:
        return ''
    out = []
    for i in used:
        key, name, color = model.ROLES[i]
        out.append('<span class="pm-key"><i style="background:%s"></i>%s</span>' % (color, name))
    return '<div class="pm-legend">%s</div>' % ''.join(out)


def _army_key(r):
    ts = _team_list(r)
    if len(ts) < 2:
        return ''
    return ('<div class="pm-armykey">'
            '<span style="color:%s"><i style="background:%s"></i>TOP &middot; %s</span>'
            '<span style="color:%s"><i style="background:%s"></i>BOTTOM &middot; %s</span>'
            '</div>' % (_team_color(r, 0), _team_color(r, 0), esc(_team_name(r, 0)),
                        _team_color(r, 1), _team_color(r, 1), esc(_team_name(r, 1))))


def _used_roles(rows):
    used = set()
    for row in rows:
        for v in (row or []):
            for i, x in enumerate(v or []):
                if _f(x) > 0:
                    used.add(i)
    return sorted(used)


def _mirrored_chart(r):
    t, army, pop, inc, sids = _series(r)
    if not t or not army:
        return '<div class="pm-none">No army samples were recorded.</div>'
    W, H = 920, 360
    L, R, T, B = 52, 14, 16, 28
    md = (T + H - B) / 2.0
    dur = max(1.0, _f(t[-1]))
    peak = 1.0
    for row in army:
        for v in (row or [])[:2]:
            peak = max(peak, sum(_f(x) for x in (v or [])))
    step, top = _axis_top(peak, 3)

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (v / top) * (md - T)

    body = []
    # grid + labels
    v = step
    while v < top + 0.001:
        for sg in (-1, 1):
            y = md - sg * ys(v)
            body.append(_line(L, y, W - R, y))
            body.append(_text(L - 8, y + 4, ('+' if sg > 0 else '-') + model.fmt_num(v), 'end'))
        v += step
    body.append(_time_axis(t, W, L, R, T, H - B))

    colors = [_team_color(r, i) for i in range(min(2, len(_team_list(r))))]
    nteams = max([len(row) for row in army] or [0])
    for ti in (0, 1):
        if ti >= nteams:
            continue
        cum = [0.0] * len(t)
        order = list(range(len(model.ROLES)))
        for ri in order:
            hi = []
            lo = []
            for i in range(len(t)):
                a = _f(army[i][ti][ri]) if ri < len(_at(army[i], ti)) else 0.0
                lo.append(cum[i])
                hi.append(cum[i] + a)
                cum[i] = hi[-1]
            if sum(hi) <= 0 and sum(lo) <= 0:
                continue
            pts_hi = []
            for i in range(len(t)):
                y = md - ys(hi[i]) if ti == 0 else md + ys(hi[i])
                pts_hi.append('%.1f %.1f' % (xs(_f(t[i])), y))
            pts_lo = []
            for i in range(len(t) - 1, -1, -1):
                y = md - ys(lo[i]) if ti == 0 else md + ys(lo[i])
                pts_lo.append('%.1f %.1f' % (xs(_f(t[i])), y))
            d = 'M' + ' L'.join(pts_hi + pts_lo) + ' Z'
            color = model.ROLES[ri][2]
            body.append('<path d="%s" fill="%s" fill-opacity="0.92" stroke="%s" stroke-width="0.6"/>'
                        % (d, color, color))
    body.append(_line(L, md, W - R, md, 'pm-mid', 2))
    return _svg(W, H, ''.join(body))


def _multi_army_chart(r):
    t, army, pop, inc, sids = _series(r)
    if not t or not army:
        return '<div class="pm-none">No army samples were recorded.</div>'
    W, H = 920, 320
    L, R, T, B = 52, 14, 16, 28
    dur = max(1.0, _f(t[-1]))
    teams = max([len(row) for row in army] or [0])
    if teams <= 0:
        return '<div class="pm-none">No team data was recorded.</div>'
    peak = 1.0
    for row in army:
        for v in (row or []):
            peak = max(peak, sum(_f(x) for x in (v or [])))
    step, top = _axis_top(peak, 4)

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (H - B) - (v / top) * (H - B - T)

    body = []
    v = step
    while v < top + 0.001:
        body.append(_line(L, ys(v), W - R, ys(v)))
        body.append(_text(L - 8, ys(v) + 4, model.fmt_num(v), 'end'))
        v += step
    body.append(_time_axis(t, W, L, R, T, H - B))
    for ti in range(teams):
        color = _team_color(r, ti)
        pts = []
        for i in range(len(t)):
            tot = sum(_f(x) for x in _at(army[i], ti))
            pts.append('%.1f,%.1f' % (xs(_f(t[i])), ys(tot)))
        body.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.2"/>'
                    % (' '.join(pts), color))
        if pts:
            x, y = pts[-1].split(',')
            body.append(_text(_f(x) - 4, _f(y) - 6, model.fmt_num(sum(_f(x) for x in _at(army[-1], ti))),
                              'end', 'pm-teamname', '11px'))
    return _svg(W, H, ''.join(body))


def _army_totals(army):
    out = []
    for row in army:
        out.append([sum(_f(x) for x in (v or [])) for v in (row or [])])
    return out


def _momentum_chart(r):
    t, army, pop, inc, sids = _series(r)
    if len(_team_list(r)) != 2:
        return '<div class="pm-none">Momentum is shown for two-team matches.</div>'
    if not t or len(army) < 3 or max([len(row) for row in army] or [0]) < 2:
        return '<div class="pm-none">Not enough was recorded to draw momentum.</div>'
    W, H = 920, 220
    L, R, T, B = 52, 14, 16, 28
    md = (T + H - B) / 2.0
    dur = max(1.0, _f(t[-1]))
    totals = _army_totals(army)
    lead = [((row[0] if row else 0.0) - (row[1] if len(row) > 1 else 0.0)) for row in totals]
    inc_tot = []
    for row in inc:
        if len(row) >= 2:
            inc_tot.append(sum(_f(x) for x in (row[0] or [])) - sum(_f(x) for x in (row[1] or [])))
        else:
            inc_tot.append(0.0)
    m = 1.0
    for v in lead + inc_tot:
        m = max(m, abs(v))
    m *= 1.1

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (v / m) * (md - T)

    body = []
    step = _nice_step(m, 3)
    v = step
    while v < m:
        for sg in (-1, 1):
            y = md - sg * ys(v)
            body.append(_line(L, y, W - R, y))
            body.append(_text(L - 8, y + 4, ('+' if sg > 0 else '-') + model.fmt_num(v), 'end'))
        v += step
    body.append(_time_axis(t, W, L, R, T, H - B))

    def path(vals, close=True):
        d = 'M%.1f %.1f' % (xs(_f(t[0])), md)
        for i in range(len(t)):
            d += ' L%.1f %.1f' % (xs(_f(t[i])), md - ys(vals[i]))
        if close:
            d += ' L%.1f %.1f Z' % (xs(_f(t[-1])), md)
        return d

    ca = ('<clipPath id="pmca"><rect x="%d" y="%d" width="%d" height="%.1f"/></clipPath>'
          '<clipPath id="pmcb"><rect x="%d" y="%.1f" width="%d" height="%.1f"/></clipPath>'
          % (L, T, W - L - R, md - T, L, md, W - L - R, H - B - md))
    body.append('<defs>%s</defs>' % ca)
    pd = path(lead)
    body.append('<path d="%s" fill="%s" fill-opacity="0.85" clip-path="url(#pmca)"/>'
                % (pd, _team_color(r, 0)))
    body.append('<path d="%s" fill="%s" fill-opacity="0.85" clip-path="url(#pmcb)"/>'
                % (pd, _team_color(r, 1)))
    body.append(_line(L, md, W - R, md, 'pm-mid'))
    # income lead line
    d = ''
    for i in range(len(t)):
        d += ('%s%.1f %.1f' % ('M' if i == 0 else 'L', xs(_f(t[i])), md - ys(inc_tot[i])))
    body.append('<path d="%s" fill="none" stroke="#e9e3d8" stroke-width="1.8" stroke-opacity="0.85"/>' % d)
    # lead flips
    flips = []
    peak = max(1.0, max(abs(x) for x in lead))
    th = peak * 0.05
    cur = 0
    for i, vv in enumerate(lead):
        sg = 1 if vv > th else (-1 if vv < -th else 0)
        if sg and sg != cur:
            if cur:
                flips.append(i)
            cur = sg
    for i in flips:
        x = xs(_f(t[i]))
        body.append('<circle cx="%.1f" cy="%.1f" r="3.6" fill="#0c0b0a" stroke="#e9e3d8" stroke-width="1.6"/>' % (x, md))
    # biggest swing over 60s
    best, bi, bj = 0.0, -1, 0
    j = 0
    for i in range(1, len(t)):
        while j < i - 1 and _f(t[j + 1]) <= _f(t[i]) - 60:
            j += 1
        dlt = lead[i] - lead[j]
        if abs(dlt) > abs(best):
            best, bi, bj = dlt, i, j
    swing = abs(best) >= peak * 0.04
    if swing:
        x0, x1 = xs(_f(t[bj])), xs(_f(t[bi]))
        body.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="none" stroke="#e9e3d8" '
                    'stroke-dasharray="3 3" stroke-opacity="0.7"/>' % (x0, T, max(2.0, x1 - x0), H - T - B))
        right = x1 + 6 + 92 < W - R
        body.append(_text(x1 + 6 if right else x0 - 6, T + 11, 'BIGGEST SWING',
                          'start' if right else 'end', 'pm-teamname', '10px'))
    return _svg(W, H, ''.join(body))


def _mini_resource_chart(r, ci, label, color):
    t, army, pop, inc, sids = _series(r)
    if not inc or not t:
        return '<div class="pm-none">No data.</div>'
    W, H = 300, 128
    L, R, T, B = 34, 8, 8, 20
    dur = max(1.0, _f(t[-1]))
    teams = max([len(row) for row in inc] or [0])
    if teams <= 0:
        return '<div class="pm-none">No data.</div>'
    mx = 1.0
    for row in inc:
        for ti in range(teams):
            if ti < len(row) and ci < len(row[ti] or []):
                mx = max(mx, _f(row[ti][ci]))
    step, top = _axis_top(mx, 2)

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (H - B) - (v / top) * (H - B - T)

    body = []
    body.append(_line(L, ys(top), W - R, ys(top)))
    body.append(_line(L, ys(top / 2.0), W - R, ys(top / 2.0)))
    body.append(_line(L, H - B, W - R, H - B))
    body.append(_text(L - 5, ys(top) + 3, model.fmt_num(top), 'end', 'pm-lbl', '9px'))
    body.append(_text(L - 5, ys(top / 2.0) + 3, model.fmt_num(top / 2.0), 'end', 'pm-lbl', '9px'))
    for ti in range(min(teams, 6)):
        col = _team_color(r, ti)
        pts = []
        for i in range(len(t)):
            v = 0.0
            if ti < len(inc[i]) and ci < len(inc[i][ti] or []):
                v = _f(inc[i][ti][ci])
            pts.append('%.1f,%.1f' % (xs(_f(t[i])), ys(v)))
        body.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2"/>'
                    % (' '.join(pts), col))
    body.append(_text(L, H - 5, '0:00', 'start', 'pm-lbl', '9px'))
    body.append(_text(W - R, H - 5, model.fmt_time(dur), 'end', 'pm-lbl', '9px'))
    return ('<div class="pm-mini"><div class="pm-mini-h"><i style="background:%s"></i>%s</div>%s</div>'
            % (color, esc(label), _svg(W, H, ''.join(body))))


def _spend_categories(r):
    ts = _team_list(r)
    cats = ['economy', 'army', 'defense', 'technology', 'other']
    have = False
    for t in ts:
        if t.get('spentCat'):
            have = True
    if not have:
        return ''
    out = ['<div class="pm-cat">']
    for ci, cat in enumerate(cats):
        vals = []
        for t in ts:
            sc = t.get('spentCat') or {}
            byres = sc.get(cat) or {}
            if cat == 'defense' and not byres:
                byres = sc.get('defence') or {}
            v = (_f((byres or {}).get('requisition')) + _f((byres or {}).get('scrap')) +
                 _f((byres or {}).get('power')))
            vals.append(v)
        mx = max([1.0] + vals)
        out.append('<div class="pm-catrow"><div class="pm-catn">%s</div><div class="pm-catbars">' % cat.title())
        for ti, v in enumerate(vals):
            out.append('<div class="pm-catbar"><i style="width:%.1f%%;background:%s"></i></div>'
                       % (100.0 * v / mx if mx else 0, _team_color(r, ti)))
        out.append('</div></div>')
    out.append('</div>')
    return ''.join(out)


def _trades(r):
    ts = _team_list(r)
    if not ts:
        return ''
    made = max([1] + [_i(t.get('made')) for t in ts] + [_i(t.get('lost')) for t in ts])
    rows = []
    for i, t in enumerate(ts):
        col = _team_color(r, i)
        m, l = _i(t.get('made')), _i(t.get('lost'))
        k, d = _i(t.get('kills')), _i(t.get('deaths'))
        rows.append(
            '<div class="pm-trade"><div class="pm-twho" style="color:%s">%s</div>'
            '<div class="pm-tbars">'
            '<div class="pm-tbar"><i style="width:%.1f%%;background:%s"></i><u style="left:%.1f%%"></u></div>'
            '<div class="pm-tcnt"><span>%d made</span><span>%d lost</span><span>%d killed</span></div>'
            '</div><div class="pm-tkd"><b>%s</b><small>K/D</small></div></div>'
            % (col, esc(_team_name(r, i)[:22]), 100.0 * m / made, col,
               100.0 * (1.0 - (float(l) / max(1, m))), m, l, k,
               ('%.2f' % (float(k) / d)) if d else '&infin;'))
    ratio = ''
    if len(ts) >= 2:
        a, b = _i(ts[0].get('kills')), _i(ts[1].get('kills'))
        if b > 0:
            ratio = ('<div class="pm-ratio"><b style="color:%s">%.2f : 1</b>'
                     '<span>%s destroyed %s bodies for every one it lost.</span></div>'
                     % (_team_color(r, 0), float(a) / b, esc(_team_name(r, 0)), '%.2f' % (float(a) / b)))
    return ''.join(rows) + ratio


def _unit_report(r):
    ts = _team_list(r)
    if not ts:
        return ''
    cols = []
    for i, t in enumerate(ts[:2]):
        merged = {}
        for p in _team_players(r, t):
            for u in (p.get('topUnits') or []):
                try:
                    nm, role, made, lost = u[0], u[1], _i(u[2]), _i(u[3])
                except Exception:
                    continue
                e = merged.setdefault(nm, [role, 0, 0])
                e[1] += made
                e[2] += lost
        items = sorted(merged.items(), key=lambda kv: (kv[1][1], kv[1][2]), reverse=True)[:12]
        rows = []
        for nm, (role, made, lost) in items:
            pc = _fmt_pct(made - lost, made)
            color = model.ROLE_COLOR.get(role, '#8f897f')
            rows.append('<div class="pm-ur" style="--c:%s">'
                        '<div class="pm-urn">%s<small>%s</small></div>'
                        '<div class="pm-urp">%d%%</div>'
                        '<div class="pm-urb"><i style="width:%d%%"></i></div>'
                        '<div class="pm-urc">%d built &middot; %d lost</div></div>'
                        % (color, esc(model.pretty_name(nm)), esc(model.ROLE_NAME.get(role, '')),
                           pc, pc, made, lost))
        cols.append('<div class="pm-ucol"><h4 style="color:%s">%s</h4>%s</div>'
                    % (_team_color(r, i), esc(_team_name(r, i)), ''.join(rows) or '<div class="pm-none">No units recorded.</div>'))
    return '<div class="pm-ucols">%s</div>' % ''.join(cols)


def _facts(r):
    t, army, pop, inc, sids = _series(r)
    totals = _army_totals(army) if army else []
    peak = 0
    flips = 0
    for row in totals:
        for v in row:
            peak = max(peak, _f(v))
    if len(_team_list(r)) == 2 and len(totals) >= 3 and len(totals[0]) >= 2:
        lead = []
        for row in totals:
            if len(row) >= 2:
                lead.append(row[0] - row[1])
        th = max(1.0, max([abs(x) for x in lead] or [1.0])) * 0.05
        cur = 0
        for v in lead:
            sg = 1 if v > th else (-1 if v < -th else 0)
            if sg and sg != cur:
                if cur:
                    flips += 1
                cur = sg
    dur = r.get('duration')
    return ('<div class="pm-facts">'
            '<div><small>Duration</small><b>%s</b></div>'
            '<div><small>Peak army</small><b>%s</b></div>'
            '<div><small>Lead changes</small><b>%d</b></div>'
            '<div><small>Units made</small><b>%d</b></div>'
            '</div>' % (model.fmt_time(dur), model.fmt_num(peak), flips,
                        _i((r.get('totals') or {}).get('unitsMade'))))


def _marks(r):
    marks = r.get('marks') or []
    if not marks:
        return ''
    pm = _player_map(r)
    owner_team = {}
    for o, p in pm.items():
        owner_team[o] = _i(p.get('team'), o)
    ts = _team_list(r)
    rows = []
    for m in marks[:14]:
        try:
            t, kind, text, team = m[0], m[1], m[2], m[3]
        except Exception:
            continue
        tid = owner_team.get(_i(team), _i(team))
        col = '#8f897f'
        for i, tt in enumerate(ts):
            if _i(tt.get('id'), -99) == tid:
                col = _team_color(r, i)
                break
        rows.append('<div class="pm-mark"><span class="pm-mt">%s</span>'
                    '<i style="background:%s"></i><span class="pm-mx">%s</span></div>'
                    % (model.fmt_time(t), col, esc(text)))
    return ('<div class="pm-panel" id="pm-moments"><div class="pm-ph"><span class="pm-tag" style="--tc:#8f897f">Key moments</span>'
            '<span class="pm-sub2">Captures and completed structures.</span></div>'
            '<div class="pm-marks">%s</div></div>' % ''.join(rows))


def _apm_series(r):
    s = r.get('series') or {}
    return s.get('t') or [], s.get('apm') or []


def _apm_rate(cum, ts, i):
    if i >= len(cum) or i >= len(ts):
        return 0.0
    t = _f(ts[i])
    if t <= 0:
        return 0.0
    j = i
    while j > 0 and _f(ts[j - 1]) >= t - 60.0:
        j -= 1
    if j == 0:
        dt = max(1.0, t)
    else:
        dt = max(1.0, t - _f(ts[j]))
    v = cum[i] - cum[j]
    if v < 0:
        v = 0.0
    return v * 60.0 / dt


def _apm_mini(r, ti):
    t, apm = _apm_series(r)
    if not t or not apm:
        return '<div class="pm-mini"><div class="pm-mini-h">No action data.</div></div>'
    raw = []
    eff = []
    for row in apm:
        v = row[ti] if ti < len(row) else [0, 0]
        raw.append(_f(v[0] if len(v) > 0 else 0))
        eff.append(_f(v[1] if len(v) > 1 else 0))
    rr = [_apm_rate(raw, t, i) for i in range(len(t))]
    er = [_apm_rate(eff, t, i) for i in range(len(t))]
    # The first sample is t=0 with zero commands; starting the line at the
    # second sample avoids a misleading vertical spike at the origin.
    if len(rr) > 1:
        rr[0] = rr[1]
    if len(er) > 1:
        er[0] = er[1]
    mx = max([10.0] + rr + er)
    step, top = _axis_top(mx, 3)
    W, H = 440, 150
    L, R, T, B = 34, 8, 8, 18
    dur = max(1.0, _f(t[-1]))

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (H - B) - (v / top) * (H - B - T)

    body = []
    body.append(_line(L, ys(top), W - R, ys(top)))
    body.append(_line(L, ys(top / 2.0), W - R, ys(top / 2.0)))
    body.append(_line(L, H - B, W - R, H - B))
    body.append(_text(L - 5, ys(top) + 3, model.fmt_num(top), 'end', 'pm-lbl', '9px'))
    body.append(_text(L - 5, ys(top / 2.0) + 3, model.fmt_num(top / 2.0), 'end', 'pm-lbl', '9px'))
    body.append(_text(L, H - 5, '0:00', 'start', 'pm-lbl', '9px'))
    body.append(_text(W - R, H - 5, model.fmt_time(dur), 'end', 'pm-lbl', '9px'))

    def poly(vals, color, dashed):
        pts = []
        for i in range(len(t)):
            pts.append('%.1f,%.1f' % (xs(_f(t[i])), ys(vals[i])))
        dash = ' stroke-dasharray="3 3" stroke-opacity="0.4"' if dashed else ''
        return ('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s"%s/>'
                % (' '.join(pts), color, '1.6' if dashed else '2.2', dash))

    col = _team_color(r, ti)
    body.append(poly(rr, col, True))
    body.append(poly(er, col, False))
    return ('<div class="pm-mini pm-apm"><div class="pm-mini-h"><i style="background:%s"></i>%s</div>%s</div>'
            % (col, esc(_team_name(r, ti)[:22]), _svg(W, H, ''.join(body))))


def _apm_table(r):
    ps = r.get('players') or []
    if not ps:
        return ''
    ts = _team_list(r)
    tindex = {}
    for i, t in enumerate(ts):
        for o in (t.get('players') or []):
            tindex[_i(o)] = i
    ps = sorted(ps, key=lambda p: (tindex.get(_i(p.get('owner')), 9), -_i(p.get('apm'))))
    head = ('<div class="pm-apmhead"><span>Player</span><span>APM</span><span>eAPM</span>'
            '<span>Move</span><span>Attack</span><span>Ability</span><span>Build</span><span>Train</span></div>')
    rows = []
    for p in ps:
        ti = tindex.get(_i(p.get('owner')), 0)
        col = _team_color(r, ti)
        cpu = ' <em class="pm-cpu">CPU</em>' if p.get('cpu') else ''
        act = p.get('act') or {}

        def n(k):
            v = act.get(k) or [0, 0]
            return _i(v[0] if len(v) > 0 else 0)

        rows.append('<div class="pm-apmrow">'
                    '<span class="pm-apmn" style="color:%s">%s%s</span>'
                    '<span>%d</span><span>%d</span>'
                    '<span>%d</span><span>%d</span><span>%d</span><span>%d</span><span>%d</span>'
                    '</div>'
                    % (col, esc(p.get('name') or '?'), cpu,
                       _i(p.get('apm')), _i(p.get('eapm')),
                       n('move'), n('attack'), n('ability'), n('build'), n('train')))
    return '<div class="pm-apmtable">' + head + ''.join(rows) + '</div>'


def _actions_panel(r):
    t, apm = _apm_series(r)
    ts = _team_list(r)
    minis = ''
    if t and apm:
        for i in range(min(len(ts), 4)):
            minis += _apm_mini(r, i)
    table = _apm_table(r)
    if not (t and apm) and not table:
        return ''
    return ('<div class="pm-panel" id="pm-actions">'
            '<div class="pm-ph"><span class="pm-tag" style="--tc:#deb062">Actions</span>'
            '<span class="pm-sub2">Server-observed APM, raw and effective, in a 60 s rolling window.</span>'
            '<span class="pm-sd"><span style="--c:#8f897f"><i></i>Raw</span>'
            '<span style="--c:#e9e3d8"><i></i>Effective</span></span></div>'
            '<div class="pm-minis">%s</div>%s'
            '<div class="pm-note2">Raw APM counts every command the server sees: move and attack orders, '
            'completed casts (auto-cast excluded), construction starts and production starts. Effective APM '
            'drops redundant orders: the same selection ordering the same point or target within %.2f s, a new '
            'ground point within %.0f units of the previous one, or an order to where a selected unit already stands. '
            'Friendly-target clicks are counted when their ability completes. Camera, selection, control groups and '
            'client-only clicks are not visible to the server.</div>'
            '</div>' % (minis, table, model.APM_DEDUPE_SEC, model.APM_MOVE_EPS))


def _score_of(p):
    s = p.get('score')
    if isinstance(s, dict):
        return {
            'economy': _i(s.get('economy')),
            'military': _i(s.get('military')),
            'technology': _i(s.get('technology')),
            'total': _i(s.get('total')),
        }
    earned = p.get('earned') or {}
    econ = sum(_f(v) for v in earned.values())
    sc = p.get('spentCat') or {}

    def cat(c):
        d = sc.get(c) or {}
        return sum(_f(v) for v in d.values())

    mil = cat('army')
    tech = cat('technology')
    return {
        'economy': int(round(econ * 100.0)),
        'military': int(round(mil * 100.0)),
        'technology': int(round(tech * 100.0)),
        'total': int(round((econ + mil + tech) * 100.0)),
    }


def _legend_teams(r, n):
    out = []
    for i in range(n):
        out.append('<span style="--c:%s"><i></i>%s</span>'
                   % (_team_color(r, i), esc(_team_name(r, i)[:18])))
    return '<span class="pm-sd">%s</span>' % ''.join(out)


def _timeline_chart(r):
    t, army, pop, inc, sids = _series(r)
    n = min(4, len(_team_list(r)))
    if not t or not army or n <= 0:
        return '<div class="pm-none">No army samples were recorded.</div>'
    W, H = 920, 320
    L, R, T, B = 52, 14, 16, 26
    dur = max(1.0, _f(t[-1]))
    peak = 1.0
    for row in army:
        for ti in range(n):
            peak = max(peak, sum(_f(x) for x in _at(row, ti)))
    step, top = _axis_top(peak, 3)

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (H - B) - (v / top) * (H - B - T)

    body = []
    v = step
    while v < top + 0.001:
        body.append(_line(L, ys(v), W - R, ys(v)))
        body.append(_text(L - 8, ys(v) + 4, model.fmt_num(v), 'end'))
        v += step
    body.append(_time_axis(t, W, L, R, T, H - B))

    totals = []
    for ti in range(n):
        totals.append([sum(_f(x) for x in _at(army[i], ti)) for i in range(len(t))])

    if n == 2:
        a0 = totals[0]
        a1 = totals[1]
        pts = ['%.1f %.1f' % (xs(_f(t[i])), ys(a0[i])) for i in range(len(t))]
        for i in range(len(t) - 1, -1, -1):
            pts.append('%.1f %.1f' % (xs(_f(t[i])), ys(a1[i])))
        body.append('<path d="M%s Z" fill="rgba(255,255,255,0.05)"/>' % ' L'.join(pts))

    for ti in range(n):
        color = _team_color(r, ti)
        pts = []
        for i in range(len(t)):
            pts.append('%.1f,%.1f' % (xs(_f(t[i])), ys(totals[ti][i])))
        body.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.4"/>'
                    % (' '.join(pts), color))

    # Captures and tech completions as small markers on the timeline.
    pm = _player_map(r)
    owner_team = {}
    for o, p in pm.items():
        owner_team[o] = _i(p.get('team'))
    ids = [_i(tt.get('id')) for tt in _team_list(r)[:n]]
    for m in (r.get('marks') or [])[:18]:
        try:
            mt = _f(m[0])
            text = m[2]
            mentor = _i(m[3])
        except Exception:
            continue
        tid = owner_team.get(mentor, mentor)
        if tid not in ids:
            continue
        ti = ids.index(tid)
        color = _team_color(r, ti)
        x = xs(mt)
        body.append('<line class="pm-markline" x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="%s"/>'
                    % (x, T, x, H - B, color))
        body.append('<circle cx="%.1f" cy="%d" r="3" fill="%s"><title>%s</title></circle>'
                    % (x, T + 4, color, esc(model.fmt_time(mt) + ' ' + str(text))))
    return _svg(W, H, ''.join(body))


def _economy_chart(r):
    t, army, pop, inc, sids = _series(r)
    n = min(4, len(_team_list(r)))
    if not t or not inc or n <= 0:
        return '<div class="pm-none">No economy samples were recorded.</div>'
    W, H = 560, 150
    L, R, T, B = 40, 10, 8, 18
    dur = max(1.0, _f(t[-1]))
    totals = []
    mx = 1.0
    for ti in range(n):
        vals = []
        for i in range(len(t)):
            row = _at(inc[i], ti)
            vals.append(_sum_row(row))
        totals.append(vals)
        mx = max(mx, max(vals or [0]))
    step, top = _axis_top(mx, 2)

    def xs(tt):
        return L + (max(0.0, min(dur, tt)) / dur) * (W - L - R)

    def ys(v):
        return (H - B) - (v / top) * (H - B - T)

    body = []
    body.append(_line(L, ys(top), W - R, ys(top)))
    body.append(_line(L, ys(top / 2.0), W - R, ys(top / 2.0)))
    body.append(_line(L, H - B, W - R, H - B))
    body.append(_text(L - 5, ys(top) + 3, model.fmt_num(top), 'end', 'pm-lbl', '9px'))
    body.append(_text(L - 5, ys(top / 2.0) + 3, model.fmt_num(top / 2.0), 'end', 'pm-lbl', '9px'))
    body.append(_text(L, H - 5, '0:00', 'start', 'pm-lbl', '9px'))
    body.append(_text(W - R, H - 5, model.fmt_time(dur), 'end', 'pm-lbl', '9px'))
    for ti in range(n):
        color = _team_color(r, ti)
        pts = ['%.1f,%.1f' % (xs(_f(t[i])), ys(totals[ti][i])) for i in range(len(t))]
        body.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.2"/>'
                    % (' '.join(pts), color))
    return _svg(W, H, ''.join(body))


def _economy_table(r):
    ts = _team_list(r)[:4]
    if not ts:
        return ''
    head = ('<div class="pm-et2head"><span>Team</span><span>Earned R / S / P</span>'
            '<span>Spent</span><span>Army</span></div>')
    rows = []
    for i, t in enumerate(ts):
        e = t.get('earned') or {}
        spent = _sum_spent(t)
        rows.append('<div class="pm-et2row">'
                    '<span class="pm-et2name" style="color:%s">%s</span>'
                    '<span>%s / %s / %s</span><span>%s</span><span>%s</span></div>'
                    % (_team_color(r, i), esc(_team_name(r, i)[:20]),
                       model.fmt_num(e.get('requisition')), model.fmt_num(e.get('scrap')),
                       model.fmt_num(e.get('power')), model.fmt_num(spent),
                       model.fmt_num(t.get('armyValue'))))
    return head + ''.join(rows)


def _spend_mix(r):
    ts = _team_list(r)[:4]
    cats = [('economy', 'Economy', '#cf880d'), ('army', 'Army', '#4f9fd6'),
            ('defense', 'Defence', '#e0645c'), ('technology', 'Tech', '#b07fe0')]
    if not any(t.get('spentCat') for t in ts):
        return ''
    rows = []
    for i, t in enumerate(ts):
        sc = t.get('spentCat') or {}
        vals = []
        for key, name, color in cats:
            d = sc.get(key) or {}
            if key == 'defense' and not d:
                d = sc.get('defence') or {}
            vals.append(sum(_f(v) for v in d.values()))
        total = sum(vals)
        if total <= 0:
            continue
        segs = ''.join('<i style="width:%.1f%%;background:%s"></i>'
                       % (100.0 * v / total, color)
                       for v, (key, name, color) in zip(vals, cats) if v > 0)
        rows.append('<div class="pm-mixrow"><span class="pm-mixname" style="color:%s">%s</span>'
                    '<div class="pm-mixbar">%s</div></div>'
                    % (_team_color(r, i), esc(_team_name(r, i)[:20]), segs))
    if not rows:
        return ''
    legend = ('<div class="pm-mixlegend">' +
              ''.join('<span><i style="background:%s"></i>%s</span>' % (c, n)
                      for k, n, c in cats) + '</div>')
    return '<div class="pm-mix">%s%s</div>' % (''.join(rows), legend)


def _scoreboard(r):
    ps = r.get('players') or []
    if not ps:
        return ''
    ts = _team_list(r)
    tindex = {}
    for i, t in enumerate(ts):
        for o in (t.get('players') or []):
            tindex[_i(o)] = i

    def key(p):
        return (tindex.get(_i(p.get('owner')), 9), -_i(_score_of(p).get('total')))

    ps = sorted(ps, key=key)
    head = ('<div class="pm-schead"><span>Player</span><span>Score</span>'
            '<span class="pm-cold">Military</span><span class="pm-cold">Economy</span>'
            '<span class="pm-cold">Tech</span><span>Units</span><span>K/D</span></div>')
    rows = []
    for p in ps:
        col = _player_color(p)
        s = _score_of(p)
        cpu = '<em class="pm-cpu">CPU</em>' if p.get('cpu') else ''
        kills = _i(p.get('kills'))
        deaths = _i(p.get('deaths'))
        kd = _kd_ratio(kills, deaths)
        rows.append('<div class="pm-scrow">'
                    '<span class="pm-scname" style="--c:%s"><i></i>%s%s</span>'
                    '<span class="pm-scv">%s</span>'
                    '<span class="pm-cold">%s</span><span class="pm-cold">%s</span>'
                    '<span class="pm-cold">%s</span>'
                    '<span>%d / %d</span>'
                    '<span title="%d kills / %d deaths">%s</span></div>'
                    % (col, esc(p.get('name') or '?'), cpu,
                       model.fmt_num(s['total']), model.fmt_num(s['military']),
                       model.fmt_num(s['economy']), model.fmt_num(s['technology']),
                       _i(p.get('made')), _i(p.get('lost')),
                       kills, deaths, kd))
    return ('<div class="pm-panel pm-scorepanel"><div class="pm-ph">'
            '<span class="pm-tag" style="--tc:#deb062">Scoreboard</span>'
            '<span class="pm-sub2">Resources + army + technology. Units made / lost and K/D ratio.</span>'
            '</div>%s%s</div>' % (head, ''.join(rows)))


def graphs_html(r, st):
    ts = _team_list(r)
    n = min(4, len(ts))
    extra = '' if len(ts) <= 4 else ' &middot; top 4 teams'
    timeline = ('<div class="pm-panel pm-tl"><div class="pm-ph">'
                '<span class="pm-tag">Match timeline</span>'
                '<span class="pm-sub2">Living army value. Dots mark captures and completed tech.</span>'
                + _legend_teams(r, n) + '</div>'
                '<div class="pm-chart">%s</div></div>' % _timeline_chart(r))
    economy = ('<div class="pm-panel pm-ec"><div class="pm-ph">'
               '<span class="pm-tag" style="--tc:#cf880d">Economy</span>'
               '<span class="pm-sub2">Resources earned (req + scrap + power)%s.</span></div>'
               '<div class="pm-chart pm-chart-eco">%s</div>%s%s</div>'
               % (extra, _economy_chart(r), _economy_table(r), _spend_mix(r)))
    body = ('<div class="pm-graphs">' + _facts(r) +
            '<div class="pm-main2">' + timeline + economy + '</div>' +
            _scoreboard(r) + '</div>')
    return _head(r, st, 'graphs') + '<div class="pm-view">%s</div>' % body + _foot()

# ------------------------------------------------------------------ waiting

def waiting_html(st):
    note = ''
    if st:
        if st.get('error'):
            note = '<div class="pm-note bad">%s</div>' % esc(st.get('error'))
        elif st.get('age'):
            note = '<div class="pm-note">Waiting for the server report%s.</div>' % (
                '' if st.get('age') < 8 else ' (check lw_postmatch.log if this stays)')
        w = st.get('winners') or []
        l = st.get('losers') or []
        if w or l:
            note += ('<div class="pm-note">Winners: %s%s</div>' % (
                esc(', '.join(str(x) for x in w) or '-'),
                (' &middot; Losers: ' + esc(', '.join(str(x) for x in l))) if l else ''))
    return ('<div class="pm-wait"><div class="pm-spin"></div>'
            '<div class="pm-wait-t">Preparing match report</div>'
            '<div class="pm-wait-s">Collecting the final stats from the server.</div>%s</div>' % note)


def render(report, tab='report', st=None):
    if not report:
        return '<div class="pm-wrap">%s</div>' % waiting_html(st)
    try:
        if tab == 'graphs':
            body = graphs_html(report, st)
        else:
            body = report_html(report, st)
    except Exception:
        import traceback
        body = ('<div class="pm-wait"><div class="pm-wait-t">Report error</div>'
                '<pre class="pm-err">%s</pre></div>' % esc(traceback.format_exc()))
    cls = ' pm-wrap-graphs' if tab == 'graphs' else ''
    if cls and len(report.get('players') or []) > 4:
        cls += ' pm-many'
    if cls and len(report.get('teams') or []) > 2:
        cls += ' pm-teams4'
    return '<div class="pm-wrap%s">%s</div>' % (cls, body)
