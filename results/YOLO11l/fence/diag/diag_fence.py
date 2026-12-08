"""Diagnose missed fence clips: log every VLM call (track, frame range, result) and save
the frames sent; for each clip also record per-frame max person confidence (conf>=0.05).
Run from repo root: .venv/bin/python <this> <out_dir> clip1 clip2 ..."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
import pipeline as P  # noqa: E402
from vlm_client import BehaviorVLM, annotate, pick_evenly, to_pil  # noqa: E402

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
clips = sys.argv[2:]
vlm = BehaviorVLM(model="qwen3-vl:8b-instruct", max_frames=6, max_side=640)
vlm.warmup()
pipe = P.Pipeline("runs/compare/YOLO11l/weights/best.pt", vlm)

state = {"frame": -1, "clip": None, "log": []}
orig_track = pipe.model.track


def track(*a, **k):
    state["frame"] += 1
    return orig_track(*a, **k)


pipe.model.track = track
orig_call = pipe._vlm_call


def call(tr, H):
    res = orig_call(tr, H)
    frames = list(tr.frames)
    idx = pick_evenly(frames, vlm.max_frames)
    end = state["frame"]
    rng = [end - len(frames) + 1 + i for i in idx]
    strip = [np.array(annotate(to_pil(frames[i][0]), j, frames[i][1]))[..., ::-1] for j, i in enumerate(idx)]
    strip = [cv2.resize(s, (240, int(240 * s.shape[0] / s.shape[1]))) for s in strip]
    k = len([e for e in state["log"] if e["clip"] == state["clip"]])
    cv2.imwrite(str(out / f"{state['clip']}_call{k}_id{tr.tid}.jpg"), np.hstack(strip))
    state["log"].append({"clip": state["clip"], "track": tr.tid, "track_frames": tr.n,
                         "sent_frames": rng, "behavior": res.behavior, "reason": res.reason})
    return res


pipe._vlm_call = call
H51 = ROOT / "data/videos/hmdb51/hmdb51/jump"
summary = {}
for c in clips:
    state.update(frame=-1, clip=c)
    r = pipe.run_video(H51 / f"{c}.avi", "fence_climbing", out)
    # final behaviour of every track that got a VLM call is the LAST call's result
    cap = cv2.VideoCapture(str(H51 / f"{c}.avi"))
    confs = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        b = pipe.model.predict(f, conf=0.05, classes=[0], verbose=False)[0].boxes
        confs.append(round(float(b.conf.max()), 2) if len(b) else 0.0)
    summary[c] = {"pred": r["pred_behavior"], "decided_by": r["decided_by"], "frames": r["frames"],
                  "tracks": r["tracks"],
                  "frames_person_conf>=0.3": sum(x >= 0.3 for x in confs),
                  "max_person_conf": max(confs or [0]),
                  "vlm_calls": [e for e in state["log"] if e["clip"] == c]}
    print(json.dumps({c: summary[c]}, ensure_ascii=False), flush=True)
(out / "diag.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
