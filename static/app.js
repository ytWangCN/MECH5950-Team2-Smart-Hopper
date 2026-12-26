'use strict';
const $ = id => document.getElementById(id);
const show = (id, v) => { $(id).textContent = v; };
const num = (n, p = 1) => Number.isFinite(n) ? (Math.abs(n) < 0.5 * 10 ** (-p) ? 0 : n).toFixed(p) : '—';
const value = (n, p, unit) => Number.isFinite(n) ? num(n, p) + ' ' + unit : '—';
const near = r => r.pair.some(x => Number.isFinite(x) && x < 50);
function fault(r) {
    if (near(r)) return 'Too close';
    if (r.pair.some(x => Number.isFinite(x) && (x > 600 || r.zero - x < -30))) {
        return 'Out of range';
    }
    return r.pair.length < 2 ? 'Sampling' : 'Missing';
}

const plot = Surface.init($('surface'));
$('help').onclick = () => {
    const panel = $('logic');
    if (panel.showModal) panel.showModal();
    else panel.setAttribute('open', '');
};
$('close').onclick = () => {
    const panel = $('logic');
    if (panel.close) panel.close();
    else panel.removeAttribute('open');
};

const names = ['CH2', 'CH3', 'CH4', 'CH5', 'HC-SR04', 'HX711'];
const positions = ['Top left', 'Top right', 'Bottom right', 'Bottom left', 'Center', 'Base'];
const rows = names.map((name, i) => {
    const row = $('readings').insertRow();
    for (let j = 0; j < 7; j++)
        row.insertCell();
    row.cells[0].innerHTML = '<b>' + name + '</b><small>' + (i < 4 ? 'VL53L0X' : i === 4 ? 'Ultrasonic' : 'Scale') + '</small>';
    row.cells[1].textContent = positions[i];
    row.cells[5].innerHTML = '<canvas aria-label="' + name + ' trend over 60 seconds"></canvas>';
    row.cells[6].innerHTML = '<span class="tag"><i></i><span></span></span>';
    return row.cells;
});
function spark(canvas, history, i) {
    const w = canvas.clientWidth, h = canvas.clientHeight, ctx = canvas.getContext('2d');
    if (!w || !h)
        return;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    ctx.scale(ratio, ratio);
    const values = history.map(a => a[i + 1]).filter(Number.isFinite);
    if (!values.length)
        return;
    const lo = Math.min(...values), hi = Math.max(...values), mid = (lo + hi) / 2;
    const span = Math.max(hi - lo, i === 5 ? 5 : 12);
    const color = i === 5 ? '#086f62' : i === 4 ? '#216d9d' : '#247a91';
    const end = history.at(-1)[0];
    let fresh = true;
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.45;
    ctx.lineJoin = 'round';
    for (const sample of history) {
        const v = sample[i + 1];
        if (!Number.isFinite(v)) {
            fresh = true;
            continue;
        }
        const x = w * (1 - (end - sample[0]) / 60000), y = h / 2 - (h - 5) * (v - mid) / span;
        if (fresh)
            ctx.moveTo(x, y);
        else
            ctx.lineTo(x, y);
        fresh = false;
    }
    ctx.stroke();
    canvas.title = 'Range ' + num(lo, 2) + ' to ' + num(hi, 2) + (i === 5 ? ' g' : ' mm');
}
function meter(id, pc) {
    $(id).style.width = Math.max(0, Math.min(100, pc || 0)) + '%';
}
// Keep the action and physical fill state separate when the mass limit wins.
function update(data) {
    const f = data.online ? data.frame : null, back = data.source === 'replay';
    $('replay').hidden = !back;
    $('link').className = back ? 'warn' : f ? 'ok' : 'warn';
    $('link').innerHTML = '<i></i>' + (back ? 'Replay' : f ? 'Live' : 'Offline');
    show('updated', f ? new Date(data.updated).toTimeString().slice(0, 8) : '--:--:--');
    show('device', back ? 'Recorded run · Replay' : ('Arduino Uno · ' + (data.port || 'Waiting for device') + (f ? ' · 115200 baud' : '')));
    $('export').setAttribute('aria-disabled', String(!f));
    const state = f?.state || 'OFFLINE';
    const status = {
        AVAILABLE: ['Available', 'Below limits', 'M11 21l6 6 12-14'],
        HOLD: ['Hold', 'Settling', 'M16 14v12M24 14v12'],
        RECHECK: ['Recheck', f?.level_state === 'BELOW' ? 'Low surface' : 'Unconfirmed', 'M20 11v11M20 28v.6'],
        OFFLOAD: [f?.trigger === 'MASS' ? 'Mass limit' : 'Full', 'Unload', 'M20 11v11M20 28v.6'],
        OFFLINE: ['Offline', 'No data', 'M12 20h16']
    }[state];
    $('verdict').dataset.state = state;
    show('valid', f ? f.valid_count + ' / 6 valid' : 'No data');
    show('status', status[0]);
    show('action', status[1]);
    $('glyph').setAttribute('d', status[2]);
    let msg = f?.reason || data.message;
    if (state === 'RECHECK') {
        const close = f.ir.filter(near).map(r => r.id);
        if (close.length)
            msg = close.join(', ') + ' below 50 mm. Check for blockage or a high pile.';
        else if (f.mass.g != null && f.mass.g < -70)
            msg = 'Mass is below tare. Check that the bucket is seated and the platform moves freely.';
        else if (f.ir.some(r => !r.valid && fault(r) === 'Out of range'))
            msg = 'Ranges are invalid. Check bucket alignment and empty baselines.';
    }
    if (f?.trigger === 'MASS')
        msg += ({ FULL: ' The level is also full.', BELOW: ' The level is below the line.', UNKNOWN: ' Level unconfirmed.' }[f.level_state]);
    show('why', msg);
    show('interval', f?.interval ? 'Scan ' + f.interval + ' ms' : '');
    const w = f?.mass, u = f?.us;
    show('weight', num(w?.g, 2));
    $('weight').classList.toggle('caution', !!w && !w.valid);
    show('height', num(f?.height_mean, 1));
    show('range', w?.valid ? 'Bounds ' + num(w.lower, 1) + ' to ' + num(w.upper, 1) + ' g' : 'Bounds —');
    show('weightInfo', w?.valid ? 'Six-sample median' : w?.g != null ? 'Diagnostic only' : 'Waiting for stable load');
    show('votes', f ? 'Votes ' + f.votes + ' / 4' : 'Votes —');
    show('usQuality', u ? 'Echo ' + u.echoes + ' / 5 · ' + (u.trusted ? 'OK' : 'Check') : 'Center echo —');
    const percent = Number.isFinite(f?.height_mean) ? 100 * f.height_mean / f.depth : null;
    show('fraction', percent === null ? '' : num(percent, 1) + '%');
    meter('hbar', percent);
    meter('wbar', w?.valid ? 100 * w.g / f.limit_g : 0);
    if (f) {
        show('depth', 'Depth ' + f.depth + ' mm');
        show('weightLine', 'Limit ' + num(f.limit_g / 1000, 2) + ' kg');
        $('mark').style.left = f.line / f.depth * 100 + '%';
        show('line', f.line);
    }
    for (let i = 0; i < 6; i++) {
        const row = rows[i];
        let note = 'Offline', style = '', a = '—', b = '—', v = '—';
        if (f && i < 4) {
            const r = f.ir[i];
            a = r.pair.map(x => num(x, 0)).join(' / ') + ' mm';
            b = value(r.d, 1, 'mm');
            v = value(r.h, 1, 'mm');
            [note, style] = !r.valid ? [fault(r), 'uncertain'] : r.vote ? ['At limit', 'hot'] : r.clear ? ['Below', 'good'] : ['Mixed', 'uncertain'];
        }
        else if (f && i === 4) {
            const raw = u.last_us != null ? u.last_us * .1715 : null;
            a = value(u.us ?? u.last_us, 1, 'μs');
            b = value(u.d ?? raw, 2, 'mm');
            v = value(u.h, 2, 'mm');
            [note, style] = u.trusted ? (u.h >= f.line ? ['At limit', 'hot'] : ['OK', 'good']) : [raw != null && raw < 50 ? 'Too close' : 'Unreliable', 'uncertain'];
        }
        else if (f) {
            a = num(w.last, 0);
            b = num(w.raw, 1);
            v = value(w.g, 2, 'g');
            [note, style] = !w.valid ? [w.g != null && w.g < -70 ? 'Low zero' : 'Check', 'uncertain'] : w.lower >= f.limit_g ? ['At limit', 'hot'] : w.upper >= f.limit_g ? ['Near limit', 'uncertain'] : ['Valid', 'good'];
        }
        row[2].textContent = a;
        row[3].textContent = b;
        row[4].textContent = v;
        row[4].classList.toggle('caution', style === 'uncertain' && note !== 'Mixed' && note !== 'Near limit');
        row[4].title = row[4].classList.contains('caution') ? 'For diagnosis only' : '';
        row[6].firstChild.className = 'tag ' + style;
        row[6].firstChild.lastChild.textContent = note;
        spark(row[5].firstChild, data.history || [], i);
    }
    plot(f);
}
async function poll() {
    let d;
    try {
        const response = await fetch('/api/live', { cache: 'no-store', signal: AbortSignal.timeout(1100) });
        if (!response.ok)
            throw Error();
        d = await response.json();
    }
    catch {
        d = { online: false, message: 'Local service unavailable. Retrying.' };
    }
    try {
        update(d);
    }
    finally {
        setTimeout(poll, 250);
    }
}
poll();
