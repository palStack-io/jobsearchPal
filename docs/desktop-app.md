# The desktop app

A jobsearchPal app for Mac and Windows that installs like any other app: no Docker and no terminal. Released with 1.2.0;
the server install (Docker, `get.sh`) works as before.

| | Mac | Windows |
|---|---|---|
| **Download** | [jobsearchPal-mac-apple-silicon.dmg](https://github.com/palStack-io/jobsearchPal/releases/latest/download/jobsearchPal-mac-apple-silicon.dmg) | [jobsearchPal-windows-setup.exe](https://github.com/palStack-io/jobsearchPal/releases/latest/download/jobsearchPal-windows-setup.exe) |
| **For** | Apple silicon (M1 and later) | Windows 10 and 11, 64-bit |
| **Signed** | Developer ID, notarized by Apple | Not yet: Windows SmartScreen warns the first time (**More info**, then **Run anyway**) |

Each release carries the two files under these fixed names (so the links above always reach the newest), plus
`SHA256SUMS.txt`.

## Running it from a checkout

```bash
pip install -e '.[app]'          # rumps (the Mac menu bar) and pywebview (the app window)
autoapply app                    # the menu bar, the dashboard and the morning run in one process
autoapply app --no-tray          # the same without the menu (Ctrl+C to quit)
autoapply app --folder ~/somewhere   # use another work folder
```

Starting it a second time opens the window of the one already running (with `--no-tray`, it only says so). It picks a port once (8787, or the next free
one) and keeps it in `data/app.json`, so bookmarks and the sign-in keep working.

## The menu

The menu shows whether the app is working on a run, needs you (setup isn't finished) or is ready. It has these items:

- **Open jobsearchPal:** opens the dashboard in the app's window. On Windows, clicking the icon does the same.
- **Open in your browser:** opens the dashboard in a browser tab instead.
- **Run now:** starts the morning run. It does nothing if a run is already going.
- **Pause the morning run:** skips the morning run until you turn it back on. The skipped run doesn't start when you resume.
- **Open your folder:** opens `Documents/jobsearchPal`.
- **Start at login:** on by default.
- **Quit:** closes the app and its window. A morning run that's already going is left to finish.

## The app window

The dashboard opens in a window of its own, not in a browser tab (`autoapply/window.py`, pywebview 6.2.1). The window
uses the system's own web view: WebKit on the Mac, WebView2 on Windows 10 and 11. Nothing else is downloaded, and it
adds about 2 MB to the Mac app.

- **Its own program:** the window runs as a separate process, `autoapply window --root <folder> --url <dashboard>`,
  because on the Mac the menu bar and the window both need the main thread. The Mac app shows in the Dock while the
  window is open.
- **One window:** the window holds `data/window.lock`. Opening it again writes the page to `data/window.show`, and
  the open window loads that page and comes forward.
- **Links:**
  - links to other sites, and email links, open in your browser;
  - the dashboard's own pages that open in a new tab (notes, files, proofs, screenshots) open in another app window,
    which is already signed in;
  - downloads such as "Download CSV" and the resume files are saved where you choose.

  A small script that runs on every page decides where each link goes. The page can ask the app for only two
  things: to open a link in the browser (`http`, `https` and `mailto` only) and to open a dashboard page in a window.
- **Closing:** closing the window doesn't stop the morning run, which carries on in the menu bar or tray. Quitting
  from the menu closes the window too.
- **Staying signed in:** the sign-in cookie is kept between launches. On Windows it's stored in `data/window/`; on
  the Mac, in WebKit's store for the app.
- **Where there is no web view** (a server, Linux, a checkout without the `app` extra, or a Windows PC without
  WebView2), the dashboard opens in the browser as before.
- **The check the smoke scripts run:** `autoapply window ... --check` loads the page in a hidden window, prints its
  title and whether the link script is in, then closes.

## Where things live

| What | Mac | Windows |
|---|---|---|
| The work folder: config, database, logs, the agent rules, your files | `~/Library/Application Support/jobsearchPal` | `%LOCALAPPDATA%\jobsearchPal` |
| What you open: links to **Your files** and **Applications** | `~/Documents/jobsearchPal` | `Documents\jobsearchPal` |
| Start at login | `~/Library/LaunchAgents/io.palstack.jobsearchpal.plist` | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value `jobsearchPal` |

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

## The AI tools

The app downloads its own copy of each AI tool the first time you choose it on the Setup page. Each is one pinned
version, and its SHA-256 is checked as it downloads (`autoapply/agentbins.py`):

- **Claude Code** 2.1.332 (about 380 MB), from Anthropic's download server.
- **Codex** 0.173.0 (about 115 MB), from OpenAI's GitHub release. Mac only: on Windows, people who use ChatGPT install
  Codex themselves.

They go in `tools/agents/` in the work folder, which the app puts first on PATH. Their self-updaters are off; a new app
release moves the pins.

The agents keep their own settings folders, so plugins and hooks from your own Claude or Codex setup don't run during
the morning run:
- Claude: `data/agent-config/claude`, set with `CLAUDE_CONFIG_DIR`;
- Codex: `data/agent-config/codex`, set with `CODEX_HOME`.

The app's agent settings keep the agents out of those two folders and out of `data/secrets.json`.

**Signing in to Claude:** press **Sign in with Claude** on the Setup page. The app runs `claude setup-token` in a
hidden terminal, and your browser opens to sign in. The token it prints is saved and checked the same way as a pasted
token, and is never shown.

The page also shows the sign-in link, in case no browser opened, and a box for the code when you sign in on another
device. **Or paste a token** is still there as a fallback.

To move a pin:
- Claude Code: `https://downloads.claude.ai/claude-code-releases/stable` names the version, and
  `<version>/manifest.json` has the checksums.
- Codex: `gh api repos/openai/codex/releases/latest` lists each file's `digest`.

## Building the Mac app

```bash
packaging/build-mac.sh      # build/jobsearchPal.app and build/jobsearchPal-<version>-<arch>.dmg (about 40 s)
packaging/smoke-mac.sh      # checks the built app with a throwaway HOME (about 8 s)
```

The build pins Playwright (the same version as the Docker image), PyInstaller and rumps. It freezes one folder with the
agent rules bundled, signs every file inside out, and makes a `.dmg` you install by dragging the app to Applications.
The app is about 180 MB and the `.dmg` about 70 MB.

Signing:
- By default the build is **ad-hoc signed** (hardened runtime). That's for testing on your own Mac; other Macs warn
  that it comes from an unidentified developer.
- With `SIGN_IDENTITY="Developer ID Application: …"` it gets the real signature.
- Add `NOTARY_PROFILE=<notarytool keychain profile>` and the `.dmg` is also notarized and stapled.
- Playwright's `node` is signed with `com.apple.security.cs.allow-jit` (it crashes at start under the hardened
  runtime without it).

The `desktop-mac` GitHub Actions run builds and checks the app on a clean Mac for each change to the packaging. It keeps
the `.dmg` as a run artifact for 14 days.

`packaging/make_icons.py` draws the menu bar icons from the sunrise mark. They are template images, so macOS tints them
for light and dark menu bars.

Note for testing: rumps creates `~/Library/Application Support/jobsearchPal` through the macOS folder lookup, which
ignores `HOME`. A run with a throwaway `HOME` still leaves that empty folder in your real home.

## Windows

The Windows app works like the Mac one, with a few differences.

- **The tray:** the icon by the clock (pystray) shows the mark in colour and has the same menu. Clicking the icon
  opens the dashboard.
- **Two programs from one build:**
  - `jobsearchPal.exe` has no console. It runs the tray, the dashboard and the morning run.
  - `autoapply.exe` is a console program. It runs the steps, for the morning run and for the agents' `autoapply.cmd`
    command. A program without a console has no output stream, so it can't run the steps.

  The tray starts every program with `CREATE_NO_WINDOW`, so a terminal window never opens.
- **Start at login:** a value in the per-user Run key, which needs no admin rights. Settings > Apps > Startup lists it.
- **Claude Code:** before it downloads Claude Code, the app downloads a pinned PortableGit 2.56.1.2, because Claude
  Code runs its tools through Git Bash and MinGit has no `bash.exe`. `CLAUDE_CODE_GIT_BASH_PATH` points Claude at it.
  **Sign in with Claude** runs `claude setup-token` in ConPTY (pywinpty).
- **Codex:** the app doesn't download it on Windows. The Setup page says how to install it with npm, and the app
  looks in npm's folder (`%APPDATA%\npm`) even when Codex was installed after the app started.
- **Documents folder:** `Documents\jobsearchPal` holds directory junctions, which need no admin rights or developer
  mode, unlike symlinks.

### Building the Windows app and its installer

On Windows, with Python 3.12 and Inno Setup 6:

```powershell
packaging\build-windows.ps1                 # build\dist\jobsearchPal\ and build\jobsearchPal-<version>-setup.exe
packaging\smoke-windows.ps1                 # checks the built program folder
packaging\smoke-windows.ps1 -Installer      # also installs silently, checks, and uninstalls
```

- **The installer** (`packaging/jobsearchPal.iss`):
  - installs for the current user only, into `%LOCALAPPDATA%\Programs\jobsearchPal`; it needs no admin rights and
    shows no UAC prompt;
  - adds a Start menu entry and, if the person picks it, a desktop shortcut;
  - an update removes the old `_internal` folder first, so no stale library is left behind.
- **Uninstalling** closes the app and removes the start-at-login value. The person's work folder
  (`%LOCALAPPDATA%\jobsearchPal`) and `Documents\jobsearchPal` stay.
- **CI:** the `build` job in `.github/workflows/desktop-windows.yml` builds the app, runs the smoke check with
  `-Installer`, scans the program folder with Defender, and uploads the setup program for 14 days.
- **Signing:** not yet. Without a signature, SmartScreen warns "Windows protected your PC" on first run. Once
  Microsoft Trusted Signing or a code-signing certificate is set up, `SIGN_COMMAND` in `build-windows.ps1` signs both
  programs and the setup program.
