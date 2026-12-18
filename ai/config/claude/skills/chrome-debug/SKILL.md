---
name: chrome-debug
description: Start the Windows Chrome with remote debugging on localhost:9222 from WSL2, for the Playwright MCP server over CDP. Use when the user says "chrome debug" or "debug Chrome", asks to start, open, or restart the debug Chrome, or before a Playwright browser action on WSL2 when localhost:9222 does not answer.
compatibility: "Linux under WSL2 only, on Windows 11 22H2 or later with networkingMode=mirrored in .wslconfig. It starts the Windows Chrome: not for Linux without WSL, macOS, or native Windows."
allowed-tools: Bash(bash ~/.claude/skills/chrome-debug/chrome-debug.sh)
---

# Chrome debug (WSL2)

Run:
```bash
bash ~/.claude/skills/chrome-debug/chrome-debug.sh
```

It prints one line: Chrome already running, or started. Either way the Playwright MCP server can connect to `http://localhost:9222`. Report that line in one sentence, then go on with the rest of the request.

On failure:
- "Chrome not found": Chrome is not installed in Windows. Tell the user; do not install it.
- "does not answer": WSL is not in mirrored networking. Point to `networkingMode=mirrored` in `%UserProfile%\.wslconfig`, then `wsl --shutdown` from PowerShell. Do not run it: it stops every WSL session, this one included.

Never start `chrome.exe` another way, and never close the user's Chrome: they may be signed in and testing in it.
