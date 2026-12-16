#!/usr/bin/env python3
"""Turns a recorded web demo into a video with its narration and subtitles.

  build.py render DIR          DIR/demo.mp4 and DIR/demo.srt, at 1x
  build.py speed DIR FACTOR    DIR/demo x<FACTOR>.mp4 and .srt, from DIR/demo.mp4

render reads DIR/frames.tsv (written by screencast.mjs) and DIR/events.tsv (written by
web-demo-record.sh). The video keeps only the windows that open at a narration line (or a show) and
close at the next cut: the time the agent spends thinking between steps is left out. A window never
closes before its speech ends.
"""
import shutil
import subprocess
import sys
from pathlib import Path

TAIL = 0.6  # seconds kept after the last word of a window when the cut came earlier
FPS = 30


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

    cues, inputs, delays = [], [], []
    for at, duration, wav, text in lines:
        out = to_output(at, windows)
        if out is None:
            continue
        cues.append((out, min(out + duration, total), text))
        inputs += ["-i", str(directory / wav)]
        delays.append(round(out * 1000))
    write_srt(directory / "demo.srt", cues)

    width, height = 1920, 1080
    video = (f"[0:v]fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=white,format=yuv420p[v]")
    graph = [video]
    if delays:
        for n, delay in enumerate(delays, 1):
            graph.append(f"[{n}:a]aresample=48000,adelay={delay}:all=1[a{n}]")
        mix = "".join(f"[a{n}]" for n in range(1, len(delays) + 1))
        graph.append(f"{mix}amix=inputs={len(delays)}:normalize=0:duration=longest,apad[a]")
    subtitles = len(delays) + 1
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", str(directory / "frames.txt"), *inputs,
               "-i", str(directory / "demo.srt"),
               "-filter_complex", ";".join(graph), "-map", "[v]"]
    if delays:
        command += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    command += ["-map", f"{subtitles}:s", "-c:s", "mov_text", "-metadata:s:s:0", "language=und",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-t", f"{total:.3f}",
                "-movflags", "+faststart", str(directory / "demo.mp4")]
    subprocess.run(command, check=True)
    print(f"{directory / 'demo.mp4'}\t{total:.1f} s\t{len(cues)} narration lines\t{len(windows)} windows")


def speed(directory, factor):
    rate = float(factor)
    if not 0.5 <= rate <= 4:
        sys.exit("the speed factor must be between 0.5 and 4")
    label = f"{rate:g}"
    source, out = directory / "demo.mp4", directory / f"demo x{label}.mp4"
    if rate == 1:
        shutil.copyfile(source, out)
        shutil.copyfile(directory / "demo.srt", out.with_suffix(".srt"))
        print(out)
        return
    cues = []
    for block in (directory / "demo.srt").read_text(encoding="utf-8").strip().split("\n\n"):
        _, times, *text = block.splitlines()
        a, b = (sum(float(x) * m for x, m in zip(t.replace(",", ".").split(":"), (3600, 60, 1)))
                for t in times.split(" --> "))
        cues.append((a / rate, b / rate, "\n".join(text)))
    write_srt(out.with_suffix(".srt"), cues)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                    "-i", str(out.with_suffix(".srt")),
                    "-filter_complex", f"[0:v]setpts=PTS/{rate}[v];[0:a]atempo={rate}[a]",
                    "-map", "[v]", "-map", "[a]", "-map", "1:s", "-c:s", "mov_text",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(out)], check=True)
    print(out)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "render":
        render(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == "speed":
        speed(Path(sys.argv[2]), sys.argv[3])
    else:
        sys.exit(__doc__)
