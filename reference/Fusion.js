/* Offline port of fusion.py. All times are Uno millis, distances mm, masses g.
 * No serial, UI or storage dependencies. See tests/parity.py for replay checks.
 */
(function (root) {
  "use strict";
  const IR = ["CH2", "CH3", "CH4", "CH5"];
  const US = "HC-SR04";
  const TTL = { I: 550, U: 220, W: 270 };
  const WINDOW = { I: 2, U: 5, W: 6 };

  function median(values) {
    if (!values.length) return null;
    const sorted = values.slice().sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function show(value) {
    if (value === null) return null;
    // Match round(value, 5). The exact binary halfway cases have odd value*64.
    if (Math.abs(value * 64) % 2 === 1) return Math.round(value * 50000) / 50000;
    return Number(value.toFixed(5));
  }

  function parseInteger(field) {
    const text = field.trim();
    // Number() alone would also accept blank, decimal and exponential fields.
    return /^[+-]?\d(?:_?\d)*$/.test(text) ? Number(text.replace(/_/g, "")) : NaN;
  }

  class Fusion {
    constructor(cfg) {
      this.c = cfg;
      this.limit = cfg.depth_mm * cfg.fill_ratio;
      this.reset();
    }

    reset() {
      this.frames = { I: [], U: [], W: [] };
      this.t = this.start = this.motion_at = null;
      this.motion_source = "Startup";
    }

    grams(n) {
      return (n - this.c.tare) * this.c.reference_g / this.c.span;
    }

    echo_distance(t) {
      return t !== null && t >= 116 && t <= 23325 ? t * this.c.echo_factor : null;
    }

    usable(key, d) {
      return d !== null && d >= this.c.raw_min && d <= this.c.raw_max &&
             this.c.empty_mm[key] - d >= -30;
    }

    feed(line) {
      const text = line.trim();
      if (text === "HOPPER,1") {
        this.reset();
        return false;
      }
      const f = text.split(",");
      const k = f[0];
      if (!Object.prototype.hasOwnProperty.call(WINDOW, k) ||
          f.length !== (k === "I" ? 6 : 3)) return false;

      const t = parseInteger(f[1]);
      let vals = f.slice(2).map(v => v === "x" ? null : parseInteger(v));
      if (!Number.isInteger(t) || t < 0 || t > 0xffffffff ||
          vals.some(v => v !== null && (!Number.isInteger(v) || Math.abs(v) > 0x800000))) {
        return false;
      }
      if (this.t !== null && (t < this.t || t - this.t > 800)) this.reset();
      if (this.start === null) this.start = this.motion_at = t;
      const q = this.frames[k];
      if (q.length && q[q.length - 1].t === t) return false;
      if (q.length && t - q[q.length - 1].t > TTL[k]) q.length = 0;
      if (k === "W" && vals[0] !== null && (vals[0] <= -8388608 || vals[0] >= 8388607)) {
        vals[0] = null;
      }
      if (k === "I") vals = vals.map(v => v !== null && v > 0 && v < 8190 ? v : null);
      if (q.length) {
        const last = q[q.length - 1].vals;
        for (let i = 0; i < vals.length; i++) {
          let a = last[i], b = vals[i];
          if (a === null || b === null) continue;
          let move;
          if (k === "W") {
            move = Math.abs(this.grams(b) - this.grams(a)) > this.c.jump_g;
          } else {
            const key = k === "I" ? IR[i] : US;
            if (k === "U") {
              a = this.echo_distance(a);
              b = this.echo_distance(b);
            }
            move = this.usable(key, a) && this.usable(key, b) &&
                   Math.abs(a - b) > this.c.jump_mm;
          }
          if (move) {
            this.motion_at = t;
            this.motion_source = k === "I" ? IR[i] : k === "U" ? "Ultrasonic channel" : "Load channel";
          }
        }
      }
      this.t = t;
      q.push({ t, vals });
      if (q.length > WINDOW[k]) q.shift();
      return true;
    }

    current(k) {
      const q = this.frames[k];
      return q.length && this.t - q[q.length - 1].t <= TTL[k] ? q.slice() : [];
    }

    reading(key, d) {
      const f = this.c.floor[key], e = this.c.empty_mm[key];
      return {
        id: key, d: show(d), h: d === null ? null : show(e - d),
        floor: d === null ? null : show((f.d0_mm - d) * f.k),
        zero: e, threshold: show(e - this.limit)
      };
    }

    optics() {
      const scans = this.current("I");
      return IR.map((key, i) => {
        const ds = scans.map(a => a.vals[i]);
        const ok = ds.length === 2 && ds.every(d => this.usable(key, d));
        const d = ok ? median(ds) : ds.length ? ds[ds.length - 1] : null;
        return Object.assign(this.reading(key, d), {
          valid: ok, pair: ds,
          vote: ok && ds.every(v => this.c.empty_mm[key] - v >= this.limit),
          clear: ok && ds.every(v => this.c.empty_mm[key] - v < this.limit)
        });
      });
    }

    acoustic() {
      const src = this.current("U");
      const times = src.map(a => a.vals[0]);
      const good = times.filter(t => this.usable(US, this.echo_distance(t)));
      const t = median(good);
      const d = this.echo_distance(t);
      const sigma = good.length ?
        1.4826 * median(good.map(a => Math.abs(this.echo_distance(a) - d))) : null;
      const trusted = src.length === 5 && src[4].t - src[0].t <= 500 &&
        good.length >= this.c.min_echoes && sigma <= this.c.mad_mm;
      return Object.assign(this.reading(US, d), {
        trusted, echoes: good.length, pings: src.length, us: t,
        last_us: times.length ? times[times.length - 1] : null, mad: show(sigma)
      });
    }

    weight() {
      const src = this.current("W");
      const data = src.map(a => a.vals[0]).filter(a => a !== null);
      const raw = median(data);
      const g = raw === null ? null : this.grams(raw);
      const span = data.length ? this.grams(Math.max(...data)) - this.grams(Math.min(...data)) : null;
      const valid = data.length === 6 && src[5].t - src[0].t <= 700 &&
        g >= -this.c.error_g && span <= this.c.jump_g;
      const lo = valid ? Math.max(0, g - this.c.error_g) : null;
      const hi = valid ? Math.max(0, g + this.c.error_g) / (1 - this.c.bypass) : null;
      return {
        raw, g: show(g), valid, n: data.length, span: show(span),
        lower: show(lo), upper: show(hi), last: src.length ? src[src.length - 1].vals[0] : null
      };
    }

    snapshot() {
      const c = this.c;
      const ir = this.optics(), us = this.acoustic(), w = this.weight();
      const selected = ir.filter(r => r.vote).map(r => r.h);
      const paired = median(selected);
      const diff = paired !== null && us.h !== null ? Math.abs(paired - us.h) : null;
      const quiet = this.t === null ? 0 : this.t - this.motion_at;
      const scans = this.current("I");
      const level = ir.every(r => r.valid) ?
        ir.reduce((s, r) => s + Math.max(0, Math.min(r.h, c.depth_mm)), 0) / 4 : null;
      const confirmed = selected.length >= 3 && us.trusted && us.h >= this.limit && diff <= c.agree_mm;
      const clear = ir.every(r => r.clear);
      const frame = {
        ms: this.t, ir, us, mass: w, votes: selected.length, paired_mm: paired,
        difference: show(diff), height_mean: show(level), stable_ms: quiet,
        interval: scans.length === 2 ? scans[1].t - scans[0].t : null,
        depth: c.depth_mm, line: this.limit, limit_g: c.limit_g,
        valid_count: ir.filter(r => r.valid).length + Number(us.trusted) + Number(w.valid)
      };
      function decision(state, reason, trigger = null) {
        const level_state = state === "HOLD" ? "UNKNOWN" :
          confirmed ? "FULL" : clear ? "BELOW" : "UNKNOWN";
        return Object.assign(frame, { state, trigger, reason, level_state });
      }
      if (quiet < c.hold_ms)
        return decision("HOLD", this.motion_source + ". Waiting for 500 ms of stability.");
      if (w.valid && w.lower >= c.limit_g)
        return decision("OFFLOAD", "The lower mass estimate has reached the unloading limit.", "MASS");
      if (confirmed)
        return decision("OFFLOAD", "The same " + selected.length + " sensors crossed the line in both scans. The center echo confirms the height.", "LEVEL");
      if (selected.length >= 3) {
        if (!us.trusted)
          return decision("RECHECK", "Optical votes passed but center echoes are missing or inconsistent.");
        if (us.h < this.limit)
          return decision("RECHECK", "Optical votes passed but the center height is below the limit.");
        return decision("RECHECK", "Optical and ultrasonic heights differ by more than 30 mm.");
      }
      if (!clear) {
        const bad = ir.filter(r => !r.valid).map(r => r.id);
        if (bad.length)
          return decision("RECHECK", bad.join(", ") + " need two consecutive valid readings.");
        return decision("RECHECK", "Only part of the surface is high or the two scans disagree.");
      }
      if (!w.valid)
        return decision("RECHECK", "Load readings are missing, unstable or below tare.");
      if (w.upper >= c.limit_g)
        return decision("RECHECK", "The mass interval spans the limit. Check the scale and handle clearance.");
      return decision("AVAILABLE", "All four optical channels stayed below the line for two scans. The upper mass estimate is below the limit.");
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = Fusion;
    module.exports.Fusion = Fusion;
  }
  if (root) root.Fusion = Fusion;
})(typeof window !== "undefined" ? window : typeof module === "undefined" ? globalThis : null);
