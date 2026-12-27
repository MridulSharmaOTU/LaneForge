# Duel rulings and action contract

References use the supplied *Riftbound Core Rules*, RUP5 English, dated 2026-10-09. Numbers below identify rules in that document. Card-specific effects follow the repository's [Origins catalog](resources/cards.json) under rule 002. This implementation targets the three included deck lists and other legal combinations of their supported cards.

## How a decision reaches the agent

The engine performs mandatory transitions until one player needs to choose. This table maps the visible phase to available decisions. A player's turn can contain multiple showdowns, chains and decisions by the opponent.

| Phase | Who chooses | Legal choices and automatic work | Core rules |
|---|---|---|---|
| `mulligan` | First player, then second | `mulligan` identifies zero to two cards. Set them aside, draw replacements, then recycle the set in random order to the bottom. | 110–118, 417, 487 |
| `main` | Turn player | `play`, `activate`, `hide`, `move`, optional `add`, or `end`. Play requires valid targets, timing, placement and total payment. | 316, 349–359, 411, 420–422 |
| `group` | Moving player | `join` another eligible unit to the same destination or `commit` the group. All origins remain unchanged until commitment. | 144, 447–455 |
| `showdown` | Focus holder | `play` or `activate` an Action or Reaction, optionally `add`, or `pass`. The contesting player starts with Focus. | 341–348, 466, 806, 813 |
| `chain` | Priority holder | `play` or `activate` a Reaction, optionally `add`, or `pass`. Two consecutive passes resolve just the newest item. | 312–313, 337–340, 430 |
| `resolve` | Controller of resolving item | Vision offers `keep` or `recycle`. Sprite Call from hand offers `summon` at base or a controlled battlefield. | 185, 420.3, 437, 817 |
| `assign` | Attacker, then defender | `assign` selects the next eligible enemy unit. The engine calculates the legal amount and deals both totals simultaneously. | 467, 815 |
| `order` | Controller of simultaneous triggers | Choose the next effect to put on the chain, bottom first. Each controller orders their own triggers. The last one is automatic. | 383.3.d, 466.2 |
| `target_runes` | Controller of Sona or a delayed Targon's Peak ability | `select_rune` by ID or `finish_targets`, including zero. A recycled rune is no longer a valid target. | 355, 359, 383 |
| `select_showdown` | Turn player | Select between multiple staged fields of the same type. Non-combat showdowns precede combats. | 323.11–13 |
| `finished` | Neither player | No decisions. The winner has at least the victory score and strictly more points than the opponent. | 194, 323.1, 474 |

Locations use −1 for the owner's base and 0 or 1 for the two battlefields. A unit's public ID is assigned on entry. Going to a non-board zone ends that identity. A later play of the same card gets a new ID. Equal copies in hand are interchangeable. The champion zone is a separate public source.

## Setup and scoring

- **Construction (103, 487).** A legend sets domain identity. The chosen champion must match its tag. A main deck has at least 40 cards including the champion, up to three copies per name, and at most three matching signatures. A submitted list needs exactly 12 runes and three different battlefields. The current pool has no supported signatures.
- **Setup (110–118, 487).** Each player contributes one independently random battlefield. The chosen champion and legend start face up outside the shuffled decks. The supplied lists each shuffle 39 remaining main cards and a separate 12-rune deck. The top of either deck is the end of its list. Single recycled objects go to index zero of their own deck. Simultaneous main-deck returns are randomized as a group. Choose the first seat randomly. Deal four cards to each player before mulligans.
- **Turn (315–317).** Resolve the ordered steps below. An unresolved chain suspends progress. Victory at a cleanup stops the sequence.
- **Control (190, 323).** Moving into an uncontrolled or opposing field contests it. A controlled field outside the active fight loses control when its controller has no units there in an open state. An ongoing showdown preserves control until its result. Losing control trashes the former controller's hidden cards.
- **Final point (469–474).** Track scored fields by seat each turn. A hold or conquer can score a given field only once per player each turn. The goal starts at eight and each Aspirant's Climb raises it by one. At one below the goal or higher, a conquest draws a card unless the player has scored every field this turn, including the new one. The field still counts as scored and conquer triggers still fire. A hold can win directly. Check victory before lethal damage at cleanup.
- **Burn Out (414, 432).** Draw the available cards first. On a shortfall, randomize trash into the main deck, give the opponent one point and complete the draw. With no trash, repeated mandatory Burn Outs lead to the opponent winning. An empty rune deck simply stops channeling. Looking at an empty main deck with Vision does not cause Burn Out.

## Turn timing

The observation's `turn_phase` gives the enclosing turn step while `phase` identifies the current decision. The sequence of public `phase` events in `info["events"]` includes steps that required no decision.

1. **Awaken.** Ready the turn player's units, gear, runes and Legend.
2. **Beginning, then Scoring.** Snapshot Beginning triggers, including the controller's Temporary Sprites and each Obelisk of Power on the turn player's first turn. An occupied Obelisk's controller has its ability, but the turn player channels the rune (190.6). Resolve triggers and responses, then Hold all controlled fields. Grove of the God-Willow triggers on a Hold. Its extra draw resolves before Channel.
3. **Channel.** Channel two ready runes, or three on the second player's first turn (487.7). Channel as many as remain. This step is separate from Obelisk and Deathknell effects.
4. **Draw and Main.** Draw one. Clear both resource pools on entering Main. The turn player can take legal actions until they end the phase. Ending remains available even if another action could be taken.
5. **Ending.** Queue Sona at the turn player's battlefields and previously scheduled Targon's Peak effects. Each player orders their simultaneous triggers, starting with the turn player. Choose up to four friendly runes for Sona. Targon's Peak allows up to two runes belonging to either player (355.9). Choose each set in ascending ID order. Finalize before granting priority. Resolve the chain with responses before expiration. Removing Sona after her ability triggered does not cancel it (383.2.a.1).
6. **Expiration.** Check lethal damage, heal all units, expire this-turn effects together, then empty both pools. Permanent buffs remain. Repeat expiration if it produced a chain, then start the other player's Awaken (317.2–3).

## Costs, effects and hidden information

1. **Choose first (355–358).** Choose a source, optional Accelerate cost, legal destination and any mandatory targets. Units normally enter exhausted at their base or a controlled field. Deadbloom Predator can also enter an occupied enemy field and start a contest. Warwick enters ready. Accelerate, a resolved Confront this turn or an existing friendly Magma Wurm can also cause ready entry. Shen retains that placement limit even as a Reaction. Gear enters base. A spell that says “a unit” may target either side, including bases. A battlefield restriction applies across both fields.
2. **Pay (164–168, 356–357, 430, 805, 809).** A ready rune can exhaust for one Energy and then recycle for matching Power. Already exhausted runes can recycle. Accelerate adds one Energy and one matching Power. An opponent targeting Pouty Poro or Deadbloom Predator pays one extra Power of any domain. Combat assignments and untargeted effects bypass Deflect. Kai'Sa's legend supplies spell-only Power. Darius supplies Energy after another card has been finalized this turn. At Action speed, Malzahar can exhaust and kill a friendly unit or gear for two universal Power. Exhausting first allows sacrificing Malzahar himself. A resulting Deathknell goes on the chain after the Add.
3. **Finalize (337–340, 359, 383, 812).** Units and gear enter immediately. Add abilities resolve immediately and preserve the acting player. Spells and non-Add abilities open a response window with the newest item's controller first. Finalized cards count toward Legion even before a spell resolves. Hiding, token creation and abilities do not. A play trigger such as Darius's ready effect uses a separate chain item.
4. **Resolve (055, 124, 359.3.e).** Check each target again. Skip invalid instructions while retaining independent effects. Void Seeker draws even if the target has died. Defy uses the targeted spell’s printed costs. Wind Wall can counter any spell. Each targets one spell ID on the chain. A countered spell goes to trash. Smoke Screen and Stupefy snapshot the actual reduction down to a minimum of one when they resolve (479.4.b).
5. **Hide (107.3, 422, 811).** Pay one unrestricted Power at a controlled field in the neutral main window. Bandle Tree allows two slots. Beginning next turn the card can be played as a Reaction ignoring the base cost. A hidden Sprite Call must place the Sprite at that field. Opponents see occupation and timing, with identities revealed on leaving the zone or game end.
6. **Tokens (179–187, 816–817).** Recruits normally enter exhausted. Sprites enter ready and trigger their own deaths at their controller's next Beginning before scoring. Tokens disappear when leaving the board. Jeweled Colossus gives its controller a private Predict choice when its Vision trigger resolves.

## Combat sequence

1. Select one or more ready units. Base units may move to either field. Battlefield units can return to base unless Vilemaw's Lair forbids it. Windswept Hillock grants Ganking for a field-to-field move. Bilgewater Bully also has Ganking while buffed. Charm moves an enemy by effect without paying a standard move cost. The moved unit’s controller can become attacker on the other player’s turn. Exhaust and relocate the group simultaneously. Resolve cleanup and resulting triggers before opening a staged fight (144, 323, 810).
2. An empty field still opens a non-combat showdown. It grants no combat bonuses and does not heal the board. With opposing units, apply attacker and defender designations. The challenger receives Focus. For simultaneous combat-opening triggers, the attacker places theirs first, then the defender. Resolve the newest first. A unit that joins later gains its designation and can trigger abilities. Stack Assault on attackers and Shield on defenders. Use effective Might, including auras, buffs, and field effects (143, 344, 466, 807, 814).
3. When a voluntary card chain ends, Focus rotates. Trigger-initiated chains and Add abilities preserve Focus. Two consecutive Focus passes close the showdown. During a chain two priority passes resolve one item. Keep the two pass counters separate (337–348).
4. If both sides remain, each seat assigns its side's total Might, attacker first. Stunned units contribute zero combat damage but retain their Might for lethal damage. All Tanks must receive lethal before other targets. Subtract existing marked damage when calculating lethal, require at least one damage at zero Might, and reserve excess for the last unit. Both sides deal simultaneously (142, 467, 815).
5. Kill lethal units, heal **all** units including those outside combat, then recall surviving attackers if defenders remain. Recall preserves exhaustion and ignores movement restrictions. Resolve Deathknells and responses. Record a combat win for the only remaining side unless a recall occurred. A recall, no survivors, or both sides remaining gives **No Result** under 468.3.d. Both sides remaining restages combat. A No Result can still leave one player in control. Establish control, score any eligible conquer, resolve resulting triggers and remove combat designations (456–460, 468, 808).

## Deliberate limits

- The engine covers best-of-one Duel. Match sideboarding, multiplayer, concessions, Equipment and later keywords such as Show Off are outside this training task.
- The default automatic payer spends available resources deterministically and prefers renewable sources before recycling runes. `RiftboundEnv(manual_add=True)` also exposes explicit Add actions for timing and resource choices. Channeled runes have individual IDs. Equivalent gear sources are grouped and automatic payment covers remaining costs. The agent does not select every possible ordering of equivalent payments.
- To keep menus small, select a moving group in ascending public ID order. The last eligible selection commits automatically. This represents every eligible subset without listing every subset in advance.
- Before enabling another card, implement its timing, costs, targets, resolution, continuous effects and any new decision windows. Add positive and negative rule scenarios, then add its exact catalog name to `SUPPORTED` and a tested deck. A change to a supported card's rules text also requires reviewing its implementation.

## Verification

Run `python -m unittest discover -v`. [The seeded timing tests](tests/test_phase_order.py) use only actions from actual shuffled games. [The showdown tests](tests/test_showdown_audit.py) also construct card-conserving positions to reach rare interactions. The tests cover payment, construction, hidden information, seeded reproduction, illegal-input rejection, combat, scoring, Burn Out, tokens, learning and replay. The `--debug` switch additionally checks main and rune card conservation, nonnegative resources, control, hidden capacity, lethal cleanup and availability of a legal decision. Run without Python's `-O` flag so these diagnostic assertions remain active. Index validation and deck checks use explicit exceptions in all modes.
