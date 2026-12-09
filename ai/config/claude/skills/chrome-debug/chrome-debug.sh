#!/usr/bin/env bash
# Starts Windows Chrome from WSL2 with remote debugging, for the Playwright MCP server over CDP.
# Does nothing when the debugging port already answers. Needs networkingMode=mirrored in .wslconfig.
#   CHROME_DEBUG_PORT   debugging port (default 9222)
set -eu

port=${CHROME_DEBUG_PORT:-9222}
chrome="/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"

answers() {
  curl -fsS --max-time 2 "http://localhost:$port/json/version" >/dev/null 2>&1
}

if answers; then
  echo "Chrome debug already running on localhost:$port"
  exit 0
fi
[ -x "$chrome" ] || { echo "Chrome not found: $chrome" >&2; exit 1; }

# cmd.exe warns about UNC paths when started from a WSL directory.
windows_home=$(cd /mnt/c && wslpath -au "$(cmd.exe /c "<nul set /p=%UserProfile%" 2>/dev/null)")

# --user-data-dir: Chrome 136 and later refuse remote debugging on the default profile.
# The three --disable flags keep rendering when the window is covered, or Playwright waits forever.
"$chrome" \
  --remote-debugging-port="$port" \
  --user-data-dir="$(wslpath -w "$windows_home/.chrome-pw")" \
  --disable-backgrounding-occluded-windows \
  --disable-renderer-backgrounding \
  --disable-background-timer-throttling >/dev/null 2>&1 &

for _ in $(seq 1 30); do
  if answers; then
    echo "Chrome debug started on localhost:$port"
    exit 0
  fi
  sleep 0.5
done
echo "Chrome started, but localhost:$port does not answer: check networkingMode=mirrored in .wslconfig" >&2
exit 1
