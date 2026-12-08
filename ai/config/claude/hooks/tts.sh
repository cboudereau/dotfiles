#!/usr/bin/env bash
# Text-to-speech for Claude Code on Linux and WSL2, with Piper local neural voices.
#   tts.sh speak   Stop hook: reads the final reply of the turn aloud, in French or UK English.
#   tts.sh prompt  UserPromptSubmit hook: cuts the current speech, and marks the turn to be read
#                  when the prompt contains the keyword, even while automatic speech is off.
# Settings (environment):
#   CLAUDE_TTS=0                 turns it off, keyword included
#   ~/.claude/tts-off            turns automatic speech off: only prompts with the keyword are read
#   CLAUDE_TTS_KEYWORD           word that asks for one reply to be read (default piper, any case)
#   CLAUDE_TTS_LANG              forces the language (fr or en); detected per reply otherwise
#   CLAUDE_TTS_VOICE_EN/_FR      Piper voice (default en_GB-alba-medium, fr_FR-siwis-medium)
#   CLAUDE_TTS_VOICES_DIR        where the voices live (default ~/.local/share/piper)
#   CLAUDE_TTS_LENGTH_SCALE      speech duration, lower is faster (default 0.9)
#   CLAUDE_TTS_MAX_CHARS         longest text read aloud (default 1000)
set -u

run_dir="${XDG_RUNTIME_DIR:-/tmp}"
pid_file="$run_dir/claude-tts.pid"
input=$(cat)
session=$(jq -r '.session_id // "default"' <<<"$input" 2>/dev/null)
once_file="$run_dir/claude-tts-once-$session"

# The speech runs in its own process group, so killing the group stops both Piper and the player.
stop_speech() {
  [ -s "$pid_file" ] && kill -- -"$(cat "$pid_file")" 2>/dev/null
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

case "${1:-speak}" in
  prompt)
    stop_speech
    rm -f "$once_file"
    keyword=${CLAUDE_TTS_KEYWORD:-piper}
    jq -r '.prompt // empty' <<<"$input" | grep -qiw -- "$keyword" || exit 0
    touch "$once_file"
    jq -n --arg k "$keyword" '{hookSpecificOutput: {hookEventName: "UserPromptSubmit",
      additionalContext: "The word \"\($k)\" in this prompt may only be a request to read the reply aloud with a text-to-speech hook. When it is, ignore it and answer the rest of the prompt."}}'
    ;;
  speak)
    [ "${CLAUDE_TTS:-1}" = 0 ] && exit 0
    if [ -e "$once_file" ]; then rm -f "$once_file"; elif [ -e ~/.claude/tts-off ]; then exit 0; fi
    command -v piper >/dev/null && command -v ffplay >/dev/null || exit 0
    text=$(last_reply "$input" | to_speech)
    [ -n "${text// /}" ] || exit 0
    if [ "${CLAUDE_TTS_LANG:-$(detect_lang "$text")}" = fr ]; then
      voice=${CLAUDE_TTS_VOICE_FR:-fr_FR-siwis-medium}
    else
      voice=${CLAUDE_TTS_VOICE_EN:-en_GB-alba-medium}
    fi
    model="${CLAUDE_TTS_VOICES_DIR:-$HOME/.local/share/piper}/$voice.onnx"
    [ -f "$model" ] || exit 0
    stop_speech
    # Detached in a new session so Claude does not wait for the speech to end.
    printf '%s' "$text" | setsid bash -c '
      piper -m "$1" --length-scale "$2" -f - 2>/dev/null | ffplay -autoexit -nodisp -loglevel quiet - 2>/dev/null' \
      _ "$model" "${CLAUDE_TTS_LENGTH_SCALE:-0.9}" >/dev/null 2>&1 &
    echo $! >"$pid_file"
    ;;
esac
exit 0
