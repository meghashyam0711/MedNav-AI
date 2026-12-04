# MedNav AI

Software-only autonomous **hospital delivery robot** project: a robot that transports medicines,
blood samples and medical supplies between hospital departments.

The whole simulation is custom built — **no ROS, no Gazebo, no Unity/Unreal, no third-party
robotics engine**. The hospital is a 2D occupancy grid served by a FastAPI backend and drawn with
the HTML Canvas API in a Next.js dashboard.

| Area | Scope | Status |
| --- | --- | --- |
| Environment | Configurable grid hospital, validation, API, 2D inspector | done |
| 3D hospital | Reconstruction of the reference plan (rooms, doors, windows, furniture, equipment), procedural robot and people, synchronised top-right 2D map | done |
| Navigation | A*, Dijkstra, event-driven replanning, Pure Pursuit, **PID tracking**, DWA, ORCA, differential-drive kinematics | done |
| Obstacles | Scenarios A/B/C, simulated 2D lidar (rays drawn from real measurements), runtime obstacles, collision boundaries | done |
| Perception | Ground-truth perception for planning + **YOLOv8n on the rendered robot camera** with IoU tracking and online precision/recall | done (pretrained COCO, no fine-tuning) |
| Prediction | Constant velocity, **Kalman filter**, **LSTM trained on simulator trajectories** (ADE/FDE/RMSE reported) | done |
| Decision | Weighted risk, TTC, fuzzy logic, multi-action evaluation, priority scheduling, explainable logs (SQLite) | done |
| Learning | **PPO** (own PyTorch implementation) on a Gymnasium env around this simulator; evaluated against the classical planners | done, see results |
| App | Simulation, Algorithms, Scenarios, Robot monitoring, Analytics, Reports, Settings (graphics quality) | done |

![MedNav AI 3D simulation](docs/images/phase7-decision-panel.jpg)

* `http://localhost:3000/` – 3D simulation with delivery management, controls, map, decisions and camera
* `/algorithms`, `/scenarios`, `/monitoring`, `/analytics`, `/reports`, `/settings` – application sections
* `/environment` – 2D grid layout inspector

**Start here:** [docs/final-system.md](docs/final-system.md) – architecture, every algorithm, measured results, limitations.

---

## Repository layout

```
MINI/
├── backend/                     FastAPI application (modular monolith)
│   ├── app/
│   │   ├── main.py              app factory, CORS, error handlers
│   │   ├── core/config.py       environment-driven settings
│   │   ├── config/layouts/      hospital layout configurations (JSON)
│   │   ├── environment/         Phase 1 grid environment (+ Phase 3 schema extensions)
│   │   ├── navigation/          Phase 3 cost map, A* planner, route service
│   │   └── simulation/          Phase 3 engine, robot, pedestrians, perception, safety, WS
│   ├── tools/                   layout generators (incl. Image 1 reconstruction) + fixtures
│   └── tests/                   pytest suite
├── frontend/                    Next.js 16 + TypeScript + Tailwind
│   ├── src/app/                 `/` 3D simulation, `/environment` 2D dashboard
│   ├── src/components/sim/      3D scene (React Three Fiber) and overlay UI
│   ├── src/components/          Phase 1 dashboard UI
│   ├── src/lib/building/        building model derived from the map payload
│   ├── src/lib/three/           materials, merged geometry, procedural assets
│   ├── src/lib/sim/             coordinates, WS client, stores, interpolation, minimap
│   ├── src/lib/map/             Phase 1 canvas model, camera, renderer, theme
│   ├── src/lib/api/             typed backend client
│   └── tests/                   vitest suite (+ API fixtures)
└── docs/                        architecture, simulation design, API contracts
```

## Prerequisites

* Python 3.11+ (developed on 3.13)
* Node.js 20+ (developed on 24)

## Running the application

Quick start (Windows): `powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Setup` (macOS/Linux:
`scripts/start.sh --setup`). It creates the venv, installs dependencies and starts both servers.

### Optional ML stack (camera detection, LSTM, PPO)

```bash
cd backend
.venv\Scripts\python -m pip install -r requirements-ml.txt
```

Retrain everything (dataset, LSTM, PPO, evaluations): `powershell -File scripts\train_all.ps1`.
Trained artefacts live in `backend/models/` (`lstm_trajectory.pt`, `ppo/ppo_policy.pt`, metrics JSON/CSV).
Without the ML stack the simulator, API and UI still work; the camera panel reports that the
detector is unavailable and the LSTM / PPO options return a clear error.

### 1. Backend (port 8000)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Interactive API docs: <http://127.0.0.1:8000/docs>

### 2. Frontend (port 3000)

```bash
cd frontend
npm install
npm run dev
```

Dashboard: <http://localhost:3000>

If the backend runs somewhere else, copy `frontend/.env.local.example` to `frontend/.env.local`
and set `NEXT_PUBLIC_API_BASE_URL`.

## Tests

```bash
cd backend
.venv\Scripts\python -m pytest
```

```bash
cd frontend
npm test
npm run typecheck
```

The frontend suite is offline: it runs against a fixture captured from the real API
(`frontend/tests/fixtures/*.json`). An opt-in end-to-end suite runs against a live backend:

```bash
cd frontend
set MEDNAV_E2E=1 && npm test
```

## Working with hospital layouts

Layouts are plain JSON under `backend/app/config/layouts/` — `small_clinic`, `standard_hospital`
(Phase 1 default), `large_hospital` and `general_hospital` (the Phase 3 reconstruction of the
reference plan, regenerated with `python tools\generate_general_hospital.py`). To add a hospital, drop in another file; nothing in the environment
engine changes. The default layout can be switched with `MEDNAV_DEFAULT_LAYOUT`.

Validate a layout without starting the UI:

```bash
curl -X POST http://127.0.0.1:8000/api/environment/validate -H "Content-Type: application/json" -d "{\"layout_id\": \"standard_hospital\"}"
```

Regenerate the shipped layouts (floor-plan arithmetic is computed, not hand written):

```bash
cd backend
.venv\Scripts\python tools\generate_layouts.py
```

## Documentation

* [docs/final-system.md](docs/final-system.md) — complete system: architecture, algorithms, models, results, testing, limitations
* [docs/phase7-decision-engine.md](docs/phase7-decision-engine.md) — risk assessment, TTC, fuzzy logic, action selection, priorities, evaluation
* [docs/phase3-3d-simulation.md](docs/phase3-3d-simulation.md) — 3D reconstruction, simulation, safety, UI
* [docs/architecture.md](docs/architecture.md) — system structure and design decisions
* [docs/simulation-design.md](docs/simulation-design.md) — coordinate system, grid, layout schema, validation, rendering
* [docs/api-contracts.md](docs/api-contracts.md) — endpoint-by-endpoint API contracts

## Environment variables

| Variable | Default | Used by |
| --- | --- | --- |
| `MEDNAV_DEFAULT_LAYOUT` | `standard_hospital` | backend |
| `MEDNAV_LAYOUT_DIR` | `backend/app/config/layouts` | backend |
| `MEDNAV_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | backend |
| `MEDNAV_SIMULATION_LAYOUT` | `general_hospital` | backend (Phase 3) |
| `MEDNAV_SIMULATION_PEDESTRIANS` | `16` | backend (Phase 3) |
| `MEDNAV_SIMULATION_SEED` | `7` | backend (Phase 3) |
| `MEDNAV_SIMULATION_AUTOSTART` | `1` | backend (Phase 3) – run the 20 Hz loop on startup |
| `MEDNAV_DB_PATH` | `backend/data/mednav.db` | backend – SQLite decision log (`:memory:` in tests) |
| `MEDNAV_DECISION_STRATEGY` | `fuzzy` | backend – `fuzzy` or `weighted` |
| `MEDNAV_PREDICTOR` | `cv` | backend – `cv`, `kalman` or `lstm` |
| `MEDNAV_LOCAL_PLANNER` | `pure_pursuit` | backend – `pure_pursuit`, `pid`, `dwa`, `orca`, `ppo` |
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` | frontend |

All variables are listed in [.env.example](.env.example); none are secrets.
