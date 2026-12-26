"""Replay the Uno line protocol against the bench decision rules, without hardware.

From the repository root run python3 -B -m unittest discover -s tests -v
"""

import unittest

from fusion import Fusion


EMPTY_MM = (267, 301, 281, 268)
NO_SCAN = ("x",) * 4
TARE = -82967
US_EMPTY = 1324
US_HIGH = 324  # 55.566 mm standoff, 171.5 mm local height.


def counts(grams):
    return TARE + round(grams * 44535 / 203)


def distances(*heights):
    """Use independent channel offsets. None represents one invalid reading."""
    return tuple(e - h if h is not None else "x" for e, h in zip(EMPTY_MM, heights))


def replay(
    *, scans=(EMPTY_MM,), echoes=(US_EMPTY,), weights=(TARE,), stop=1900, start=0, device=None
):
    """Periodic streams. Empty tuple suppresses a stream, 'x' reports a fault.

    Absolute sample indices preserve the phases across partial replays.
    """
    if device is None:
        device = Fusion()
    events = []
    for code, phase, period, payloads in (
        ("I", 40, 200, scans),
        ("W", 0, 90, weights),
        ("U", 15, 70, echoes),
    ):
        if not payloads:
            continue
        for idx, ms in enumerate(range(phase, stop + 1, period)):
            if ms < start:
                continue
            item = payloads[idx % len(payloads)]
            value = ",".join(map(str, item)) if code == "I" else str(item)
            events.append((ms, f"{code},{ms},{value}"))
    for _, line in sorted(events):
        device.feed(line)
    return device


class BenchFusionTests(unittest.TestCase):
    def check(self, device, state, trigger=None):
        data = device.snapshot()
        self.assertEqual((data["state"], data["trigger"]), (state, trigger), data)
        return data

    def test_installed_empty_reference(self):
        s = self.check(replay(), "AVAILABLE")
        self.assertEqual([p["d"] for p in s["ir"]], list(EMPTY_MM))
        self.assertEqual([p["h"] for p in s["ir"]], [0] * 4)
        self.assertEqual(s["votes"], 0)
        self.assertTrue(s["us"]["trusted"])
        self.assertAlmostEqual(s["mass"]["g"], 0.0, places=2)

    def test_independent_empty_rechecks_keep_signed_residuals(self):
        # Recombine the 15:01 ranging and 15:57 weight checks as a test input.
        f = replay(scans=((265, 301, 281, 268),), echoes=(1377,), weights=(-82944,))
        s = self.check(f, "AVAILABLE")
        self.assertEqual([p["h"] for p in s["ir"]], [2, 0, 0, 0])
        self.assertAlmostEqual(s["mass"]["g"], 0.10, delta=0.01)
        s = self.check(replay(scans=((267, 302, 281, 268),)), "AVAILABLE")
        self.assertEqual(s["ir"][1]["h"], -1)

    def test_load_calibration_points_and_third_sample(self):
        for raw, grams in ((-38432, 203), (3169, 392.63)):
            with self.subTest(raw=raw):
                s = self.check(replay(weights=(raw,)), "AVAILABLE")
                self.assertAlmostEqual(s["mass"]["g"], grams, delta=0.01)

    def test_confirmed_mass_bypasses_obscured_heads(self):
        s = self.check(
            replay(weights=(counts(6120),), scans=(NO_SCAN,), echoes=("x",)), "OFFLOAD", "MASS"
        )
        self.assertFalse(s["us"]["trusted"])
        self.assertEqual(s["votes"], 0)

    def test_mass_has_priority_over_confirmed_level(self):
        self.check(
            replay(
                scans=(distances(165, 165, 165, 165),),
                echoes=(US_HIGH,),
                weights=(counts(6100),),
            ),
            "OFFLOAD",
            "MASS",
        )

    def test_mass_interval_with_bypass_and_error(self):
        # With 70 g error and 3% possible bypass, the upper endpoint hits
        # 6000 g at an indicated 5750 g. Avoid integer ADC rounding at equality.
        for grams, state in (
            (5749, "AVAILABLE"),
            (5751, "RECHECK"),
            (5800, "RECHECK"),
            (6000, "RECHECK"),
            (6069, "RECHECK"),
            (6071, "OFFLOAD"),
        ):
            with self.subTest(grams=grams):
                self.check(
                    replay(weights=(counts(grams),)),
                    state,
                    "MASS" if state == "OFFLOAD" else None,
                )

    def test_paired_three_head_vote_at_inclusive_height_threshold(self):
        f = replay(
            scans=(distances(153, 153, None, 153), distances(154, 153, 140, 155)), echoes=(431,)
        )
        self.assertEqual(self.check(f, "OFFLOAD", "LEVEL")["votes"], 3)

    def test_two_three_head_votes_with_different_members_do_not_pass(self):
        a = distances(154, 154, 154, 152)
        b = distances(154, 154, 152, 154)
        s = self.check(replay(scans=(a, b), echoes=(431,)), "RECHECK")
        self.assertEqual(s["votes"], 2)

    def test_central_echo_agreement_includes_exactly_30_mm(self):
        for offset, state in ((0, "OFFLOAD"), (1, "RECHECK")):
            # The paired median is 201.5 + offset, and central h is 171.5.
            a = distances(*(v + offset for v in (201, 202, 201, 202)))
            with self.subTest(offset=offset):
                s = self.check(
                    replay(scans=(a,), echoes=(US_HIGH,)),
                    state,
                    "LEVEL" if offset == 0 else None,
                )
                self.assertTrue(s["us"]["trusted"])
                self.assertEqual(s["votes"], 4)

    def test_central_echo_must_itself_reach_threshold(self):
        # One microsecond changes the central height across 153 mm.
        for t, state in ((431, "OFFLOAD"), (432, "RECHECK")):
            with self.subTest(t=t):
                s = self.check(
                    replay(scans=(distances(155, 155, 155, 155),), echoes=(t,)),
                    state,
                    "LEVEL" if state == "OFFLOAD" else None,
                )
                self.assertTrue(s["us"]["trusted"])

    def test_five_ping_quality_rejects_poor_rate_and_spread(self):
        # A raw MAD of 31 us scales to 7.88 mm, and 32 us to 8.14 mm.
        for pings, trusted in (
            ((420, 420, "x", 420, 420), True),
            ((420, 420, "x", "x", 420), False),
            ((380, 389, 420, 451, 460), True),
            ((380, 388, 420, 452, 460), False),
            ((360, 365, 420, 475, 480), False),
            (("x",), False),
        ):
            with self.subTest(pings=pings):
                f = replay(scans=(distances(156, 156, 156, 156),), echoes=pings)
                s = self.check(
                    f, "OFFLOAD" if trusted else "RECHECK", "LEVEL" if trusted else None
                )
                self.assertEqual(s["us"]["trusted"], trusted)

    def test_single_protrusion_cannot_confirm_bulk_fill(self):
        s = self.check(
            replay(scans=(distances(165, 50, 55, 45),), echoes=(US_HIGH,)), "RECHECK"
        )
        self.assertEqual(s["votes"], 1)

    def test_one_missing_ir_blocks_available(self):
        for scan in (
            distances(0, 0, None, 0),
            (267, 301, 0, 268),
            (267, 301, 8190, 268),
            (267, 301, 49, 268),
        ):
            with self.subTest(scan=scan):
                self.check(replay(scans=(scan,)), "RECHECK")

    def test_missing_mass_cannot_authorize_continued_loading(self):
        for stream in ((), ("x",), (-8388608,), (8388607,)):
            with self.subTest(weights=stream):
                self.check(replay(weights=stream), "RECHECK")

    def test_expired_samples_do_not_remain_valid(self):
        for missing in ("weights", "scans", "echoes"):
            with self.subTest(missing=missing):
                kwargs = {}
                if missing == "echoes":
                    kwargs = dict(scans=(distances(160, 160, 160, 160),), echoes=(US_HIGH,))
                f = replay(**kwargs)
                if missing == "echoes":
                    self.check(f, "OFFLOAD", "LEVEL")
                else:
                    self.check(f, "AVAILABLE")
                kwargs[missing] = ()
                replay(device=f, start=1901, stop=2800, **kwargs)
                self.check(f, "RECHECK")

    def test_mass_only_offload_is_not_reported_as_full_level(self):
        for scan, expected in ((NO_SCAN, "UNKNOWN"), (EMPTY_MM, "BELOW")):
            with self.subTest(scan=scan):
                f = replay(scans=(scan,), weights=(counts(6200),))
                s = self.check(f, "OFFLOAD", "MASS")
                self.assertEqual(s["level_state"], expected)

    def test_malformed_lines_and_duplicate_frames_cannot_make_two_votes(self):
        f = replay(scans=(), echoes=(US_HIGH,))
        for row in (
            "I,1900,102,136,116,103",
            "I,1900,102,136,116,103",
            "I,1901,102,136,116",
            "I,1902,102,136,116,nan",
            "log",
            "W,1903,not-a-count",
            "U,1904,324,324",
        ):
            f.feed(row)
        self.assertEqual(self.check(f, "RECHECK")["votes"], 0)

    def test_partial_first_burst_cannot_confirm_full(self):
        f = replay(scans=(distances(160, 160, 160, 160),), echoes=())
        for ms in (1910, 1980, 2050, 2120):
            f.feed(f"U,{ms},{US_HIGH}")
        self.assertFalse(self.check(f, "RECHECK")["us"]["trusted"])
        f.feed(f"U,2190,{US_HIGH}")
        self.assertTrue(self.check(f, "OFFLOAD", "LEVEL")["us"]["trusted"])

    def test_stable_level_can_trigger_when_scale_is_missing(self):
        self.check(
            replay(scans=(distances(165, 165, 165, 165),), echoes=(US_HIGH,), weights=()),
            "OFFLOAD",
            "LEVEL",
        )

    def test_mass_step_requires_500_ms_of_rest(self):
        f = replay(stop=1979)
        self.check(f, "AVAILABLE")
        # First heavier W occurs at 1980 ms.
        replay(device=f, start=1980, stop=2479, weights=(-38432,))
        self.check(f, "HOLD")
        replay(device=f, start=2480, stop=3200, weights=(-38432,))
        self.check(f, "AVAILABLE")

    def test_single_head_step_requires_500_ms_of_rest(self):
        f = replay(stop=2039)
        self.check(f, "AVAILABLE")
        change = (distances(0, 0, 0, 40),)
        replay(device=f, start=2040, stop=2539, scans=change)
        self.check(f, "HOLD")
        replay(device=f, start=2540, stop=3400, scans=change)
        self.check(f, "AVAILABLE")

    def test_board_restart_discards_previously_full_readings(self):
        f = replay(
            scans=(distances(170, 170, 170, 170),), echoes=(US_HIGH,), weights=(counts(6150),)
        )
        self.check(f, "OFFLOAD", "MASS")
        f.feed("HOPPER,1")
        replay(device=f, stop=400)
        self.check(f, "HOLD")
        replay(device=f, start=401, stop=1900)
        s = self.check(f, "AVAILABLE")
        self.assertEqual(s["votes"], 0)
        self.assertAlmostEqual(s["mass"]["g"], 0, places=2)


if __name__ == "__main__":
    unittest.main()
