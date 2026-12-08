# Claude

Claude has the same issue as copilot since it does not check the input.

References:
 - [terminal config](https://code.claude.com/docs/en/terminal-config)
 - [plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)

This folder mirrors `~/.claude/`. Skills ship as the [ni plugin](https://github.com/itsaspacestation/natural-intelligence), installed from the [itsaspacestation marketplace](https://github.com/itsaspacestation/claude-marketplace) and loaded as `ni:<skill>`.

## install
```bash
cp ai/config/claude/{settings.json,statusline-command.sh} ~/.claude/
mkdir -p ~/.claude/hooks && cp ai/config/claude/hooks/tts.sh ~/.claude/hooks/
```

`settings.json` declares the marketplace and enables `ni@itsaspacestation`. Claude prompts to install it on the next start. To install by hand:
```
/plugin marketplace add itsaspacestation/claude-marketplace
/plugin install ni@itsaspacestation
```

## text-to-speech
Voice mode (`/voice`) is dictation only. [`hooks/tts.sh`](hooks/tts.sh) reads Claude's final reply aloud with [Piper](https://github.com/OHF-Voice/piper1-gpl) local neural voices. Nothing leaves the machine. Works on Linux and WSL2 (Ubuntu).

| Dependency | Where | Used by | Install |
|---|---|---|---|
| Audio server | Linux: PipeWire or PulseAudio. WSL2: WSLg (`guiApplications=true` in `.wslconfig`, the default) | `ffplay` plays the speech | Linux: desktop default. WSL2: included |
| FFmpeg and jq | Linux, WSL | `ffplay` plays the WAV, `jq` reads the hook input | `sudo apt install -y ffmpeg jq` |
| uv | Linux, WSL | installs Piper in its own Python | [uv](https://docs.astral.sh/uv/getting-started/installation/) |
| Piper and voices | Linux, WSL | synthesises French and UK English | see below |
| Dotfiles | Linux, WSL | `tts-on` and `tts-off` from `.bash_aliases` | `cp linux/.bash_aliases ~` or `cp wsl2/.bash_aliases ~` |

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

`settings.json` registers two hooks:
- `Stop`: `tts.sh speak` reads the final reply of the turn, the text after the last tool call. It drops code blocks, links, and markdown, picks French or UK English by counting stop words, and plays in the background so Claude does not wait.
- `UserPromptSubmit`: `tts.sh stop` cuts the speech when you send a new prompt.

Turn it off and on at runtime, from any shell:
```bash
tts-off
tts-on
```

The hook stays silent when Piper, `ffplay`, or the voice is missing.

Settings, as environment variables (in `settings.json` `env` or the shell):

| Variable | Effect |
|---|---|
| `CLAUDE_TTS=0` | Turns it off. At runtime: `tts-off`. |
| `CLAUDE_TTS_LANG` | Forces `fr` or `en` instead of detecting it. |
| `CLAUDE_TTS_VOICE_EN`, `CLAUDE_TTS_VOICE_FR` | Piper voice (default `en_GB-alba-medium`, `fr_FR-siwis-medium`). |
| `CLAUDE_TTS_VOICES_DIR` | Voice folder (default `~/.local/share/piper`). |
| `CLAUDE_TTS_LENGTH_SCALE` | Speech duration, lower is faster (default 0.9). |
| `CLAUDE_TTS_MAX_CHARS` | Longest text read aloud (default 1000). |
