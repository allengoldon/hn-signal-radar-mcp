"""Offline tests for exact micro-USD PPE BillingLedger and budget safety."""

from __future__ import annotations

import math
import unittest

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_ALGOLIA_QUERY,
    EVENT_SIGNAL_EMITTED,
    normalize_budget_micro_usd,
)


class TestBillingLedger(unittest.TestCase):
    def test_infinite_and_nan_budgets_become_unlimited(self) -> None:
        self.assertIsNone(normalize_budget_micro_usd(None))
        self.assertIsNone(normalize_budget_micro_usd(float("inf")))
        self.assertIsNone(normalize_budget_micro_usd(float("-inf")))
        self.assertIsNone(normalize_budget_micro_usd(math.nan))

        ledger = BillingLedger(max_budget_usd=float("inf"))
        self.assertTrue(ledger.is_unlimited)
        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))
        self.assertTrue(ledger.charge(EVENT_ALGOLIA_QUERY, 10))
        self.assertTrue(ledger.charge(EVENT_SIGNAL_EMITTED, 25))
        self.assertEqual(ledger.total_micro_usd, 5000 + 10 * 2000 + 25 * 4000)
        self.assertEqual(ledger.total_usd, 0.125)
        self.assertFalse(ledger.budget_stopped)

    def test_finite_budget_soft_stop_and_max_affordable(self) -> None:
        ledger = BillingLedger(max_budget_usd=0.015)  # 15,000 micro-USD
        self.assertFalse(ledger.is_unlimited)
        self.assertTrue(ledger.charge(EVENT_ACTOR_START, 1))  # 5,000 left: 10,000
        self.assertEqual(ledger.max_affordable_units(EVENT_ALGOLIA_QUERY), 5)
        self.assertTrue(ledger.charge(EVENT_ALGOLIA_QUERY, 3))  # 6,000 left: 4,000
        self.assertEqual(ledger.max_affordable_units(EVENT_SIGNAL_EMITTED), 1)
        self.assertFalse(ledger.charge(EVENT_SIGNAL_EMITTED, 2))
        self.assertTrue(ledger.budget_stopped)
        self.assertEqual(ledger.total_micro_usd, 11_000)


if __name__ == "__main__":
    unittest.main()
