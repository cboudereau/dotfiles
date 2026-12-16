#!/usr/bin/env bash
# Records a narrated web demo from the debug Chrome: the page as video, each narration line spoken
# live by Piper and mixed into the video, subtitles from the same lines.
#   web-demo-record.sh start NAME    starts recording the tab on show, in a new demo folder
#   web-demo-record.sh say TEXT      speaks TEXT now and opens a window of the video; returns at once
#   web-demo-record.sh cut           closes the window: what follows, until the next say, is left out
#   web-demo-record.sh show SECONDS  records SECONDS more with no narration, then cuts
#   web-demo-record.sh focus TEXT    records the tab whose URL contains TEXT, and brings it to the front
#   web-demo-record.sh stop          waits for the speech, stops recording, renders demo.mp4 at 1x
#   web-demo-record.sh open [FILE]   plays the video (default demo.mp4) in the Windows player
#   web-demo-record.sh speed FACTOR  writes "demo x<FACTOR>.mp4" from demo.mp4, subtitles kept in step
#   web-demo-record.sh clean         deletes the frames and the narration files, keeps the videos
#   web-demo-record.sh status        the demo folder, and whether the recorder runs
# Settings (environment):
#   WEB_DEMO_DIR    where demo folders go (default the Windows Videos\web-demo on WSL2, ~/Videos/web-demo)
#   WEB_DEMO_CDP    the debug Chrome (default http://localhost:9222)
#   WEB_DEMO_TTS    the speech script (default ~/.claude/hooks/tts.sh), which needs its render command
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state="${XDG_CACHE_HOME:-$HOME/.cache}/web-demo-record"
mkdir -p "$state"
cdp=${WEB_DEMO_CDP:-http://localhost:9222}
tts=${WEB_DEMO_TTS:-$HOME/.claude/hooks/tts.sh}

die() { echo "web-demo-record: $*" >&2; exit 1; }
now() { date +%s.%N | cut -c1-14; }
start_time() { awk '{print $22}' "/proc/$1/stat" 2>/dev/null; }

# True while the process in the file runs: the file holds its ID and start time, as IDs get reused.
alive() {
  local pid start
  [ -s "$1" ] && read -r pid start <"$1" || return 1
  [ -n "$start" ] && [ "$(start_time "$pid")" = "$start" ]
}

demo() {
  local dir
  dir=$(cat "$state/current" 2>/dev/null) || die "no demo: run start NAME first"
  [ -d "$dir" ] || die "the demo folder is gone: $dir"
  printf '%s' "$dir"
}

default_root() {
  local home
  # set /p ends with error level 1 even when it prints the folder.
  home=$(cmd.exe /c "<nul set /p=%UserProfile%" 2>/dev/null || true)
  if [ -n "$home" ]; then
    printf '%s/Videos/web-demo' "$(wslpath -au "$home")"
  else
    printf '%s/Videos/web-demo' "$HOME"
  fi
}

wait_speech() {
  local dir=$1
  while alive "$dir/speech.pid"; do sleep 0.1; done
}

case "${1:-}" in
  start)
    name=${2:?usage: start NAME}
    curl -sf "$cdp/json/version" >/dev/null || die "the debug Chrome does not answer on $cdp: run the chrome-debug skill"
    if dir=$(cat "$state/current" 2>/dev/null) && alive "$dir/recorder.pid"; then
      die "a recording runs already in $dir: stop it first"
    fi
    root=${WEB_DEMO_DIR:-$(default_root)}
    dir="$root/$(date +%Y-%m-%d_%H%M)_$(tr -cs '[:alnum:]-' '-' <<<"$name" | sed 's/-*$//')"
    mkdir -p "$dir/narration"
    : >"$dir/events.tsv"
    setsid node "$here/screencast.mjs" "$dir" "$cdp" >"$dir/recorder.log" 2>&1 </dev/null &
    echo "$! $(start_time $!)" >"$dir/recorder.pid"
    printf '%s' "$dir" >"$state/current"
    for _ in $(seq 1 50); do
      [ -s "$dir/frames.tsv" ] && break
      alive "$dir/recorder.pid" || die "the recorder stopped: $(cat "$dir/recorder.log")"
      sleep 0.1
    done
    [ -s "$dir/frames.tsv" ] || echo "web-demo-record: no frame yet; the first change of the page starts the video" >&2
    echo "$dir"
    ;;
  say)
    text=${2:?usage: say TEXT}
    dir=$(demo)
    alive "$dir/recorder.pid" || die "the recorder is not running: see $dir/recorder.log"
    n=$(($(find "$dir/narration" -name '*.wav' | wc -l) + 1))
    wav="narration/$(printf '%03d' "$n").wav"
    bash "$tts" render "$text" "$dir/$wav" && [ -s "$dir/$wav" ] || die "Piper could not render the line: check tts.sh and the voices"
    duration=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$dir/$wav")
    wait_speech "$dir"
    printf '%s\tsay\t%s\t%s\t%s\n' "$(now)" "$duration" "$wav" "$(printf '%s' "$text" | tr '\t\n' '  ')" >>"$dir/events.tsv"
    setsid ffplay -autoexit -nodisp -loglevel quiet "$dir/$wav" >/dev/null 2>&1 </dev/null &
    echo "$! $(start_time $!)" >"$dir/speech.pid"
    echo "speaking ${duration%.*} s"
    ;;
  cut)
    dir=$(demo)
    printf '%s\tcut\n' "$(now)" >>"$dir/events.tsv"
    ;;
  show)
    seconds=${2:?usage: show SECONDS}
    dir=$(demo)
    printf '%s\topen\n' "$(now)" >>"$dir/events.tsv"
    sleep "$seconds"
    printf '%s\tcut\n' "$(now)" >>"$dir/events.tsv"
    ;;
  focus)
    dir=$(demo)
    printf '%s' "${2:?usage: focus URL_TEXT}" >"$dir/focus"
    sleep 0.6
    [ -e "$dir/focus" ] && die "the recorder did not take the focus request"
    tail -n 1 "$dir/recorder.log" 2>/dev/null | grep -q 'no tab whose URL' && die "$(tail -n 1 "$dir/recorder.log")"
    echo "recording the tab with $2"
    ;;
  stop)
    dir=$(demo)
    wait_speech "$dir"
    sleep 0.5
    printf '%s\tstop\n' "$(now)" >>"$dir/events.tsv"
    if alive "$dir/recorder.pid"; then kill -TERM "$(cut -d' ' -f1 "$dir/recorder.pid")"; fi
    rm -f "$dir/recorder.pid"
    python3 "$here/build.py" render "$dir"
    ;;
  open)
    dir=$(demo)
    file="$dir/${2:-demo.mp4}"
    [ -f "$file" ] || die "no video $file"
    explorer.exe "$(wslpath -w "$file")" || true
    ;;
  speed)
    dir=$(demo)
    python3 "$here/build.py" speed "$dir" "${2:?usage: speed FACTOR}"
    ;;
  clean)
    dir=$(demo)
    alive "$dir/recorder.pid" && die "the recorder still runs: stop it first"
    rm -rf "$dir/frames" "$dir/narration" "$dir/frames.tsv" "$dir/frames.txt" "$dir/events.tsv" \
      "$dir/recorder.log" "$dir/speech.pid" "$dir/focus" "$dir/demo.ass"
    rm -f "$state/current"
    ls "$dir"
    ;;
  status)
    dir=$(demo)
    running=no
    alive "$dir/recorder.pid" && running=yes
    echo "$dir"
    echo "recorder running: $running, frames: $(wc -l <"$dir/frames.tsv" 2>/dev/null || echo 0), narration lines: $(grep -c $'\tsay\t' "$dir/events.tsv" || true)"
    ;;
  *)
    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
