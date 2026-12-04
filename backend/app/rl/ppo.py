"""Proximal Policy Optimisation (Schulman et al. 2017) for HospitalNavEnv.

Clipped surrogate objective, GAE(lambda), Gaussian policy with learned log-std,
running observation normalisation, parallel environments (Gymnasium AsyncVectorEnv).

Train:     python -m app.rl.ppo --steps 1000000 --envs 12
Outputs:   models/ppo/ppo_policy.pt (best on validation), checkpoints/, train_log.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import gymnasium as gym
import numpy as np
import torch
from torch import nn

from app.rl.observation import OBS_DIM

OUT = Path(__file__).resolve().parents[2] / "models" / "ppo"


class RunningNorm:
    def __init__(self, dim: int) -> None:
        self.mean, self.var, self.count = np.zeros(dim), np.ones(dim), 1e-4

    def update(self, x: np.ndarray) -> None:
        m, v, n = x.mean(0), x.var(0), len(x)
        delta, total = m - self.mean, self.count + n
        self.mean = self.mean + delta * n / total
        self.var = (self.var * self.count + v * n + delta ** 2 * self.count * n / total) / total
        self.count = total

    def __call__(self, x: np.ndarray) -> np.ndarray:
        return np.clip((x - self.mean) / np.sqrt(self.var + 1e-8), -5, 5).astype(np.float32)


class ActorCritic(nn.Module):
    def __init__(self, obs_dim: int = OBS_DIM, act_dim: int = 2, hidden: int = 128) -> None:
        super().__init__()
        def mlp(out: int) -> nn.Sequential:
            return nn.Sequential(nn.Linear(obs_dim, hidden), nn.Tanh(), nn.Linear(hidden, hidden), nn.Tanh(),
                                 nn.Linear(hidden, out))
        self.pi, self.v = mlp(act_dim), mlp(1)
        self.log_std = nn.Parameter(torch.full((act_dim,), -0.5))

    def dist(self, obs: torch.Tensor) -> torch.distributions.Normal:
        return torch.distributions.Normal(self.pi(obs), self.log_std.exp())

    def value(self, obs: torch.Tensor) -> torch.Tensor:
        return self.v(obs).squeeze(-1)


def _make(seed: int, layout: str):
    def thunk():
        from app.rl.env import HospitalNavEnv

        return HospitalNavEnv(layout=layout, seed=seed)
    return thunk


def train(total_steps: int, n_envs: int = 12, horizon: int = 256, epochs: int = 8, minibatch: int = 1024,
          lr: float = 3e-4, gamma: float = 0.99, lam: float = 0.95, clip: float = 0.2, ent: float = 0.0,
          seed: int = 0, eval_every: int = 25, device: str | None = None, resume: Path | None = None) -> dict:
    from app.rl.evaluate import evaluate_policy

    torch.manual_seed(seed)
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    (OUT / "checkpoints").mkdir(parents=True, exist_ok=True)
    # SAME_STEP autoreset: the step that ends an episode already returns the next reset
    # observation, so "done" masks in GAE line up with real episode boundaries
    envs = gym.vector.AsyncVectorEnv([_make(seed * 1000 + i, "general_hospital") for i in range(n_envs)],
                                     autoreset_mode=gym.vector.AutoresetMode.SAME_STEP)
    model = ActorCritic().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    norm = RunningNorm(OBS_DIM)
    header = ["update", "env_steps", "wall_s", "episodes", "mean_return", "success_rate", "collision_rate",
              "override_rate", "policy_loss", "value_loss", "entropy", "approx_kl", "val_success", "val_collisions"]
    steps, update, best, wall_offset = 0, 0, -1.0, 0.0
    if resume is not None:  # continue an interrupted run from a checkpoint
        ckpt = torch.load(resume, map_location="cpu", weights_only=False)
        model.load_state_dict(ckpt["state_dict"])
        if "optimizer" in ckpt:
            opt.load_state_dict(ckpt["optimizer"])
        norm.mean, norm.var, norm.count = ckpt["obs_mean"], ckpt["obs_var"], ckpt["obs_count"]
        steps = int(ckpt["env_steps"])
        with (OUT / "train_log.csv").open() as f:
            rows = [r for r in csv.DictReader(f) if int(r["env_steps"]) <= steps]
        update = int(rows[-1]["update"]) if rows else 0
        wall_offset = float(rows[-1]["wall_s"]) if rows else 0.0
        best = max((float(r["val_success"]) - float(r["val_collisions"]) for r in rows if r["val_success"]), default=-1.0)
        with (OUT / "train_log.csv").open("w", newline="") as f:  # drop rows logged after the checkpoint
            w = csv.DictWriter(f, fieldnames=header)
            w.writeheader()
            w.writerows(rows)
        print(f"resumed from {resume.name}: {steps} steps, update {update}, best val score {best}", flush=True)
    obs, _ = envs.reset(seed=seed + update)
    log = open(OUT / "train_log.csv", "a" if resume is not None else "w", newline="")
    writer = csv.writer(log)
    if resume is None:
        writer.writerow(header)
    ep_ret, ep_returns, ep_success, ep_coll = np.zeros(n_envs), [], [], []
    started = time.perf_counter() - wall_offset
    while steps < total_steps:
        update += 1
        frac = 1.0 - steps / total_steps
        for g in opt.param_groups:
            g["lr"] = lr * max(0.1, frac)
        buf_o, buf_a, buf_lp, buf_r, buf_d, buf_v = [], [], [], [], [], []
        overrides = 0
        for _ in range(horizon):
            norm.update(obs)
            o = torch.tensor(norm(obs), device=device)
            with torch.no_grad():
                d = model.dist(o)
                a = d.sample()
                lp, v = d.log_prob(a).sum(-1), model.value(o)
            nobs, r, term, trunc, info = envs.step(a.cpu().numpy())
            done = term | trunc
            buf_o.append(o); buf_a.append(a); buf_lp.append(lp); buf_v.append(v)
            buf_r.append(torch.tensor(r, device=device, dtype=torch.float32))
            buf_d.append(torch.tensor(done, device=device, dtype=torch.float32))
            ep_ret += r
            overrides += int(np.sum(info.get("overridden", np.zeros(n_envs))))
            final = info.get("final_info") or {}
            for i in np.flatnonzero(done):
                ep_returns.append(ep_ret[i]); ep_ret[i] = 0
                src = final if "arrived" in final else info  # SAME_STEP: episode-end info lives in final_info
                ep_success.append(bool(src["arrived"][i])); ep_coll.append(bool(src["collided"][i]))
            obs = nobs
            steps += n_envs
        with torch.no_grad():
            last_v = model.value(torch.tensor(norm(obs), device=device))
        adv = torch.zeros(horizon, n_envs, device=device)
        gae = torch.zeros(n_envs, device=device)
        for t in reversed(range(horizon)):
            nv = last_v if t == horizon - 1 else buf_v[t + 1]
            delta = buf_r[t] + gamma * nv * (1 - buf_d[t]) - buf_v[t]
            gae = delta + gamma * lam * (1 - buf_d[t]) * gae
            adv[t] = gae
        ret = adv + torch.stack(buf_v)
        O, A, LP = torch.cat(buf_o), torch.cat(buf_a), torch.cat(buf_lp)
        ADV, RET = adv.flatten(), ret.flatten()
        ADV = (ADV - ADV.mean()) / (ADV.std() + 1e-8)
        stats = []
        for _ in range(epochs):
            perm = torch.randperm(len(O), device=device)
            for i in range(0, len(O), minibatch):
                idx = perm[i:i + minibatch]
                d = model.dist(O[idx])
                lp = d.log_prob(A[idx]).sum(-1)
                ratio = (lp - LP[idx]).exp()
                pl = -torch.min(ratio * ADV[idx], ratio.clamp(1 - clip, 1 + clip) * ADV[idx]).mean()
                vl = ((model.value(O[idx]) - RET[idx]) ** 2).mean()
                en = d.entropy().sum(-1).mean()
                loss = pl + 0.5 * vl - ent * en
                opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), 0.5); opt.step()
                stats.append((pl.item(), vl.item(), en.item(), ((LP[idx] - lp).mean()).item()))
        pl, vl, en, kl = np.mean(stats, axis=0)
        recent = slice(-100, None)
        val_s = val_c = ""
        if update % eval_every == 0:
            save(model, norm, OUT / "checkpoints" / f"ppo_{steps:08d}.pt", steps, opt)
            val = evaluate_policy(lambda o: act(model, norm, o, device), episodes=10, seed=10_000)
            val_s, val_c = val["success_rate"], val["collision_rate"]
            score = val["success_rate"] - val["collision_rate"]
            if score > best:
                best = score
                save(model, norm, OUT / "ppo_policy.pt", steps)
        writer.writerow([update, steps, round(time.perf_counter() - started, 1), len(ep_returns),
                         round(float(np.mean(ep_returns[recent])) if ep_returns else 0, 3),
                         round(float(np.mean(ep_success[recent])) if ep_success else 0, 3),
                         round(float(np.mean(ep_coll[recent])) if ep_coll else 0, 3),
                         round(overrides / (horizon * n_envs), 4), round(pl, 4), round(vl, 4), round(en, 3),
                         round(kl, 5), val_s, val_c])
        log.flush()
        print(f"upd {update} steps {steps} ret {np.mean(ep_returns[recent]) if ep_returns else 0:.2f} "
              f"succ {np.mean(ep_success[recent]) if ep_success else 0:.2f} coll {np.mean(ep_coll[recent]) if ep_coll else 0:.2f} "
              f"val {val_s} {val_c} {time.perf_counter() - started:.0f}s", flush=True)
    envs.close()
    log.close()
    save(model, norm, OUT / "ppo_last.pt", steps)
    if not (OUT / "ppo_policy.pt").exists():
        save(model, norm, OUT / "ppo_policy.pt", steps)
    return {"env_steps": steps, "updates": update, "wall_s": round(time.perf_counter() - started, 1), "best_val": best}


def act(model: ActorCritic, norm: RunningNorm, obs: np.ndarray, device: str = "cpu") -> np.ndarray:
    with torch.no_grad():
        o = torch.tensor(norm(obs[None] if obs.ndim == 1 else obs), device=device)
        a = model.pi(o).cpu().numpy()  # deterministic: the mean action
    return a[0] if obs.ndim == 1 else a


def save(model: ActorCritic, norm: RunningNorm, path: Path, steps: int, opt: torch.optim.Optimizer | None = None) -> None:
    data = {"state_dict": {k: v.cpu() for k, v in model.state_dict().items()}, "obs_mean": norm.mean,
            "obs_var": norm.var, "obs_count": norm.count, "env_steps": steps}
    if opt is not None:  # lets an interrupted run resume with the same Adam moments
        data["optimizer"] = opt.state_dict()
    torch.save(data, path)


def load(path: Path = OUT / "ppo_policy.pt") -> tuple[ActorCritic, RunningNorm] | None:
    if not path.exists():
        return None
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    model = ActorCritic()
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    norm = RunningNorm(OBS_DIM)
    norm.mean, norm.var, norm.count = ckpt["obs_mean"], ckpt["obs_var"], ckpt["obs_count"]
    return model, norm


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--steps", type=int, default=1_000_000)
    p.add_argument("--envs", type=int, default=12)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--resume", type=Path, default=None, help="checkpoint to continue from (e.g. the latest in checkpoints/)")
    args = p.parse_args()
    print(json.dumps(train(args.steps, args.envs, seed=args.seed, resume=args.resume)))
