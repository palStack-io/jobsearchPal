# The desktop app (in progress)

A jobsearchPal app for Mac and Windows that installs like any other app: no Docker and no terminal. It's being built
on the `feat/desktop-app` branch and isn't released yet. The server install (Docker, `get.sh`) works as before.

## Running it from a checkout

```bash
pip install -e '.[app]'          # rumps, for the Mac menu bar
autoapply app                    # the menu bar, the dashboard and the morning run in one process
autoapply app --no-tray          # the same without the menu (Ctrl+C to quit)
autoapply app --folder ~/somewhere   # use another work folder
```

Starting it a second time opens the dashboard of the one already running. It picks a port once (8787, or the next free
one) and keeps it in `data/app.json`, so bookmarks and the sign-in keep working.

## The menu

The menu shows whether the app is working on a run, needs you (setup isn't finished) or is ready. It has these items:

- **Open jobsearchPal:** opens the dashboard.
- **Run now:** starts the morning run. It does nothing if a run is already going.
- **Pause the morning run:** skips the morning run until you turn it back on. The skipped run doesn't start when you resume.
- **Open your folder:** opens `Documents/jobsearchPal`.
- **Start at login:** on by default.
- **Quit:** closes the app. A morning run that's already going is left to finish.

## Where things live

| What | Mac | Windows |
|---|---|---|
| The work folder: config, database, logs, the agent rules, your files | `~/Library/Application Support/jobsearchPal` | `%LOCALAPPDATA%\jobsearchPal` |
| What you open: links to **Your files** and **Applications** | `~/Documents/jobsearchPal` | `Documents\jobsearchPal` |
| Start at login | `~/Library/LaunchAgents/io.palstack.jobsearchpal.plist` | (Phase 4) |

The database stays out of `Documents` because iCloud and OneDrive can evict a database file or fork it when two copies
conflict. If `Documents/jobsearchPal` already holds a whole install (it has its own `config.yaml`), the app keeps using it
there.

Each time the app opens, it updates its own files in the work folder: `CLAUDE.md`, `AGENTS.md`, `prompts/` and
`.claude/settings.json`. Its copy of the settings leaves `python3` and `soffice` off the allow list, because on a Mac
without the developer tools either one opens an install dialog.

The app never changes your own files: `CLAUDE.local.md`, `config.yaml`, `profile.yaml` and `materials/`.

`bin/` in the work folder holds two things the morning run puts first on the agents' PATH:
- an `autoapply` command that runs the app itself with this folder's config;
- on a Mac, a `git` that fails quietly. Claude Code runs `git` when it starts, and the real one would open the install dialog.
