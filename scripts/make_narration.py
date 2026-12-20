"""데모 영상 내레이션 생성(오프라인 한국어 TTS: sherpa-onnx + mimic3 ko_KO-kss_low).

    python scripts/make_narration.py <모델 디렉터리> <출력 디렉터리> [speed]
모델: https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-mimic3-ko_KO-kss_low.tar.bz2
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx

model_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
speed = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
out.mkdir(parents=True, exist_ok=True)
cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(vits=sherpa_onnx.OfflineTtsVitsModelConfig(
    model=str(model_dir / "ko_KO-kss_low.onnx"), tokens=str(model_dir / "tokens.txt"), data_dir=str(model_dir / "espeak-ng-data")), num_threads=4))
tts = sherpa_onnx.OfflineTts(cfg)
script = json.loads((Path(__file__).parent / "demo_script.json").read_text(encoding="utf-8"))
durs = {}
for s in script:
    a = tts.generate(s["tts"], sid=0, speed=speed)
    x = (np.clip(np.array(a.samples), -1, 1) * 32767).astype(np.int16)
    with wave.open(str(out / f"{s['id']}.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(a.sample_rate); w.writeframes(x.tobytes())
    durs[s["id"]] = round(len(x) / a.sample_rate, 2)
(out / "durations.json").write_text(json.dumps(durs, indent=1))
print(durs, "total", round(sum(durs.values()), 1))
