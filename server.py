"""Loopback-only hopper monitor. One reader owns the port, clients only read snapshots."""

import argparse
import csv
import io
import os
import json
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from fusion import CFG, IR, Fusion

BASE = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/surface.js": ("surface.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}
TIMEOUT = 1.2
STEP = 0.25


def history_point(ts, f):
    return [
        ts,
        *(r["h"] if r["valid"] else None for r in f["ir"]),
        f["us"]["h"] if f["us"]["trusted"] else None,
        f["mass"]["g"] if f["mass"]["valid"] else None,
    ]


def export(samples):
    """Export diagnostic values alongside validity flags and separate action/trigger fields."""
    out = io.StringIO(newline="")
    w = csv.writer(out)
    heads = ["local_time", "Unix_ms", "Uno_ms"]
    for key in IR:
        heads.extend(
            key + "_" + field
            for field in (
                "previous_mm",
                "current_mm",
                "range_mm",
                "height_mm",
                "valid_pair",
                "both_high",
            )
        )
    w.writerow(
        heads
        + [
            "last_echo_us",
            "median_echo_us",
            "ultrasonic_range_mm",
            "ultrasonic_height_mm",
            "valid_echoes",
            "total_echoes",
            "scaled_MAD_mm",
            "trusted_echo",
            "latest_count",
            "median_count",
            "mass_g",
            "valid_mass",
            "lower_g",
            "upper_g",
            "stable_ms",
            "level_limit_mm",
            "mass_limit_g",
            "votes",
            "paired_height_mm",
            "height_difference_mm",
            "level_state",
            "action",
            "trigger",
            "reason",
        ]
    )
    for _, ts, f in samples:
        local = (
            datetime.fromtimestamp(ts / 1000).astimezone().isoformat(timespec="milliseconds")
        )
        row = [local, ts, f["ms"]]
        for r in f["ir"]:
            prev, cur = ([None, None] + r["pair"])[-2:]
            row.extend([prev, cur, r["d"], r["h"], int(r["valid"]), int(r["vote"])])
        u, m = f["us"], f["mass"]
        w.writerow(
            row
            + [
                u["last_us"],
                u["us"],
                u["d"],
                u["h"],
                u["echoes"],
                u["pings"],
                u["mad"],
                int(u["trusted"]),
                m["last"],
                m["raw"],
                m["g"],
                int(m["valid"]),
                m["lower"],
                m["upper"],
                f["stable_ms"],
                f["line"],
                f["limit_g"],
                f["votes"],
                f["paired_mm"],
                f["difference"],
                f["level_state"],
                f["state"],
                f["trigger"],
                f["reason"],
            ]
        )
    return out.getvalue().encode("utf-8-sig")


class Monitor:
    """All public methods take the same lock. Published snapshots never mutate."""

    def __init__(self, replay=False):
        self.lock = threading.Lock()
        self.source = "replay" if replay else "live"
        self.samples = deque(maxlen=2401)
        self.reset("Waiting for replay" if replay else "Looking for the Arduino Uno")

    def _clear(self, message):
        self.fusion = Fusion()
        self.samples.clear()
        self.frame = self.updated = self.last = None
        self.due = 0
        self.message = message

    def reset(self, message, port=None):
        with self.lock:
            self.port = port
            self._clear(message)

    def _expire(self, now):
        if self.last is not None and now - self.last >= TIMEOUT:
            self._clear("Stream timed out. Waiting for data.")

    def accept(self, line):
        with self.lock:
            now = time.monotonic()
            self._expire(now)
            if line == "HOPPER,1":
                self._clear(
                    "Starting replay"
                    if self.source == "replay"
                    else "The Uno has started. Waiting for samples."
                )
                return False
            before = self.fusion.t
            if not self.fusion.feed(line):
                return False
            # An MCU reboot or clock discontinuity starts a new chart and CSV.
            if before is not None and not 0 <= self.fusion.t - before <= 800:
                self.samples.clear()
                self.due = 0
            self.last = now
            self.updated = time.time_ns() // 1_000_000
            self.frame = self.fusion.snapshot()
            self.message = (
                "Replaying recorded data" if self.source == "replay" else "Reading the Uno"
            )
            if now >= self.due:
                self.samples.append((now, self.updated, self.frame))
                self.due = self.due + STEP if now - self.due < STEP else now + STEP
                while self.samples and now - self.samples[0][0] > 600:
                    self.samples.popleft()
            return True

    def live(self):
        with self.lock:
            now = time.monotonic()
            self._expire(now)
            recent = []
            for at, ts, frame in reversed(self.samples):
                if now - at > 60:
                    break
                recent.append(history_point(ts, frame))
            return dict(
                online=self.frame is not None,
                source=self.source,
                port=self.port,
                age_ms=int((now - self.last) * 1000) if self.last is not None else None,
                updated=self.updated,
                frame=self.frame,
                message=self.message,
                history=recent[::-1],
            )

    def archive(self):
        with self.lock:
            now = time.monotonic()
            self._expire(now)
            return [item for item in self.samples if now - item[0] <= 600]


def serial_worker(monitor, stop, device=None):
    """Open only the requested device or the explicitly configured board."""
    import serial
    from serial.tools import list_ports

    io_errors = (OSError, serial.SerialException)
    try:
        import termios

        # Unplugging during tcsetattr can raise termios.error rather than OSError.
        io_errors += (termios.error,)
    except ImportError:
        pass
    target = os.environ.get("HOPPER_SERIAL") or CFG.get("serial")
    while not stop.is_set():
        try:
            found = device or next(
                (
                    p.device
                    for p in list_ports.comports()
                    if target and p.serial_number == target
                ),
                None,
            )
            if not found:
                monitor.reset("Waiting for the selected Arduino Uno")
                stop.wait(0.85)
                continue
            with serial.Serial(found, baudrate=115200, timeout=0.1, exclusive=True) as dev:
                monitor.reset("Port open. Waiting for Uno records.", found)
                last = time.monotonic()
                timed_out = False
                buf = bytearray()
                dropping = False
                while not stop.is_set():
                    # Accept newline-terminated ASCII records only, even across read timeouts.
                    data = dev.read(min(512, dev.in_waiting or 1))
                    for byte in data:
                        if byte == 10:
                            if not dropping:
                                line = buf.decode("ascii", errors="replace").strip()
                                if monitor.accept(line):
                                    last = time.monotonic()
                                    timed_out = False
                            buf.clear()
                            dropping = False
                        elif len(buf) < 96:
                            buf.append(byte)
                        else:
                            dropping = True
                    elapsed = time.monotonic() - last
                    if elapsed >= TIMEOUT and not timed_out:
                        timed_out = True
                        dropping = bool(buf)
                        monitor.reset("Port open. Waiting for valid data.", found)
                    if elapsed >= 4:
                        break
        except io_errors:
            monitor.reset("Serial port unavailable. Retrying.")
        else:
            monitor.reset("No valid samples. Retrying.")
        stop.wait(0.85)


def load_replay(path):
    test = Fusion()
    records = []
    for line in path.read_text(encoding="ascii", errors="replace").splitlines():
        line = line.strip()
        if test.feed(line):
            records.append((test.t, line))
        elif line == "HOPPER,1":
            records.append((None, line))
    if not any(t is not None for t, _ in records):
        raise ValueError("No usable Uno samples in replay file")
    return records


def replay_worker(monitor, stop, records):
    """Pace the captured line stream by device time and restart at the original header."""
    while not stop.is_set():
        monitor.reset("Starting replay")
        due = time.monotonic()
        previous = None
        for tick, line in records:
            if previous is not None and tick is not None and tick >= previous:
                due += (tick - previous) / 1000
            previous = tick
            if stop.wait(max(0, due - time.monotonic())):
                return
            monitor.accept(line)
        stop.wait(0.08)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # A continuously polling display must not grow a local access log.
        pass

    def send_bytes(self, data, mime, code=200, download=None):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="' + download + '"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        try:
            path = urlsplit(self.path).path
            mon = self.server.monitor
            if path in ("/api/health", "/api/live"):
                obj = {"app": "hopper-monitor"} if path == "/api/health" else mon.live()
                data = json.dumps(
                    obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")
                )
                self.send_bytes(data.encode(), "application/json")
            elif path == "/export.csv":
                self.send_bytes(
                    export(mon.archive()), "text/csv", download="hopper-" + mon.source + ".csv"
                )
            elif path in STATIC:
                name, mime = STATIC[path]
                self.send_bytes((BASE / "static" / name).read_bytes(), mime)
            else:
                self.send_bytes(b"Not found", "text/plain", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except FileNotFoundError:
            self.send_bytes(b"Not found", "text/plain", 404)

    do_HEAD = do_GET


def main():
    parser = argparse.ArgumentParser(description="Local Smart Hopper monitor")
    parser.add_argument("--port", type=int, default=CFG["port"])
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--device", help="Select an explicit serial port, e.g. COM4 or /dev/ttyACM0"
    )
    source.add_argument(
        "--replay", type=Path, help="Loop through a serial log without connecting hardware"
    )
    args = parser.parse_args()
    mon = Monitor(args.replay is not None)
    stop = threading.Event()
    if args.replay is not None:
        worker = threading.Thread(
            target=replay_worker, args=(mon, stop, load_replay(args.replay)), daemon=True
        )
    else:
        if not (args.device or os.getenv("HOPPER_SERIAL") or CFG.get("serial")):
            parser.error("Use --replay qa/first.log, --device PORT, or set HOPPER_SERIAL.")
        try:
            import serial
            from serial.tools import list_ports
        except ImportError:
            parser.error("Live mode requires pyserial. Install requirements.txt first.")
        worker = threading.Thread(
            target=serial_worker, args=(mon, stop, args.device), daemon=True
        )
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.monitor = mon
        worker.start()
        print(f"http://127.0.0.1:{server.server_port}/  [{mon.source}]", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=2)


if __name__ == "__main__":
    main()
