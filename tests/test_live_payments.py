"""Check payments in both saved games by reconciling costs with actual sources."""

from collections import Counter
import json
import unittest

from game.decks import CARDS
from game.env import RiftboundEnv
from tests.fixtures import FIXTURES, load_deck


class LivePaymentTests(unittest.TestCase):
    def test_every_card_play_and_hide_in_saved_games(self):
        covered = Counter()
        for name in ("duel", "showcase"):
            src = FIXTURES / f"{name}.jsonl"
            header, *actions, result = map(json.loads, src.read_text().splitlines())
            env = RiftboundEnv(tuple(map(load_deck, header["decks"])), debug=True)
            obs = env.reset(header["seed"])
            for step in actions:
                seat = obs["player"]
                a = obs["actions"][step["index"]]
                p = obs["state"]["players"][seat]
                # Track even recycled objects, using their identities before
                # the action to see if they were exhausted as well.
                runes = {r.uid: (r, r.ready) for r in env.game.players[seat].runes}
                deck = env.game.players[seat].rune_deck.copy()
                board = obs["state"]["units"]
                obs, _, _, _, info = env.step(step["index"])
                if a["kind"] not in ("play", "hide"):
                    continue
                covered[a["kind"]] += 1
                card = CARDS[a["card"]]
                energy = power = tax = 0
                if a["kind"] == "hide":
                    tax = 1
                else:
                    if a["source"] != "hidden":
                        energy, power = card.energy_cost, card.power
                    if card.name == "Noxus Hopeful" and p["played"]:
                        energy -= 2
                    if a["accelerate"]:
                        energy += 1
                        power += 1
                    if any(u["id"] == a.get("target") and u["owner"] != seat and
                           "[DEFLECT]" in CARDS[u["name"]].rules_text for u in board):
                        tax = 1

                q = obs["state"]["players"][seat]
                paid, = [e for e in info["events"] if e["kind"] == "payment"]
                self.assertEqual((paid["energy"], paid["power"], paid["any_power"]),
                                 (energy, power, tax))
                self.assertEqual(a["cost"]["energy"], energy)
                self.assertEqual(a["cost"]["power"], power)
                self.assertEqual(a["cost"]["any_power"], tax)
                exhausted = {uid for uid, (r, ready) in runes.items() if ready and not r.ready}
                recycled = set(runes) - set(q["rune_ids"])
                self.assertCountEqual(paid["exhausted"], exhausted)
                self.assertCountEqual(paid["recycled"], recycled)
                new_deck = env.game.players[seat].rune_deck
                self.assertEqual(new_deck[len(recycled):], deck)
                self.assertCountEqual(new_deck[:len(recycled)],
                                      [runes[uid][0].domain + " Rune" for uid in recycled])
                sources = {g["id"]: g["name"] for g in p["gear"] if g["ready"]}
                used = [sources[g["id"]] for g in q["gear"] if not g["ready"] and g["id"] in sources]
                legend = p["legend_ready"] and not q["legend_ready"]
                supply = p["energy"] - q["energy"] + len(exhausted) + used.count("Energy Conduit")
                supply += legend and p["legend"] == "Darius, Hand of Noxus"
                self.assertEqual(supply, energy)
                actual = sum(p["power"].values()) - sum(q["power"].values()) + len(recycled)
                actual += sum(n.startswith("Seal of ") for n in used)
                actual += legend and p["legend"] == "Kai'Sa, Daughter of the Void"
                self.assertEqual(actual, power + tax)
                covered["energy"] += energy
                covered["power"] += power
                covered["recycling"] += len(recycled)
            self.assertEqual(result["winner"], info["winner"])
        for key in ("play", "energy", "power", "recycling"):
            self.assertGreater(covered[key], 0)
