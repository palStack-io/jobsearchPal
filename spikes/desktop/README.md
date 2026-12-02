# Desktop app, Phase 0 spikes (throwaway, 2026-12-02)

Not for main. Results go into the monorepo spec
`docs/superpowers/specs/2026-12-02-jobsearchpal-desktop-app-design.md` ("Spike results").

- (a) agents: `agent_workdir.py` (a work folder the way the app lays it out, plus the shim and tripwires), `get_claude.py`
- (b) signing: `hello.py` frozen with PyInstaller
- (c) Claude sign-in: `pty_token.py` (Mac pty), `pty_token_win.py` (ConPTY)
- (d) LibreOffice: `make_resumes.py`, `lo_convert.py`, `fonts_conf.py`

Windows and the clean macOS runner: `.github/workflows/desktop-spike.yml` (runs on this branch only).
