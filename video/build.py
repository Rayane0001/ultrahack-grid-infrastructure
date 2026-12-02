"""Render every scene and join them into out/on-record-briefing.mp4, with chapters and English subtitles.

    uv run python fetch.py          # once: voice model + Elia data
    uv run python build.py          # 1080p30; add --draft for a quick 480p15 pass
"""
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
DRAFT = "--draft" in sys.argv
QUALITY = ["-ql"] if DRAFT else ["--resolution", "1920,1080", "--fps", "30"]
QDIR = "480p15" if DRAFT else "1080p30"
SCENES = [  # (file, scene, chapter title or None)
    ("ch1_challenge", "Intro", "Introduction"), ("ch1_challenge", "Challenge", "1. The challenge"),
    ("ch1_challenge", "SixQuestions", None), ("ch1_challenge", "Rules", None), ("ch1_challenge", "Judging", None),
    ("ch2_market", "EliaGroup", "2. Elia and the Belgian electricity market"), ("ch2_market", "Balancing", None),
    ("ch2_market", "Prices", None), ("ch2_market", "Regulation", None), ("ch2_market", "OpenData", None),
    ("ch3_onrecord", "Product", "3. On Record"), ("ch3_onrecord", "CoreRules", None), ("ch3_onrecord", "Chain", None),
    ("ch3_onrecord", "Recipes", "3. On Record: questions, alerts, build"), ("ch3_onrecord", "Proactive", None),
    ("ch3_onrecord", "Build", None),
    ("ch4_results", "Parties", "4. What we measured"), ("ch4_results", "Stance", None),
    ("ch4_results", "Spikes", "4. What we measured: the market"),
    ("ch4_results", "Outages", None), ("ch4_results", "NewFormula", None), ("ch4_results", "Tihange", None),
    ("ch4_results", "Limits", None), ("ch4_results", "Outro", "Wrap-up"),
]


def render(item):
    f, scene, _ = item
    r = subprocess.run(["manim", "render", *QUALITY, f"{f}.py", scene], cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{scene} failed:\n{r.stderr[-1500:]}")
    return ROOT / "media" / "videos" / f / QDIR / f"{scene}.mp4"


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout
    return float(out)


def srt_time(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def subtitles(offsets):
    """One cue per sentence chunk, timed in proportion to its length within the spoken line."""
    out, n = [], 0
    for (_, scene, _), off in zip(SCENES, offsets):
        for start, end, text in json.loads((ROOT / "media" / "cues" / f"{scene}.json").read_text()):
            chunks = [c for c in re.split(r"(?<=[.?!:;])\s+", text) if c]
            total, t = sum(map(len, chunks)), start
            for c in chunks:
                dt = (end - start) * len(c) / total
                n += 1
                out.append(f"{n}\n{srt_time(off + t)} --> {srt_time(off + t + dt)}\n{c}\n")
                t += dt
    return "\n".join(out)


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(render, s) for s in SCENES]
    errors = [str(j.exception()) for j in jobs if j.exception()]
    if errors:
        sys.exit("\n\n".join(errors))
    clips = [j.result() for j in jobs]
    durs = [duration(c) for c in clips]
    offsets = [sum(durs[:i]) for i in range(len(durs))]
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    srt = out / "on-record-briefing.srt"
    srt.write_text(subtitles(offsets))
    marks = [(off, s[2]) for s, off in zip(SCENES, offsets) if s[2]] + [(sum(durs), None)]
    meta = out / "chapters.txt"
    meta.write_text(";FFMETADATA1\ntitle=On Record: team briefing\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(a * 1000)}\nEND={round(b * 1000)}\ntitle={t}\n"
        for (a, t), (b, _) in zip(marks, marks[1:])))
    # Pad each clip's audio to its video length so voices never drift across clips.
    inputs = [x for c in clips for x in ("-i", str(c))]
    pads = "".join(f"[{i}:a]apad,atrim=0:{d:.3f}[a{i}];" for i, d in enumerate(durs))
    joined = "".join(f"[{i}:v][a{i}]" for i in range(len(clips)))
    graph = pads + f"{joined}concat=n={len(clips)}:v=1:a=1[v][a]"
    n = len(clips)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-i", str(meta), "-i", str(srt),
                    "-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-map", f"{n + 1}:s",
                    "-map_metadata", str(n), "-map_chapters", str(n), "-c:v", "libx264", "-crf", "20",
                    "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text",
                    "-metadata:s:s:0", "language=eng", "-movflags", "+faststart",
                    str(out / "on-record-briefing.mp4")], check=True)
    # With a subtitle track, the mp4 muxer silently drops any chapter longer than about 6 minutes.
    got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json",
                                     str(out / "on-record-briefing.mp4")], capture_output=True, text=True,
                                    check=True).stdout)["chapters"]
    if [(round(float(c["start_time"])), c["tags"]["title"]) for c in got] != [(round(a), t) for a, t in marks[:-1]]:
        sys.exit(f"chapters in the mp4 differ from {meta}: split any chapter longer than 6 minutes in SCENES")
    # A dropped voice clip leaves the picture intact, so only the audio can show it.
    log = subprocess.run(["ffmpeg", "-nostats", "-i", str(out / "on-record-briefing.mp4"), "-vn", "-af",
                          "silencedetect=noise=-45dB:d=5", "-f", "null", "-"], capture_output=True, text=True).stderr
    if "silence_start" in log:
        sys.exit("no voice for 5 s or more:\n" + "\n".join(x for x in log.splitlines() if "silence_" in x))
    print(f"{out / 'on-record-briefing.mp4'}: {sum(durs) / 60:.1f} min, {len(clips)} scenes")


if __name__ == "__main__":
    main()
