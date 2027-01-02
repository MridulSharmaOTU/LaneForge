# A Deep CFR experiment with a hidden reaction

**Keep Deep CFR experimental for now.** Counterfactual regret minimization (CFR) learns how often to choose each action when the player cannot distinguish several possible deals. In a small showdown where we can calculate the answer exactly, the neural method improved on uniform play. The simpler tabular methods got closer to equilibrium. This benchmark measures a particular tactical problem. It cannot rank full-match policies or determine how much longer to train Phase 2.

## Reproduce the comparison

After the Windows launcher has set up PyTorch, open PowerShell in the extracted project directory and run

```powershell
& "$env:LOCALAPPDATA\LaneForge\runtime-v1\env\Scripts\python.exe" -m game.cfr_study
```

With a Python installation containing NumPy and PyTorch, use `python -m game.cfr_study`. Add `--tabular-only` to run without PyTorch. The experiment runs on CPU, prints JSON and leaves all checkpoints untouched. See [the implementation](game/cfr_study.py) and [the tests](tests/test_cfr_study.py).

## Why hidden information changes the answer

Yasuo has a ready **Wielder of Water** at base. Sett controls **Grove of the God-Willow** with a lone **Pit Rookie**. Yasuo privately holds either En Garde or Stalwart Poro. Sett privately holds either Call to Glory or Cithria of Cloudfield. For this experiment each possibility has a 50% chance, independently. These probabilities are hypothetical.

Yasuo can decline this contest or move in and pass Focus. Sett can pass or cast Call to Glory if available. After Sett casts and passes priority, Yasuo can respond with En Garde if available. All remaining windows are passed. Each side has a single legal damage target. The Duel engine checks legal menus, pays costs and resolves the showdown. The position is constructed and the experiment deliberately restricts other plays.

| Branch | Final Might, Yasuo vs Sett | Yasuo utility |
|---|---|---:|
| Decline this contest | No combat | 0.4 |
| Attack and Sett passes | 4 vs 2 | 1.0 |
| Sett protects, Yasuo passes | 4 vs 5 | −0.6 |
| Sett protects, Yasuo replies | 6 vs 5 | 1.2 |

The evaluation uses +1 for capturing the field, −1 for losing, and a deduction of 0.1 per energy and card spent by the spender. Sett receives the opposite utility. The value of declining represents an alternative play elsewhere. These assumptions give a useful mixed-strategy problem. The numbers are neither win probabilities nor recommended card valuations.

Sett sees the attack and knows whether Call to Glory is available. Sett must use the **same** protection probability against both possible Yasuo hands. Yasuo likewise has to choose whether to attack before seeing Sett's card. At equilibrium Yasuo always attacks with En Garde, attacks 12.5% of the time without it, and always replies when able. Sett protects 75% of the time when able. The attacker's expected utility is 0.7375.

To check the mixing, write *q* for Sett's protection probability when holding Call to Glory. A Yasuo attack without En Garde has expected utility 1 − 0.8*q*. It ties the alternative 0.4 at *q* = 0.75. For Sett, protecting against a weak attack improves utility by 1.6 and protecting against En Garde costs 0.2. With equally likely hands and every strong hand attacking, firing one weak attack for every eight strong attacks makes Sett indifferent.

## Measured results

The default run used 64 simultaneous iterations, 64 external traversals per player per iteration, and seeds 0 through 4. The full-tree method visits the four deals exactly each iteration. These budgets compare algorithms at an equal iteration count. Execution time and numbers of expanded nodes differ.

| Policy | Mean exploitability | Range across seeds |
|---|---:|---:|
| Uniform choices | 0.20625 | Deterministic |
| Full-tree tabular CFR | 0.00523 | Deterministic |
| External-sampling tabular CFR | 0.00743 | 0.00263–0.01098 |
| Deep CFR, learned average strategy | 0.02527 | 0.01262–0.03444 |
| Analytic equilibrium | 0 | Deterministic |

Exploitability here is half the sum of the improvements the two players could gain by unilaterally switching to their best responses. Lower is better. The evaluator enumerates eight pure attacker strategies and two pure defender strategies. Each strategy chooses once per information set. Choosing a different response for each private deal would give a player information they could never have in the game.

The [Deep CFR paper](https://proceedings.mlr.press/v97/brown19b.html) motivates the neural variant. At each traverser's decisions it expands every allowed alternative, and elsewhere it samples the opponent's behavior and the deal. Fresh advantage networks for each player fit the accumulated regret samples. Positive predictions determine the next policy by regret matching. A separate network fits the average strategy. All samples use linear iteration weights. With only four information sets, weighted counts and sums preserve the squared-error fitting objective exactly up to an additive constant. The study uses these summaries in place of a large replay reservoir. Both network types use two 16-unit hidden layers. The default uses 32 Adam updates per advantage fit and 128 for the final strategy fit.

The sampled average strategy before fitting the final strategy network scored 0.02539. The largest error therefore appears earlier in this particular experiment. Five seeds and four information sets are too small to assess the benefits of neural generalization. A follow-up should vary the position, legal menus and hand distributions, then compare with search and frozen Phase 2 policies on held-out matches at a fixed compute budget.
