"""녹화본 + 내레이션 + 자막(ASS) + 배경음 → docs/demo.mp4 (H.264/AAC, 1920x1080).

    python scripts/build_video.py <video_dir(raw.webm, timings.json)> <narration_dir> <out.mp4>
"""
import json
import subprocess
import sys
from pathlib import Path

vdir, ndir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
script = {s["id"]: s for s in json.loads((Path(__file__).parent / "demo_script.json").read_text(encoding="utf-8"))}
timings = json.loads((vdir / "timings.json").read_text())
total = timings[-1]["end"]
assert 150 <= total <= 179, f"영상 길이 {total:.1f}s — 2:30~2:59 범위를 벗어남"


def ts(t: float) -> str:
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


ass = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 0", "",
       "[V4+ Styles]",
       "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
       "Style: Sub,Noto Sans CJK KR,40,&H00FFFFFF,&H00FFFFFF,&H00101828,&HB4101828,1,0,0,0,100,100,0,0,3,14,0,2,140,140,46,1",
       "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
for t in timings:
    ass.append(f"Dialogue: 0,{ts(t['start'] + 0.15)},{ts(t['end'] - 0.1)},Sub,,0,0,0,,{script[t['id']]['sub']}")
(vdir / "subs.ass").write_text("\n".join(ass) + "\n", encoding="utf-8")

inputs = ["-i", str(vdir / "raw.webm")]
filters, labels = [], []
for k, t in enumerate(timings, start=1):
    inputs += ["-i", str(ndir / f"{t['id']}.wav")]
    d = int((t["start"] + 0.45) * 1000)
    filters.append(f"[{k}:a]aresample=48000,adelay={d}|{d},apad[n{k}]")
    labels.append(f"[n{k}]")
n = len(timings)
# 배경음: 낮은 볼륨의 부드러운 화음(C–E–G–B) + 느린 트레몰로, 시작·끝 페이드
music = (f"sine=f=130.81:d={total}[m1];sine=f=164.81:d={total}[m2];sine=f=196:d={total}[m3];sine=f=246.94:d={total}[m4];"
         f"[m1][m2][m3][m4]amix=inputs=4,tremolo=f=0.25:d=0.5,lowpass=f=900,volume=0.11,aresample=48000,"
         f"afade=t=in:d=3,afade=t=out:st={total - 4}:d=4[mus]")
filters.append(music)
filters.append(f"{''.join(labels)}amix=inputs={n}:normalize=0,volume=1.6[nar]")
filters.append("[nar][mus]amix=inputs=2:normalize=0,alimiter=limit=0.95[aout]")
filters.append(f"[0:v]fps=30,scale=1920:1080:flags=lanczos,setsar=1,ass={vdir / 'subs.ass'}[vout]")
cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]",
       "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-profile:v", "high",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(out)]
subprocess.run(cmd, check=True)
print(f"{out} · {total:.1f}s")
