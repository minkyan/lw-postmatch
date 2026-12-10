# Lambda Wars in-game match report

A post-game overlay for Lambda Wars, rendered inside the existing CEF
`CefPostGamePlayers` panel. Python 3.4 (no f-strings), Chromium 63 safe.

## What it does

At the end of a match the winning/losing players are replaced by a full-screen
report:

* **Report** - verdict, map/mode, per-player dossier with Steam avatar
  (faction crest for CPUs and for players without a Steam ID), kills/deaths,
  army value, orders/min, population, a player-coloured accent, a role strip
  with a colour legend, plus team totals. Team panels are neutral; only
  individual players carry a colour.
* **Graphs** - a single-screen overview: match timeline (living army value
  with capture and tech markers), economy (resources earned over time, an
  earned/spent/army table and a spend-category bar), and a scoreboard using
  Lambda Wars' own score formula (resources + army + technology, each x100),
  with units made/lost and K/D. The overview is sized to fit the viewport
  without scrolling at 1080p and 720p (up to eight players; on very short
  screens the facts strip is compacted, and hidden for large lobbies).

The overlay is shown by the game's own `showwinlosedialog` usermessage, so it
appears for winners, losers and spectators.

## Files

```
lambdawars/python/postmatch/__init__.py
lambdawars/python/postmatch/model.py        role taxonomy, colours, helpers
lambdawars/python/postmatch/render.py       HTML + SVG renderer (pure python)
lambdawars/python/postmatch/stats.py        server: signals -> report -> client
lambdawars/python/postmatch/client.py       client: chunks -> CefPostGamePlayers
lambdawars/python/postmatch/sample.py       synthetic report for lw_report_test
lambdawars/python/autorun_once/lw_postmatch.py
lambdawars/ui/viewport/wars/postgame.html   minimal root (backup: .bak_pre_postmatch)
lambdawars/ui/viewport/wars/postgame.css    report styles (backup: .bak_pre_postmatch)
```

Runtime files in the game folder:

```
lw_postmatch.log     diagnostics (server and client, tagged [client])
lw_report.json       the last report (written by the server)
lw_reports/          timestamped copies of every report
lw_report_debug.json written by lw_report_dump on the client
```

## Test commands

Start a match (a local/listen server is enough) and open the console:

```
lw_report_test       client: show the sample report immediately
lw_report_show       client: show the last received/loaded report
lw_report_load       client: reload lw_report.json and show it
lw_report_dump       client: write LW state + report to lw_report_debug.json
lw_report_now        server: build/send the current match report now (no endgame)
lw_report_status     server: log collector state
postmatch_release    server: release the report's intermission hold and return
```

`lw_report_test` is the fastest way to iterate on the layout: it does not need
a real match result, only a loaded map (the panel is created with the gamerules).

The report is written and sent by the server at the `endgame` signal, before the
stock statistics recorder writes its `.lwmatch` file. If the server sends but a
client shows "PREPARING MATCH REPORT" forever, check `lw_postmatch.log` for
`report received` (client) and `report ... parts ... sent to N client(s)`
(server). A listen server also has a disk fallback (`lw_report.json`).

## Graphs overview and score

The Graphs tab is one screen, not a scrolling dashboard:

* **Facts** - duration, peak army, lead changes, units made.
* **Match timeline** - living army value for every team, with a filled band
  between two teams and small markers for control-point captures and completed
  technology. It answers "who was ahead, and when".
* **Economy** - cumulative resources earned (requisition + scrap + power) over
  time, an earned / spent / current-army table per team, and a 100% spend bar
  split into economy, army, defence and technology.
* **Scoreboard** - one row per player with score, military, economy, technology,
  units made/lost and kills/deaths.

The timeline uses the 5 s living-army samples (the collector keeps no
historical score series); the official formula is applied to the final totals in
the scoreboard.

Scores use the game's own website formula
(`ui/menu_next/app/js/matches/charts/scores.directive.js`):

```
economy    = total resources collected * 100
military   = resources spent in category 'army' * 100
technology = resources spent in category 'technology' * 100
total      = economy + military + technology
```

The layout is height-aware: a compact variant for short viewports fits 1280x720
without scrolling, and the page fills 1080p evenly. On large displays (2000 px
wide and 1300 px tall) the report widens, the scoreboard scales up, and the
timeline/economy panels grow together as one aligned row. If the report needs
more depth later, add sub-tabs (Overview / Economy / Military / Units) rather
than reintroducing a long scroll.

## Data sources

All numbers come from server signals (`core.signals`), not from the replay:

* `unitspawned` / `unitkilled` (`dmginfo.GetAttacker()`) - made, lost, kills,
  deaths, value destroyed
* `buildingfinished` - buildings constructed and tech key moments
* `resourcecollected` / `resourcespent` (`resource_category`) - earned, spent,
  spend by category
* `post_orderunits` - move/attack orders, raw and effective APM
* `selectionchanged` - selection and control-group changes (raw/effective APM)
* `abilitycompleted` - non-auto-cast ability casts (production/build abilities
  are excluded and counted by their own signals)
* `buildingstarted` - construction starts (build APM)
* `productionstarted` - unit production starts (train APM)
* control point entities sampled every 5 s - capture moments
* a 5 s scan of `unitlist` - living army value by role and population
* `endgame` - winners and the report trigger

## APM and effective APM

Both are **server-observed commands per game minute**, not mouse clicks.

* **APM (raw)** counts every command the server sees: move/attack right-click
  orders, selection and control-group changes, completed ability casts,
  construction starts and production starts.
* **Effective APM (eAPM)** removes redundant or meaningless commands:
  - the same selection ordering the same target/ground point within
    `model.APM_DEDUPE_SEC` (1.0 s),
  - a new ground point within `model.APM_MOVE_EPS` (64 units) of the previous
    one with the same selection,
  - an order to a point within `model.APM_STAND_EPS` (24 units) of a selected
    unit's current position,
  - re-selecting the same selection/control group within
    `model.APM_SELECT_DEDUPE_SEC` (1.0 s).
* Friendly-target right-clicks are not counted as separate orders; the ability
  that completes is counted instead, so a cast is one action rather than two.
* Auto-cast abilities and cheat abilities are excluded. Research/upgrade
  completions count as ability actions; unit production and construction count
  once, at their own start signals.

The report shows `APM / eAPM` per player and per team on the **Report** cards
and team totals. Normalisation uses game time with a one-minute floor, so a very
short match cannot inflate the rate. The Graphs overview deliberately does not
chart APM: at RTS score-screen scale it is a niche stat, and the compact overview
is reserved for the match timeline, economy and scoreboard. The per-action counts
(move, attack, select, ability, build, train) are still collected and remain
available in the report payload.

The first selection event for each player writes
`selection APM active for owner N` to `lw_postmatch.log`. If that line is
missing during a match, the server is not receiving selection changes (for
example on a dedicated server) and a client-side counter would be needed.

**Why this is still lower than StarCraft II APM:** this is server-observed
command APM, not client input APM. It counts orders, selections, control-group
recalls, completed abilities, construction and production. It does **not** see
camera movement, camera hotkeys, UI clicks that do not start production, stance
toggles, failed commands or raw mouse/keyboard spam. SC2-style APM includes all
of those, so a 40-80 APM here is a normal command rate even when the same player
would show 150+ in SC2.

**What APM does not see:** camera movement, camera hotkeys, UI clicks that do
not start a build/production order, stance toggles, failed commands and raw
mouse/keyboard events. A true click-APM would need a client-side input counter
sent to the server (and is easy to cheat); the replay trace only records
right-click move orders, so old replays cannot provide APM. Shift-queued
production can count once per unit produced because the server sees production
starts, not the queue click.

If you want true client click APM, the requirements are: a client hook on the
input path, a trusted counter per player sent at endgame (or periodically),
validation on the server, and a separate replay event stream for `.evt.jsonl`.
None of that is in this version.

Damage dealt is **not** tracked: `unitkilled` only exposes the killing blow
(`dmginfo.damage`). Adding it would need a damage hook in the engine/entity
layer. Everything else on the page is exact or sampled at 5 s.

## Role taxonomy

`postmatch/model.py` has one primary role per unit (mutually exclusive, so the
stacked chart adds up):

infantry, mechanical, vehicles, synths, air, support, defence.

Classification is by name patterns. Buildings are ignored except defensive
ones (turret, sentry, bunker, barricade, cannon, mortar, spire, shield, trap,
mine, wall, tower, garrison, fortress). To reclassify a unit, edit the pattern
lists at the top of `model.py` - the caches rebuild on the next map.

Army value is `requisition + scrap + power` cost of living units. Weights live
in `model.COST_WEIGHTS` if you want power or scrap to count differently.

## Avatars and player colours

The report keeps team identity neutral: the Winners/Losers panels are not
coloured by the game's team colour. Each player row carries that player's own
colour as a left accent. The Graphs scoreboard uses the same player colours for
its row dots.

For human players the 44x44 crest loads the Steam avatar through the game's
`avatar://medium/<steamid>` scheme. If the avatar cannot be loaded, the faction
crest is shown instead. CPU players always use the faction crest. Steam IDs are
read from the gamerules `gameplayers` entry (`steamid`) when the report is
built, so no extra network request is made by the report itself.

## Forfeit / early elimination

A player who forfeits, or is eliminated while the match continues, gets a
personal report immediately: the header reads `Defeated`, the sub-line says
`you are out of this match`, and the tables show the stats recorded up to that
point. If the match then ends for everyone, the final report replaces it.

Spectators are included in the report recipients. The base game's
`GetRealPlayers()` excludes spectators, and forfeiting moves the player to
`TEAM_SPECTATOR`; the collector therefore sends to `UTIL_GetPlayers()` and
filters by CPU/bot instead. Clicking **Leave** (forfeit + disconnect) can still
skip the overlay because the client is already gone.

## AI-only and spectator matches

The report is sent to every connected human, not just game players, so it works
while spectating an AI-vs-AI match. The final screen is opened explicitly with
a `postmatch.show` message, so it does not depend on the stock winner/loser
dialog reaching a spectator (the base `GetSpectators()` helper does not
actually return spectators).

* Natural end: both AI teams and their stats appear; the spectator gets the
  final report.
* **Forfeit** as a spectator: the base game ignores it, so the report hook
  sends a `Match report · current match snapshot` instead.
* **End game** in an AI-only game: the host's button normally disconnects
  immediately. The client asks the server for a snapshot, shows it, and cancels
  that first disconnect. Use **Back to lobby** to leave after reading it, or
  press End game again.
* In a normal human multiplayer game, End game/Leave still disconnect
  immediately; the in-game overlay cannot survive that. Use Forfeit or let the
  match end if you want the post-game screen.

If the game is force-ended or the host leaves, a `prelevelshutdown` safety net
still writes the last stats to `lw_report.json` and `lw_reports/`.

## Victory/defeat transition

The stock `ShowWinLoseDialog` creates the faction victory/defeat screen-space
particle effect and music immediately after it asks the post-game panel to show.
The patched panel now hides itself for `SHOW_DELAY` seconds (4.0 s, set in
`postmatch/client.py`) so that effect can play, then shows the report and fades
the whole overlay in over 0.55 s. The report itself still updates if it arrives
during the delay; only the first appearance is delayed and faded.

## Mode support

Only **Annihilation** is supported. Both sides check the active gamerules name
before collecting or showing anything:

* the server collector does not track or send a report for other modes;
* the client hides the panel in other modes and in the lobby;
* the client also checks `lw_replay_state_<pid>.json`, so loading a replay does
  not leave the previous match report on screen. The replay mod runs on an
  annihilation map, so the mode check alone is not enough.

The stock end-of-match flow is left alone for unsupported modes.

## Returning to the lobby

The report holds the ended match in intermission so the game's normal
`ChangeToGamelobby` timer cannot disconnect you while you are reading it. This
matters most for offline/listen games, where the mode calls
`engine.ClientCommand(player, 'disconnect')` as soon as the intermission ends.

* **Back to lobby** disconnects immediately (the explicit user action).
* **Close** hides the report and sends `postmatch_release`, which lets the
  normal end-of-match flow continue.
* The hold is one hour as a safety net. The server log records
  `intermission held for report`, `intermission released by client`, and any
  `disconnect command` seen by the client panel.

If the host force-ends the match before an `endgame` signal, the report still
comes from the pre-shutdown snapshot path and the game may already be leaving
the map; that path cannot be held.

## Known limits

* A match that starts before this module is loaded only records from the moment
  it loaded (no retroactive history).
* The Graphs timeline is living army value; the collector does not keep a
  historical score series, so the official score formula is applied to final
  totals only.
* APM is server-observed command APM, not mouse-click APM. See the APM section
  for exactly what is counted and what is invisible.
* The unit figures are per unit type, not per entity; short-lived units
  between two 5 s samples are still counted from the spawn/kill signals, and
  the Report cards show only the most-built types.
* Reports are sent as reliable usermessage chunks (a single message is limited
  to about 255 bytes). Very long matches are downsampled to 140 points (70 if
  the compressed payload is too large).
* The armoury/report page in the main menu is untouched; this is the in-game
  overlay only.

## Uninstall

Delete `lambdawars/python/postmatch`, `lambdawars/python/autorun_once/lw_postmatch.py`
and restore `postgame.html` / `postgame.css` from the `.bak_pre_postmatch`
backups.
