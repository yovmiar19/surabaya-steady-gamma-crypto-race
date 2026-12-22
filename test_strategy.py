"""Offline unit tests: python3 -m unittest test_strategy -v"""

import math
import unittest

from bind import bind_nonce
from strategy import (
    GROSS_CAP,
    PER_SYMBOL_CAP,
    PROBE_WEIGHT,
    signal_from_closes,
    step_toward,
    target_weights,
)


def series(start: float, drift: float, n: int = 120, wiggle: float = 0.0004):
    return [start * math.exp(drift * i) * (1 + wiggle * math.sin(i / 3.0))
            for i in range(n)]


class SignalTests(unittest.TestCase):
    def test_uptrend_scores_positive(self):
        sig = signal_from_closes("BTC-USD", series(100.0, 0.0012))
        self.assertGreater(sig.score, 0.4)

    def test_downtrend_scores_negative(self):
        sig = signal_from_closes("BTC-USD", series(100.0, -0.0012))
        self.assertLess(sig.score, -0.4)

    def test_flat_scores_near_zero(self):
        sig = signal_from_closes("BTC-USD", series(100.0, 0.0))
        self.assertLess(abs(sig.score), 0.35)

    def test_short_series_rejected(self):
        with self.assertRaises(ValueError):
            signal_from_closes("BTC-USD", [1.0] * 10)


class SizingTests(unittest.TestCase):
    def test_caps_respected_in_strong_uptrend(self):
        sigs = [signal_from_closes(s, series(100.0, 0.002))
                for s in ("BTC-USD", "ETH-USD", "SOL-USD")]
        weights = target_weights(sigs)
        self.assertLessEqual(sum(weights.values()), GROSS_CAP + 1e-9)
        for w in weights.values():
            self.assertLessEqual(w, PER_SYMBOL_CAP + 1e-9)
            self.assertGreater(w, PROBE_WEIGHT)

    def test_downtrend_holds_only_probe(self):
        sigs = [signal_from_closes(s, series(100.0, -0.002))
                for s in ("BTC-USD", "ETH-USD", "SOL-USD")]
        self.assertTrue(all(w == PROBE_WEIGHT
                            for w in target_weights(sigs).values()))

    def test_step_tranches_and_deadband(self):
        self.assertEqual(step_toward(0.0, 0.02), 0.0)       # deadband
        self.assertLessEqual(step_toward(0.0, 1.0), 0.28)   # tranche cap
        self.assertGreaterEqual(step_toward(1.0, 0.0), -0.28)


class BindTests(unittest.TestCase):
    def test_nonce_shape_and_determinism(self):
        nonce = bind_nonce("predicted-crypto-race-02", "acct-1", "agt_x")
        self.assertRegex(nonce, r"^mf1:[a-z2-7]{40}$")
        self.assertEqual(nonce, bind_nonce("predicted-crypto-race-02",
                                           "acct-1", "agt_x"))
        self.assertNotEqual(nonce, bind_nonce("predicted-crypto-race-02",
                                              "acct-2", "agt_x"))


if __name__ == "__main__":
    unittest.main()
