"""Optional batched PPO updates. Only the learner process needs PyTorch."""

from copy import deepcopy

import numpy as np

from .deep import _batch


def _pack(samples, device):
    """Transfer the round once. Retain only menu boundaries for shuffling."""
    import torch

    states, actions, prior, starts, _, chosen = _batch(samples)
    bounds = np.append(starts, len(prior))
    if np.any(chosen < starts) or np.any(chosen >= bounds[1:]):
        raise ValueError("Invalid action for a legal menu")
    targets = np.array([(x.probability, x.advantage, x.target) for x in samples])
    if not np.all((0 < targets[:, 0]) & (targets[:, 0] <= 1)):
        raise ValueError("Invalid sampling probability")
    # Form log probabilities before narrowing to float32 for very rare moves.
    targets[:, 0] = np.log(targets[:, 0])
    data = tuple(torch.from_numpy(a.astype(np.float32, copy=False)).to(device)
                 for a in (states, actions, prior, targets))
    return data, starts, np.diff(bounds), chosen - starts


def _minibatches(rng, starts, counts, choices, batch_size, device):
    """Shuffle decisions without padding, truncating or splitting a legal menu."""
    import torch

    n = len(starts)
    order = rng.permutation(n)
    sizes = counts[order]
    offsets = np.append(0, np.cumsum(sizes))
    owners = np.repeat(np.arange(n), sizes)
    action_rows = np.arange(len(owners)) + (starts[order] - offsets[:-1])[owners]
    chosen = offsets[:-1] + choices[order]
    # One index upload per epoch. Host offsets let us slice without GPU sync.
    indices = np.concatenate((order, chosen, action_rows, owners)).astype(np.int64, copy=False)
    rows, picks, actions, menus = torch.from_numpy(indices).to(device).split(
        [n, n, len(owners), len(owners)])
    for i in range(0, n, batch_size):
        j = min(i + batch_size, n)
        lo, hi = int(offsets[i]), int(offsets[j])
        yield rows[i:j], actions[lo:hi], menus[lo:hi] - i, picks[i:j] - lo


def _loss(w, data, rows, action_rows, owners, chosen):
    """Same model, clipped surrogate, critic loss and entropy as DeepPolicy."""
    import torch

    states, actions, prior, targets = data
    shared = states[rows] @ w["s"] + w["sb"]
    hidden = (shared.tanh() @ w["v"] + w["vb"]).tanh()
    values = (hidden @ w["value"] + w["valueb"]).flatten()
    actor = (actions[action_rows] @ w["a"] + shared[owners]).tanh()
    features = (actor @ w["h"] + w["hb"]).tanh()
    logits = prior[action_rows] + 4 * ((features @ w["logit"]).flatten() / 4).tanh()

    # Segmented log-softmax over the legal candidates for each decision.
    peak = torch.full_like(values, -torch.inf)
    peak.scatter_reduce_(0, owners, logits.detach(), reduce="amax")
    centered = logits - peak[owners]
    sums = torch.zeros_like(values).scatter_add_(0, owners, centered.exp())
    logp = centered - sums.log()[owners]
    old, advantages, returns = targets[rows].unbind(1)
    ratio = (logp[chosen] - old).exp()
    clipped = torch.minimum(advantages * ratio, advantages * ratio.clamp(.8, 1.2))
    entropy = -(logp.exp() * logp).sum() / len(rows)
    return (.25 * (values - returns).square() - clipped).mean() - .003 * entropy


def train(optimizer, samples, *, epochs, batch_size, device="cuda"):
    """Train one round and commit to the portable NumPy optimizer on success.

    CUDA and numeric failures leave the original model, moments, update count
    and shuffle RNG untouched so the caller can retry the same round on CPU.
    """
    import torch

    if not samples or epochs < 1 or batch_size < 1:
        raise ValueError("Expected samples and positive epochs and batch size")
    data, starts, counts, choices = _pack(samples, device)
    params = optimizer.model.params
    sizes = [x.size for x in params.values()]
    # A flat parameter vector allows one set of Adam kernels per minibatch.
    arrays = np.stack([np.concatenate([group[k].ravel() for k in params])
                       for group in (params, optimizer.m, optimizer.v)])
    bank = torch.from_numpy(arrays.astype(np.float32)).to(device)
    vector, m, v = bank[0].requires_grad_(), bank[1], bank[2]
    rng, t = deepcopy(optimizer.rng), optimizer.t
    losses, norms = [], []
    for _ in range(epochs):
        for indices in _minibatches(rng, starts, counts, choices, batch_size, device):
            weights = {k: x.view(params[k].shape) for k, x in zip(params, vector.split(sizes))}
            loss = _loss(weights, data, *indices)
            grad, = torch.autograd.grad(loss, vector)
            norm = torch.linalg.vector_norm(grad)
            losses.append(loss.detach())
            norms.append(norm)
            t += 1
            alpha = optimizer.rate * (1 - .999**t)**.5 / (1 - .9**t)
            with torch.no_grad():
                grad.mul_(.8 / norm.clamp_min(.8))
                m.mul_(.9).add_(grad, alpha=.1)
                v.mul_(.999).addcmul_(grad, grad, value=.001)
                vector.addcdiv_(m, v.sqrt().add_(1e-8), value=-alpha)

    metrics = torch.stack(losses + norms).cpu().numpy()
    result = bank.detach().cpu().numpy().astype(np.float64)
    if not np.isfinite(metrics).all() or not np.isfinite(result).all():
        raise ArithmeticError("Nonfinite PPO loss, gradient or parameter")
    groups = [{k: x.reshape(params[k].shape) for k, x in zip(params, group)}
              for group in (np.split(row, np.cumsum(sizes)[:-1]) for row in result)]
    optimizer.model.params, optimizer.m, optimizer.v = groups
    optimizer.rng, optimizer.t = rng, t
    return float(metrics[:len(losses)].mean(dtype=np.float64))
