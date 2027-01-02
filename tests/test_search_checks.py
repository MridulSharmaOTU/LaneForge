"""A hidden or late card must not split the future guessing decision."""

import unittest
from unittest.mock import patch

from game.ismcts import Budget
from game.search_checks import check


class SearchChecksTests(unittest.TestCase):
    def test_balanced_values_and_public_recall(self):
        results = check(1024, 8, balanced=True)
        self.assertEqual(results["hidden"], results["opponent_only"])
        self.assertEqual(results["hidden"], results["after"])
        self.assertEqual({row.nodes for row in results["hidden"]}, {1})
        self.assertEqual({row.nodes for row in results["before"]}, {2})

    def test_default_live_selection_even_with_bad_prior(self):
        for biased in (False, True):
            with self.subTest(biased=biased):
                check(Budget().simulations, 64, balanced=False, biased=biased)

    def test_check_detects_ignoring_public_reveals(self):
        # This broken key merges both revealed worlds at the guess.
        with patch("game.ismcts._key", return_value=()):
            with self.assertRaisesRegex(AssertionError, "before must have 2"):
                check(128, 4, balanced=True)

    def test_check_detects_optimizing_each_sample_separately(self):
        # A new key on every sampled world prevents all information sharing.
        with patch("game.ismcts._key", side_effect=lambda *_: object()):
            with self.assertRaisesRegex(AssertionError, "hidden must have 1"):
                check(128, 4, balanced=True)
