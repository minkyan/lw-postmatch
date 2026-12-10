# Client side of the match report: receives the compressed report from the
# server, patches the existing CefPostGamePlayers panel and renders the
# report when the match ends. Python 3.4, no f-strings.

import base64
import json
import os
import time
import traceback
import zlib

from . import model
from . import render
from . import sample

CWD = os.getcwd()
LOG = os.path.join(CWD, 'lw_postmatch.log')
REPORT = os.path.join(CWD, 'lw_report.json')

# Let the game's victory/defeat particle and music play before covering the
# screen with the report. The stock ShowWinLoseDialog creates those effects
# right after it calls CefPostGamePlayers.ShowPanel.
SHOW_DELAY = 4.0

LW = {
    'patched': False, 'patch_err': '', 'panel': None, 'report': None,
    'tab': 'report', 'shown': False, 'shown_at': 0.0, 'dirty': False,
    'pending': False, 'file_try': 0.0, 'file_mtime': 0.0, 'got_at': 0.0,
    'local_owner': 0, 'match_start': 0.0, 'wait_note': False,
    'result': '', 'winners': [], 'losers': [], 'test_mode': False,
    'show_pending': False, 'snapshot_pending': False, 'allow_disconnect': False,
    'show_at': 0.0, 'fade': False,
}

B = {'total': 0, 'parts': {}}


def log(*a):
    try:
        if os.path.getsize(LOG) > 2 * 1024 * 1024:
            os.replace(LOG, LOG + '.1')
    except Exception:
        pass
    try:
        with open(LOG, 'a') as f:
            f.write('%.1f [client] %s\n' % (time.time(), ' '.join(str(x) for x in a)))
    except Exception:
        pass


def _gr():
    try:
        import gamerules
        return gamerules.gamerules
    except Exception:
        return None


def _arg0(a):
    if isinstance(a, (list, tuple)):
        return a[0] if a else ''
    return a


def _local_owner():
    try:
        from entities import C_HL2WarsPlayer
        p = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
        if p is not None:
            return int(p.GetOwnerNumber())
    except Exception:
        pass
    return 0


def _find_panel(gr):
    if gr is None:
        return None
    for getter in ('GetHudPanel',):
        try:
            p = getattr(gr, getter)('CefPostGamePlayers')
            if p is not None:
                return p
        except Exception:
            pass
    try:
        refs = getattr(gr, 'hudrefs', None) or {}
        p = refs.get('CefPostGamePlayers')
        if p is not None:
            return p
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- transport

def _on_part(*args, **kwargs):
    try:
        if len(args) == 1 and isinstance(args[0], (list, tuple)):
            args = tuple(args[0])
        if len(args) < 3:
            log('short part message', repr(args)[:120])
            return
        def _s(x):
            if isinstance(x, bytes):
                try:
                    return x.decode('ascii', 'replace')
                except Exception:
                    return str(x)
            return str(x)
        seq = int(_s(args[0]))
        total = int(_s(args[1]))
        data = _s(args[2])
        if total <= 0 or total > 400 or seq < 0 or seq >= total:
            return
        if B['total'] != total:
            B['total'] = total
            B['parts'] = {}
        B['parts'][seq] = data
        if len(B['parts']) >= total:
            s = ''.join(B['parts'][i] for i in range(total))
            raw = zlib.decompress(base64.b64decode(s.encode('ascii'))).decode('utf-8')
            rep = json.loads(raw)
            LW['report'] = rep
            LW['dirty'] = True
            LW['got_at'] = time.time()
            B['parts'] = {}
            log('report received: %d bytes, %d parts, %d teams'
                % (len(raw), total, len(rep.get('teams') or [])))
    except Exception:
        log('part handler failed', traceback.format_exc().splitlines()[-1])


def _on_show(*args, **kwargs):
    """Server asked us to open the report (used when a player leaves the match)."""
    try:
        if LW.get('show_at'):
            log('show request deferred for victory/defeat effect')
            return
        log('show request received')
        panel = LW['panel'] or _find_panel(_gr())
        if panel is not None:
            LW['show_pending'] = False
            LW['result'] = ''
            _show(panel)
        else:
            LW['show_pending'] = True
    except Exception:
        log('show handler failed', traceback.format_exc().splitlines()[-1])


def _load_file():
    try:
        mt = os.path.getmtime(REPORT)
        if mt < (LW['match_start'] or 0.0) - 5.0:
            return None
        if time.time() - mt > 180.0:
            return None
        with open(REPORT) as f:
            rep = json.load(f)
        LW['file_mtime'] = mt
        return rep
    except Exception:
        return None


# ---------------------------------------------------------------- panel patch

def _patch_panel():
    try:
        from core.ui.postgame import CefPostGamePlayers as P
    except Exception:
        LW['patch_err'] = traceback.format_exc().splitlines()[-1]
        return False
    if getattr(P, '_pm_patched', False):
        LW['patched'] = True
        return True
    try:
        orig_setup = P.SetupFunctions
        orig_show = P.ShowPanel

        def SetupFunctions(self):
            try:
                orig_setup(self)
            except Exception:
                pass
            for fn in ('pmTab', 'pmClose', 'pmHide'):
                try:
                    self.CreateFunction(fn, False)
                except Exception:
                    log('CreateFunction failed', fn, traceback.format_exc().splitlines()[-1])

        def ShowPanel(self, winners=None, losers=None, iswinner=None, **kw):
            # ShowWinLoseDialog on the client calls this with names and "won"/"lost"/"".
            if LW.get('test_mode'):
                LW['test_mode'] = False
                LW['report'] = None
            try:
                orig_show(self, winners, losers, iswinner)
            except Exception:
                try:
                    self.visible = True
                except Exception:
                    pass
            LW['panel'] = self
            LW['winners'] = winners or []
            LW['losers'] = losers or []
            LW['result'] = {'won': 'win', 'lost': 'lose'}.get(str(iswinner or ''), '')
            if LW['local_owner'] <= 0:
                LW['local_owner'] = _local_owner()
            _schedule_show(self, SHOW_DELAY, True)

        def pmTab(self, methodargs, callbackid):
            a = _arg0(methodargs)
            tab = 'graphs' if str(a).strip().lower() == 'graphs' else 'report'
            LW['tab'] = tab
            LW['panel'] = self
            _render(self, True)

        def pmClose(self, methodargs, callbackid):
            try:
                log('back to lobby requested by user')
                from gameinterface import engine
                engine.ClientCommand('disconnect\n')
            except Exception:
                log('close failed', traceback.format_exc().splitlines()[-1])

        def pmHide(self, methodargs, callbackid):
            log('report hidden by user')
            try:
                from gameinterface import engine
                engine.ServerCommand('postmatch_release\n')
            except Exception:
                log('release request failed', traceback.format_exc().splitlines()[-1])
            try:
                LW['shown'] = False
                self.visible = False
            except Exception:
                pass

        def Render(self, force=False):
            if not getattr(self, 'isloaded', False):
                LW['pending'] = True
                return
            if (not force) and (not LW['dirty']) and (not LW['pending']):
                return
            try:
                st = {
                    'local_owner': LW['local_owner'] or _local_owner(),
                    'age': int(time.time() - (LW['shown_at'] or time.time())),
                    'result': LW['result'],
                    'winners': LW['winners'],
                    'losers': LW['losers'],
                }
                html = render.render(LW['report'], LW['tab'], st)
                self.ReplaceContent(html)
                if LW.get('fade'):
                    LW['fade'] = False
                    try:
                        self.viewport.ExecuteJavaScript(
                            "var e=document.getElementById('wars_pm_root');"
                            "if(e){e.classList.remove('pm-fade-in');void e.offsetWidth;"
                            "e.classList.add('pm-fade-in');}", "")
                    except Exception:
                        pass
                try:
                    self.viewport.ExecuteJavaScript(
                        "var e=document.getElementById('wars_pm_root');if(e){e.scrollTop=0;}", "")
                except Exception:
                    pass
                LW['dirty'] = False
                LW['pending'] = False
            except Exception:
                log('render failed', traceback.format_exc())

        P.SetupFunctions = SetupFunctions
        P.ShowPanel = ShowPanel
        P.pmTab = pmTab
        P.pmClose = pmClose
        P.pmHide = pmHide
        P.Render = Render
        P._pm_patched = True
        LW['patched'] = True
        log('CefPostGamePlayers patched')
        return True
    except Exception:
        LW['patch_err'] = traceback.format_exc().splitlines()[-1]
        log('panel patch failed', traceback.format_exc())
        return False


def _bind(panel):
    if panel is None or not LW['patched']:
        return
    if getattr(panel, '_pm_bound', False):
        return
    if getattr(panel, 'obj', None) is None:
        return
    try:
        panel.SetupFunctions()
        panel._pm_bound = True
        log('panel bindings installed')
    except Exception:
        log('panel bind failed', traceback.format_exc().splitlines()[-1])


def _render(panel, force=False):
    if panel is None:
        return
    _bind(panel)
    try:
        panel.Render(force)
    except Exception:
        log('panel render call failed', traceback.format_exc().splitlines()[-1])


# ---------------------------------------------------------------- show

def _schedule_show(panel, delay, from_panel=False):
    """Delay the report so the game's victory/defeat effect can play first."""
    if panel is None or LW.get('shown'):
        return
    now = time.time()
    if from_panel or not LW.get('show_at'):
        LW['show_at'] = now + max(0.0, float(delay))
    LW['panel'] = panel
    LW['show_pending'] = False
    try:
        panel.visible = False
    except Exception:
        pass
    log('report scheduled in %.1fs (victory/defeat effect)' % max(0.0, LW['show_at'] - now))


def _show(panel):
    if panel is None:
        return
    first = not LW.get('shown')
    LW['panel'] = panel
    LW['shown'] = True
    LW['shown_at'] = time.time()
    LW['show_at'] = 0.0
    LW['wait_note'] = False
    if first:
        LW['fade'] = True
        log('report shown with fade-in')
    if LW['local_owner'] <= 0:
        LW['local_owner'] = _local_owner()
    if LW['report'] is None:
        rep = _load_file()
        if rep is not None:
            LW['report'] = rep
            log('report loaded from disk')
    try:
        panel.visible = True
    except Exception:
        pass
    _render(panel, True)


def on_endgame(gamerules=None, winners=None, losers=None, **kwargs):
    try:
        if LW['shown']:
            return
        panel = LW['panel'] or _find_panel(gamerules or _gr())
        if panel is None:
            log('endgame: no CefPostGamePlayers panel in this game mode')
            return
        _schedule_show(panel, SHOW_DELAY, False)
    except Exception:
        log('endgame handler failed', traceback.format_exc())


def on_startgame(*args, **kwargs):
    LW['report'] = None
    LW['tab'] = 'report'
    LW['shown'] = False
    LW['dirty'] = False
    LW['pending'] = False
    LW['result'] = ''
    LW['winners'] = []
    LW['losers'] = []
    LW['test_mode'] = False
    LW['snapshot_pending'] = False
    LW['allow_disconnect'] = False
    LW['show_at'] = 0.0
    LW['fade'] = False
    LW['match_start'] = time.time()
    LW['file_mtime'] = 0.0
    B['total'] = 0
    B['parts'] = {}
    log('new match')


def on_level_init(*args, **kwargs):
    LW['panel'] = None
    LW['report'] = None
    LW['result'] = ''
    LW['snapshot_pending'] = False
    LW['allow_disconnect'] = False
    LW['show_at'] = 0.0
    LW['fade'] = False
    LW['match_start'] = time.time()
    LW['local_owner'] = _local_owner()


# ---------------------------------------------------------------- tick

def tick():
    try:
        if not LW['patched']:
            if not _patch_panel():
                return
        _patch_mode_huds()
        panel = LW['panel']
        if panel is None:
            panel = _find_panel(_gr())
            if panel is not None:
                LW['panel'] = panel
                _bind(panel)
        if panel is None:
            return
        _bind(panel)

        if (not LW['shown']) and LW.get('show_at'):
            if time.time() >= LW['show_at']:
                LW['show_at'] = 0.0
                log('showing report after victory/defeat delay')
                _show(panel)

        if LW.get('show_pending'):
            LW['show_pending'] = False
            _show(panel)

        if LW['shown'] and LW['report'] is None:
            now = time.time()
            if now - LW['file_try'] >= 1.0:
                LW['file_try'] = now
                rep = _load_file()
                if rep is not None:
                    LW['report'] = rep
                    LW['dirty'] = True
                    log('report loaded from disk')
                elif (not LW['wait_note']) and (now - LW['shown_at'] > 8.0):
                    LW['wait_note'] = True
                    LW['dirty'] = True

        if LW['shown'] and not getattr(panel, 'visible', False):
            try:
                panel.visible = True
            except Exception:
                pass

        if LW['shown'] and (LW['dirty'] or LW['pending']):
            _render(panel, True)
    except Exception:
        log('tick failed', traceback.format_exc().splitlines()[-1])


# ---------------------------------------------------------------- commands

def _msg(text):
    try:
        from srcbuiltins import Msg
        Msg('[postmatch] ' + text + '\n')
    except Exception:
        print('[postmatch] ' + text)


def _cmd_test(args):
    rep = sample.sample_report()
    LW['report'] = rep
    LW['test_mode'] = True
    LW['tab'] = 'report'
    LW['result'] = 'win'
    LW['winners'] = ['JJ', 'Vex']
    LW['losers'] = ['Keller', 'CPU 2']
    LW['local_owner'] = _local_owner()
    gr = _gr()
    panel = LW['panel'] or _find_panel(gr)
    if panel is None:
        _msg('no postgame panel yet; start a match first (or load a map)')
        log('test command: no panel')
        return
    _msg('showing sample match report')
    _show(panel)


def _cmd_dump(args):
    try:
        path = os.path.join(CWD, 'lw_report_debug.json')
        with open(path, 'w') as f:
            json.dump({'state': dict((k, v) for k, v in LW.items() if k != 'panel'),
                       'report': LW['report']}, f, indent=1, default=str)
        _msg('wrote ' + path)
    except Exception:
        _msg('dump failed: ' + traceback.format_exc().splitlines()[-1])


def _cmd_show(args):
    panel = LW['panel'] or _find_panel(_gr())
    if panel is None:
        _msg('no postgame panel yet')
        return
    if LW['report'] is None:
        LW['report'] = _load_file()
    _show(panel)


def _cmd_load(args):
    rep = _load_file()
    if rep is None:
        _msg('no usable lw_report.json')
        return
    LW['report'] = rep
    _show(LW['panel'] or _find_panel(_gr()))


def _patch_mode_huds():
    """Some modes replace GamerulesInfo.huds; make sure the report panel is in all of them."""
    if 'patched_infos' not in LW:
        LW['patched_infos'] = set()
    try:
        import gamemgr
        dbs = getattr(gamemgr, 'dblist', None)
        infos = {}
        if dbs is not None:
            try:
                infos = dbs['gamerules']
            except Exception:
                infos = {}
            if not infos and hasattr(dbs, 'get'):
                infos = dbs.get('gamerules', {}) or {}
    except Exception:
        return
    if not infos:
        return
    for name, info in list(infos.items()):
        if name in LW['patched_infos']:
            continue
        try:
            h = list(getattr(info, 'huds', []) or [])
            if 'core.ui.postgame.CefPostGamePlayers' not in h:
                h.append('core.ui.postgame.CefPostGamePlayers')
                info.huds = h
                log('postgame panel enabled for', name)
        except Exception:
            pass
        LW['patched_infos'].add(name)
    # belt and braces for packages that replaced the default huds list
    try:
        import sys
        m = sys.modules.get('standoff.gamerules')
        if m is not None and 'standoff' not in LW['patched_infos']:
            info = getattr(m, 'StandoffInfo', None)
            if info is not None:
                h = list(getattr(info, 'huds', []) or [])
                if 'core.ui.postgame.CefPostGamePlayers' not in h:
                    h.append('core.ui.postgame.CefPostGamePlayers')
                    info.huds = h
                    log('postgame panel enabled for standoff')
                LW['patched_infos'].add('standoff')
    except Exception:
        pass


def _ai_only():
    try:
        gr = _gr()
        gp = list(getattr(gr, 'gameplayers', []) or [])
    except Exception:
        return False
    if not gp:
        try:
            if list(getattr(gr, 'GetRealPlayers', lambda: [])()):
                return False
        except Exception:
            pass
        return True
    for d in gp:
        try:
            if not d.get('iscpu'):
                return False
        except Exception:
            return False
    return True


def _request_snapshot():
    if not _ai_only():
        return False
    panel = LW['panel'] or _find_panel(_gr())
    if panel is None:
        return False
    LW['snapshot_pending'] = True
    LW['result'] = ''
    _show(panel)
    try:
        from gameinterface import engine
        engine.ClientCommand('gameui_hide\n')
        engine.ServerCommand('postmatch_snapshot\n')
        log('requested match snapshot before disconnect')
    except Exception:
        log('snapshot request failed', traceback.format_exc().splitlines()[-1])
    return True


def _patch_disconnect():
    """In an AI-only game the host's End game / Leave disconnects before any
    report exists. Ask the server for a snapshot and show it instead; the
    second attempt (or Back to lobby) really disconnects."""
    try:
        from cef import Viewport
    except Exception:
        return
    if getattr(Viewport, '_pm_disconnect_patched', False):
        return
    orig = Viewport.OnMethodCall

    def OnMethodCall(self, identifier, methodargs, callbackid):
        try:
            if getattr(self, 'clientCommand', None) is not None and identifier == self.clientCommand.identifier:
                try:
                    cmd = str(methodargs[0]).strip().lower()
                except Exception:
                    cmd = ''
                if cmd.startswith('disconnect'):
                    log('disconnect command: shown=%s allow=%s snapshot=%s'
                        % (bool(LW.get('shown')), bool(LW.get('allow_disconnect')),
                           bool(LW.get('snapshot_pending'))))
                    if LW.get('allow_disconnect'):
                        LW['allow_disconnect'] = False
                        return orig(self, identifier, methodargs, callbackid)
                    if LW.get('snapshot_pending'):
                        LW['allow_disconnect'] = True
                        return orig(self, identifier, methodargs, callbackid)
                    if LW.get('report') is None and _ai_only():
                        if _request_snapshot():
                            return True
        except Exception:
            log('disconnect hook failed', traceback.format_exc().splitlines()[-1])
        return orig(self, identifier, methodargs, callbackid)

    Viewport.OnMethodCall = OnMethodCall
    Viewport._pm_disconnect_patched = True
    log('disconnect snapshot hook installed')


def start():
    try:
        from core.usermessages import usermessage
        usermessage('postmatch.part')(_on_part)
        usermessage('postmatch.show')(_on_show)
        log('part/show messages registered')
    except Exception:
        log('part registration failed', traceback.format_exc().splitlines()[-1])
    try:
        from core.signals import endgame, startgame, postlevelinit
        for sig, fn in ((endgame, on_endgame), (startgame, on_startgame), (postlevelinit, on_level_init)):
            try:
                sig.connect(fn, weak=False)
            except TypeError:
                sig.connect(fn)
            except Exception:
                log('signal connect failed', traceback.format_exc().splitlines()[-1])
    except Exception:
        log('signal import failed', traceback.format_exc())
    _patch_panel()
    _patch_mode_huds()
    _patch_disconnect()
    try:
        from srcbuiltins import RegisterTickMethod
        RegisterTickMethod(tick, 0.5)
    except Exception:
        log('tick registration failed', traceback.format_exc().splitlines()[-1])
    try:
        from gameinterface import concommand
        for name, fn, help_ in (
                ('lw_report_test', _cmd_test, 'show the post-match report with sample data'),
                ('lw_report_show', _cmd_show, 'show the last post-match report'),
                ('lw_report_load', _cmd_load, 'load lw_report.json and show it'),
                ('lw_report_dump', _cmd_dump, 'write the current report state to lw_report_debug.json')):
            try:
                concommand(name, help_, 0, useweakref=False)(fn)
            except Exception:
                log('concommand failed', name)
    except Exception:
        log('concommand import failed')
    log('client started')
