"""Unit tests for the strategy core: python3 -m unittest -v"""
import math
import unittest

from bot import desired_weights, session_multiplier
from datetime import datetime, timezone
from strategy import drawdown_guard, momentum_score, target_weights


def series(drift, n=120, vol=0.002, start=100.0):
    out, p = [], start
    for i in range(n):
        p *= math.exp(drift + vol * math.sin(i / 3.0))
        out.append(p)
    return out


class StrategyTests(unittest.TestCase):
    def test_uptrend_scores_positive_downtrend_not(self):
        self.assertGreater(momentum_score(series(0.0015)), 0.15)
        self.assertLessEqual(momentum_score(series(-0.0015)), 0.0)

    def test_weights_respect_caps(self):
        scores = {"BTC-USD": 1.2, "ETH-USD": 0.8, "SOL-USD": 0.5}
        vols = {"BTC-USD": 0.003, "ETH-USD": 0.004, "SOL-USD": 0.005}
        w = target_weights(scores, vols, 0.65, 0.22, 0.10)
        self.assertLessEqual(sum(w.values()), 0.65 + 1e-9)
        self.assertTrue(all(v <= 0.22 + 1e-9 for v in w.values()))

    def test_no_trend_no_book_but_probe(self):
        scores = {"BTC-USD": -0.4, "ETH-USD": -0.2, "SOL-USD": -0.9,
                  "LTC-USD": -0.1}
        vols = {s: 0.004 for s in scores}
        self.assertEqual(target_weights(scores, vols), {})
        probe = desired_weights(scores, vols)
        self.assertAlmostEqual(sum(probe.values()), 0.08, places=6)
        self.assertNotIn("SOL-USD", probe)

    def test_drawdown_guard_steps(self):
        self.assertEqual(drawdown_guard(100, 100), 1.0)
        self.assertEqual(drawdown_guard(99.0, 100), 0.5)
        self.assertEqual(drawdown_guard(98.0, 100), 0.0)

    def test_session_multiplier_flattens_at_deadline(self):
        end = datetime(2026, 12, 23, 11, 50, tzinfo=timezone.utc)
        mid = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(session_multiplier(end), 0.0)
        self.assertEqual(session_multiplier(mid), 1.0)


if __name__ == "__main__":
    unittest.main()
