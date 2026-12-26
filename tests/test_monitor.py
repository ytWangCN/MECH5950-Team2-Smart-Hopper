import unittest, time, io, csv
from pathlib import Path
from unittest.mock import patch
from server import Monitor, export, history_point, load_replay


class MonitorTests(unittest.TestCase):
    def test_disconnect_reboot_and_csv(self):
        monitor = Monitor()
        for tick, line in load_replay(Path(__file__).resolve().parents[1] / "qa/first.log"):
            monitor.accept(line)
        f = monitor.live()
        self.assertEqual(f["frame"]["state"], "AVAILABLE")
        self.assertEqual(f["frame"]["valid_count"], 6)
        self.assertEqual(f["source"], "live")
        csv_rows = list(csv.reader(io.StringIO(export(monitor.archive()).decode("utf-8-sig"))))
        self.assertGreater(len(csv_rows), 1)
        self.assertEqual(len(csv_rows[0]), len(csv_rows[-1]))
        with patch("server.time.monotonic", return_value=time.monotonic() + 1.3):
            self.assertIsNone(monitor.live()["frame"])
            self.assertEqual(monitor.live()["history"], [])
        monitor.accept("I,245,268,302,280,265")
        self.assertEqual(monitor.live()["frame"]["state"], "HOLD")
        monitor.accept("HOPPER,1")
        self.assertFalse(monitor.live()["online"])

    def test_overrange_no_valid_chart_value(self):
        mon = Monitor(True)
        for s in ["I,100,35,61,44,39", "I,300,36,62,41,37", "W,310,-168000", "U,320,145"]:
            mon.accept(s)
        p = mon.live()
        self.assertEqual(p["source"], "replay")
        self.assertEqual(history_point(0, p["frame"]), [0, None, 239.5, None, None, None, None])
        self.assertFalse(p["frame"]["us"]["trusted"])

    def test_reset_after_time_rollover(self):
        mon = Monitor()
        mon.accept("I,4294967200,224,24,122,127")
        mon.accept("I,124,225,225,225,225")
        self.assertEqual(mon.live()["frame"]["ir"][0]["pair"], [225])
        self.assertEqual(len(mon.live()["history"]), 1)
