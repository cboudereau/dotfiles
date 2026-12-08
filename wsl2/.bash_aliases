. ~/.dotenv
. ~/.cloclo
WINDOWS_HOME=$(wslpath -au "$(cmd.exe /c "<nul set /p=%UserProfile%" 2>/dev/null)")
alias git="${WINDOWS_HOME}/bin/Git/bin/git.exe"
alias g="${WINDOWS_HOME}/bin/Git/bin/git.exe"
alias ssh='/mnt/c/Windows/System32/OpenSSH/ssh.exe'
alias pwsh='/mnt/c/Program\ Files/PowerShell/7/pwsh.exe'
alias d='docker'
alias dc='docker compose'
alias dcd='docker compose down --remove-orphans -v --rmi local'
alias dcu='docker compose down --remove-orphans -v --rmi local && docker compose up'
alias dctcpdump='bridge=$(docker network inspect -f json $(dc config --format json | jq -r ".networks.bridge.name") | jq -r ".[0].Id" | cut -c 1-12) && if [ -n "${bridge}" ]; then echo "running tcp dump on docker compose network bridge ${bridge}" && sudo tcpdump -i br-${bridge} -U -w - | tee ${bridge}.pcap | tcpdump -r -; else echo "bridge not found"; fi'
alias ddf='docker system df'
alias dsp='docker system prune -a -f --volumes'
alias k='kubectl'
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
alias k9s='/snap/k9s/current/bin/k9s --readonly'
alias c=claude

# Start Windows Chrome with remote debugging for the Playwright MCP server (see ai/config/claude/README.md)
chrome-debug() {
  "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe" \
    --remote-debugging-port=9222 \
    --user-data-dir="$(wslpath -w "$WINDOWS_HOME/.chrome-pw")" \
    --disable-backgrounding-occluded-windows \
    --disable-renderer-backgrounding \
    --disable-background-timer-throttling >/dev/null 2>&1 &
}

# Turn Claude Code text-to-speech off and on (see ai/config/claude/README.md)
alias tts-off='touch ~/.claude/tts-off'
alias tts-on='rm -f ~/.claude/tts-off'
