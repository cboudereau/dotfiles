#!/usr/bin/env python3
"""Turns a recorded web demo into a video with its narration and subtitles.

  build.py render DIR          DIR/demo.mp4 and its transcript, at 1x
  build.py speed DIR FACTOR    DIR/demo x<FACTOR>.mp4 and its transcript, from DIR/demo.mp4

render reads DIR/frames.tsv (written by screencast.mjs) and DIR/events.tsv (written by
web-demo-record.sh). The video keeps only the windows that open at a narration line (or a show) and
close at the next cut: the time the agent spends thinking between steps is left out. A window never
closes before its speech ends.

Captions are burned in the way short-form videos show them: a phrase at a time on up to two lines,
white and bold, the word being spoken in white on a red box. Piper gives no word timings, so each
line is split at its pauses (found with silencedetect) and the words of each part share its time by
length. DIR/transcript.srt holds the full lines: not demo.srt, which a player loads beside demo.mp4
and shows on top of the burned-in captions. For the same reason the captions file is captions.ass,
deleted once burned in. WEB_DEMO_CAPTIONS=off burns nothing and writes demo.srt instead, also muxed
as a subtitle track.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TAIL = 0.6  # seconds kept after the last word of a window when the cut came earlier
FPS = 30
CHUNK_WORDS = 6  # most words on screen at once
# Two layers draw the same phrase at the same place: Text in white with a thin dark outline, legible on
# a white page; Box draws only the spoken word, on an opaque red box (BorderStyle 3); the rest of the
# phrase keeps its place with transparent text and no box (border 0). Colours are in ASS order, alpha-blue-green-red: the box is #E0302A.
ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Text,Ubuntu Sans,68,&H00FFFFFF,&H00FFFFFF,&H00202020,&H80000000,-1,0,0,0,100,100,0,0,1,3,2,2,460,460,120,1
Style: Box,Ubuntu Sans,68,&H00FFFFFF,&H00FFFFFF,&H002A30E0,&H00000000,-1,0,0,0,100,100,0,0,3,7,0,2,460,460,120,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def read_tsv(path):
    if not path.exists():
        return []
    return [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line]


def windows_and_lines(events):
    """The recorded windows [(start, end)] and the narration lines [(time, duration, wav, text)]."""
    windows, lines, opened, speech_end = [], [], None, 0.0
    for event in events:
        at, kind = float(event[0]), event[1]
        if kind in ("say", "open") and opened is None:
            opened = at
        if kind == "say":
            duration = float(event[2])
            lines.append((at, duration, event[3], event[4]))
            speech_end = max(speech_end, at + duration)
        if kind in ("cut", "stop") and opened is not None:
            windows.append((opened, max(at, speech_end + TAIL if speech_end > opened else at)))
            opened = None
    # Windows that overlap after the speech extension merge.
    merged = []
    for start, end in windows:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged, lines


def to_output(at, windows):
    """The time in the video of a moment of the recording; None when it was cut out."""
    elapsed = 0.0
    for start, end in windows:
        if start <= at <= end:
            return elapsed + at - start
        elapsed += end - start
    return None


def srt_time(seconds):
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write_srt(path, cues):
    blocks = [f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n" for n, (a, b, text) in enumerate(cues, 1)]
    path.write_text("\n".join(blocks), encoding="utf-8")


def speech_parts(wav):
    """The spans of a WAV where Piper speaks, between its pauses."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "silencedetect=noise=-35dB:d=0.12",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    h, m, sec = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log).groups()
    duration = int(h) * 3600 + int(m) * 60 + float(sec)
    marks = [(kind, float(at)) for kind, at in re.findall(r"silence_(start|end): ([\d.]+)", log)]
    parts, speaking_from = [], 0.0
    for kind, at in marks:
        if kind == "start" and at > speaking_from:
            parts.append((speaking_from, at))
        elif kind == "end":
            speaking_from = at
    if speaking_from < duration and (not marks or marks[-1][0] == "end"):
        parts.append((speaking_from, duration))
    return [(a, b) for a, b in parts if b - a > 0.05] or [(0.0, duration)]


def word_times(text, wav):
    """[(start, end, word)] within the line: each phrase gets a span of speech, its words share it by length."""
    phrases = [p.split() for p in re.findall(r"[^,.;:!?]+[,.;:!?]*", text) if p.split()]
    parts = speech_parts(wav)
    # More pauses than phrases: close the shortest pauses first.
    while len(parts) > len(phrases) > 0:
        gap = min(range(len(parts) - 1), key=lambda i: parts[i + 1][0] - parts[i][1])
        parts[gap:gap + 2] = [(parts[gap][0], parts[gap + 1][1])]
    if len(parts) != len(phrases):
        phrases, parts = [[w for p in phrases for w in p]], [(parts[0][0], parts[-1][1])]
    times = []
    for words, (start, end) in zip(phrases, parts):
        weights = [len(w) + 2 for w in words]
        at = start
        for word, weight in zip(words, weights):
            step = (end - start) * weight / sum(weights)
            times.append((at, at + step, word))
            at += step
    return times


def ass_time(seconds):
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def ass_events(line_start, times, line_end):
    """Per word: its phrase on screen, and the word itself on the red box. Times are within the line."""
    clean = lambda w: w.replace("\\", "").replace("{", "(").replace("}", ")")
    # Phrases end at punctuation. Short ones join while they fit and no sentence ends between them;
    # long ones split into equal parts, so no part is left with one or two words.
    phrases, phrase = [], []
    for item in times:
        phrase.append(item)
        if re.search(r"[,.;:!?]$", item[2]):
            phrases.append(phrase)
            phrase = []
    if phrase:
        phrases.append(phrase)
    joined = []
    for phrase in phrases:
        if joined and len(joined[-1]) + len(phrase) <= CHUNK_WORDS and not re.search(r"[.!?]$", joined[-1][-1][2]):
            joined[-1] = joined[-1] + phrase
        else:
            joined.append(phrase)
    chunks = []
    for phrase in joined:
        parts = -(-len(phrase) // CHUNK_WORDS)
        size = -(-len(phrase) // parts)
        chunks += [phrase[k:k + size] for k in range(0, len(phrase), size)]
    events = []
    for n, chunk in enumerate(chunks):
        chunk_end = chunks[n + 1][0][0] if n + 1 < len(chunks) else line_end
        phrase = " ".join(clean(w) for _, _, w in chunk)
        for i, (start, _, _) in enumerate(chunk):
            end = chunk[i + 1][0] if i + 1 < len(chunk) else chunk_end
            span = f"{ass_time(line_start + start)},{ass_time(line_start + end)}"
            boxed = " ".join(f"{{\\1a&H00&\\bord7}}{clean(w)}{{\\1a&HFF&\\bord0}}" if j == i else clean(w)
                             for j, (_, _, w) in enumerate(chunk))
            events.append(f"Dialogue: 0,{span},Text,,0,0,0,,{phrase}")
            events.append(f"Dialogue: 1,{span},Box,,0,0,0,,{{\\1a&HFF&\\bord0}}{boxed}")
    return events


def concat_list(frames, windows, directory):
    """An ffmpeg concat list: in each window, the frame on show at its start, then each new one."""
    entries = []
    for start, end in windows:
        shown = [f for f in frames if f[0] <= start][-1:] or frames[:1]
        inside = [f for f in frames if start < f[0] < end]
        sequence = [(start, shown[0][1])] + inside if shown else inside
        for (at, name), following in zip(sequence, sequence[1:] + [(end, None)]):
            if following[0] - at > 0:
                entries.append((directory / "frames" / name, following[0] - at))
    if not entries:
        sys.exit("no frame was recorded: is the debug Chrome showing a page?")
    quote = lambda p: "'" + str(p).replace("'", "'\\''") + "'"
    text = "".join(f"file {quote(p)}\nduration {d:.3f}\n" for p, d in entries)
    return text + f"file {quote(entries[-1][0])}\n"


def render(directory):
    frames = [(float(at), name) for at, name in read_tsv(directory / "frames.tsv")]
    windows, lines = windows_and_lines(read_tsv(directory / "events.tsv"))
    if not windows:
        sys.exit("nothing to render: no narration line or show was recorded")
    total = sum(end - start for start, end in windows)
    (directory / "frames.txt").write_text(concat_list(frames, windows, directory), encoding="utf-8")

    cues, inputs, delays, captions = [], [], [], []
    for at, duration, wav, text in lines:
        out = to_output(at, windows)
        if out is None:
            continue
        cues.append((out, min(out + duration, total), text))
        inputs += ["-i", str(directory / wav)]
        delays.append(round(out * 1000))
        captions += ass_events(out, word_times(text, directory / wav), min(duration, total - out))
    burn = os.environ.get("WEB_DEMO_CAPTIONS", "shorts") != "off" and bool(captions)
    transcript = directory / ("transcript.srt" if burn else "demo.srt")
    for stale in ("transcript.srt", "demo.srt"):
        (directory / stale).unlink(missing_ok=True)
    write_srt(transcript, cues)
    if burn:
        (directory / "captions.ass").write_text(ASS_HEADER + "\n".join(captions) + "\n", encoding="utf-8")

    width, height = 1920, 1080
    video = (f"[0:v]fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=white,{'ass=captions.ass,' if burn else ''}format=yuv420p[v]")
    graph = [video]
    if delays:
        for n, delay in enumerate(delays, 1):
            graph.append(f"[{n}:a]aresample=48000,adelay={delay}:all=1[a{n}]")
        mix = "".join(f"[a{n}]" for n in range(1, len(delays) + 1))
        graph.append(f"{mix}amix=inputs={len(delays)}:normalize=0:duration=longest,apad[a]")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", str(directory / "frames.txt"), *inputs]
    if not burn:
        command += ["-i", str(transcript)]
    command += ["-filter_complex", ";".join(graph), "-map", "[v]"]
    if delays:
        command += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    if not burn:
        command += ["-map", f"{len(delays) + 1}:s", "-c:s", "mov_text", "-metadata:s:s:0", "language=und"]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-t", f"{total:.3f}", "-movflags", "+faststart", str(directory / "demo.mp4")]
    # The ass filter reads captions.ass from the working folder: no path to escape in the filter graph.
    subprocess.run(command, check=True, cwd=directory)
    (directory / "captions.ass").unlink(missing_ok=True)
    print(f"{directory / 'demo.mp4'}\t{total:.1f} s\t{len(cues)} narration lines\t{len(windows)} windows")


def speed(directory, factor):
    rate = float(factor)
    if not 0.5 <= rate <= 4:
        sys.exit("the speed factor must be between 0.5 and 4")
    label = f"{rate:g}"
    source, out = directory / "demo.mp4", directory / f"demo x{label}.mp4"
    burned = (directory / "transcript.srt").exists()
    transcript = directory / ("transcript.srt" if burned else "demo.srt")
    target = directory / (f"transcript x{label}.srt" if burned else f"demo x{label}.srt")
    if rate == 1:
        shutil.copyfile(source, out)
        shutil.copyfile(transcript, target)
        print(out)
        return
    cues = []
    for block in transcript.read_text(encoding="utf-8").strip().split("\n\n"):
        _, times, *text = block.splitlines()
        a, b = (sum(float(x) * m for x, m in zip(t.replace(",", ".").split(":"), (3600, 60, 1)))
                for t in times.split(" --> "))
        cues.append((a / rate, b / rate, "\n".join(text)))
    write_srt(target, cues)
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
    if not burned:
        command += ["-i", str(target)]
    command += ["-filter_complex", f"[0:v]setpts=PTS/{rate}[v];[0:a]atempo={rate}[a]", "-map", "[v]", "-map", "[a]"]
    if not burned:
        command += ["-map", "1:s", "-c:s", "mov_text"]
    command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", str(out)]
    subprocess.run(command, check=True)
    print(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "render":
        render(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == "speed":
        speed(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(__doc__)
