# Claude

Claude has the same issue as copilot since it does not check the input.

References:
 - [terminal config](https://code.claude.com/docs/en/terminal-config)
 - [plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)

This folder mirrors `~/.claude/`. Skills ship as the [ni plugin](https://github.com/itsaspacestation/natural-intelligence), installed from the [itsaspacestation marketplace](https://github.com/itsaspacestation/claude-marketplace) and loaded as `ni:<skill>`.

## system requirements
Claude Code runs in WSL2 (Ubuntu). Setup order:

| Dependency | Where | Used by | Install |
|---|---|---|---|
| [WSL2 config](../../../wsl2/.wslconfig) | Windows | voice mode (WSLg audio), Playwright MCP (mirrored `localhost`) | see [WSL2](#wsl2) |
| [wsl2 dotfiles](../../../wsl2/README.md) | WSL | `WINDOWS_HOME` and `chrome-debug` from `.bash_aliases` | `cp wsl2/.bash_aliases ~` |
| Node.js (nvm) | WSL | `npx` for the Playwright MCP server | [nvm](https://github.com/nvm-sh/nvm), then `nvm install 22` |
| SoX with PulseAudio format | WSL | voice mode (`rec` records the microphone) | `sudo apt install sox libsox-fmt-pulse` |
| Google Chrome | Windows | Playwright MCP drives it over CDP | [google.com/chrome](https://www.google.com/chrome/) |

### WSL2
Copy [.wslconfig](../../../wsl2/.wslconfig) to `%UserProfile%\.wslconfig`, then restart WSL from PowerShell:
```powershell
wsl --shutdown
```

- `guiApplications=true`: keeps WSLg, whose PulseAudio server (`/mnt/wslg/PulseServer`) gives WSL access to the Windows microphone.
- `networkingMode=mirrored`: WSL and Windows share `localhost` both ways (Windows 11 22H2 or later). In the default NAT mode, WSL cannot reach Windows Chrome on `localhost:9222`. WSL and Windows also share ports: a server on port 5000 in WSL clashes with one on port 5000 in Windows.

Check:
```bash
wslinfo --networking-mode   # mirrored
ls /mnt/wslg/PulseServer    # exists
```

## install
```bash
cp ai/config/claude/{settings.json,statusline-command.sh} ~/.claude/
```

`settings.json` declares the marketplace and enables `ni@itsaspacestation`. Claude prompts to install it on the next start. To install by hand:
```
/plugin marketplace add itsaspacestation/claude-marketplace
/plugin install ni@itsaspacestation
```

## voice mode
Enabled in `settings.json` (`voice.mode: hold`: hold the key to talk). Needs WSLg and SoX from the [system requirements](#system-requirements).

## browser testing (Playwright MCP)
Claude drives the Windows Chrome over the Chrome DevTools Protocol (CDP), so tests run with the Windows fonts, company certificates, proxy, and SSO. Pointing Playwright at `chrome.exe` directly does not work from WSL: its pipe transport does not cross the WSL/Windows boundary.

MCP servers live in `~/.claude.json`, not in `settings.json`. Register it once, for every project:
```bash
claude mcp add playwright -s user -- npx @playwright/mcp@latest --cdp-endpoint http://localhost:9222
```

Before each test session, start Chrome from WSL:
```bash
chrome-debug
```

`chrome-debug` (from [.bash_aliases](../../../wsl2/.bash_aliases)) starts Windows Chrome with:
- `--remote-debugging-port=9222`: the CDP endpoint the MCP server connects to.
- `--user-data-dir=$WINDOWS_HOME/.chrome-pw`: a dedicated profile. Chrome 136 and later refuse remote debugging on the default profile. Sign-ins are kept between launches.
- `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`, `--disable-background-timer-throttling`: keep the page rendering when the window is covered. Otherwise Playwright waits forever for elements to be stable.

During a test:
- Keep the Chrome window open, not minimised: a minimised window still pauses rendering.
- Sign in to the target sites yourself in that Chrome.
- Close it when done: while it runs, any local process can control it through port 9222.

Snapshots and screenshots go to `.playwright-mcp/` in the working directory: add it to `.gitignore` (global: `~/.config/git/ignore`).
