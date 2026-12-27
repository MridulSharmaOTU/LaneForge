"""A shared softmax policy over the legal actions in a player's observation."""

import json
import math
from pathlib import Path
from random import Random


class Policy:
    """Score each legal action's features with the same linear model.

    The environment supplies the mask by omitting illegal actions. The number
    of options and the meaning of an index can change after every decision.
    """

    FORMAT = "laneforge-linear-v2"

    def __init__(self, weights):
        if not isinstance(weights, list) or not weights or not all(
            type(w) in (float, int) and math.isfinite(w) for w in weights
        ):
            raise ValueError("Expected a nonempty list of finite policy weights")
        self.weights = weights.copy()

    @classmethod
    def uniform(cls, obs):
        if not obs["features"]:
            raise ValueError("Initialize the policy from a nonterminal observation")
        return cls([0.0] * len(obs["features"][0]))

    def probabilities(self, obs) -> list[float]:
        rows = obs["features"]
        if not rows or len(rows) != len(obs["actions"]):
            raise ValueError("Expected one feature vector per legal action")
        if any(len(row) != len(self.weights) for row in rows):
            raise ValueError("Policy and observation feature sizes differ")
        logits = [sum(w * x for w, x in zip(self.weights, row)) for row in rows]
        peak = max(logits)
        scores = [math.exp(logit - peak) for logit in logits]
        total = sum(scores)
        if not math.isfinite(total):
            raise ValueError("Nonfinite policy scores")
        return [s / total for s in scores]

    def choose(self, obs, rng: Random, *, eligibility: list[float] | None = None) -> int:
        """Sample an index and optionally accumulate the log-policy gradient."""
        probs = self.probabilities(obs)
        if len(probs) == 1:
            return 0
        chosen = rng.choices(range(len(probs)), weights=probs)[0]
        if eligibility is not None:
            # ∇ log π(chosen) = features(chosen) - E_π[features].
            for i, row in enumerate(obs["features"]):
                scale = (i == chosen) - probs[i]
                for j, value in enumerate(row):
                    eligibility[j] += scale * value
        return chosen

    def update(self, gradient: list[float], learning_rate: float) -> None:
        """One ascent step with a unit norm cap for long games."""
        scale = learning_rate / max(1.0, math.hypot(*gradient))
        self.weights = [
            w + scale * g for w, g in zip(self.weights, gradient, strict=True)
        ]

    def save(self, path: str | Path) -> None:
        data = {"format": self.FORMAT, "weights": self.weights}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, allow_nan=False) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("format") != cls.FORMAT:
            raise ValueError("Unknown policy checkpoint format")
        return cls(data.get("weights"))
