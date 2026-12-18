#!/usr/bin/env python3
"""Turns a recorded web demo into a video with its narration and subtitles.

  build.py render DIR          DIR/demo.mp4 and its transcript, at 1x
  build.py speed DIR FACTOR    DIR/demo x<FACTOR>.mp4 and its transcript, from DIR/demo.mp4

render reads DIR/frames.tsv (written by screencast.mjs) and DIR/events.tsv (written by
web-demo-record.sh). The video keeps only the windows that open at a narration line (or a show) and
close at the next cut: the time the agent spends thinking between steps is left out. A window never
closes before its speech ends.

Captions are burned in the way short-form videos show them: a few words at a time, in the
narration's own case, white in a condensed extra-bold font, the word being spoken in yellow. Piper gives no word timings, so each
line is split at its pauses (found with silencedetect) and the words of each part share its time by
length. DIR/transcript.srt holds the full lines: not demo.srt, which a player loads beside demo.mp4
and shows on top of the burned-in captions. For the same reason the captions file is captions.ass,
deleted once burned in. WEB_DEMO_CAPTIONS=off burns nothing and writes demo.srt instead, also muxed
as a subtitle track.

Silences longer than FF_MIN_SPAN seconds inside a window play fast, with a fast-forward badge in
the top-right corner: an action the agent does without speaking (typing a card, waiting for a page)
stays visible but takes a moment. Each silence keeps FF_MARGIN seconds at normal speed on both sides
and plays at FF_MIN_FACTOR or faster, so that it lasts about FF_TARGET seconds, never past
FF_MAX_FACTOR. WEB_DEMO_FASTFORWARD=off keeps every silence at normal speed.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TAIL = 0.6  # seconds kept after the last word of a window when the cut came earlier
FPS = 30
CHUNK_WORDS = 4  # most words on screen at once
YELLOW = "&H00C8FF&"  # the spoken word, #FFC800 in ASS order, blue-green-red
FF_MIN_SPAN = 5  # shortest silence played fast, margins included: a shorter one would flash the badge
FF_MARGIN = 0.5  # seconds at normal speed after the speech ends and before it starts again
FF_MIN_FACTOR = 4
FF_MAX_FACTOR = 16
FF_TARGET = 2.5  # seconds a long silence lasts once fast
# Two triangles, in ASS drawing units: the fast-forward sign.
FF_SIGN = "m 0 0 l 26 18 l 0 36 m 26 0 l 52 18 l 26 36"
BADGE_RIGHT, BADGE_TOP, BADGE_HEIGHT, BADGE_PAD = 1860, 40, 76, 26
ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Short,Ubuntu Sans Condensed ExtraBold,84,&H00FFFFFF,&H00FFFFFF,&H00181818,&HA0000000,0,0,0,0,100,100,1,0,1,2,3,2,200,200,120,1
Style: Badge,Ubuntu Sans Condensed ExtraBold,52,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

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


def fast_spans(speech, total):
    """[(start, end, factor)] in the 1x video: the silences between speech spans, played fast."""
    if os.environ.get("WEB_DEMO_FASTFORWARD", "on") == "off":
        return []
    spans, at = [], 0.0
    for start, end in sorted(speech) + [(total + FF_MARGIN, total + FF_MARGIN)]:
        a, b = at + (FF_MARGIN if at > 0 else 0), start - FF_MARGIN
        if b - a >= FF_MIN_SPAN - 2 * FF_MARGIN and start - at >= FF_MIN_SPAN:
            factor = min(FF_MAX_FACTOR, max(FF_MIN_FACTOR, round((b - a) / FF_TARGET)))
            spans.append((a, min(b, total), factor))
        at = max(at, end)
    return spans


def time_map(spans):
    """The final time of a moment of the 1x video, once the fast spans are shrunk."""
    def final(t):
        saved = 0.0
        for a, b, factor in spans:
            if t <= a:
                break
            saved += (min(t, b) - a) * (1 - 1 / factor)
        return t - saved
    return final


def pill(width, height):
    """A rounded rectangle as an ASS drawing, its corners half the height."""
    r, c = height / 2, height / 2 * 0.448  # c: from the corner to the bezier control point
    w, h = width, height
    return (f"m {r} 0 l {w - r} 0 b {w - c} 0 {w} {c} {w} {r} b {w} {h - c} {w - c} {h} {w - r} {h} "
            f"l {r} {h} b {c} {h} 0 {h - c} 0 {r} b 0 {c} {c} 0 {r} 0")


def badge_events(spans, final):
    """Per fast span, top right: a dark pill, then the fast-forward sign and its factor on it."""
    events = []
    for a, b, factor in spans:
        label = f"\u00d7{factor}"
        width = BADGE_PAD + 52 + 14 + 24 * len(label) + BADGE_PAD  # sign, gap and label in a condensed font
        left, middle = BADGE_RIGHT - width, BADGE_TOP + BADGE_HEIGHT / 2
        span = f"{ass_time(final(a))},{ass_time(final(b))}"
        events.append(f"Dialogue: 1,{span},Badge,,0,0,0,,{{\\an7\\pos({left},{BADGE_TOP})\\1c&H000000&\\1a&H40&\\p1}}"
                      f"{pill(width, BADGE_HEIGHT)}")
        events.append(f"Dialogue: 2,{span},Badge,,0,0,0,,{{\\an4\\pos({left + BADGE_PAD},{middle:g})\\blur0.4}}"
                      f"{{\\p1}}{FF_SIGN}{{\\p0}}\\h{label}")
    return events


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


def caption_steps(line_start, times, line_end):
    """[(span, phrase, words, i)]: one per word, its phrase on screen and i the word spoken. Times are within the line."""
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
    steps = []
    for n, chunk in enumerate(chunks):
        chunk_end = chunks[n + 1][0][0] if n + 1 < len(chunks) else line_end
        words = [clean(w) for _, _, w in chunk]
        for i, (start, _, _) in enumerate(chunk):
            end = chunk[i + 1][0] if i + 1 < len(chunk) else chunk_end
            steps.append((f"{ass_time(line_start + start)},{ass_time(line_start + end)}", " ".join(words), words, i))
    return steps


def ass_events(steps):
    """One event per word: its phrase in white, the spoken word in yellow."""
    return [f"Dialogue: 0,{span},Short,,0,0,0,,{{\\blur0.6}}"
            + " ".join(f"{{\\c{YELLOW}}}{w}{{\\c&HFFFFFF&}}" if j == i else w for j, w in enumerate(words))
            for span, _, words, i in steps]


def concat_list(frames, windows, directory, final):
    """An ffmpeg concat list: in each window, the frame on show at its start, then each new one.
    Each frame lasts from its final start to its final end, so the fast spans play fast."""
    entries, elapsed = [], 0.0
    for start, end in windows:
        shown = [f for f in frames if f[0] <= start][-1:] or frames[:1]
        inside = [f for f in frames if start < f[0] < end]
        sequence = [(start, shown[0][1])] + inside if shown else inside
        for (at, name), following in zip(sequence, sequence[1:] + [(end, None)]):
            if following[0] - at > 0:
                length = final(elapsed + following[0] - at) - final(elapsed)
                if length > 0.0005:
                    entries.append((directory / "frames" / name, length))
                elapsed += following[0] - at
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
    at_1x = sum(end - start for start, end in windows)
    speech = [(out, out + duration) for out, duration in
              ((to_output(at, windows), duration) for at, duration, _, _ in lines) if out is not None]
    spans = fast_spans(speech, at_1x)
    final = time_map(spans)
    total = final(at_1x)
    (directory / "frames.txt").write_text(concat_list(frames, windows, directory, final), encoding="utf-8")

    cues, inputs, delays, steps = [], [], [], []
    for at, duration, wav, text in lines:
        out = to_output(at, windows)
        if out is None:
            continue
        out = final(out)  # speech never plays fast: only its start moves
        cues.append((out, min(out + duration, total), text))
        inputs += ["-i", str(directory / wav)]
        delays.append(round(out * 1000))
        steps += caption_steps(out, word_times(text, directory / wav), min(duration, total - out))
    burn = os.environ.get("WEB_DEMO_CAPTIONS", "shorts") != "off" and bool(steps)
    overlay = (ass_events(steps) if burn else []) + badge_events(spans, final)
    transcript = directory / ("transcript.srt" if burn else "demo.srt")
    for stale in ("transcript.srt", "demo.srt"):
        (directory / stale).unlink(missing_ok=True)
    write_srt(transcript, cues)
    if overlay:
        (directory / "captions.ass").write_text(ASS_HEADER + "\n".join(overlay) + "\n", encoding="utf-8")

    width, height = 1920, 1080
    video = (f"[0:v]fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=white,{'ass=captions.ass,' if overlay else ''}format=yuv420p[v]")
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
    fast = f"\t{len(spans)} fast-forwards, {at_1x - total:.0f} s saved" if spans else ""
    print(f"{directory / 'demo.mp4'}\t{total:.1f} s\t{len(cues)} narration lines\t{len(windows)} windows{fast}")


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
