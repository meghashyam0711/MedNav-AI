"""Analytics: aggregates *recorded* results only - nothing here is synthesised.

Sources:
  * scenario / delivery runs recorded by the live simulator (MetricsRecorder)
  * the last headless benchmark (scenario x planner)
  * decision store counts and decision latency
  * YOLO detection statistics (online, vs projected ground truth)
  * LSTM training/evaluation report  (models/lstm_trajectory_metrics.json)
  * PPO training log + evaluation    (models/ppo/train_log.csv, evaluation.json)
  * decision-layer evaluation        (models/decision_evaluation.json)
A source that has not been produced yet is reported as ``null`` with a hint.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from app.simulation.runtime import get_simulation_runtime

router = APIRouter(prefix="/analytics", tags=["analytics"])
MODELS = Path(__file__).resolve().parents[2] / "models"


def _json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _ppo_log() -> list[dict] | None:
    path = MODELS / "ppo" / "train_log.csv"
    if not path.exists():
        return None
    with path.open() as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append({k: (float(v) if v not in ("", None) else None) for k, v in r.items()})
    return out


def _runs() -> list[dict]:
    engine = get_simulation_runtime().engine
    return [r.to_dict() for r in engine.metrics.history]


def summary() -> dict:
    from app.vision.service import get_vision_service

    runtime = get_simulation_runtime()
    engine = runtime.engine
    runs = _runs()
    finished = [r for r in runs if r["status"] in ("success", "failed")]
    ok = [r for r in finished if r["status"] == "success"]
    lstm = _json(MODELS / "lstm_trajectory_metrics.json")
    if lstm:
        lstm = {k: v for k, v in lstm.items() if k != "history"} | {"history": lstm.get("history", [])}
    lat = list(engine.decision_engine.latencies_ms)
    store = engine.decision_engine.store
    benchmark = runtime.benchmark if runtime.benchmark.get("status") != "idle" else None
    return {
        "deliveries": {
            "runs": len(finished),
            "success_rate": round(len(ok) / len(finished), 3) if finished else None,
            "mean_time_s": round(sum(r["duration_s"] for r in ok) / len(ok), 2) if ok else None,
            "collision_rate": round(sum(1 for r in finished if r["collisions"]) / len(finished), 3) if finished else None,
            "path_efficiency": round(sum(r["route_length_m"] / r["path_length_m"] for r in ok if r["path_length_m"]) / len(ok), 3) if ok else None,
            "mean_replans": round(sum(r["replans"] for r in finished) / len(finished), 2) if finished else None,
            "history": runs,
        },
        "benchmark": benchmark,
        "decision": {
            "strategy": engine.decision_engine.strategy,
            "latency_ms_mean": round(sum(lat) / len(lat), 3) if lat else None,
            "persisted": store.counts() if store else None,
            "evaluation": _json(MODELS / "decision_evaluation.json"),
        },
        "detection": get_vision_service().stats.summary(),
        "prediction": lstm,
        "ppo": {"training_log": _ppo_log(), "evaluation": _json(MODELS / "ppo" / "evaluation.json")},
    }


@router.get("/summary", summary="All recorded metrics (no synthetic values)")
async def get_summary() -> dict:
    return summary()


@router.get("/report", summary="Exportable evaluation report (json | csv | md)")
async def report(fmt: str = Query("json", pattern="^(json|csv|md)$")):
    data = summary()
    if fmt == "json":
        return PlainTextResponse(json.dumps(data, indent=2, default=str), media_type="application/json",
                                 headers={"Content-Disposition": "attachment; filename=mednav-report.json"})
    if fmt == "csv":
        buf = io.StringIO()
        runs = data["deliveries"]["history"]
        if runs:
            writer = csv.DictWriter(buf, fieldnames=list(runs[0].keys()))
            writer.writeheader()
            writer.writerows(runs)
        return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=mednav-runs.csv"})
    return PlainTextResponse(_markdown(data), media_type="text/markdown",
                             headers={"Content-Disposition": "attachment; filename=mednav-report.md"})


def _fmt(v) -> str:
    return "–" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))


def _markdown(d: dict) -> str:
    lines = ["# MedNav AI evaluation report", "", "## Deliveries (recorded in this session)"]
    dl = d["deliveries"]
    for k in ("runs", "success_rate", "mean_time_s", "collision_rate", "path_efficiency", "mean_replans"):
        lines.append(f"- {k}: {_fmt(dl[k])}")
    lines += ["", "## Camera detection (YOLO vs projected ground truth, person, IoU 0.5)"]
    for k, v in d["detection"].items():
        lines.append(f"- {k}: {_fmt(v)}")
    pred = d["prediction"]
    lines += ["", "## Trajectory prediction (ADE / FDE / RMSE, metres)"]
    if pred:
        for split, by in pred["evaluation"].items():
            for model, m in by.items():
                lines.append(f"- {split} / {model}: ADE {m['ade_m']:.3f}, FDE {m['fde_m']:.3f}, RMSE {m['rmse_m']:.3f} (n={m['samples']})")
    else:
        lines.append("- not trained yet (`python -m app.prediction.lstm`)")
    ppo = d["ppo"]["evaluation"]
    lines += ["", "## PPO vs classical planners"]
    if ppo:
        for split, by in ppo.items():
            for name, r in by.items():
                lines.append(f"- {split} / {name}: success {_fmt(r['success_rate'])}, collisions {_fmt(r['collision_rate'])}, "
                             f"time {_fmt(r['mean_time_s'])} s, path efficiency {_fmt(r['path_efficiency'])}")
    else:
        lines.append("- not evaluated yet (`python -m app.rl.evaluate`)")
    lines += ["", "## Decision layer", f"- mean latency: {_fmt(d['decision']['latency_ms_mean'])} ms"]
    return "\n".join(lines) + "\n"
