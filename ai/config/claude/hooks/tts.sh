#!/usr/bin/env bash
# Text-to-speech for Claude Code on Linux and WSL2, with Piper local neural voices.
#   tts.sh speak   Stop hook: reads the final reply of the turn aloud, in French or UK English.
#   tts.sh prompt  UserPromptSubmit hook: cuts this session's speech, switches its mode, and marks
#                  the turn to be read.
#   tts.sh tool    PreToolUse hook: in a narrated turn, reads each progress line Claude writes
#                  before a tool call, as the tool starts, so the work is narrated while it runs.
#   tts.sh say TEXT  speaks TEXT with the same Piper voices, for Claude or a script outside the
#                  hooks: the one speech engine, so every line sounds the same.
#   tts.sh render TEXT FILE  writes TEXT to the WAV FILE with the same voices and pace, without
#                  playing it, for a recorded demo.
# Each session is silent until a prompt asks, and a mode only applies to its own session:
#   "piper ..."    any prompt containing the keyword: narrates this turn
#   "piper on"     narrates every turn of this session
#   "piper demo"   narrates every turn for an audience: Claude introduces the scenario, says why
#                  each step matters, and says goodbye at the end
#   "piper off"    back to silent (also "piper stop")
# A command may start a longer prompt ("piper stop, continue"): the rest goes to Claude. A prompt
# that is only a command is handled here and never reaches Claude.
# Settings (environment):
#   CLAUDE_TTS=0                 turns it off in every session
#   CLAUDE_TTS_KEYWORD           the keyword (default piper, any case)
#   CLAUDE_TTS_LANG              forces the language (fr or en); detected per reply otherwise
#   CLAUDE_TTS_VOICE_EN/_FR      Piper voice (default en_GB-alba-medium, fr_FR-siwis-medium)
#   CLAUDE_TTS_VOICES_DIR        where the voices live (default ~/.local/share/piper)
#   CLAUDE_TTS_LENGTH_SCALE      speech duration, lower is faster (default 1, the voice's own pace)
#   CLAUDE_TTS_MAX_CHARS         longest text read aloud (default 1000)
set -u

# Not $XDG_RUNTIME_DIR: systemd deletes it when the last login session closes, modes included.
run_dir="${XDG_CACHE_HOME:-$HOME/.cache}/claude-tts"
mkdir -p "$run_dir"
# The hooks pass their event on stdin; say takes its text as an argument and reads nothing.
if [ "${1:-}" = say ] || [ "${1:-}" = render ]; then input='{"session_id": "say"}'; else input=$(cat); fi
session=$(jq -r '.session_id // "default"' <<<"$input" 2>/dev/null)
pid_file="$run_dir/claude-tts-pid-$session"
mode_file="$run_dir/claude-tts-mode-$session"
once_file="$run_dir/claude-tts-once-$session"
said_file="$run_dir/claude-tts-said-$session"
gen_file="$run_dir/claude-tts-gen-$session"
lock_file="$run_dir/claude-tts-lock-$session"
narrate_file="$run_dir/claude-tts-narrate-$session"

# Process start time, in clock ticks since boot.
start_time() {
  awk '{print $22}' "/proc/$1/stat" 2>/dev/null
}

# True while this session's speech plays. The file holds the ID and its start time: the file
# outlives a reboot, and the ID may then belong to another process.
speaking() {
  local pid start
  [ -s "$pid_file" ] && read -r pid start <"$pid_file" || return 1
  [ -n "$start" ] && [ "$(start_time "$pid")" = "$start" ]
}

# The speech runs in its own process group, so killing the group stops both Piper and the player.
stop_speech() {
  speaking && kill -- -"$(cut -d' ' -f1 "$pid_file")" 2>/dev/null
  rm -f "$pid_file"
}

# Final reply of the turn: assistant text written after the last user or tool-result entry.
last_reply() {
  local input=$1 msg transcript
  msg=$(jq -r '.last_assistant_message // empty' <<<"$input")
  if [ -n "$msg" ]; then printf '%s' "$msg"; return; fi
  transcript=$(jq -r '.transcript_path // empty' <<<"$input")
  [ -f "$transcript" ] || return
  jq -rs 'reduce .[] as $e ([];
      if $e.type == "user" then []
      elif $e.type == "assistant" then . + [$e.message.content[]? | select(.type == "text") | .text]
      else . end) | join("\n")' "$transcript"
}

# Assistant text written in this turn before the tool call with the given id.
text_before_tool() {
  jq -rs --arg id "$2" 'reduce .[] as $e ({text: [], done: false};
      if .done then .
      elif $e.type == "assistant" and any($e.message.content[]?; .id? == $id) then .done = true
      elif $e.type == "user" then .text = []
      elif $e.type == "assistant" then .text += [$e.message.content[]? | select(.type == "text") | .text]
      else . end) | .text | join("\n")' "$1"
}

# Drops code blocks, links, and markdown markup so the voice reads prose only.
to_speech() {
  sed -E '/^[[:space:]]*```/,/^[[:space:]]*```/d' \
    | sed -E 's/\[([^]]*)\]\([^)]*\)/\1/g; s#https?://[^[:space:])]+#link#g; s/[`*_#>|]//g; s/^[[:space:]]*[-+][[:space:]]+//' \
    | tr -s '[:space:]' ' ' \
    | cut -c "1-${CLAUDE_TTS_MAX_CHARS:-1000}"
}

# fr when French stop words outnumber English ones, en otherwise.
detect_lang() {
  local fr en
  fr=$(grep -oiwE 'le|la|les|des|du|une|est|et|pour|que|qui|pas|avec|dans|sur|cette|vous|je|il|sont|ou|mais' <<<"$1" | wc -l)
  en=$(grep -oiwE 'the|and|is|are|to|of|for|that|with|this|it|you|in|not|be|was|or|but' <<<"$1" | wc -l)
  if [ "$fr" -gt "$en" ]; then echo fr; else echo en; fi
}

# The Piper model for the text's language; fails when the voice is missing.
model_for() {
  local voice
  if [ "${CLAUDE_TTS_LANG:-$(detect_lang "$1")}" = fr ]; then
    voice=${CLAUDE_TTS_VOICE_FR:-fr_FR-siwis-medium}
  else
    voice=${CLAUDE_TTS_VOICE_EN:-en_GB-alba-medium}
  fi
  model="${CLAUDE_TTS_VOICES_DIR:-$HOME/.local/share/piper}/$voice.onnx"
  [ -f "$model" ] && printf '%s' "$model"
}

# Speaks the text in the background, after the speech already playing in this session. A new
# prompt changes the generation, so lines still queued from the previous turn are dropped.
say() {
  local text=$1 model gen scale=${CLAUDE_TTS_LENGTH_SCALE:-1}
  command -v piper >/dev/null && command -v ffplay >/dev/null || return
  [ -n "${text// /}" ] || return
  model=$(model_for "$text") || return
  gen=$(cat "$gen_file" 2>/dev/null)
  (
    exec 9>"$lock_file"
    flock -w 60 9 || exit 0
    while speaking; do sleep 0.2; done
    [ "$(cat "$gen_file" 2>/dev/null)" = "$gen" ] || exit 0
    # Its own process group, so the next prompt stops both Piper and the player at once.
    printf '%s' "$text" | setsid bash -c '
      piper -m "$1" --length-scale "$2" -f - 2>/dev/null | ffplay -autoexit -nodisp -loglevel quiet - 2>/dev/null' \
      _ "$model" "$scale" >/dev/null 2>&1 9>&- &
    echo "$! $(start_time $!)" >"$pid_file"
  ) >/dev/null 2>&1 </dev/null &
}

case "${1:-speak}" in
  prompt)
    date +%s%N >"$gen_file"
    stop_speech
    rm -f "$once_file" "$said_file" "$narrate_file"
    [ "${CLAUDE_TTS:-1}" = 0 ] && exit 0
    keyword=$(tr '[:upper:]' '[:lower:]' <<<"${CLAUDE_TTS_KEYWORD:-piper}")
    prompt=$(jq -r '.prompt // empty' <<<"$input")
    # Mode commands open the prompt, any case, punctuation ignored.
    words=$(tr '[:upper:]' '[:lower:]' <<<"$prompt" | tr -d '[:punct:]' | tr -s '[:space:]' ' ' | sed -E 's/^ //; s/ $//')
    case "$words" in
      "$keyword on" | "$keyword on "*)
        echo on >"$mode_file"; command=on; reason="Piper narrates every turn in this session." ;;
      "$keyword demo" | "$keyword demo "*)
        echo demo >"$mode_file"; command=demo; reason="Piper narrates every turn as a demo in this session." ;;
      "$keyword off" | "$keyword off "* | "$keyword stop" | "$keyword stop "*)
        rm -f "$mode_file"; command=off; reason="Piper is silent in this session." ;;
      *) command= ;;
    esac
    # A prompt that is only a command never reaches Claude.
    if [ -n "$command" ] && [ "$(wc -w <<<"$words")" -eq 2 ]; then
      jq -n --arg r "$reason" '{decision: "block", reason: $r}'
      exit 0
    fi
    [ "$command" = off ] && exit 0
    mode=$(cat "$mode_file" 2>/dev/null)
    if [ -n "$mode" ] || grep -qiw -- "$keyword" <<<"$prompt"; then
      touch "$once_file" "$narrate_file"
      demo=
      [ "$mode" = demo ] && demo=" This is a recorded demo for an audience. Before the first step, introduce the scenario in one or two sentences. At each step, say why it matters to the audience, not only what you do. When the demo is finished, say goodbye and say that the demo is over."
      jq -n --arg k "$keyword" --arg d "$demo" '{hookSpecificOutput: {hookEventName: "UserPromptSubmit",
        additionalContext: "A text-to-speech hook narrates this turn: as each tool call starts, it reads aloud the text you wrote just before it, then your final answer. Before the first tool call and at each new step, write one plain sentence of at most 15 words saying what you are doing or what you found. End with a final answer of at most two short sentences. The word \"\($k)\" in the prompt only asks for this narration: ignore it. To speak a line outside this narration, run `bash ~/.claude/hooks/tts.sh say \"<text>\"`; never use another speech engine, such as the Windows voice.\($d)"}}'
    fi
    ;;
  tool)
    [ -e "$narrate_file" ] || exit 0
    transcript=$(jq -r '.transcript_path // empty' <<<"$input")
    tool_id=$(jq -r '.tool_use_id // empty' <<<"$input")
    [ -f "$transcript" ] && [ -n "$tool_id" ] || exit 0
    # The text reaches the transcript after this hook returns: wait for it in the background.
    # Parallel tool calls share the same text: the checksum makes it play once.
    (
      for _ in $(seq 1 "${CLAUDE_TTS_INTRO_WAIT:-100}"); do
        if grep -qF "$tool_id" "$transcript"; then
          text=$(text_before_tool "$transcript" "$tool_id" | to_speech)
          sum=$(printf '%s' "$text" | md5sum)
          exec 8>"$lock_file.said"
          flock 8
          [ "$sum" = "$(cat "$said_file" 2>/dev/null)" ] && break
          echo "$sum" >"$said_file"
          say "$text"
          break
        fi
        sleep 0.1
      done
    ) >/dev/null 2>&1 </dev/null &
    ;;
  say)
    [ "${CLAUDE_TTS:-1}" = 0 ] && exit 0
    say "$(printf '%s' "${2:-}" | to_speech)"
    ;;
  render)
    # An explicit request, so CLAUDE_TTS=0 does not silence it; fails when Piper or the voice is missing.
    text=$(printf '%s' "${2:-}" | to_speech)
    [ -n "${text// /}" ] && [ -n "${3:-}" ] && command -v piper >/dev/null || exit 1
    model=$(model_for "$text") || exit 1
    printf '%s' "$text" | piper -m "$model" --length-scale "${CLAUDE_TTS_LENGTH_SCALE:-1}" -f "$3" 2>/dev/null || exit 1
    ;;
  speak)
    [ "${CLAUDE_TTS:-1}" = 0 ] && exit 0
    [ -e "$once_file" ] || exit 0
    rm -f "$once_file"
    say "$(last_reply "$input" | to_speech)"
    ;;
esac
exit 0
