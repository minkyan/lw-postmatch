# postmatch - in-game match report for Lambda Wars.
#
# Python 3.4 (the game's embedded interpreter). No f-strings.
#
# Modules:
#   model.py   shared role taxonomy, colours, helpers (pure python)
#   stats.py   server side collector: signals -> report json
#   client.py  client side: usermessage receiver, CefPostGamePlayers patch
#   render.py  report/graphs HTML + SVG (pure python, safe to test offline)
#   sample.py  a synthetic report used by the lw_report_test command
