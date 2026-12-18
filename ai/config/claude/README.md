# Claude

Claude has the same issue as copilot since it does not check the input.

References:
 - [terminal config](https://code.claude.com/docs/en/terminal-config)
 - [plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)

This folder mirrors `~/.claude/`. Skills ship as the [ni plugin](https://github.com/itsaspacestation/natural-intelligence), installed from the [itsaspacestation marketplace](https://github.com/itsaspacestation/claude-marketplace) and loaded as `ni:<skill>`.

## system requirements
Only Linux is supported: Ubuntu, either on its own or under WSL2. macOS and native Windows are not supported yet.

| Part | Linux | Linux under WSL2 |
|---|---|---|
| settings, status line, ni plugin | yes | yes |
| voice mode and the Piper hook ([tts.sh](hooks/tts.sh)) | yes | yes |
| Playwright MCP | yes, launches its own Chrome | yes, drives the Windows Chrome |
| [chrome-debug](skills/chrome-debug/SKILL.md) skill | no | yes |
| [web-demo-record](skills/web-demo-record/SKILL.md) skill | no | yes |

Each skill states its platform in the `compatibility` field of its `SKILL.md` frontmatter.

Pick your platform, then continue with [install](#install).

### linux
| Dependency | Used by | Install |
|---|---|---|
| [linux dotfiles](../../../linux/README.md) | shell setup | see linux README |
| Node.js (nvm) | `npx` for the Playwright MCP server | [nvm](https://github.com/nvm-sh/nvm), then `nvm install 22` |
| SoX with PulseAudio format | voice mode (`rec` records the microphone through PulseAudio or PipeWire) | `sudo apt install sox libsox-fmt-pulse` |
| Google Chrome | Playwright MCP launches it | see below |

```bash
wget -P /tmp https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y /tmp/google-chrome-stable_current_amd64.deb
```

### wsl2
Claude Code runs in WSL2 (Ubuntu) and drives the Windows Chrome.

| Dependency | Where | Used by | Install |
|---|---|---|---|
| [WSL2 config](../../../wsl2/.wslconfig) | Windows | voice mode (WSLg audio), Playwright MCP (mirrored `localhost`) | see below |
| [wsl2 dotfiles](../../../wsl2/README.md) | WSL | `WINDOWS_HOME` and the `chrome-debug` alias from `.bash_aliases` | `cp wsl2/.bash_aliases ~` |
| Node.js (nvm) | WSL | `npx` for the Playwright MCP server | [nvm](https://github.com/nvm-sh/nvm), then `nvm install 22` |
| SoX with PulseAudio format | WSL | voice mode (`rec` records the microphone) | `sudo apt install sox libsox-fmt-pulse` |
| Google Chrome | Windows | Playwright MCP drives it over CDP | [google.com/chrome](https://www.google.com/chrome/) |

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
mkdir -p ~/.claude/hooks && cp ai/config/claude/hooks/tts.sh ~/.claude/hooks/
mkdir -p ~/.claude/skills && cp -r ai/config/claude/skills/chrome-debug ~/.claude/skills/  # WSL2 only
cp -r ai/config/claude/skills/web-demo-record ~/.claude/skills/  # WSL2 only
```

`settings.json` declares the marketplace and enables `ni@itsaspacestation`. Claude prompts to install it on the next start. To install by hand:
```
/plugin marketplace add itsaspacestation/claude-marketplace
/plugin install ni@itsaspacestation
```

## voice
Two independent features, each with its own setup:

| | Speech-to-text | Text-to-speech |
|---|---|---|
| Does | dictates the prompt | reads the reply aloud |
| Provided by | Claude Code voice mode (`/voice`) | [`hooks/tts.sh`](hooks/tts.sh) |
| Settings | `voice` in `settings.json` | `hooks` and `env` `CLAUDE_TTS_*` in `settings.json` |
| Audio | microphone, sent to Anthropic for transcription | speakers, synthesised locally |

Both run on Linux and WSL2 (Ubuntu). Audio goes through the desktop sound server: PipeWire or PulseAudio on Linux, WSLg on WSL2 (`guiApplications=true` in `.wslconfig`, the default; check `ls /mnt/wslg/PulseServer`).

### speech-to-text (voice mode)
Enabled in `settings.json` with `voice.mode: hold`: hold the key to talk, release to send the transcript to the prompt. Toggle it with `/voice`.

Needs SoX from the [system requirements](#system-requirements). Check that the microphone records, then plays back:
```bash
rec -c 1 /tmp/mic.wav trim 0 3 && play /tmp/mic.wav
```

### text-to-speech
[`hooks/tts.sh`](hooks/tts.sh) reads Claude's final reply aloud with [Piper](https://github.com/OHF-Voice/piper1-gpl) local neural voices. Nothing leaves the machine.

| Dependency | Where | Used by | Install |
|---|---|---|---|
| FFmpeg and jq | Linux, WSL | `ffplay` plays the WAV, `jq` reads the hook input | `sudo apt install -y ffmpeg jq` |
| uv | Linux, WSL | installs Piper in its own Python | [uv](https://docs.astral.sh/uv/getting-started/installation/) |
| Piper and voices | Linux, WSL | synthesises French and UK English | see below |

Install Piper (Python 3.12: no wheels yet for newer Python) and the voices:
```bash
uv tool install --python 3.12 piper-tts
~/.local/share/uv/tools/piper-tts/bin/python -m piper.download_voices \
  --data-dir ~/.local/share/piper fr_FR-siwis-medium en_GB-alba-medium
```

Other voices: [Piper voice samples](https://rhasspy.github.io/piper-samples/).

Check:
```bash
echo "Bonjour, le test est prêt." | piper -m ~/.local/share/piper/fr_FR-siwis-medium.onnx -f - | ffplay -autoexit -nodisp -loglevel error -
echo "Hello, the test is ready." | piper -m ~/.local/share/piper/en_GB-alba-medium.onnx -f - | ffplay -autoexit -nodisp -loglevel error -
```

`settings.json` registers three hooks:
- `Stop`: `tts.sh speak` reads the final reply of the turn, the text after the last tool call. It drops code blocks, links, and markdown, picks French or UK English by counting stop words, and plays in the background so Claude does not wait.
- `UserPromptSubmit`: `tts.sh prompt` cuts this session's speech when you send a new prompt, switches the session's mode, and marks the turn to be narrated.
- `PreToolUse`: `tts.sh tool` reads, in a narrated turn, the progress line Claude wrote before each tool, as that tool starts.

`tts.sh render "<text>" <file.wav>` writes a line to a WAV file with the same voice, without playing it, for the [web demo recording](#web-demo-recording).

`tts.sh say "<text>"` speaks a line with the same voices outside the hooks, for example a greeting during a recorded demo. A narrated turn tells Claude to speak only through it, never through another engine such as the Windows voice, so every line sounds the same.

Every session starts silent. Speech is per session: other Claude sessions stay silent and never cut it. Type in the session:

| Prompt | Effect in this session |
|---|---|
| any prompt containing `piper`, e.g. `piper, run the demo` | narrates this turn |
| `piper on` | narrates every turn |
| `piper demo` | narrates every turn for an audience: Claude introduces the scenario, says why each step matters, and says goodbye at the end |
| `piper off` (or `piper stop`) | silent again, and cuts the speech |

A command can open a longer prompt, e.g. `piper stop, continue`: the mode changes and the rest goes to Claude. A prompt that is only a command is handled by the hook and never reaches Claude, so it costs no tokens. Modes live in `~/.cache/claude-tts`, so they survive WSL and machine restarts: a resumed session (`claude --resume`) keeps its mode, a new one starts silent.

A narrated turn asks Claude to write one sentence of at most 15 words before each step, saying what it is doing or what it found, and to end with at most two short sentences. Each line reaches the transcript only once its tool starts, so it plays about 0.2 s into that tool, while the work runs. Lines queue instead of cutting each other, parallel tool calls read their shared line once, and a new prompt drops what is still queued.

The keyword is matched as a whole word anywhere in the prompt, typed or dictated. The hook tells Claude to ignore it, but a prompt about Piper itself also triggers it: change the word with `CLAUDE_TTS_KEYWORD`.

The hook stays silent when Piper, `ffplay`, or the voice is missing.

Settings, as environment variables (in `settings.json` `env` or the shell):

| Variable | Effect |
|---|---|
| `CLAUDE_TTS=0` | Turns it off in every session, keyword included. |
| `CLAUDE_TTS_KEYWORD` | The keyword, also used by the commands (default `piper`). |
| `CLAUDE_TTS_LANG` | Forces `fr` or `en` instead of detecting it. |
| `CLAUDE_TTS_VOICE_EN`, `CLAUDE_TTS_VOICE_FR` | Piper voice (default `en_GB-alba-medium`, `fr_FR-siwis-medium`). |
| `CLAUDE_TTS_VOICES_DIR` | Voice folder (default `~/.local/share/piper`). |
| `CLAUDE_TTS_LENGTH_SCALE` | Speech duration, lower is faster (default 1, the voice's own pace). |
| `CLAUDE_TTS_MAX_CHARS` | Longest text read aloud (default 1000). |

## browser testing (Playwright MCP)
MCP servers live in `~/.claude.json`, not in `settings.json`: register the server once per machine, for every project.

### linux
No need to start Chrome before a test, and no `chrome-debug`: the MCP server launches `google-chrome` itself, in a visible window, on the first browser action.
```bash
claude mcp add playwright -s user -- npx @playwright/mcp@latest --user-data-dir "$HOME/.chrome-pw"
```

`--user-data-dir` shares one persistent profile across projects, so sign-ins are kept between sessions. Without it, the default profile is per project (`~/.cache/ms-playwright/mcp-chrome-<workspace-hash>`). A profile serves one browser at a time: two Claude sessions testing at once conflict.

### wsl2
Claude drives the Windows Chrome over the Chrome DevTools Protocol (CDP), so tests run with the Windows fonts, company certificates, proxy, and SSO. Pointing Playwright at `chrome.exe` directly does not work from WSL: its pipe transport does not cross the WSL/Windows boundary.

```bash
claude mcp add playwright -s user -- npx @playwright/mcp@latest --cdp-endpoint http://localhost:9222
```

Before each test session, start Chrome, in one of three ways:
- in Claude, say "chrome debug" anywhere in the prompt, e.g. `chrome debug, run the BET-1937 demo`: the [chrome-debug skill](skills/chrome-debug/SKILL.md) starts it first;
- in Claude, type `/chrome-debug`;
- in a WSL shell, run `chrome-debug` (alias from [.bash_aliases](../../../wsl2/.bash_aliases)).

All three run [chrome-debug.sh](skills/chrome-debug/chrome-debug.sh). It does nothing when port 9222 already answers, otherwise starts Windows Chrome with:
- `--remote-debugging-port=9222`: the CDP endpoint the MCP server connects to.
- `--user-data-dir=%UserProfile%\.chrome-pw`: a dedicated profile. Chrome 136 and later refuse remote debugging on the default profile. Sign-ins are kept between launches.
- `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`, `--disable-background-timer-throttling`: keep the page rendering when the window is covered. Otherwise Playwright waits forever for elements to be stable.

Close that Chrome when done: while it runs, any local process can control it through port 9222.

### during a test
- Keep the Chrome window open, not minimised: a minimised window pauses rendering and blocks clicks.
- Sign in to the target sites yourself in that Chrome.
- Snapshots and screenshots go to `.playwright-mcp/` in the working directory: add it to `.gitignore` (global: `~/.config/git/ignore`).

## web demo recording
The [web-demo-record skill](skills/web-demo-record/SKILL.md) records a narrated video of a demo Claude drives in the debug Chrome (WSL2). Ask Claude to "record the demo", or type `/web-demo-record`.

- [screencast.mjs](skills/web-demo-record/screencast.mjs) records the page on show as frames over CDP, with Node's built-in WebSocket: no package to install. It follows a tab a link opens, and records the page only, never the address bar.
- Each narration line is spoken live with `tts.sh render` and `ffplay`, and logged with its time.
- [build.py](skills/web-demo-record/build.py) keeps only the windows from a narration line to the next cut, so Claude's thinking time between steps is left out. It mixes the lines in at their times and renders `demo.mp4` at 1x. Captions are burned in as short-form videos show them: up to four words, white in Ubuntu Sans Condensed ExtraBold, the spoken word in yellow. Piper gives no word timings, so each line is split at its pauses and the words share each part's time by length. `transcript.srt` keeps the full lines, under a name the video player does not load on top of the captions (`WEB_DEMO_CAPTIONS=off`: no burned-in captions, `demo.srt` instead). A silence of 5 s or more inside a window plays at ×4 or faster, up to ×16, so it lasts about 2.5 s, with a fast-forward badge (a dark pill, the sign and the factor) in the top-right corner. Each silence keeps 0.5 s at normal speed on both sides, and the narration never plays fast (`WEB_DEMO_FASTFORWARD=off`: every silence at normal speed).
- After a preview, `speed <factor>` writes a faster copy, with the subtitles kept in step.

Needs Node.js 22 or later, Python 3, FFmpeg, and [text-to-speech](#text-to-speech). Videos go to `Videos\web-demo` in the Windows home, or `WEB_DEMO_DIR`.
