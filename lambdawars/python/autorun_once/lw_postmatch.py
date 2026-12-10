# lw_postmatch.py - boots the in-game match report.
# Server interpreter: collect stats. Client interpreter: receive and render.
# Python 3.4. Never stops the game from starting.

def _lwpm_main():
    import os
    import time
    import traceback

    def note(text):
        try:
            with open(os.path.join(os.getcwd(), 'lw_postmatch.log'), 'a') as f:
                f.write('%.1f [boot] %s\n' % (time.time(), text))
        except Exception:
            pass

    srv = False
    cli = False
    try:
        srv = bool(isserver)
    except Exception:
        pass
    try:
        cli = bool(isclient)
    except Exception:
        pass

    if srv:
        try:
            from postmatch import stats
            stats.start()
            note('server collector started')
        except Exception:
            note('server start failed\n' + traceback.format_exc())
    if cli:
        try:
            from postmatch import client
            client.start()
            note('client started')
        except Exception:
            note('client start failed\n' + traceback.format_exc())


try:
    _lwpm_main()
except Exception:
    pass
