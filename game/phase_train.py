"""PyTorch learner for BO3 match policy and probability estimates. Parent process only."""

import numpy as np
import torch
from torch.nn import functional as F

from .phase_model import NA, NX
from .torch_ppo import _minibatches


def _expand(chunks, sizes, width, device):
    offsets = np.cumsum([0, *sizes[:-1]]) * width
    indices = np.concatenate([idx + start for start, (idx, _) in zip(offsets, chunks, strict=True)])
    values = np.concatenate([v for _, v in chunks])
    flat = torch.zeros(int(sum(sizes))*width, dtype=torch.float32, device=device)
    flat[torch.as_tensor(indices, device=device, dtype=torch.long)] = torch.as_tensor(values, device=device)
    return flat.view(-1, width)


def _batch(parts, device):
    widths, choices, priors, oldp, pred, target, sx, sa = zip(*parts, strict=True)
    counts = np.concatenate(widths)
    starts = np.cumsum(counts) - counts
    picks = np.concatenate(choices)
    if (np.any(picks < 0) or np.any(picks >= counts) or np.any(counts < 2)
            or np.any(np.concatenate(oldp) <= 0)):
        raise ValueError("Invalid sampled legal menu")
    # The actor sees only eventual match outcome minus its prior estimate.
    # No spending, point shaping, or last-game bonus enters this advantage.
    advantage = np.concatenate(target)[:, 1] - np.concatenate(pred)[:, 1]
    advantage = (advantage - advantage.mean()) / max(.01, float(advantage.std()))
    fixed = np.column_stack((np.log(np.concatenate(oldp)), advantage, np.concatenate(target)))
    data = (_expand(sx, list(map(len, widths)), NX, device),
            _expand(sa, list(map(len, priors)), NA, device),
            torch.as_tensor(np.concatenate(priors), device=device),
            torch.as_tensor(fixed, device=device))
    return data, starts, counts, picks


def forward(w, state, actions, prior, owners):
    shared = state @ w["x"] + w["xb"]
    values = (shared.tanh() @ w["v"] + w["vb"]).tanh() @ w["heads"] + w["bias"]
    action = (actions @ w["a"] + shared[owners]).tanh()
    residual = (action @ w["h"] + w["hb"]).tanh() @ w["actor"]
    logits = prior + 5 * (residual.flatten()/5).tanh()
    return logits, values


def loss(w, data, rows, action_rows, owners, picks):
    x, a, prior, targets = data
    logits, values = forward(w, x[rows], a[action_rows], prior[action_rows], owners)
    # Exact categorical normalization inside each legal menu, no padding.
    peak = torch.full_like(values[:, 0], -torch.inf)
    peak.scatter_reduce_(0, owners, logits.detach(), reduce="amax")
    shifted = logits - peak[owners]
    sums = torch.zeros_like(peak).scatter_add_(0, owners, shifted.exp())
    logp = shifted - sums.log()[owners]
    entropy = -(logp.exp()*logp).sum()/len(rows)
    y = targets[rows]
    ratio = (logp[picks]-y[:, 0]).exp()
    advantage = y[:, 1]
    actor = -torch.minimum(ratio*advantage, ratio.clamp(.8, 1.2)*advantage).mean()
    binary = F.binary_cross_entropy_with_logits(values, y[:, 2:])
    return actor + binary - .003*entropy, binary


class Learner:
    def __init__(self, model, device, optimizer=None):
        self.device = device
        self.model = model
        self.w = {k: torch.nn.Parameter(torch.tensor(v, device=device)) for k, v in model.params.items()}
        self.opt = torch.optim.AdamW(self.w.values(), lr=.00025, weight_decay=.0001)
        if optimizer is not None:
            self.restore(optimizer)

    def update(self, parts, seed, *, epochs=3, batch_size=512):
        data, starts, counts, choices = _batch(parts, self.device)
        rng = np.random.default_rng(seed)
        metrics = []
        for _ in range(epochs):
            for mb in _minibatches(rng, starts, counts, choices, batch_size, self.device):
                self.opt.zero_grad(set_to_none=True)
                objective, binary = loss(self.w, data, *mb)
                objective.backward()
                norm = torch.nn.utils.clip_grad_norm_(self.w.values(), 1.)
                self.opt.step()
                metrics.append(torch.stack([objective.detach(), binary.detach(), norm]))
        log = torch.stack(metrics).cpu().numpy()
        pending = {k: w.detach().cpu().numpy().copy() for k, w in self.w.items()}
        if not np.isfinite(log).all() or not all(np.isfinite(v).all() for v in pending.values()):
            raise ArithmeticError("Nonfinite Phase 2 update. Retaining the previous saved round.")
        self.model.params.update(pending)
        return dict(updates=len(metrics), loss=float(log[:, 0].mean()), bce=float(log[:, 1].mean()))

    def moments(self):
        return {f"opt_{key}_{name}": v.detach().cpu().numpy()
                for key, t in self.w.items() for name, v in self.opt.state[t].items()}

    def restore(self, arrays):
        for k, param in self.w.items():
            for tag in ("step", "exp_avg", "exp_avg_sq"):
                key = f"opt_{k}_{tag}"
                a = arrays[key]
                if a.shape != (() if tag == "step" else tuple(param.shape)) or not np.isfinite(a).all():
                    raise ValueError(f"Corrupt optimizer array {key}")
                self.opt.state[param][tag] = torch.tensor(a, device="cpu" if tag=="step" else self.device)
