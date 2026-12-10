# Synthetic match report used by lw_report_test and by the offline renderer test.
# Pure python 3.4; mirrors the dict produced by postmatch/stats.py.

from . import model


def _roles():
    return [{'key': k, 'name': n, 'color': c} for (k, n, c) in model.ROLES]


def _cost(t):
    # (requisition, scrap, power) per unit, for the sample
    table = {
        'unit_rebel_partisan': (50, 0, 0),
        'unit_rebel': (70, 0, 10),
        'unit_rebel_veteran': (120, 0, 30),
        'unit_rebel_rpg': (100, 0, 40),
        'unit_rebel_medic': (90, 0, 20),
        'unit_rebel_engineer': (80, 0, 15),
        'unit_rebel_scout': (60, 0, 0),
        'unit_rebel_tau': (140, 0, 60),
        'unit_rebel_sg': (110, 0, 25),
        'unit_rebel_ar2': (150, 0, 70),
        'unit_rebel_winchester': (130, 0, 35),
        'unit_rebel_heavy': (180, 20, 80),
        'unit_vortigaunt': (160, 0, 90),
        'unit_metropolice': (55, 0, 0),
        'unit_combine': (75, 0, 10),
        'unit_combine_smg1': (90, 0, 20),
        'unit_combine_sg': (115, 0, 25),
        'unit_combine_elite': (160, 0, 80),
        'unit_combine_sniper': (170, 0, 90),
        'unit_combine_heavy': (190, 25, 85),
        'unit_manhack': (60, 10, 25),
        'unit_rollermine': (70, 20, 30),
        'unit_scanner': (50, 0, 20),
        'unit_hunter': (240, 40, 140),
        'unit_strider': (520, 100, 300),
        'unit_gunship': (380, 60, 220),
        'unit_crab_synth': (300, 60, 160),
        'unit_mortar_synth': (340, 70, 180),
        'unit_jeep': (200, 40, 80),
        'unit_turret': (100, 0, 25),
        'unit_bunker': (150, 0, 40),
        'unit_barricade': (60, 0, 0),
    }
    return table.get(t, (60, 0, 0))


def _player(owner, name, team, faction, color, cpu, units, kills, deaths, apm, role_value, role_count):
    earned = {
        'requisition': 7200 + owner * 300,
        'scrap': 900 + owner * 60,
        'power': 420 + owner * 30,
    }
    spent = {
        'requisition': earned['requisition'] - 300,
        'scrap': earned['scrap'] - 40,
        'power': earned['power'] - 20,
    }
    top = []
    for t, made, lost in units:
        top.append([t, model.classify(t), made, lost])
    dur_min = 1432.0 / 60.0
    eapm = int(round(apm * 0.64))
    raw_total = int(round(apm * dur_min))
    eff_total = int(round(eapm * dur_min))
    act = {
        'move': [int(raw_total * 0.52), int(eff_total * 0.50)],
        'attack': [int(raw_total * 0.34), int(eff_total * 0.38)],
        'ability': [int(raw_total * 0.06), int(eff_total * 0.06)],
        'build': [int(raw_total * 0.04), int(eff_total * 0.03)],
        'train': [int(raw_total * 0.04), int(eff_total * 0.03)],
    }
    spent_cat = {
        'economy': {'requisition': int(spent['requisition'] * 0.25)},
        'army': {'requisition': int(spent['requisition'] * 0.55)},
        'defense': {'requisition': int(spent['requisition'] * 0.10)},
        'technology': {'requisition': int(spent['requisition'] * 0.10)},
    }
    score_econ = sum(earned.values()) * 100
    score_mil = sum(spent_cat['army'].values()) * 100
    score_tech = sum(spent_cat['technology'].values()) * 100
    return {
        'owner': owner, 'name': name, 'team': team, 'faction': faction,
        'color': color, 'cpu': cpu,
        'steamid': ('' if cpu else '7656119800000%04d' % owner),
        'kills': kills, 'deaths': deaths,
        'made': sum(u[1] for u in units), 'lost': sum(u[2] for u in units),
        'buildingsMade': 5 + owner, 'buildingsLost': 1,
        'buildingsKilled': 2 + owner,
        'earned': earned, 'spent': spent, 'spentCat': spent_cat,
        'score': {'economy': score_econ, 'military': score_mil,
                  'technology': score_tech, 'total': score_econ + score_mil + score_tech},
        'apm': apm, 'eapm': eapm,
        'actionsRaw': raw_total, 'actionsEff': eff_total,
        'act': act,
        'armyValue': sum(role_value), 'pop': 38 + owner * 2,
        'roleValue': role_value, 'roleCount': role_count,
        'topUnits': top,
    }


def _local_steamid():
    try:
        from steam import steamapicontext
        sid = str(steamapicontext.SteamUser().GetSteamID())
        return sid if sid.isdigit() else ''
    except Exception:
        return ''


def sample_report():
    c0 = '#cf880d'
    c1 = '#4f9fd6'
    roles = model.ROLE_KEYS
    rv0 = [2600, 700, 300, 1900, 0, 900, 1500]
    rv1 = [1900, 1200, 800, 2400, 900, 400, 700]
    rc0 = [26, 4, 2, 3, 0, 5, 6]
    rc1 = [20, 9, 3, 4, 2, 3, 4]

    p0 = _player(4, 'JJ', 2, 'rebels', c0, False,
                 [('unit_rebel_partisan', 38, 21), ('unit_rebel', 26, 14),
                  ('unit_rebel_veteran', 12, 7), ('unit_rebel_rpg', 8, 3),
                  ('unit_rebel_medic', 6, 2), ('unit_rebel_engineer', 4, 1),
                  ('unit_vortigaunt', 3, 1), ('unit_rebel_tau', 2, 1),
                  ('unit_rebel_heavy', 1, 0), ('unit_rebel_scout', 10, 6),
                  ('unit_turret', 4, 1), ('unit_bunker', 2, 0)],
                 78, 54, 64, rv0, rc0)
    p1 = _player(5, 'Vex', 2, 'rebels', '#5cc28b', True,
                 [('unit_rebel', 22, 12), ('unit_rebel_sg', 14, 9),
                  ('unit_rebel_winchester', 9, 5), ('unit_rebel_ar2', 6, 3),
                  ('unit_rebel_medic', 5, 2), ('unit_rebel_partisan', 18, 11),
                  ('unit_turret', 5, 2), ('unit_barricade', 3, 1)],
                 52, 41, 41, [1500, 0, 0, 700, 0, 800, 1200],
                 [18, 0, 0, 1, 0, 4, 5])

    p2 = _player(6, 'Keller', 3, 'combine', c1, False,
                 [('unit_metropolice', 34, 22), ('unit_combine', 24, 15),
                  ('unit_combine_smg1', 18, 12), ('unit_combine_elite', 8, 4),
                  ('unit_manhack', 12, 7), ('unit_hunter', 3, 2),
                  ('unit_strider', 1, 1), ('unit_combine_sniper', 2, 1),
                  ('unit_turret', 3, 2), ('unit_bunker', 2, 1)],
                 61, 67, 58, rv1, rc1)
    p3 = _player(7, 'CPU 2', 3, 'combine', '#b07fe0', True,
                 [('unit_combine', 18, 11), ('unit_metropolice', 26, 17),
                  ('unit_combine_sg', 10, 6), ('unit_gunship', 2, 1),
                  ('unit_crab_synth', 1, 1), ('unit_scanner', 4, 3),
                  ('unit_rollermine', 6, 4), ('unit_jeep', 2, 1),
                  ('unit_turret', 4, 2)],
                 44, 58, 39, [1200, 900, 500, 1400, 700, 300, 500],
                 [14, 7, 2, 2, 1, 2, 3])

    players = [p0, p1, p2, p3]
    local_sid = _local_steamid()
    if local_sid:
        p0['steamid'] = local_sid

    def team(tid, name, color, win, members):
        raw = sum(m.get('actionsRaw', 0) for m in members)
        eff = sum(m.get('actionsEff', 0) for m in members)
        act = {}
        spent_cat = {}
        score = {'economy': 0, 'military': 0, 'technology': 0, 'total': 0}
        for m in members:
            for k, v in (m.get('act') or {}).items():
                r = act.setdefault(k, [0, 0])
                r[0] += v[0]
                r[1] += v[1]
            for k in score:
                score[k] += (m.get('score') or {}).get(k, 0)
            for cat, byres in (m.get('spentCat') or {}).items():
                dst = spent_cat.setdefault(cat, {})
                for k, v in byres.items():
                    dst[k] = dst.get(k, 0) + v
        dur_min = 1432.0 / 60.0
        return {
            'id': tid, 'name': name, 'color': color, 'win': win,
            'players': [m['owner'] for m in members],
            'kills': sum(m['kills'] for m in members),
            'deaths': sum(m['deaths'] for m in members),
            'made': sum(m['made'] for m in members),
            'lost': sum(m['lost'] for m in members),
            'buildingsMade': sum(m['buildingsMade'] for m in members),
            'buildingsLost': sum(m['buildingsLost'] for m in members),
            'buildingsKilled': sum(m['buildingsKilled'] for m in members),
            'earned': dict((k, sum(m['earned'].get(k, 0) for m in members)) for k in ('requisition', 'scrap', 'power')),
            'spent': dict((k, sum(m['spent'].get(k, 0) for m in members)) for k in ('requisition', 'scrap', 'power')),
            'spentCat': spent_cat, 'score': score,
            'armyValue': sum(m['armyValue'] for m in members),
            'pop': sum(m['pop'] for m in members),
            'apm': int(round(raw / dur_min)),
            'eapm': int(round(eff / dur_min)),
            'actionsRaw': raw, 'actionsEff': eff, 'act': act,
            'valueKilled': 62000 if win else 43000,
        }

    teams = [team(2, 'JJ & Vex', c0, True, [p0, p1]),
             team(3, 'Keller & CPU 2', c1, False, [p2, p3])]

    # ---- series: 120 points over 23:52
    duration = 1432.0
    n = 120
    ts, army, pop, earned, apm = [], [], [], [], []
    e0 = [0.0, 0.0, 0.0]
    e1 = [0.0, 0.0, 0.0]
    a_raw0 = a_eff0 = a_raw1 = a_eff1 = 0.0
    for i in range(n):
        t = duration * i / float(n - 1)
        f = float(i) / float(n - 1)
        # two armies grow, with a mid-game swing toward team 1 before team 0 recovers
        a0 = 2200 + 5200 * f + 900 * (0.5 + 0.5 * __import__('math').sin(f * 9.0))
        a1 = 2400 + 4600 * f + 1100 * (0.5 + 0.5 * __import__('math').sin(f * 9.0 + 1.2))
        if 0.45 < f < 0.62:
            a0 *= 0.78
            a1 *= 1.08
        # distribute across roles
        w0 = [0.36, 0.09, 0.05, 0.22, 0.0, 0.11, 0.17]
        w1 = [0.27, 0.16, 0.10, 0.26, 0.09, 0.06, 0.06]
        r0 = [a0 * w for w in w0]
        r1 = [a1 * w for w in w1]
        ts.append(int(t))
        army.append([[int(v) for v in r0], [int(v) for v in r1]])
        pop.append([int(34 + 40 * f + 4 * (0.5 + 0.5 * __import__('math').sin(f * 7.0))),
                    int(32 + 36 * f + 4 * (0.5 + 0.5 * __import__('math').sin(f * 7.0 + 2.0)))])
        e0[0] += 4.7 * duration / float(n)
        e0[1] += 0.55 * duration / float(n)
        e0[2] += 0.42 * duration / float(n)
        e1[0] += 4.4 * duration / float(n)
        e1[1] += 0.62 * duration / float(n)
        e1[2] += 0.46 * duration / float(n)
        earned.append([[int(e0[0]), int(e0[1]), int(e0[2])],
                       [int(e1[0]), int(e1[1]), int(e1[2])]])
        a_raw0 += 104.0 * duration / float(n) / 60.0
        a_eff0 += 67.0 * duration / float(n) / 60.0
        a_raw1 += 96.0 * duration / float(n) / 60.0
        a_eff1 += 62.0 * duration / float(n) / 60.0
        apm.append([[int(a_raw0), int(a_eff0)], [int(a_raw1), int(a_eff1)]])

    marks = [
        [96, 'cp', 'CP A', 2], [168, 'cp', 'CP C', 3], [254, 'build', 'Armory', 2],
        [310, 'cp', 'CP B', 2], [402, 'tech', 'Research Center', 3],
        [515, 'cp', 'CP C', 2], [640, 'build', 'Mech Factory', 3],
        [742, 'cp', 'CP A', 3], [901, 'build', 'Special Ops', 2],
        [1060, 'cp', 'CP B', 2], [1215, 'tech', 'Energy Cell', 3],
        [1330, 'cp', 'CP C', 2],
    ]

    meta = {}
    for p in players:
        for t, role, made, lost in p['topUnits']:
            meta[t] = [model.pretty_name(t), role]
    for t in ('unit_turret', 'unit_bunker', 'unit_barricade'):
        meta[t] = [model.pretty_name(t), 'defence']

    return {
        'v': 1,
        'map': 'hlw_woodland',
        'mode': 'annihilation',
        'type': '2v2',
        'duration': duration,
        'start': '2026-12-09 21:14',
        'winnerTeam': 2,
        'result': 'win',
        'teams': teams,
        'players': players,
        'roles': _roles(),
        'meta': meta,
        'series': {'t': ts, 'teams': [2, 3], 'army': army, 'pop': pop, 'earned': earned, 'apm': apm},
        'marks': marks,
        'totals': {
            'players': len(players),
            'unitsMade': sum(p['made'] for p in players),
            'unitsLost': sum(p['lost'] for p in players),
            'earned': sum(sum(t['earned'].values()) for t in teams),
        },
    }
