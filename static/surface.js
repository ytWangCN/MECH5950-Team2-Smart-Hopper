'use strict';
// Bucket coordinates in millimetres. The back post is in the +y direction.
const Surface = (() => {
    const sites = [[-35, -35], [35, -35], [35, 35], [-35, 35], [0, 0]];
    const clip = (v, a, b) => Math.max(a, Math.min(b, v));
    const cross = (p, q, r) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x);
    function hull(pts) {
        const sorted = [...pts].sort((a, b) => a.x - b.x || a.y - b.y);
        function half(seq) {
            const side = [];
            for (const p of seq) {
                while (side.length > 1 && cross(side.at(-2), side.at(-1), p) <= 0)
                    side.pop();
                side.push(p);
            }
            side.pop();
            return side;
        }
        return half(sorted).concat(half(sorted.reverse()));
    }
    // Display only. The server makes decisions from validated readings at the sites.
    function estimate(x, y, pts) {
        let sum = 0, total = 0;
        for (const p of pts) {
            const r2 = (x - p.x) ** 2 + (y - p.y) ** 2;
            if (r2 < 1e-10)
                return p.z;
            sum += p.z / r2;
            total += 1 / r2;
        }
        return total ? sum / total : null;
    }
    function init(canvas) {
        const ctx = canvas.getContext('2d');
        const el = id => document.getElementById(id);
        let yaw = -.31, pitch = .64, mode = false, drag = null, frame = null;
        let lastKey = null;
        const top = () => { mode = true; yaw = 0; pitch = Math.PI / 2; render(); };
        const reset = () => { mode = false; yaw = -.31; pitch = .64; render(); };
        el('iso').onclick = reset;
        el('plan').onclick = top;
        el('reset').onclick = reset;
        canvas.ondblclick = reset;
        canvas.onpointerdown = e => {
            if (e.button !== 0)
                return;
            canvas.setPointerCapture(e.pointerId);
            drag = { x: e.clientX, y: e.clientY, yaw, pitch };
        };
        canvas.onlostpointercapture = () => drag = null;
        canvas.onpointermove = e => {
            if (!drag)
                return;
            mode = false;
            yaw = drag.yaw + (e.clientX - drag.x) * .009;
            pitch = clip(drag.pitch + (drag.y - e.clientY) * .007, .26, 1.52);
            render();
        };
        canvas.onkeydown = e => {
            if (e.key === 'Home') {
                reset();
                return;
            }
            if (!e.key.startsWith('Arrow'))
                return;
            e.preventDefault();
            mode = false;
            yaw += e.key === 'ArrowLeft' ? -.12 : e.key === 'ArrowRight' ? .12 : 0;
            pitch = clip(pitch + (e.key === 'ArrowUp' ? .08 : e.key === 'ArrowDown' ? -.08 : 0), .26, 1.52);
            render();
        };
        function render() {
            el('iso').setAttribute('aria-pressed', String(!mode));
            el('plan').setAttribute('aria-pressed', String(mode));
            const W = canvas.clientWidth, H = canvas.clientHeight;
            if (!W || !H)
                return;
            const ratio = Math.min(devicePixelRatio || 1, 2);
            if (canvas.width !== Math.round(W * ratio) || canvas.height !== Math.round(H * ratio)) {
                canvas.width = Math.round(W * ratio);
                canvas.height = Math.round(H * ratio);
            }
            ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            ctx.clearRect(0, 0, W, H);
            ctx.lineCap = 'round';
            ctx.lineJoin = 'round';
            const mobile = W < 460;
            const c = Math.cos(yaw), s = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
            const reach = 100 * (Math.abs(c) + Math.abs(s)), zfactor = .77;
            const zmax = 210;
            const fit = Math.min((W - (mobile ? 106 : 173)) / (2 * reach), (H - 47) / (2 * reach * sp + zmax * cp * zfactor));
            function project(x, y, z) {
                return [W / 2 + fit * (c * x - s * y), H / 2 + fit * ((s * x + c * y) * sp - (z - zmax / 2) * cp * zfactor) - 3];
            }
            function draw(ps, stroke, width = 1, fill = null, dash = []) {
                ctx.beginPath();
                for (let i = 0; i < ps.length; i++)
                    i ? ctx.lineTo(...ps[i]) : ctx.moveTo(...ps[0]);
                if (fill) {
                    ctx.closePath();
                    ctx.fillStyle = fill;
                    ctx.fill();
                }
                if (stroke) {
                    ctx.setLineDash(dash);
                    ctx.lineWidth = width;
                    ctx.strokeStyle = stroke;
                    ctx.stroke();
                    ctx.setLineDash([]);
                }
            }
            function text(label, x, y, color, size = 12, align = 'center', weight = 500) {
                ctx.font = weight + ' ' + size + 'px "Helvetica Neue", "PingFang SC", sans-serif';
                ctx.fillStyle = color;
                ctx.textAlign = align;
                ctx.textBaseline = 'middle';
                ctx.fillText(label, x, y);
            }
            function dot(pt, r, fill, edge, width = 1) {
                ctx.beginPath();
                ctx.arc(...pt, r, 0, 2 * Math.PI);
                ctx.fillStyle = fill;
                ctx.fill();
                ctx.strokeStyle = edge;
                ctx.lineWidth = width;
                ctx.stroke();
            }
            const data = frame ? [...frame.ir, frame.us] : [];
            let pts = sites.map(([x, y], i) => {
                const r = data[i], good = i === 4 ? r?.trusted : r?.valid;
                const ok = good && Number.isFinite(r?.h);
                return { x, y, z: ok ? clip(r.h, 0, zmax) : 0, h: ok ? r.h : null, name: i < 4 ? 'CH' + (i + 2) : 'Center', ok };
            });
            const valid = pts.filter(p => p.ok), poly = hull(valid);
            el('points').textContent = valid.length + ' / 5 sites';
            const corners = [[-100, -100], [100, -100], [100, 100], [-100, 100]];
            const square = z => [...corners, corners[0]].map(([x, y]) => project(x, y, z));
            const screenMax = fit * reach;
            const full = frame?.line ?? 153;
            const ring = mode ? [] : square(full);
            // A fixed Cartesian cage keeps the real height scale even when empty.
            draw(square(0), '#96cbdc', 1, '#153a4b');
            if (!mode) {
                for (const [x, y] of corners)
                    draw([project(x, y, 0), project(x, y, 210)], '#94c3d26e', 1.15);
                for (const z of [45, 90, 135, 180, 210]) {
                    for (let i = 0; i < 4; i++) {
                        let [x, y] = corners[i], [a, b] = corners[(i + 1) % 4];
                        if (z !== 210 && (x + a) * s + (y + b) * c > 0)
                            continue;
                        draw([project(x, y, z), project(a, b, z)], z === 210 ? '#97c4d586' : '#81c6d52e', z === 210 ? 1.25 : 1);
                    }
                }
                draw(ring, '#ffa566ce', 1.4, null, [5, 5]);
            }
            for (let v = -80; v <= 80; v += 20) {
                draw([project(v, -100, 0), project(v, 100, 0)], '#90d4e330');
                draw([project(-100, v, 0), project(100, v, 0)], '#90d4e330');
            }
            if (poly.length >= 3) {
                const outside = (x, y) => poly.some((p, i) => cross(p, poly[(i + 1) % poly.length], { x, y }) < 0);
                const cells = [], grid = [];
                const N = 40, step = 200 / N;
                for (let j = 0; j <= N; j++) {
                    const row = [];
                    for (let i = 0; i <= N; i++) {
                        const x = -100 + i * step, y = -100 + j * step, z = estimate(x, y, valid);
                        row.push({ x, y, z, p: project(x, y, z) });
                    }
                    grid.push(row);
                }
                for (let j = 0; j < N; j++)
                    for (let i = 0; i < N; i++) {
                        const a = grid[j][i], b = grid[j][i + 1], d = grid[j + 1][i], e = grid[j + 1][i + 1];
                        const x = a.x + step / 2, y = a.y + step / 2, z = (a.z + b.z + d.z + e.z) / 4;
                        const light = clip((d.z - b.z) * 1.2, -11, 11);
                        const outsideHull = outside(x, y);
                        const band = z >= full ? 30 : 183 - 25 * z / full;
                        const l = (outsideHull ? 31 : 44) + light + z / 22;
                        const color = 'hsl(' + band + ' ' + (outsideHull ? 35 : 69) + '% ' + l + '%)';
                        cells.push({ a, b, d, e, color, dist: s * x + c * y, xi: i % 2 === 0, yi: j % 2 === 0 });
                    }
                cells.sort((a, b) => a.dist - b.dist);
                for (const { a, b, d, e, color, xi, yi } of cells) {
                    draw([a.p, b.p, e.p, d.p], color, .72, color);
                    if (yi)
                        draw([a.p, b.p], '#a3e1e548', .65);
                    if (xi)
                        draw([a.p, d.p], '#a3e1e548', .65);
                }
                draw([...poly, poly[0]].map(p => project(p.x, p.y, p.z)), '#6de1e1b0', 1, null, [3, 4]);
            }
            if (!mode) {
                for (let i = 0; i < 4; i++) {
                    const [x, y] = corners[i], [a, b] = corners[(i + 1) % 4];
                    if ((x + a) * s + (y + b) * c >= 0)
                        draw([ring[i], ring[i + 1]], '#ffab60', 1.6, null, [5, 5]);
                }
            }
            // Post and loading side use the installed orientation, including during rotation.
            const back = project(0, 100, 0), front = project(0, -100, 210);
            draw([project(-13, 100, 0), project(13, 100, 0)], '#f3a76a', 4);
            if (Math.abs(c) > .52) {
                const adjust = c > 0 ? 1 : -1;
                text('Post', back[0], clip(back[1] + adjust * 15, 11, H - 10), '#fbc18b', 11);
                text('Inlet', front[0], clip(front[1] - adjust * 14, 11, H - 10), '#b1d1db', 11);
            }
            pts.forEach(p => p.screen = project(p.x, p.y, p.z));
            const sorted = pts.slice(0, 4).sort((a, b) => a.screen[0] - b.screen[0] || a.screen[1] - b.screen[1]);
            const number = p => p.ok ? ((Math.abs(p.h) < .05 ? 0 : p.h).toFixed(1)) : '—';
            for (let side of [-1, 1]) {
                const pair = (side < 0 ? sorted.slice(0, 2) : sorted.slice(2)).sort((a, b) => a.screen[1] - b.screen[1]);
                const x = clip(W / 2 + side * (screenMax + (mobile ? 2 : 15)), mobile ? 48 : 64, W - (mobile ? 48 : 64));
                const align = side < 0 ? 'right' : 'left';
                const center = clip((pair[0].screen[1] + pair[1].screen[1]) / 2, 70, H - 83);
                const gap = clip((pair[1].screen[1] - pair[0].screen[1]) / 2, 36, 69);
                pair.forEach((p, i) => {
                    const y = clip(center + (i ? gap : -gap), 24, H - 53);
                    const color = p.ok ? (p.h >= full ? '#ffbc87' : '#dbf8ff') : '#ffae87';
                    draw([p.screen, [x - side * 12, y], [x, y]], p.ok ? '#abdae6b0' : '#fc987f', 1.12);
                    text(p.name, x + side * 4, y - 10, color, mobile ? 11 : 12, align, 600);
                    text(number(p), x + side * 4, y + 9, color, mobile ? 13 : 16, align, 650);
                });
            }
            pts.forEach(p => {
                const [x, y] = p.screen;
                if (p.ok) {
                    dot(p.screen, 7, '#122d4180', '#e3ffff80', 1);
                    dot(p.screen, 4, p.h >= full ? '#ffab61' : '#f0ffff', '#15435c', 1.5);
                }
                else {
                    draw([[x - 4, y - 4], [x + 4, y + 4]], '#ff9e77', 2.5);
                    draw([[x + 4, y - 4], [x - 4, y + 4]], '#ff9e77', 2.5);
                }
            });
            const center = pts[4], [cx, cy] = center.screen;
            const label = 'US ' + number(center), y = clip(cy - 39, 6, H - 32);
            ctx.fillStyle = '#0d2a3aec';
            ctx.beginPath();
            ctx.roundRect(cx - 39, y, 78, 23, 5);
            ctx.fill();
            text(label, cx, y + 11.5, center.ok ? '#fff' : '#ffae87', 12, 'center', 600);
            if (!frame || poly.length < 3) {
                text(frame ? 'Too few points to draw surface' : 'Waiting for measurements', W / 2, 17, '#ffbd91', 13);
            }
        }
        new ResizeObserver(render).observe(canvas);
        return next => {
            frame = next;
            let key = JSON.stringify(next ? [...next.ir.map(i => i.valid ? i.h : null), next.us.trusted ? next.us.h : null] : []);
            if (key !== lastKey) {
                lastKey = key;
                render();
            }
        };
    }
    return { init, hull, estimate };
})();
if (typeof module !== 'undefined')
    module.exports = Surface;
