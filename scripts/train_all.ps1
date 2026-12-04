# Reproduce every learned model and evaluation (needs backend/requirements-ml.txt).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\train_all.ps1 [-PPOSteps 1000000]
param([int]$PPOSteps = 1000000, [int]$Envs = 12)
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $root "backend")
$env:PYTHONPATH = (Get-Location).Path
$env:MEDNAV_DB_PATH = ":memory:"
& $py -m app.prediction.dataset          # simulator trajectories -> data/trajectories.npz
& $py -m app.prediction.lstm             # LSTM -> models/lstm_trajectory.pt (+ metrics json)
& $py -m app.rl.ppo --steps $PPOSteps --envs $Envs   # PPO -> models/ppo/
& $py -m app.rl.evaluate --episodes 40   # PPO vs classical -> models/ppo/evaluation.json
& $py -m app.decision.evaluation       # -> models/decision_evaluation.json
Pop-Location
