"""Run a small, deterministic strategy-fusion regression with the real ISMCTS.

Use python -m game.search_checks. Only the game and neural model are replaced.
The future action must be a function of the observer's information. Optimizing
it separately in each sampled world would incorrectly value a blind guess at 1.
"""

from array import array
from dataclasses import dataclass
from statistics import mean
from types import SimpleNamespace

from .ismcts import Budget, search
from .search_world import Position


ROOT = ({"kind": "take_75"}, {"kind": "wait"})
GUESS = ({"kind": "guess_A"}, {"kind": "guess_B"})
PRIVATE = ({"kind": "mark_A"}, {"kind": "mark_B"})
TIMINGS = ("hidden", "before", "after", "opponent_only")


class _Policy:
    def __init__(self, prior):
        self.prior = prior

    def predict(self, obs):
        actions = obs["actions"]
        if actions == PRIVATE:
            # Only the opponent sees this card. Their private choice must
            # have no effect on the observer's next information set.
            p = 1. - obs["duel"]["state"]["peek"]
        else:
            p = self.prior
        return SimpleNamespace(probabilities=array("d", (p, 1-p)))


class _Position(Position):
    def __init__(self, timing, player):
        self.actor, self.seat = player, 0
        self.timing = timing
        self.obs = self.observe(ROOT, 1)

    def observe(self, actions, turn, seat=0, **state):
        return dict(actions=actions, player=self.actor ^ seat, starter=self.actor,
                    phase="play", score=(1, 1),
                    duel=dict(turn=turn, player=seat, state=state))

    def sample(self, rng, *, debug=False):
        # No deterministic A/B alternation a search could learn to exploit.
        return _Match(self, rng.randrange(2), rng.randrange(4) < 3)


class _Match:
    def __init__(self, root, card, immediate):
        self.root, self.card, self.immediate = root, card, immediate
        self.current = root.obs
        self.duel = SimpleNamespace(game=SimpleNamespace(
            actor=0, events=[], chain=[], showdown=None, turn=1))

    def step(self, i):
        g = self.duel.game
        g.events = []
        reveal = dict(kind="reveal", player=1, zone="hand", cards=("AB"[self.card],))
        if g.turn == 1 and i == 1:
            g.turn = 2
            g.events.append(dict(kind="turn", turn=2))
            # Keep the current board and guess menu identical. Remembering
            # the public event is the only way to distinguish A from B.
            if self.root.timing == "before":
                g.events.append(reveal)
            if self.root.timing == "opponent_only":
                g.actor = 1
                self.current = self.root.observe(PRIVATE, 2, seat=1, peek=self.card)
            else:
                self.current = self.root.observe(GUESS, 2)
            return self.current, None, False, False, {}
        if g.actor == 1:
            if i != self.card:
                raise AssertionError("Opponent did not use its own private observation")
            g.actor = 0
            self.current = self.root.observe(GUESS, 2)
            return self.current, None, False, False, {}
        won = self.immediate if g.turn == 1 else i == self.card
        if g.turn == 2 and self.root.timing == "after":
            g.events.append(reveal)
        winner = self.root.actor if won else 1-self.root.actor
        return {}, None, True, False, dict(winner=winner)


@dataclass(frozen=True)
class Trial:
    take: float
    wait: float
    choice: int
    nodes: int


def trial(timing, seed, simulations, *, balanced, prior=.5):
    if timing not in TIMINGS:
        raise ValueError("Unknown reveal timing")
    result = search(_Position(timing, seed % 2), _Policy(prior), seed=seed,
                    budget=Budget(simulations, turns=3, steps=5, noise=0),
                    balanced=balanced)
    if result.stats["match_ends"] != result.summary["simulations"]:
        raise AssertionError("Each simulation must reach a true terminal payoff")
    take, wait = result.summary["actions"]
    return Trial(take["value"], wait["value"], result.index, result.stats["expanded"])


def check(simulations, seeds, *, balanced, biased=False):
    """Gate information boundaries and decision quality using fixed test seeds."""
    results = {}
    for timing in TIMINGS:
        revealed = timing == "before"
        # Stress an overconfident network. The wrong root option and the
        # same fixed guess in every world each receive 99.9% of the prior.
        prior = (.999 if revealed else .001) if biased else .5
        rows = [trial(timing, seed, simulations, balanced=balanced, prior=prior)
                for seed in range(seeds)]
        expected_nodes = 2 if revealed else 1
        if any(r.nodes != expected_nodes for r in rows):
            raise AssertionError(f"{timing} must have {expected_nodes} guess information set(s)")
        if timing in ("after", "opponent_only") and rows != results["hidden"]:
            raise AssertionError(f"{timing} changed a choice or value despite no public evidence")
        if mean(r.choice == int(revealed) for r in rows) < .90:
            raise AssertionError(f"{timing} chose the optimal action on fewer than 90% of seeds")
        # Adaptive visit counts bias per-seed means of infrequently tried
        # moves. Only compare balanced estimates to the known probabilities.
        if balanced:
            target = 1. if revealed else .5
            if (abs(mean(r.take for r in rows) - .75) > .04
                    or abs(mean(r.wait for r in rows) - target) > .06):
                raise AssertionError(f"{timing} balanced values differ from .75 and {target}")
        results[timing] = rows
    return results


def main():
    print("Take wins 75%. A guess wins 50%, or 100% with a reveal before guessing.")
    for label, simulations, seeds, balanced, biased in (
        ("Balanced analysis", 1024, 8, True, False),
        ("Live selection", Budget().simulations, 64, False, False),
        ("Live with 99.9% wrong root prior", Budget().simulations, 64, False, True),
    ):
        print(f"\n{label} | {simulations} simulations | {seeds} seeds")
        print("Card timing      Take     Wait    Correct   Guess sets")
        results = check(simulations, seeds, balanced=balanced, biased=biased)
        for timing, rows in results.items():
            correct = sum(r.choice == int(timing == "before") for r in rows)
            print(f"{timing:14} {mean(r.take for r in rows):7.2%}  "
                  f"{mean(r.wait for r in rows):7.2%}   {correct:2}/{seeds:<2}       {rows[0].nodes}")
    print("\nPASS. At least 90% correct choices per case. Only balanced values are scored.")


if __name__ == "__main__":
    main()
