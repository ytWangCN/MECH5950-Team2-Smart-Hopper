"""Decision engine. Distances in mm, payload in g, event time in Uno milliseconds."""

import json
from pathlib import Path
from collections import deque
from statistics import median

CFG = json.loads(Path(__file__).with_name("settings.json").read_text(encoding="utf-8"))
IR = ("CH2", "CH3", "CH4", "CH5")
US = "HC-SR04"
TTL = {"I": 550, "U": 220, "W": 270}


def median_or_none(a):
    return median(a) if a else None


def show(x):
    return None if x is None else round(x, 5)


class Fusion:
    """Evaluate three asynchronous streams at the latest Uno timestamp.

    Each optical scan contains four sequential distances. Echoes and load
    readings arrive individually. A fresh window can still have invalid slots.
    """

    def __init__(self, cfg=CFG):
        self.c = cfg
        self.limit = cfg["depth_mm"] * cfg["fill_ratio"]
        self.frames = {k: deque(maxlen=n) for k, n in [("I", 2), ("U", 5), ("W", 6)]}
        self.t = self.start = self.motion_at = None
        self.motion_source = "Startup"

    def grams(self, n):
        return (n - self.c["tare"]) * self.c["reference_g"] / self.c["span"]

    def echo_distance(self, t):
        return t * self.c["echo_factor"] if t is not None and 116 <= t <= 23325 else None

    def usable(self, key, d):
        return (
            d is not None
            and self.c["raw_min"] <= d <= self.c["raw_max"]
            and self.c["empty_mm"][key] - d >= -30
        )

    def feed(self, line):
        """Accept only complete records. Invalid sensor slots are never forward-filled."""
        if line.strip() == "HOPPER,1":
            self.__init__(self.c)
            return False
        f = line.strip().split(",")
        k = f[0]
        if k not in self.frames or len(f) != (6 if k == "I" else 3):
            return False
        try:
            t = int(f[1])
            vals = [None if a == "x" else int(a) for a in f[2:]]
        except ValueError:
            return False
        if not 0 <= t <= 0xFFFFFFFF or any(x is not None and abs(x) > 0x800000 for x in vals):
            return False
        if self.t is not None and (t < self.t or t - self.t > 800):
            self.__init__(self.c)  # reset, large gap or millis rollover
        if self.start is None:
            self.start = self.motion_at = t
        q = self.frames[k]
        if q and q[-1][0] == t:
            return False
        if q and t - q[-1][0] > TTL[k]:
            q.clear()
        if k == "W" and vals[0] is not None and not -8388608 < vals[0] < 8388607:
            vals[0] = None
        if k == "I":
            vals = [a if a is not None and 0 < a < 8190 else None for a in vals]
        if q:
            for idx, (a, b) in enumerate(zip(q[-1][1], vals)):
                if a is None or b is None:
                    continue
                if k == "W":
                    move = abs(self.grams(b) - self.grams(a)) > self.c["jump_g"]
                else:
                    key = IR[idx] if k == "I" else US
                    if k == "U":
                        a, b = self.echo_distance(a), self.echo_distance(b)
                    move = (
                        self.usable(key, a)
                        and self.usable(key, b)
                        and abs(a - b) > self.c["jump_mm"]
                    )
                if move:
                    self.motion_at = t
                    self.motion_source = (
                        IR[idx]
                        if k == "I"
                        else ("Ultrasonic channel" if k == "U" else "Load channel")
                    )
        self.t = t
        q.append((t, vals))
        return True

    def current(self, k):
        q = self.frames[k]
        if q and self.t - q[-1][0] <= TTL[k]:
            return list(q)
        return []

    def reading(self, key, d):
        """Use the installed empty baseline for voting. Floor height is diagnostic."""
        f = self.c["floor"][key]
        e = self.c["empty_mm"][key]
        return dict(
            id=key,
            d=show(d),
            h=show(e - d) if d is not None else None,
            floor=show((f["d0_mm"] - d) * f["k"]) if d is not None else None,
            zero=e,
            threshold=show(e - self.limit),
        )

    def optics(self):
        """Vote per channel over two scans before counting the voting sites."""
        scans = self.current("I")
        out = []
        for i, key in enumerate(IR):
            ds = [a[i] for _, a in scans]
            ok = len(ds) == 2 and all(self.usable(key, d) for d in ds)
            r = self.reading(key, median(ds) if ok else ds[-1] if ds else None)
            heights = [self.c["empty_mm"][key] - d if d is not None else None for d in ds]
            r.update(
                valid=ok,
                pair=ds,
                vote=ok and min(heights) >= self.limit,
                clear=ok and max(heights) < self.limit,
            )
            out.append(r)
        return out

    def acoustic(self):
        """Filter echoes first. The scaled MAD rejects a noisy confirmation window."""
        src = self.current("U")
        times = [a[0] for _, a in src]
        good = [a for a in times if self.usable(US, self.echo_distance(a))]
        t = median_or_none(good)
        d = self.echo_distance(t)
        sigma = 1.4826 * median(abs(self.echo_distance(a) - d) for a in good) if good else None
        trusted = (
            len(src) == 5
            and src[-1][0] - src[0][0] <= 500
            and len(good) >= self.c["min_echoes"]
            and sigma <= self.c["mad_mm"]
        )
        r = self.reading(US, d)
        r.update(
            trusted=trusted,
            echoes=len(good),
            pings=len(src),
            us=t,
            last_us=times[-1] if times else None,
            mad=show(sigma),
        )
        return r

    def weight(self):
        """Estimate a mass interval using assumed readout and mechanical bypass margins."""
        src = self.current("W")
        data = [a[0] for _, a in src if a[0] is not None]
        raw = median_or_none(data)
        g = self.grams(raw) if raw is not None else None
        span = self.grams(max(data)) - self.grams(min(data)) if data else None
        valid = (
            len(data) == 6
            and src[-1][0] - src[0][0] <= 700
            and g >= -self.c["error_g"]
            and span <= self.c["jump_g"]
        )
        lo = max(0, g - self.c["error_g"]) if valid else None
        hi = max(0, g + self.c["error_g"]) / (1 - self.c["bypass"]) if valid else None
        return dict(
            raw=raw,
            g=show(g),
            valid=valid,
            n=len(data),
            span=show(span),
            lower=show(lo),
            upper=show(hi),
            last=src[-1][1][0] if src else None,
        )

    def snapshot(self):
        """Apply the settling gate, independent unloading triggers and clearance checks."""
        c = self.c
        ir = self.optics()
        us = self.acoustic()
        w = self.weight()
        selected = [r["h"] for r in ir if r["vote"]]
        paired = median_or_none(selected)
        diff = abs(paired - us["h"]) if paired is not None and us["h"] is not None else None
        quiet = 0 if self.t is None else self.t - self.motion_at
        irs = self.current("I")
        level = (
            sum(max(0, min(r["h"], c["depth_mm"])) for r in ir) / 4
            if all(r["valid"] for r in ir)
            else None
        )
        confirmed = (
            len(selected) >= 3
            and us["trusted"]
            and us["h"] >= self.limit
            and diff <= c["agree_mm"]
        )
        clear = all(r["clear"] for r in ir)
        frame = dict(
            ms=self.t,
            ir=ir,
            us=us,
            mass=w,
            votes=len(selected),
            paired_mm=paired,
            difference=show(diff),
            height_mean=show(level),
            stable_ms=quiet,
            interval=irs[-1][0] - irs[0][0] if len(irs) == 2 else None,
            depth=c["depth_mm"],
            line=self.limit,
            limit_g=c["limit_g"],
            valid_count=sum(int(r["valid"]) for r in ir) + int(us["trusted"]) + int(w["valid"]),
        )

        def decision(state, reason, trigger=None):
            # A load-only stop must never be reported as a measured volumetric full.
            level_state = "UNKNOWN"
            if state != "HOLD":
                if confirmed:
                    level_state = "FULL"
                elif clear:
                    level_state = "BELOW"
            return dict(
                frame, state=state, trigger=trigger, reason=reason, level_state=level_state
            )

        if quiet < c["hold_ms"]:
            return decision("HOLD", self.motion_source + ". Waiting for 500 ms of stability.")
        if w["valid"] and w["lower"] >= c["limit_g"]:
            return decision(
                "OFFLOAD", "The lower mass estimate has reached the unloading limit.", "MASS"
            )
        if confirmed:
            return decision(
                "OFFLOAD",
                f"The same {len(selected)} sensors crossed the line in both scans. The center echo confirms the height.",
                "LEVEL",
            )
        if len(selected) >= 3:
            if not us["trusted"]:
                return decision(
                    "RECHECK",
                    "Optical votes passed but center echoes are missing or inconsistent.",
                )
            if us["h"] < self.limit:
                return decision(
                    "RECHECK", "Optical votes passed but the center height is below the limit."
                )
            return decision(
                "RECHECK", "Optical and ultrasonic heights differ by more than 30 mm."
            )
        if not clear:
            bad = [r["id"] for r in ir if not r["valid"]]
            if bad:
                return decision(
                    "RECHECK", ", ".join(bad) + " need two consecutive valid readings."
                )
            return decision(
                "RECHECK", "Only part of the surface is high or the two scans disagree."
            )
        if not w["valid"]:
            return decision("RECHECK", "Load readings are missing, unstable or below tare.")
        if w["upper"] >= c["limit_g"]:
            return decision(
                "RECHECK",
                "The mass interval spans the limit. Check the scale and handle clearance.",
            )
        return decision(
            "AVAILABLE",
            "All four optical channels stayed below the line for two scans. The upper mass estimate is below the limit.",
        )
