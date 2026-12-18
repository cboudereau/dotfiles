---
name: web-demo-record
description: Record a narrated video of a web demo driven in the debug Chrome, with Piper narration mixed in and subtitles, then preview it and pick the speed. Use when the user asks to record a demo, make a demo video, record a walkthrough with the voice or TTS, or says "web demo record".
compatibility: "Linux under WSL2 only: it records the Windows Chrome that the chrome-debug skill starts, saves to the Windows Videos folder, and plays videos in the Windows player. Needs Node 22, Python 3, FFmpeg, and the Piper hook (hooks/tts.sh). Not for Linux without WSL, macOS, or native Windows."
allowed-tools: Bash(bash ~/.claude/skills/web-demo-record/web-demo-record.sh *)
---

# Web demo record

The script records the page on show in the debug Chrome, frame by frame, over the Chrome DevTools Protocol. Each narration line is spoken live by Piper, then mixed into the video at the moment it was spoken. Captions are burned in as short-form videos show them: up to four words at a time, white in a condensed extra-bold font, the spoken word in yellow. `transcript.srt` keeps the full lines; it is not named `demo.srt`, which a player would load and show on top of the captions. `WEB_DEMO_CAPTIONS=off` burns nothing and writes `demo.srt` instead. Only the windows between a `say` and the next `cut` reach the video, so the time you spend thinking between steps is left out. Inside a window, a silence of 5 s or more plays fast, at ×4 or faster so it lasts about 2.5 s, with a fast-forward badge in the top-right corner; the narration never plays fast. `WEB_DEMO_FASTFORWARD=off` keeps every silence at normal speed.

```bash
d=~/.claude/skills/web-demo-record/web-demo-record.sh
```

## Steps

1. Start the debug Chrome with the `chrome-debug` skill. Start the app the project's docs describe, only what does not run yet.
2. Write the script before recording: an introduction, one line per step, and a goodbye that says the demo is over. One or two sentences per line, in the user's language, saying why the step matters to the audience, not only what happens.
3. Show the first page in Chrome, then run `bash $d start <name>`. It prints the demo folder.
4. For each step:
   - `bash $d say "<line>"`: it returns as the voice starts, so the action runs while the line is spoken.
   - Do the step with the Playwright MCP tools.
   - `bash $d cut` once the result shows. Run `bash $d show 3` first when the audience needs longer to read it.
5. A link that opens a tab is followed by the recorder. After `browser_tabs` selects another tab, run `bash $d focus <part of its URL>`.
6. `bash $d say "<goodbye>"`, then `bash $d stop`. It renders `demo.mp4` and `transcript.srt` at 1x and prints the path, the length, and the number of lines.
7. Preview: run `bash $d open`, then ask the user which speed to keep: 1x, 1.25x, 1.5x, or another factor. They may also ask to record again.
8. For any speed other than 1x, run `bash $d speed <factor>`, then `bash $d open "demo x<factor>.mp4"`.
9. Once the user accepts the video, run `bash $d clean`: it keeps the videos and transcripts, and deletes the frames and the narration files.

## Rules

- Speak only through `say`. Never use another speech engine, such as the Windows voice: the video holds only the `say` lines, in the one Piper voice.
- Use test cards and fictitious guests only. The video records every field the page shows.
- The recorder captures the page only, never the address bar, but a URL or an ID shown on the page is recorded: keep secrets off the screen.
- Keep the Chrome window open, not minimised: a minimised window sends no frame.
- Never close the user's Chrome. Stop only the processes you started; `stop` ends the recorder.
- When the session's Piper hook narrates the turn too (`piper on` or `piper demo`), the user hears your progress lines live, but they never reach the video.

## When it fails

- "the debug Chrome does not answer": run the `chrome-debug` skill.
- "the recorder stopped" or "is not running": read `recorder.log` in the demo folder.
- "Piper could not render the line": `~/.claude/hooks/tts.sh` lacks the `render` command, or Piper or the voice is missing.
- "no frame was recorded": the window was minimised, or no tab was open.
