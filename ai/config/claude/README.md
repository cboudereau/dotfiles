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

| Dependency | Where | Used by | Install |
|---|---|---|---|
| SoX with PulseAudio format | Linux, WSL | `rec` records the microphone | `sudo apt install -y sox libsox-fmt-pulse` |

Check that the microphone records, then plays back:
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
- `UserPromptSubmit`: `tts.sh prompt` cuts the speech when you send a new prompt, and marks the turn to be read when the prompt contains `piper`.

Two modes, switched at runtime from any shell:
```bash
tts-on    # automatic: reads every reply
tts-off   # on demand: reads only the reply to a prompt containing "piper", e.g. "piper, summarise this"
```

The keyword is matched as a whole word, in any case, anywhere in the prompt (typed or dictated). It reads that one reply; the next prompt cuts it. The hook tells Claude to ignore the keyword, but a prompt about Piper itself also triggers it: change the word with `CLAUDE_TTS_KEYWORD`.

The hook stays silent when Piper, `ffplay`, or the voice is missing.

Settings, as environment variables (in `settings.json` `env` or the shell):

| Variable | Effect |
|---|---|
| `CLAUDE_TTS=0` | Turns it off entirely, keyword included. |
| `CLAUDE_TTS_KEYWORD` | Word that asks for one reply to be read (default `piper`). |
| `CLAUDE_TTS_LANG` | Forces `fr` or `en` instead of detecting it. |
| `CLAUDE_TTS_VOICE_EN`, `CLAUDE_TTS_VOICE_FR` | Piper voice (default `en_GB-alba-medium`, `fr_FR-siwis-medium`). |
| `CLAUDE_TTS_VOICES_DIR` | Voice folder (default `~/.local/share/piper`). |
| `CLAUDE_TTS_LENGTH_SCALE` | Speech duration, lower is faster (default 0.9). |
| `CLAUDE_TTS_MAX_CHARS` | Longest text read aloud (default 1000). |
