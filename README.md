# Lambda Wars post-game report

## Other Lambda Wars Repos

- [Lambda Wars post-game report](https://github.com/minkyan/lw-postmatch)
- [Lambda Wars replay system](https://github.com/minkyan/lambdawars-replay)

![Post-game report tab](docs/report.png)

![Post-game graphs tab](docs/graphs.png)

An in-game post-game report for **Lambda Wars**.

The mod replaces the stock winners/losers panel with a full-screen match report
rendered inside the game's existing CEF overlay. It is server-driven: the match
collector listens to game signals and sends a compact report to every human
client at the end of the match.

## Features

- **Report tab** - verdict, map/mode, per-player dossiers with Steam avatars
  (faction crests for CPUs and missing Steam IDs), K/D ratio, army value,
  APM/eAPM, population and role composition with a colour legend.
- **Graphs tab** - a single-screen overview with the match timeline, economy
  (earned/spent/army and spend mix), and a scoreboard using Lambda Wars' own
  score formula.
- **No scrolling on normal displays** - the graphs layout is height-aware and
  has compact variants for 1280x720 and 8-player lobbies.
- **Player colours only** - team panels are neutral; each player row uses that
  player's own colour.
- **End-of-match flow** - waits for the game's victory/defeat particle and music,
  fades the report in, and holds the intermission so the game does not return
  to the lobby while you are reading.
- **Forfeit/spectator support** - personal reports on elimination, spectator
  snapshots, and AI-only match handling.
- **Annihilation only** - the report is disabled in other game modes, in
  replays, and in the lobby. The server does not collect or send a report for
  unsupported modes.

## Installation

1. Install Lambda Wars through Steam.
2. Clone or download this repository.
3. Run PowerShell from the repository folder:

```powershell
.\install.ps1 -GamePath "C:\Program Files (x86)\Steam\steamapps\common\Lambda Wars"
```

The installer copies the module into `lambdawars\python\postmatch`, installs the
autorun bootstrap, and installs `postgame.html` / `postgame.css`. Existing
`postgame` files are backed up as `*.bak_pre_postmatch` the first time.

Restart Lambda Wars after installing so the embedded Python and CEF reload the
files.

## Usage

Open the in-game console:

```text
lw_report_test       client: show the sample report immediately
lw_report_show       client: show the last received/loaded report
lw_report_load       client: reload lw_report.json and show it
lw_report_now        server: build/send the current match report now
lw_report_status     server: log collector state
postmatch_snapshot   server: send a current snapshot to the caller
postmatch_release    server: release the intermission hold
```

At the end of a normal match the report opens automatically for players and
spectators. `lw_report_test` is the fastest way to iterate on the layout.

## Repository layout

```text
lambdawars/python/postmatch/            collector, renderer, client patch
lambdawars/python/autorun_once/         startup hook
lambdawars/ui/viewport/wars/            CEF root and stylesheet
install.ps1 / uninstall.ps1             install helpers
```

The detailed technical notes live in
[`lambdawars/python/postmatch/README.md`](lambdawars/python/postmatch/README.md):
data sources, APM definitions, role taxonomy, forfeit handling and known limits.

## Requirements

- Lambda Wars (Steam)
- The game's embedded Python 3.4 and Chromium 63 CEF
- No external Python packages

## License

MIT. See [LICENSE](LICENSE).

Lambda Wars and its assets belong to their respective owners. This repository
contains only the addon code and the replacement CEF files, not game assets.
