const { estimate, hull } = require('../static/surface.js');
const assert = require('node:assert/strict');
const sites = [[-35, -35], [35, -35], [35, 35], [-35, 35], [0, 0]];
const pts = heights => sites.map(([x, y], i) => ({ x, y, z: heights[i] }));
const tilted = pts([15, 36, 120, 167, 103]);
assert.equal(hull(tilted).length, 4);
assert.equal(hull([tilted[0], tilted[2], tilted[4]]).length, 2);
assert.equal(hull([tilted[0], tilted[1], tilted[4]]).length, 3);
for (const p of tilted)
    assert.equal(estimate(p.x, p.y, tilted), p.z);
for (let y = -100; y <= 100; y += 5)
    for (let x = -100; x <= 100; x += 5) {
        const h = estimate(x, y, tilted);
        assert(h >= 15 && h <= 167);
        assert(Math.abs(estimate(x, y, pts([78, 78, 78, 78, 78])) - 78) < 1e-8);
    }
assert.equal(estimate(0, 0, []), null);
console.log('Passed: exact measured points, bounded interpolation, flat plane, hull, empty data');
