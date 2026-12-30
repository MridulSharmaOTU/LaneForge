"""A shared, legal-action actor and a state-value critic, with NumPy backprop."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .encoding import ACTION, EXTRA, LEGENDS, STATE, VOCAB, Menu, encode, prior_weights
from .env import FEATURE_NAMES


FORMAT = "laneforge-actor-critic-v2"
SCHEMA = (*FEATURE_NAMES, *EXTRA, *LEGENDS, *VOCAB)
WIDTH = 48


@dataclass
class Sample:
    menu: Menu
    choice: int
    probability: float = 0.
    value: float = 0.
    advantage: float = 0.
    target: float = 0.


def _batch(samples):
    counts = np.array([len(x.menu.prior) for x in samples])
    starts = np.cumsum(counts) - counts
    return (np.stack([x.menu.state for x in samples]),
            np.vstack([x.menu.actions for x in samples]),
            np.concatenate([x.menu.prior for x in samples]),
            starts, np.repeat(np.arange(len(samples)), counts),
            starts + [x.choice for x in samples])


def _softmax(scores, starts, owners):
    weights = np.exp(scores - np.maximum.reduceat(scores, starts)[owners])
    return weights / np.add.reduceat(weights, starts)[owners]


class DeepPolicy:
    """Two nonlinear layers per head. Score one row per legal candidate."""

    def __init__(self, seed=1, *, prior=None):
        self.prior = prior_weights() if prior is None else prior
        rng = np.random.default_rng(seed)
        self.params = {}
        for name, inputs, outputs in (
            ("s", STATE, WIDTH), ("a", ACTION, WIDTH),
            ("h", WIDTH, WIDTH), ("v", WIDTH, WIDTH),
            ("logit", WIDTH, 1), ("value", WIDTH, 1)
        ):
            self.params[name] = (np.zeros((inputs, outputs)) if outputs == 1
                                 else rng.normal(0, (2 / (inputs + outputs))**.5, (inputs, outputs)))
            if name not in ("a", "logit"):
                self.params[name + "b"] = np.zeros(outputs)

    def _forward(self, state, actions, prior, owners):
        w = self.params
        shared = state @ w["s"] + w["sb"]
        zs = np.tanh(shared)
        zv = np.tanh(zs @ w["v"] + w["vb"])
        values = (zv @ w["value"] + w["valueb"]).ravel()
        za = np.tanh(actions @ w["a"] + (shared if owners is None else shared[owners]))
        zh = np.tanh(za @ w["h"] + w["hb"])
        residual = np.tanh((zh @ w["logit"]).ravel() / 4)
        return prior + 4 * residual, values, (zs, zv, za, zh, residual)

    def predict(self, menu):
        scores, values, _ = self._forward(menu.state, menu.actions, menu.prior, None)
        exp = np.exp(scores - scores.max())
        return exp / exp.sum(), float(values[0])

    def probabilities(self, obs):
        if not obs["actions"]:
            raise ValueError("No legal actions in a terminal observation")
        if len(obs["actions"]) == 1:
            return [1.]
        return self.predict(encode(obs, self.prior))[0].tolist()

    def choose(self, obs, rng, *, eligibility=None):
        if eligibility is not None:
            raise ValueError("Use game.learn to update a deep policy")
        if len(obs["actions"]) == 1:
            return 0
        p = self.probabilities(obs)
        return rng.choices(range(len(p)), weights=p)[0]

    def sample(self, obs, rng):
        menu = encode(obs, self.prior)
        p, value = self.predict(menu)
        choice = rng.choices(range(len(p)), weights=p.tolist())[0]
        return Sample(menu, choice, float(p[choice]), value)

    def gradients(self, samples, *, imitate=False):
        state, actions, prior, starts, owners, chosen = _batch(samples)
        logits, values, cache = self._forward(state, actions, prior, owners)
        p = _softmax(logits, starts, owners)
        logp = np.log(np.maximum(1e-300, p))
        n = len(samples)
        if imitate:
            coeff = np.ones(n)
            dv = np.zeros((n, 1))
            loss = -logp[chosen].mean()
        else:
            adv = np.array([x.advantage for x in samples])
            ratio = p[chosen] / [x.probability for x in samples]
            raw = adv * ratio
            clipped = adv * np.clip(ratio, .8, 1.2)
            coeff = np.where(raw <= clipped, raw, 0.)
            diff = values - [x.target for x in samples]
            dv = (0.5 / n * diff)[:, None]
            loss = np.mean(.25 * diff**2 - np.minimum(raw, clipped))
        # Categorical log probability with a separate softmax per menu.
        grad = p * coeff[owners]
        grad[chosen] -= coeff
        if not imitate:
            entropy = -np.add.reduceat(p * logp, starts)
            loss -= .003 * entropy.mean()
            grad += .003 * p * (logp + entropy[owners])
        w = self.params
        zs, zv, za, zh, residual = cache
        dl = ((grad / n) * (1 - residual**2))[:, None]
        dh = (dl @ w["logit"].T) * (1 - zh**2)
        da = (dh @ w["h"].T) * (1 - za**2)
        dzv = (dv @ w["value"].T) * (1 - zv**2)
        ds = (dzv @ w["v"].T) * (1 - zs**2) + np.add.reduceat(da, starts, axis=0)
        return float(loss), {
            "s": state.T @ ds, "sb": ds.sum(axis=0), "a": actions.T @ da,
            "h": za.T @ dh, "hb": dh.sum(axis=0), "logit": zh.T @ dl,
            "v": zs.T @ dzv, "vb": dzv.sum(axis=0), "value": zv.T @ dv,
            "valueb": dv.sum(axis=0),
        }

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as stream:
            np.savez_compressed(stream, format=FORMAT, schema=SCHEMA, prior=self.prior, **self.params)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as saved:
            if saved["format"].item() != FORMAT or tuple(saved["schema"]) != SCHEMA:
                raise ValueError("Unknown deep checkpoint or incompatible features")
            model = cls(prior=np.zeros((len(LEGENDS), len(FEATURE_NAMES))))
            for k, param in dict(model.params, prior=model.prior).items():
                x = saved[k]
                if x.shape != param.shape or x.dtype.kind != "f" or not np.isfinite(x).all():
                    raise ValueError(f"Invalid parameter {k}")
                param[:] = x
            return model


class Adam:
    """One optimizer per run. Clip the global gradient before updating moments."""

    def __init__(self, model, rate, seed):
        self.model, self.rate = model, rate
        self.rng = np.random.default_rng(seed)
        self.t = 0
        self.m = {k: np.zeros_like(v) for k, v in model.params.items()}
        self.v = {k: np.zeros_like(v) for k, v in model.params.items()}

    def train(self, samples, *, epochs, imitate=False, batch_size=192):
        if not samples:
            raise ValueError("No decisions to train on")
        losses = []
        for _ in range(epochs):
            order = self.rng.permutation(len(samples))
            for start in range(0, len(samples), batch_size):
                minibatch = [samples[i] for i in order[start:start + batch_size]]
                loss, grads = self.model.gradients(minibatch, imitate=imitate)
                norm = sum((g**2).sum() for g in grads.values())**.5
                if not np.isfinite(loss + norm):
                    raise ArithmeticError("Nonfinite gradient")
                losses.append(loss)
                self.t += 1
                alpha = self.rate * (1 - .999**self.t)**.5 / (1 - .9**self.t)
                for k, g in grads.items():
                    g *= .8 / max(.8, norm)
                    self.m[k] = .9 * self.m[k] + .1 * g
                    self.v[k] = .999 * self.v[k] + .001 * g**2
                    self.model.params[k] -= alpha * self.m[k] / (np.sqrt(self.v[k]) + 1e-8)
        return float(np.mean(losses))


def labeled(model, decisions):
    return [Sample(encode(obs, model.prior), index) for obs, index in decisions]


def agreement(model, samples):
    """Choice quality against expert labels, independent of the eventual winner."""
    if not samples:
        return {"decisions": 0}
    probs = [model.predict(x.menu)[0] for x in samples]
    return dict(decisions=len(samples), top1=float(np.mean(
        [np.argmax(p) == x.choice for p, x in zip(probs, samples)])),
        nll=float(-np.mean([np.log(max(1e-300, p[x.choice])) for p, x in zip(probs, samples)])))
