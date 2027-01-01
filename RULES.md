# Match and Duel rulings

References use the supplied *Riftbound Core Rules*, RUP5 English, dated 2026-10-09. Numbers below identify rules in that document. Card-specific effects follow the repository's [Origins catalog](resources/cards.json) under rule 002. The target is the six supplied Origins tournament lists, including all their sideboards and battlefields. Additional effects used by older regression scenarios are still implemented.

## Best-of-three setup

[Match](game/match.py) tracks stable player IDs 0 and 1 throughout the match. The [six registrations](resources/bo3.json) add eight reserve cards and the three labeled field preferences per player to the [original decks](resources/decks). [Match tests](tests/test_match.py) cover seat changes, sealed choices, swaps, field use and outcomes.

**Core rules.** CR 103, 110–118 and 488 govern deck construction, setup and Match. Both legends and chosen champions are public. Each player privately selects one unused field. Both are revealed together. The same name can appear in two independent slots when supplied by different players. A game win removes both fields from their respective owners' choices for the rest of the match. Each game resets the board and score and shuffles fresh decks. The first player with two game wins takes the match. A simulation timeout discards the incomplete match from training. It never awards a game win or counts as a tournament draw. The engine does not simulate clock draws or the field reuse exception for a game with no winner under CR 488.5.a.

**Format assumptions.** The supplied core PDF does not fully specify tournament sideboarding or the choice of starting player. These conventions apply to this training pool. They have not been independently verified against event regulations.

1. In Game 1 each player submits a field before the roll. The winner of a fair random tiebreak chooses first or second after seeing the fields and before seeing an opening hand. Both use registered decks.
2. In later games the previous loser chooses first or second before swaps and field selection. Each player privately chooses zero to eight one-for-one exchanges. The model can finish at zero or after any completed exchange. Reserve copies and main copies are tracked by name. An identical swap in both directions is redundant and omitted. Neither player sees the other submission. The guide to [Phase 2](PHASE2.md) explains learned choices.
3. Each new configuration starts from the registered list. This represents every legal post-board composition, including a full reversal of Game 2 changes. The 39-card shuffled main plus the chosen champion stays at 40. The chosen copy, legend, 12 runes and three registered fields stay fixed. Another copy of the chosen champion in the main deck or reserve is eligible. The 48-card combined pool must satisfy three-copy, signature and domain restrictions.
4. The registered plan uses the Game 1 label, then the label for the player's actual Game 2 starting position, then the only unused battlefield. With field learning enabled, all unused fields are legal. Players cannot inspect the other's selection until both have submitted.
5. In each game local seat 0 starts. XOR of the local seat with the stable starter ID returns the stable player ID. Public history preserves game outcomes, points, starters, choosers, played fields and named public disclosures for each seat. A hand reveal preserves multiplicity without exposing the order drawn. A card seen twice can be the same copy. Private looks, mulligan identities, unrevealed cards and opponent swaps stay out of that history. CR 422.4 exposes facedown cards on departure or at game end. No private zone contents carry over as policy observations.

The outer decision menu uses `battlefield`, `start`, `board_in`, `board_out` and `play` phases. The `board_done` action commits a balanced list. Within `play`, `obs["duel"]` holds the current game observation for the acting seat. The match returns zero reward between games and +1 or −1 at match completion. The trainer separately labels each game outcome.

## How a decision reaches the agent

The engine performs mandatory transitions until one player needs to choose. This table maps the visible phase to available decisions. A player's turn can contain multiple showdowns, chains and decisions by the opponent.

| Phase | Who chooses | Legal choices and automatic work | Core rules |
|---|---|---|---|
| `mulligan` | First player, then second | `mulligan` identifies zero to two cards. Set them aside, draw replacements, then recycle the set in random order to the bottom. | 110–118, 417, 487 |
| `main` | Turn player | `play`, `activate`, `hide`, `move`, optional `add`, or `end`. Play requires valid targets, timing, placement and total payment. | 316, 349–359, 411, 420–422 |
| `group` | Moving player | `join` another eligible unit to the same destination or `commit` the group. All origins remain unchanged until commitment. | 144, 447–455 |
| `showdown` | Focus holder | `play` or `activate` an Action or Reaction, optionally `add`, or `pass`. The contesting player starts with Focus. | 341–348, 466, 806, 813 |
| `chain` | Priority holder | `play` or `activate` a Reaction, optionally `add`, or `pass`. Two consecutive passes resolve just the newest item. | 312–313, 337–340, 430 |
| `aim` | Spell controller | Select the remaining hits of Falling Star or Icathian Rain. The last choice plays the card and pays for every target. No priority passes between hits. | 355–357, 809 |
| `target` | Trigger controller | Choose units, a card in trash, a rune, gear or a legend. Optional effects and taxed triggers may be declined. | 383.3, 403–405 |
| `resolve` | Controller of resolving item | Choose a card for Stacked Deck, a discard, a payment for Bullet Time, a channel or draw for Qiyana, or a unit destination for Dazzling Aurora. | 204.3, 359, 420.3, 437 |
| `replacement` | Controller of a dying unit | Choose one simultaneous victim to protect, or decline an optional save. Resume lethal cleanup before opening priority. | 369–373, 468 |
| `assign` | Attacker, then defender | `assign` selects the next eligible enemy unit. The engine calculates the legal amount and deals both totals simultaneously. | 467, 815 |
| `order` | Controller of simultaneous triggers | Choose the next effect to put on the chain, bottom first. Each controller orders their own triggers. The last one is automatic. | 383.3.d, 466.2 |
| `target_runes` | Controller of Annie, Sona or a delayed Targon's Peak ability | `select_rune` by ID or `finish_targets`, including zero. A recycled rune is no longer a valid target. | 355, 359, 383 |
| `select_showdown` | Turn player | Select between multiple staged fields of the same type. Non-combat showdowns precede combats. | 323.11–13 |
| `finished` | Neither player | No decisions. The winner has at least the victory score and strictly more points than the opponent. | 194, 323.1, 474 |

Locations use −1 for the owner's base and 0 or 1 for the two battlefields. A unit's public ID is assigned on entry. Going to a non-board zone ends that identity. A later play of the same card gets a new ID. Equal copies in hand are interchangeable. The champion zone is a separate public source.

## Setup and scoring

- **Construction (103, 487–488).** A legend sets domain identity. The chosen champion must match its tag. A main deck has at least 40 cards including the champion, up to three copies per name, and at most three matching signatures. A submitted list needs exactly 12 runes and three different battlefields. The signature spells in these lists are Showstopper, Icathian Rain and Bullet Time.
- **Setup (110–118, 487–488).** BO3 uses the schedule above. The earlier fixed BO1 mode uses the first field in each deck file. Identical copies retain independent slots and effects. The chosen champion and legend start face up outside the shuffled decks. The supplied lists each shuffle 39 remaining main cards and a separate 12-rune deck. The top of either deck is the end of its list. Single recycled objects go to index zero of their own deck. Simultaneous main-deck returns are randomized as a group. In fixed BO1 the first deck starts. Each ordered matchup has its own seed. Non-fixed historical test fixtures retain their random starter and battlefield selection. Deal four cards to each player before mulligans.
- **Turn (315–317).** Resolve the ordered steps below. An unresolved chain suspends progress. Victory at a cleanup stops the sequence.
- **Control (190, 323).** Moving into an uncontrolled or opposing field contests it. A controlled field outside the active fight loses control when its controller has no units there in an open state. An ongoing showdown preserves control until its result. Losing control trashes the former controller's hidden cards.
- **Final point (469–474).** Track scored fields by seat each turn. A hold or conquer can score a given field only once per player each turn. The goal starts at eight and each Aspirant's Climb raises it by one. At one below the goal or higher, a conquest draws a card unless the player has scored every field this turn, including the new one. The field still counts as scored and conquer triggers still fire. A hold can win directly. Check victory before lethal damage at cleanup.
- **Burn Out (414, 432).** Draw the available cards first. On a shortfall, randomize trash into the main deck, give the opponent one point and complete the draw. With no trash, repeated mandatory Burn Outs lead to the opponent winning. An empty rune deck simply stops channeling. Looking at an empty main deck with Vision does not cause Burn Out.

## Turn timing

The observation's `turn_phase` gives the enclosing turn step while `phase` identifies the current decision. The sequence of public `phase` events in `info["events"]` includes steps that required no decision.

1. **Awaken.** Ready the turn player's units, gear, runes and Legend.
2. **Beginning, then Scoring.** Snapshot Beginning triggers. Each copy of The Arena’s Greatest grants the turn player a point on that player’s first turn. This is separate from scoring a battlefield. Other supported starting effects include Temporary Sprites and Obelisk of Power. An occupied Obelisk's controller has its ability, but the turn player channels the rune (190.6). Resolve triggers and responses, then Hold all controlled fields. Grove of the God-Willow triggers on a Hold. Its extra draw resolves before Channel.
3. **Channel.** Channel two ready runes, or three on the second player's first turn (487.7, 488.7). Channel as many as remain. This step is separate from Obelisk and Deathknell effects.
4. **Draw and Main.** Draw one. Clear both resource pools on entering Main. The turn player can take legal actions until they end the phase. Ending remains available even if another action could be taken.
5. **Ending.** Queue Annie, Dark Child, each Dazzling Aurora, Sona at the turn player’s battlefields and scheduled Targon’s Peak effects as applicable. Annie targets up to two runes. Aurora reveals through the next unit, banishes and plays it ignoring its printed cost, then recycles the rest. Each player orders their simultaneous triggers, starting with the turn player. Choose up to four friendly runes for Sona. Targon's Peak allows up to two runes belonging to either player (355.9). Choose each set in ascending ID order. Finalize before granting priority. Resolve the chain with responses before expiration. Removing Sona after her ability triggered does not cancel it (383.2.a.1).
6. **Expiration.** Check lethal damage, heal all units, expire this-turn effects together, then empty both pools. Permanent buffs remain. Repeat expiration if it produced a chain, then start the next queued player's Awaken (317.2–3, 734–738).

## Battlefield effects in the six registrations

Each copy has its own location and trigger history. Conquer abilities trigger when the player scores that battlefield by conquering, including when the final-point rule replaces a point with a draw (383.4.c, 473). Players can respond after an ability joins the chain. The [battlefield tests](tests/test_bo3_fields.py) exercise these choices through the legal menus.

| Battlefield | Timing and effect |
|---|---|
| Monastery of Hirana | On conquest, decline or spend a buff from any friendly unit, including one in base, while finalizing the trigger. Draw one on resolution if paid (383.3, 702.2). |
| Sigil of the Storm | On resolution of the conquest trigger, choose one of your remaining runes by ID, ready or exhausted. Recycle it to the bottom of the rune deck without gaining resources. Skip this instruction if none remain (355.10.f, 417). |
| The Candlelit Sanctum | On resolution after conquest, privately look at the top two cards or as many as remain. Recycle neither, one or both. Put any kept cards back on top in either order. Recycling both randomizes their order on the bottom (417.5). |
| Zaun Warrens | On resolution after conquest, discard a card of your choice if possible, then draw one even if the hand was empty. A discarded Scrapheap triggers a separate draw (423.4). |
| The Dreaming Tree | The first time each player targets a friendly unit here with a spell each turn, that player draws one through a trigger above the spell. Countering the spell leaves the trigger intact. Spending a buff as a cost does not target its bearer (190.6, 355.10.c, 383.4.b). |
| The Arena's Greatest and Obelisk of Power | At the start of each player's first Beginning, that player gains a point or channels a rune, respectively. Each copy triggers separately. |
| Aspirant's Climb | Each copy increases the victory score by one, up to ten with two copies. |
| Grove of the God-Willow | Holding here triggers a draw before Channel. |
| Reaver's Row | When defending here, the defender may move one friendly unit here to base. This triggers once per combat. |
| Targon's Peak | Conquering here schedules an end-of-turn trigger to ready up to two runes belonging to either player. |
| Windswept Hillock | Units here have Ganking and can make a standard move directly to the other battlefield. |

## Costs, effects and hidden information

1. **Choose first (355–358).** Choose a source, optional Accelerate cost, legal destination and any mandatory targets. Units normally enter exhausted at their base or a controlled field. Deadbloom Predator can also enter an occupied enemy field and start a contest. Sneaky Deckhand may enter an unoccupied and uncontrolled field. Master Yi, Honed and Warwick enter ready. Accelerate, a resolved Confront this turn or an existing friendly Magma Wurm can also cause ready entry. Shen retains that placement limit even as a Reaction. Gear enters base. A spell that says “a unit” may target either side, including bases. A battlefield restriction applies across both fields.
2. **Pay (164–168, 356–357, 430, 805, 809).** A ready rune can exhaust for one Energy and then recycle for matching Power. Already exhausted runes can recycle. Accelerate adds one Energy and one matching Power. An opponent targeting Pouty Poro, Deadbloom Predator, Qiyana or a Mighty Fiora pays one extra Power of any domain for each selection. A multi-domain card’s matching Power can come from either of its own domains. Call to Glory can spend a buff to waive the printed cost while preserving Deflect. Meditation and Clockwork Keeper offer optional additional costs. Combat assignments and untargeted effects bypass Deflect. Kai'Sa's legend supplies spell-only Power. The additional test legend Darius, Hand of Noxus supplies Energy after another card has been finalized this turn. At Action speed, Malzahar can exhaust and kill a friendly unit or gear for two universal Power. Exhausting first allows sacrificing Malzahar himself. A resulting Deathknell goes on the chain after the Add.
3. **Finalize (337–340, 359, 383, 812).** Units and gear enter immediately. Add abilities resolve immediately and preserve the acting player. Spells and non-Add abilities open a response window with the newest item's controller first. Finalized cards count toward Legion even before a spell resolves. Hiding, token creation and abilities do not. A play trigger such as Darius, Trifarian’s second-card ready effect uses a separate chain item. A countered spell counts for Legion but cannot produce a spell-resolution trigger for Ravenbloom Student (420.4).
4. **Resolve (055, 124, 359.3.e).** Check each target again. Skip invalid instructions while retaining independent effects. Void Seeker draws even if the target has died. Defy uses the targeted spell’s printed costs. Wind Wall can counter any spell. Each targets one spell ID on the chain. A countered spell goes to trash. Smoke Screen and Stupefy snapshot the actual reduction down to a minimum of one when they resolve (479.4.b).
5. **Hide (107.3, 422, 811).** Pay one unrestricted Power at a controlled field in the neutral main window. Bandle Tree allows two slots. Beginning next turn the card can be played as a Reaction ignoring the base cost. Hidden Blade and Fight or Flight played from hiding must target a unit at that same battlefield. Tideturner can choose another location because its text requires one. A hidden Hourglass enters at the field and is recalled to base. A hidden Sprite Call must place the Sprite at that field. Opponents see occupation and timing, with identities revealed on leaving the zone or game end.
6. **Tokens (179–187, 816–817).** Recruits normally enter exhausted. Sprites enter ready and trigger their own deaths at their controller's next Beginning before scoring. Tokens disappear when leaving the board. Jeweled Colossus gives its controller a private Predict choice when its Vision trigger resolves.

## Choices during the new interactions

- **Private zones.** Stacked Deck presents the top three cards or as many as remain to its controller. Take one into hand and recycle the rest together. Sabotage lets the caster recycle one revealed non-unit. Mindsplitter lets the controller select a revealed card to discard. Discarding Scrapheap triggers a draw. Returning a unit to hand ends its public board identity and clears board modifiers.
- **Moves.** The first Move each turn by Miss Fortune, Captain can ready another exhausted object. Traveling Merchant discards and then draws on a Move. A Recall does not trigger either effect. Yasuo’s legend moves a friendly unit to or from its base. Ride the Wind readies the unit after its effect Move. A Tideturner swap moves both units together.
- **Combat triggers.** Reaver’s Row gives the defender one optional move to base per combat. Yasuo, Remorseful chooses an enemy at his battlefield when his trigger finalizes. Recheck location and Might on resolution. Master Yi’s legend gives a lone friendly defender +2 Might. Sett, Kingpin counts each buffed friendly unit at his battlefield, including himself if buffed. Fiora gains Deflect, Ganking and Shield when Mighty.
- **Saving a unit.** Zhonya’s Hourglass is mandatory and is killed in place of a dying friendly unit. Sett’s legend can spend one unrestricted Power, exhaust and spend the victim’s buff to save a buffed unit. The unit heals, exhausts and returns to base. Sett readies on conquer. Hidden Blade’s linked draw can still happen following a death replacement. If its target becomes illegal, the linked draw is also lost.

## Sideboard card rulings

These nine cards extend the existing pool. [The interaction tests](tests/test_side_cards.py) exercise their legal choices and responses.

| Card | What to check in a replay |
|---|---|
| Facebreaker | Choose a friendly and an enemy unit at the same battlefield. From hiding, both must be there and Deflect still applies. Recheck the original targets on resolution. If a reaction splits them between two fields, choose which to stun (355.11, 424, 811). |
| Fading Memories | Give a unit at a battlefield or any gear Temporary. Multiple grants produce one kill trigger at its controller’s next Beginning before scoring. Moving preserves the effect. Returning to hand clears it (124, 816). |
| Salvage | Choose zero or one gear on play. Choose whether to kill a still-legal target on resolution. Draw one either way, including if the target disappeared (355.12–13, 359.3.e). |
| Sett, Brawler | Playing him and conquering with him each trigger a buff. In an open Main window, spend his buff as the activation cost. His +4 Might lasts until expiration. |
| Time Warp | Resolution banishes the spell and inserts a full turn immediately after the current one. A countered copy goes to trash. Additional turns leave normal order and first-turn bonuses intact. A next-turn Hold reward tracks the scorer’s actual next turn (734–738). |
| Unchecked Power | Exhaust every friendly unit, including those at base, then deal 12 to units on both sides at both battlefields. This targets no units and incurs no Deflect cost. |
| Unyielding Spirit | Prevent spell and ability damage for the rest of the turn, including damage from Yasuo’s attack trigger. Combat and Challenge deal damage from units, so both still work (418.6, 438). |
| Vayne, Hunter | She enters ready if an opponent controls a battlefield and has Assault 3 when attacking. On conquer, pay one Energy at trigger finalization or decline. If paid, she returns to hand on resolution if still on the board (383.3). |
| Volibear, Imposing | Shield 3 applies while defending. Tank affects assignment order. An opponent’s group move to another battlefield triggers one draw, including when Volibear is at base. A Recall never triggers it (144.3, 412.4, 458). |

## Combat sequence

1. Select one or more ready units. Base units may move to either field. Battlefield units can return to base unless Vilemaw's Lair forbids it. Miss Fortune, Captain, Vi and Master Yi, Honed have Ganking for field-to-field moves. Miss Fortune’s legend can grant Ganking for the turn. Windswept Hillock also grants it. Bilgewater Bully also has Ganking while buffed. Charm moves an enemy by effect without paying a standard move cost. The moved unit’s controller can become attacker on the other player’s turn. Exhaust and relocate the group simultaneously. Resolve cleanup and resulting triggers before opening a staged fight (144, 323, 810).
2. An empty field still opens a non-combat showdown. It grants no combat bonuses and does not heal the board. With opposing units, apply attacker and defender designations. The challenger receives Focus. For simultaneous combat-opening triggers, the attacker places theirs first, then the defender. Resolve the newest first. A unit that joins later gains its designation and can trigger abilities. Stack Assault on attackers and Shield on defenders. Use effective Might, including auras, buffs, and field effects (143, 344, 466, 807, 814).
3. When a voluntary card chain ends, Focus rotates. Trigger-initiated chains and Add abilities preserve Focus. Two consecutive Focus passes close the showdown. During a chain two priority passes resolve one item. Keep the two pass counters separate (337–348).
4. If both sides remain, each seat assigns its side's total Might, attacker first. Stunned units contribute zero combat damage but retain their Might for lethal damage. All Tanks must receive lethal before other targets. Subtract existing marked damage when calculating lethal, require at least one damage at zero Might, and reserve excess for the last unit. Both sides deal simultaneously (142, 467, 815).
5. Apply any death replacements, kill remaining lethal units, heal **all** units including those outside combat, then recall surviving attackers if defenders remain. Recall preserves exhaustion and ignores movement restrictions. Resolve Deathknells and responses. Record a combat win for the only remaining side unless a recall occurred. A recall, no survivors, or both sides remaining gives **No Result** under 468.3.d. Both sides remaining restages combat. A No Result can still leave one player in control. Establish control, score any eligible conquer, resolve resulting triggers and remove combat designations (456–460, 468, 808).

## Deliberate limits

- The engine covers the six supplied lists in two-player BO3 and the earlier BO1 experiments. Multiplayer, concessions, tournament clock procedures, Equipment and later keywords such as Show Off are outside this scope.
- The default automatic payer spends available resources deterministically and prefers renewable sources before recycling runes. `RiftboundEnv(manual_add=True)` also exposes explicit Add actions for timing and resource choices. Channeled runes have individual IDs. Equivalent gear sources are grouped and automatic payment covers remaining costs. The agent does not select every possible ordering of equivalent payments.
- To keep menus small, select a moving group in ascending public ID order. The last eligible selection commits automatically. This represents every eligible subset without listing every subset in advance.
- Before enabling another card, implement its timing, costs, targets, resolution, continuous effects and any new decision windows. Add positive and negative rule scenarios, then add its exact catalog name to `SUPPORTED` and a tested deck. A change to a supported card's rules text also requires reviewing its implementation.

## Verification

Run `python -m unittest discover -v`. [The seeded timing tests](tests/test_phase_order.py) use only actions from actual shuffled games. [The showdown tests](tests/test_showdown_audit.py) also construct card-conserving positions to reach rare interactions. The tests cover payment, construction, hidden information, seeded reproduction, illegal-input rejection, combat, scoring, Burn Out, tokens, learning and replay. The `--debug` switch additionally checks main and rune card conservation, nonnegative resources, control, hidden capacity, lethal cleanup and availability of a legal decision. Run without Python's `-O` flag so these diagnostic assertions remain active. Index validation and deck checks use explicit exceptions in all modes.
