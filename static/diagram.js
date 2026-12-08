/* Wirewise wiring diagram (spec §8): deterministic SVG from the wiring JSON and the board pinout.
   No libraries. Board in the middle with its real header order; parts on the side of the pins they
   use; helpers (dividers, level shifters, resistors) in the column next to the board; parts with no
   direct board wire further out. Every wire gets its own vertical lane, so parallel wires never overlap.
   checkLayout() checks the drawing itself: every wire drawn, no overlapping boxes, no wire hidden under a
   box, labels that fit. */
(function () {
  'use strict';

  const PITCH = 20, BOARD_W = 220, BOARD_TOP = 70, PIN_ROW = 18, BOX_HEAD = 38, GAP_Y = 18;
  const COL_W = { 1: 120, 2: 176, 3: 176 }, LANE = 8, GAP_MIN = 40, TOP_LANE0 = 26;
  const WIRE_HEX = { red: '#e03131', black: '#2b2b2b', blue: '#1c7ed6', yellow: '#e8a300', green: '#2f9e44',
    orange: '#f76707', purple: '#7048e8', white: '#f4f4f4' };
  const SIGNAL_COLOR = { power: 'red', ground: 'black', i2c_sda: 'blue', spi_mosi: 'blue', spi_miso: 'blue',
    i2s_data_in: 'blue', i2s_data_out: 'blue', i2c_scl: 'yellow', spi_sck: 'yellow', i2s_bclk: 'yellow',
    i2s_ws: 'yellow', pwm_in: 'orange', analog_out: 'purple', uart_tx: 'white', uart_rx: 'white' };
  const HELPERS = ['pullup', 'series_resistor', 'bulk_capacitor', 'flyback_diode', 'voltage_divider', 'level_shift'];

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
  const avg = a => a.reduce((x, y) => x + y, 0) / a.length;
  const EM = { mono: 0.6, sans: 0.58 };  // average glyph width per font size: IBM Plex Mono / Plex Sans

  // ------------------------------------------------------------------------------------------
  // Model: instances, edges, board pins
  // ------------------------------------------------------------------------------------------
  function buildModel(resp, pinout, catalog) {
    const boardBc = resp.bom.components.find(c => (catalog[c.id] || {}).category === 'board');
    const boardIid = boardBc ? boardBc.instance_id : 'board';
    const inst = {};
    resp.bom.components.forEach(bc => {
      const comp = catalog[bc.id];
      if (bc.instance_id !== boardIid && comp && comp.pins.length) inst[bc.instance_id] = { iid: bc.instance_id, comp, bc };
    });
    const pinType = (i, p) => { const c = inst[i]; const pin = c && c.comp.pins.find(x => x.name === p); return pin ? pin.type : null; };

    // Board header: first row on the left, second on the right, camera connectors under the right row.
    const rows = pinout.layout.rows, main = rows.filter(r => r !== 'connector');
    const sideOf = {};
    if (main.includes('top')) { sideOf.bottom = 'L'; sideOf.top = 'R'; } else { sideOf[main[0]] = 'L'; sideOf[main[1]] = 'R'; }
    const nRows = Math.max(...main.map(r => pinout.layout.pins_per_row[r]));
    const bpins = pinout.pins.map(p => {
      const conn = p.side === 'connector';
      const idx = conn ? nRows + 1 + p.index : p.index;
      return { name: p.name, side: conn ? 'R' : sideOf[p.side], idx, y: BOARD_TOP + (idx - 0.5) * PITCH, caps: p.caps,
        note: p.note || '', alias: p.alias || '', conn };
    });
    const maxIdx = Math.max(...bpins.map(p => p.idx));
    const board = { iid: boardIid, id: boardBc ? boardBc.id : '', name: boardBc ? (catalog[boardBc.id] || {}).name || boardBc.id : '',
      pins: bpins, h: BOARD_TOP + maxIdx * PITCH + 34 };

    const edges = [], dropped = [];
    const known = r => r.instance_id === boardIid || inst[r.instance_id];
    const add = (a, b, signal, color, via, note, id) => {
      if (!known(a) || !known(b)) {
        dropped.push({ id, a: { i: a.instance_id, p: a.pin }, b: { i: b.instance_id, p: b.pin }, reason: 'part' });
        return;
      }
      const ta = pinType(a.instance_id, a.pin), tb = pinType(b.instance_id, b.pin);
      let sig = signal || 'signal';
      if (sig === 'power' && (ta === 'ground' || tb === 'ground')) sig = 'ground';
      const c = color && WIRE_HEX[color] ? color : (SIGNAL_COLOR[sig] || 'green');
      edges.push({ id, a: { i: a.instance_id, p: a.pin }, b: { i: b.instance_id, p: b.pin }, signal: sig, color: c,
        via: (via || []).map(v => v.instance_id), note: note || '' });
    };
    (resp.wiring.connections || []).forEach((c, k) => add(c.from, c.to, c.signal, c.wire_color, c.via, c.note, 'c' + k));
    (resp.wiring.power_connections || []).forEach((c, k) => add(c.from, c.to, 'power', null, [], c.note, 'p' + k));
    return { inst, edges, board, boardIid, dropped };
  }

  // ------------------------------------------------------------------------------------------
  // Layout
  // ------------------------------------------------------------------------------------------
  function layout(m) {
    const { inst, edges, board, boardIid } = m;
    const isBoard = i => i === boardIid;
    const recs = name => board.pins.filter(p => p.name === name);
    const ids = Object.keys(inst);
    const nbr = {}; ids.forEach(i => (nbr[i] = new Set()));
    const boardEdges = {}; ids.forEach(i => (boardEdges[i] = []));
    edges.forEach(e => {
      if (!isBoard(e.a.i) && !isBoard(e.b.i)) { nbr[e.a.i].add(e.b.i); nbr[e.b.i].add(e.a.i); }
      if (isBoard(e.b.i) && !isBoard(e.a.i)) boardEdges[e.a.i].push({ e, bp: e.b.p, own: e.a.p });
      if (isBoard(e.a.i) && !isBoard(e.b.i)) boardEdges[e.b.i].push({ e, bp: e.a.p, own: e.b.p });
    });

    // Side: vote with the board pins used (signal pins weigh more than power/ground pins).
    const side = {};
    ids.forEach(i => {
      let L = 0, R = 0;
      boardEdges[i].forEach(({ e, bp }) => {
        const sides = new Set(recs(bp).map(r => r.side));
        if (sides.size !== 1) return;
        const w = ['power', 'ground'].includes(e.signal) ? 1 : 3;
        if (sides.has('L')) L += w; else R += w;
      });
      if (L || R) side[i] = L > R ? 'L' : 'R';
    });
    for (let pass = 0; pass < 4; pass++) {
      ids.forEach(i => {
        if (side[i]) return;
        const s = [...nbr[i]].map(n => side[n]).filter(Boolean);
        if (s.length) side[i] = s.filter(x => x === 'L').length > s.length / 2 ? 'L' : 'R';
      });
    }
    ids.forEach(i => { if (!side[i]) side[i] = ids.filter(j => side[j] === 'L').length <= ids.filter(j => side[j] === 'R').length ? 'L' : 'R'; });

    const isHelper = i => inst[i].comp.category === 'passive_helper' && HELPERS.some(h => (inst[i].comp.provides || []).includes(h));
    const col = {};
    ids.forEach(i => (col[i] = boardEdges[i].length ? (isHelper(i) ? 1 : 2) : 3));
    const colOf = n => (isBoard(n) ? 0 : col[n]);

    // Pins shown on each box: used pins plus required ones (so missing wires are visible). Each faces the
    // board (inner) when it connects to something closer to the board, else away from it (outer). A pin wired
    // both ways (e.g. a supply's GND to the board and to a motor further out) gets its own row with a pad on
    // both edges, so neither wire has to run under the box.
    const used = {}; ids.forEach(i => (used[i] = {}));
    edges.forEach(e => [[e.a, e.b], [e.b, e.a]].forEach(([x, y]) => { if (!isBoard(x.i)) (used[x.i][x.p] = used[x.i][x.p] || []).push(y.i); }));
    ids.forEach(i => {
      const c = inst[i];
      c.inner = []; c.outer = []; c.both = [];
      c.comp.pins.forEach(p => {
        const others = used[i][p.name];
        if (!others && p.required === false) return;
        const closer = !others || others.some(o => colOf(o) < col[i]), away = !!others && others.some(o => o !== i && colOf(o) >= col[i]);
        c[closer && away ? 'both' : closer ? 'inner' : 'outer'].push({ name: p.name, type: p.type, used: !!others });
      });
      c.side = side[i]; c.col = col[i];
      c.w = COL_W[c.col];
      c.rows = Math.max(c.inner.length, c.outer.length);
      c.h = BOX_HEAD + Math.max(c.rows + c.both.length, 1) * PIN_ROW + 10;
    });

    // Vertical placement: near the board pins they use, then near their neighbours; no overlaps.
    const pickRec = (name, s) => { const r = recs(name); return r.find(x => x.side === s) || r[0]; };
    const center = {};
    const place = (list, desired) => {
      list.sort((a, b) => desired[a] - desired[b] || a.localeCompare(b));
      let bottom = -Infinity;
      list.forEach(i => {
        const c = inst[i];
        c.y = Math.max(0, desired[i] - c.h / 2, bottom + GAP_Y);
        bottom = c.y + c.h; center[i] = c.y + c.h / 2;
      });
    };
    ['L', 'R'].forEach(s => {
      [1, 2].forEach(k => {
        const list = ids.filter(i => side[i] === s && col[i] === k);
        const desired = {};
        list.forEach(i => (desired[i] = avg(boardEdges[i].map(({ bp }) => (pickRec(bp, s) || { y: BOARD_TOP }).y))));
        place(list, desired);
      });
    });
    ['L', 'R'].forEach(s => {
      const list = ids.filter(i => side[i] === s && col[i] === 3);
      const desired = {};
      list.forEach(i => {
        const ys = [...nbr[i]].map(n => center[n]).filter(v => v !== undefined);
        desired[i] = ys.length ? avg(ys) : BOARD_TOP;
      });
      place(list, desired);
    });

    // Pin anchor positions (x filled in after the columns get their x).
    const pinY = (i, name) => {
      const c = inst[i];
      for (const face of ['inner', 'outer', 'both']) {
        const k = c[face].findIndex(p => p.name === name);
        if (k >= 0) return { face, y: c.y + BOX_HEAD + (face === 'both' ? c.rows + k : k) * PIN_ROW + PIN_ROW / 2 };
      }
      return { face: 'inner', y: c.y + BOX_HEAD / 2, hidden: true };  // wire ends at the header
    };

    // Routes: each wire uses one vertical lane in one gap; wires crossing sides go over the board.
    const endpoint = (ref, otherSide, nearY) => {
      if (isBoard(ref.i)) {
        const r = recs(ref.p).slice().sort((a, b) => (a.side !== otherSide) - (b.side !== otherSide) || Math.abs(a.y - nearY) - Math.abs(b.y - nearY))[0];
        return r ? { board: true, side: r.side, col: 0, y: r.y, rec: r } : null;
      }
      const c = inst[ref.i], py = pinY(ref.i, ref.p);
      return { board: false, side: c.side, col: c.col, y: py.y, face: py.face, iid: ref.i, hidden: !!py.hidden };
    };
    // A horizontal run through column k at height y must not pass under one of its boxes.
    const boxesIn = (s, k) => ids.filter(i => side[i] === s && col[i] === k).map(i => inst[i]);
    const span = (a, b) => { const r = []; for (let k = a; k <= b; k++) r.push(k); return r; };
    const blocked = (s, cols, y) => cols.some(k => boxesIn(s, k).some(c => y > c.y - 4 && y < c.y + c.h + 4));
    const freeY = (s, cols, near) => {
      // Height nearest `near` that is clear of every box in the given columns: between two boxes, or above / below all.
      const iv = cols.flatMap(k => boxesIn(s, k)).map(c => [c.y - 8, c.y + c.h + 8]).sort((a, b) => a[0] - b[0]);
      if (!iv.length) return near;
      const merged = [iv[0].slice()];
      iv.slice(1).forEach(([a, b]) => { const last = merged[merged.length - 1]; if (a <= last[1]) last[1] = Math.max(last[1], b); else merged.push([a, b]); });
      const cand = [merged[0][0], merged[merged.length - 1][1]];
      merged.slice(1).forEach(([a], k) => cand.push((merged[k][1] + a) / 2));
      return cand.sort((p, q) => Math.abs(p - near) - Math.abs(q - near))[0];
    };

    // Routes. Same side: one vertical lane, in the gap next to the outer part if the way to the inner one is
    // clear, else in a gap further in; when no gap works, two lanes joined by a run between the boxes.
    // Across the board: out to a lane on each side and over the top. Each lane records where its horizontal
    // runs join it: from the board side ('in') or from the far side ('out'), at which height.
    const lanes = {}; // key side:gap -> [lane]
    const top = [];
    const routes = [];
    const lane = (r, s, gap, att) => { const l = { r, key: s + ':' + gap, att }; (lanes[l.key] = lanes[l.key] || []).push(l); return l; };
    edges.forEach(e => {
      // Board-to-board wires (e.g. a jumper) loop out through the first gap like any other wire.
      const ai = isBoard(e.a.i) ? e.b : e.a, bi = isBoard(e.a.i) ? e.a : e.b;
      const A = endpoint(ai, null, 0);
      const B = A && endpoint(bi, A.side, A.y);
      if (!A || !B) { m.dropped.push({ id: e.id, a: e.a, b: e.b, reason: 'pin' }); return; }
      const r = { e, A, B }, s = A.side;
      if (A.side === B.side) {
        const outer = A.col >= B.col ? A : B, inner = outer === A ? B : A;
        if (outer.col === inner.col) {
          [outer, inner].forEach(P => { if (P.face === 'both') P.face = 'outer'; });
          r.lanes = [lane(r, s, outer.col + 1, [[outer.y, 'in'], [inner.y, 'in']])];
        } else {
          if (outer.face === 'both') outer.face = 'inner';
          if (inner.face === 'both') inner.face = 'outer';
          let g = 0;
          for (let k = outer.col; k > inner.col && !g; k--) {
            if (!blocked(s, span(k, outer.col - 1), outer.y) && !blocked(s, span(inner.col + 1, k - 1), inner.y)) g = k;
          }
          if (g) r.lanes = [lane(r, s, g, [[outer.y, 'out'], [inner.y, 'in']])];
          else {
            r.fy = freeY(s, span(inner.col + 1, outer.col - 1), inner.y);
            const lo = lane(r, s, outer.col, [[outer.y, 'out'], [r.fy, 'in']]), li = lane(r, s, inner.col + 1, [[r.fy, 'out'], [inner.y, 'in']]);
            r.lanes = outer === A ? [lo, li] : [li, lo];
          }
        }
      } else {
        r.cross = true;
        const out = P => {
          if (P.face === 'both') P.face = 'inner';
          return P.board ? [1, 'in'] : P.face === 'outer' ? [P.col + 1, 'in'] : [P.col, 'out'];
        };
        const [ga, fa] = out(A), [gb, fb] = out(B);
        r.lanes = [lane(r, A.side, ga, [[A.y, fa]]), lane(r, B.side, gb, [[B.y, fb]])];
        top.push(r);
      }
      routes.push(r);
    });
    // Lanes nearest the board go to the wires that start highest, which keeps crossings down. A run that joins
    // from the board side needs a lane nearer the board than a run joining from the far side at the same
    // height, or the two would lie on one line.
    Object.values(lanes).forEach(list => {
      const y0 = l => Math.min(...l.att.map(a => a[0]));
      list.sort((a, b) => y0(a) - y0(b));
      const after = list.map((b, j) => new Set(list.map((a, i) => i).filter(i => i !== j &&
        list[i].att.some(([ya, fa]) => fa === 'in' && b.att.some(([yb, fb]) => fb === 'out' && Math.abs(ya - yb) < 2)))));
      const order = [], done = new Set();
      while (order.length < list.length) {
        let k = list.findIndex((_, i) => !done.has(i) && [...after[i]].every(x => done.has(x)));
        if (k < 0) k = list.findIndex((_, i) => !done.has(i));  // a cycle: keep the height order
        done.add(k); order.push(list[k]);
      }
      list.splice(0, list.length, ...order);
    });
    top.sort((a, b) => a.A.y - b.A.y);
    top.forEach((r, k) => (r.ty = -(TOP_LANE0 + k * LANE)));

    // Column x positions per side, from the board outward.
    const colX = { L: {}, R: {} }, gapX = { L: {}, R: {} };
    ['L', 'R'].forEach(s => {
      let edge = s === 'L' ? 0 : BOARD_W;
      const dir = s === 'L' ? -1 : 1;
      for (let g = 1; g <= 4; g++) {
        const n = (lanes[s + ':' + g] || []).length;
        const hasCol = g <= 3 && ids.some(i => side[i] === s && col[i] === g);
        const gw = n ? GAP_MIN + n * LANE : (hasCol ? GAP_MIN / 2 : 0);
        gapX[s][g] = { from: edge, dir, n };
        edge += dir * gw;
        if (g <= 3) {
          const w = hasCol ? COL_W[g] : 0;
          colX[s][g] = s === 'L' ? edge - w : edge;
          edge += dir * w;
        }
      }
    });
    ids.forEach(i => { const c = inst[i]; c.x = colX[c.side][c.col]; });
    const laneX = l => {
      const [s, g] = l.key.split(':');
      const gx = gapX[s][+g];
      return gx.from + gx.dir * (GAP_MIN / 2 + lanes[l.key].indexOf(l) * LANE);
    };
    const ax = P => {
      if (P.board) return P.side === 'L' ? 0 : BOARD_W;
      const c = inst[P.iid];
      const innerEdge = c.side === 'L' ? c.x + c.w : c.x, outerEdge = c.side === 'L' ? c.x : c.x + c.w;
      return P.face === 'outer' ? outerEdge : innerEdge;
    };
    routes.forEach(r => {
      const xs = r.lanes.map(laneX);
      const mid = r.cross ? [[xs[0], r.ty], [xs[1], r.ty]] : r.fy !== undefined ? [[xs[0], r.fy], [xs[1], r.fy]] : [];
      r.pts = [[ax(r.A), r.A.y], [xs[0], r.A.y], ...mid, [xs[xs.length - 1], r.B.y], [ax(r.B), r.B.y]];
    });

    // Extent. Wire lanes can sit on a side with no parts (e.g. a pin on the left header wired to a part on the right).
    let minX = 0, maxX = BOARD_W, minY = 0, maxY = board.h;
    ids.forEach(i => { const c = inst[i]; minX = Math.min(minX, c.x); maxX = Math.max(maxX, c.x + c.w); maxY = Math.max(maxY, c.y + c.h); });
    routes.forEach(r => r.pts.forEach(([x, y]) => {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y - 12); maxY = Math.max(maxY, y);
    }));
    return { routes, labels: labels(m), box: { x: minX - 24, y: minY - 24, w: maxX - minX + 48, h: maxY - minY + 48 } };
  }

  // Rows of a box: inner and outer pins share rows, two-sided pins follow below.
  const pinRows = c => ['inner', 'outer', 'both'].flatMap(face =>
    c[face].map((p, k) => ({ p, face, row: face === 'both' ? c.rows + k : k })));

  // Every text drawn on the board and the boxes, with its estimated extent: draw() and checkLayout() share it.
  function labels(m) {
    const out = [];
    const lab = (owner, key, cls, text, x, y, anchor, size, font = 'mono') => {
      const w = text.length * size * EM[font];
      const x0 = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
      out.push({ owner, key, cls, text, x, y, anchor, box: { x: x0, y: y - 0.75 * size, w, h: size } });
    };
    const b = m.board;
    lab(m.boardIid, 'title', 'silk title', clip(b.name.replace(/\s*\(.*\)/, ''), 24), BOARD_W / 2, 34, 'middle', 14, 'sans');
    lab(m.boardIid, 'sub', 'silk sub', b.id, BOARD_W / 2, 52, 'middle', 11);
    b.pins.forEach(p => {
      const left = p.side === 'L';
      lab(m.boardIid, `pin:${p.side}:${p.idx}`, 'silk pinlabel', p.name, left ? 12 : BOARD_W - 12, p.y + 4, left ? 'start' : 'end', 11);
    });
    Object.values(m.inst).forEach(c => {
      const left = c.side === 'L', room = c.w - 20;
      lab(c.iid, 'iid', 'iid', clip(c.iid, Math.floor(room / (13 * EM.mono))), c.x + 10, c.y + 16, 'start', 13);
      lab(c.iid, 'cname', 'cname', clip(c.comp.name.replace(/\s*\(.*\)/, ''), Math.floor(room / (12 * EM.sans))),
        c.x + 10, c.y + 30, 'start', 12, 'sans');
      pinRows(c).forEach(({ p, face, row }) => {
        const onRight = (face !== 'outer') === left;  // two-sided pins are labelled on the board side
        const x = onRight ? c.x + c.w : c.x, y = c.y + BOX_HEAD + row * PIN_ROW + PIN_ROW / 2;
        lab(c.iid, `pin:${p.name}`, 'plabel', p.name, onRight ? x - 9 : x + 9, y + 4, onRight ? 'end' : 'start', 11);
      });
    });
    return out;
  }

  // ------------------------------------------------------------------------------------------
  // Layout checks: plain data in, issues out ({level, code, message, instance_ids}, like the validators)
  // ------------------------------------------------------------------------------------------
  function checkLayout(m, L) {
    const issues = [], seen = new Set();
    const issue = (level, code, message, ids) => {
      if (seen.has(code + message)) return;
      seen.add(code + message);
      issues.push({ level, code, message, instance_ids: [...new Set(ids)] });
    };
    const ref = x => `${x.i}.${x.p}`;
    const wire = r => `${ref(r.e.a)} -> ${ref(r.e.b)}`;
    const hit = (a, b, pad = 0) => a.x + pad < b.x + b.w && b.x + pad < a.x + a.w && a.y + pad < b.y + b.h && b.y + pad < a.y + a.h;
    const inside = (a, b, tol = 1) => a.x >= b.x - tol && a.y >= b.y - tol && a.x + a.w <= b.x + b.w + tol && a.y + a.h <= b.y + b.h + tol;

    // Every connection is drawn, and ends on a pin shown on its box.
    (m.dropped || []).forEach(d => issue('error', 'LAYOUT_WIRE_NOT_DRAWN',
      `Wire ${ref(d.a)} -> ${ref(d.b)} is not drawn: ${d.reason === 'part' ? 'a part is not in the BOM or has no pins' : 'the pin is not on the board'}.`,
      [d.a.i, d.b.i]));
    L.routes.forEach(r => [r.A, r.B].forEach(P => {
      const x = [r.e.a, r.e.b].find(z => z.i === P.iid);
      if (P.hidden && x) issue('error', 'LAYOUT_PIN_NOT_SHOWN', `Pin ${ref(x)} is not on the part's box; its wire ends at the header.`, [x.i]);
    }));

    const boxes = [{ iid: m.boardIid, x: 0, y: 0, w: BOARD_W, h: m.board.h }]
      .concat(Object.values(m.inst).map(c => ({ iid: c.iid, x: c.x, y: c.y, w: c.w, h: c.h })));
    boxes.forEach((a, k) => boxes.slice(k + 1).forEach(b => {
      if (hit(a, b)) issue('error', 'LAYOUT_BOX_OVERLAP', `${a.iid} and ${b.iid} overlap.`, [a.iid, b.iid]);
    }));

    // Wires are drawn under the boxes: a segment through a box looks like it ends there.
    const segs = [];
    L.routes.forEach(r => r.pts.slice(1).forEach((q, k) => {
      const p = r.pts[k];
      segs.push({ r, x: Math.min(p[0], q[0]), y: Math.min(p[1], q[1]), w: Math.abs(q[0] - p[0]), h: Math.abs(q[1] - p[1]) });
    }));
    segs.forEach(s => boxes.forEach(b => {
      if (hit(s, b, 1)) issue('error', 'LAYOUT_WIRE_THROUGH_BOX', `Wire ${wire(s.r)} runs under ${b.iid}.`, [s.r.e.a.i, s.r.e.b.i, b.iid]);
    }));
    // Two wires on one line read as one wire, unless they leave the same pin.
    const ends = r => [ref(r.e.a), ref(r.e.b)];
    segs.forEach((s, k) => segs.slice(k + 1).forEach(t => {
      if (s.r === t.r || ends(s.r).some(x => ends(t.r).includes(x))) return;
      const horiz = s.h < 0.5 && t.h < 0.5 && Math.abs(s.y - t.y) < 1.5 && Math.min(s.x + s.w, t.x + t.w) - Math.max(s.x, t.x) > 3;
      const vert = s.w < 0.5 && t.w < 0.5 && Math.abs(s.x - t.x) < 1.5 && Math.min(s.y + s.h, t.y + t.h) - Math.max(s.y, t.y) > 3;
      if (horiz || vert) issue('warning', 'LAYOUT_WIRE_OVERLAP', `Wires ${wire(s.r)} and ${wire(t.r)} run on the same line.`,
        [s.r.e.a.i, s.r.e.b.i, t.r.e.a.i, t.r.e.b.i]);
    }));

    // Everything fits in the frame (the viewBox the page shows and exports).
    const frame = L.box;
    boxes.forEach(b => { if (!inside(b, frame, 0)) issue('error', 'LAYOUT_OUT_OF_FRAME', `${b.iid} is outside the drawing.`, [b.iid]); });
    L.routes.forEach(r => {
      if (r.pts.some(([x, y]) => !inside({ x, y, w: 0, h: 0 }, frame, 0)))
        issue('error', 'LAYOUT_OUT_OF_FRAME', `Wire ${wire(r)} leaves the drawing.`, [r.e.a.i, r.e.b.i]);
    });

    // Labels stay inside their box and clear of each other.
    const boxOf = Object.fromEntries(boxes.map(b => [b.iid, b]));
    const labs = L.labels || [];
    labs.forEach((l, k) => {
      if (boxOf[l.owner] && !inside(l.box, boxOf[l.owner]))
        issue('warning', 'LAYOUT_LABEL_COLLISION', `Label "${l.text}" sticks out of ${l.owner}.`, [l.owner]);
      labs.slice(k + 1).forEach(o => {
        if (hit(l.box, o.box)) issue('warning', 'LAYOUT_LABEL_COLLISION', `Labels "${l.text}" and "${o.text}" overlap.`, [l.owner, o.owner]);
      });
    });
    return issues;
  }

  function check(resp, pinout, catalog) {
    const m = buildModel(resp, pinout, catalog);
    return checkLayout(m, layout(m));
  }

  // ------------------------------------------------------------------------------------------
  // Drawing
  // ------------------------------------------------------------------------------------------
  function pathD(pts) {
    const r = 5;
    let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let k = 1; k < pts.length - 1; k++) {
      const [x0, y0] = pts[k - 1], [x1, y1] = pts[k], [x2, y2] = pts[k + 1];
      const d1 = Math.hypot(x1 - x0, y1 - y0), d2 = Math.hypot(x2 - x1, y2 - y1);
      const rr = Math.min(r, d1 / 2, d2 / 2);
      if (rr < 0.5) { d += ` L${x1},${y1}`; continue; }
      const p1 = [x1 - (x1 - x0) / d1 * rr, y1 - (y1 - y0) / d1 * rr], p2 = [x1 + (x2 - x1) / d2 * rr, y1 + (y2 - y1) / d2 * rr];
      d += ` L${p1[0].toFixed(1)},${p1[1].toFixed(1)} Q${x1},${y1} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
    }
    const last = pts[pts.length - 1];
    return d + ` L${last[0]},${last[1]}`;
  }

  function issueIndex(resp) {
    const lvl = {};
    Object.values(resp.validation || {}).forEach(v => {
      [['error', v.errors], ['warning', v.warnings]].forEach(([l, list]) => (list || []).forEach(i => (i.pins || []).forEach(p => {
        if (lvl[p] !== 'error') lvl[p] = l;
      })));
    });
    return lvl;
  }

  function draw(m, L, resp, t) {
    const { inst, board, boardIid, edges } = m;
    const issues = issueIndex(resp);
    const usedBoard = new Set(edges.flatMap(e => [e.a, e.b]).filter(x => x.i === boardIid).map(x => x.p));
    const out = [];

    // wires (under the boxes)
    out.push('<g class="wires">');
    L.routes.forEach(r => {
      const e = r.e, d = pathD(r.pts);
      const lv = issues[`${e.a.i}.${e.a.p}`] && issues[`${e.b.i}.${e.b.p}`] ? (issues[`${e.a.i}.${e.a.p}`] === 'error' || issues[`${e.b.i}.${e.b.p}`] === 'error' ? 'error' : 'warning') : '';
      const halo = e.color === 'white' ? 'halo-white' : e.color === 'black' ? 'halo-black' : 'halo';
      out.push(`<g class="wire${lv ? ' is-' + lv : ''}" data-id="${e.id}" data-a="${esc(e.a.i + '.' + e.a.p)}" data-b="${esc(e.b.i + '.' + e.b.p)}">` +
        (lv ? `<path class="flag" d="${d}"/>` : '') +
        `<path class="${halo}" d="${d}"/><path class="core" d="${d}" stroke="${WIRE_HEX[e.color]}"/>` +
        `<circle class="end" cx="${r.pts[0][0]}" cy="${r.pts[0][1]}" r="2.6" fill="${WIRE_HEX[e.color]}"/>` +
        `<circle class="end" cx="${r.pts[r.pts.length - 1][0]}" cy="${r.pts[r.pts.length - 1][1]}" r="2.6" fill="${WIRE_HEX[e.color]}"/>` +
        `<path class="hit" d="${d}"/></g>`);
    });
    out.push('</g>');

    // board: solder mask, mounting holes, module, header pads with silkscreen labels
    const H = board.h;
    out.push(`<g class="board" data-iid="${esc(boardIid)}">`);
    out.push(`<rect class="pcb" x="0" y="0" width="${BOARD_W}" height="${H}" rx="12"/>`);
    [[14, 14], [BOARD_W - 14, 14], [14, H - 14], [BOARD_W - 14, H - 14]].forEach(([x, y]) => out.push(`<circle class="hole" cx="${x}" cy="${y}" r="5"/>`));
    out.push(`<rect class="module" x="${BOARD_W / 2 - 34}" y="${BOARD_TOP + 8}" width="68" height="${Math.min(150, H - BOARD_TOP - 60)}" rx="4"/>`);
    const lbl = Object.fromEntries(L.labels.map(l => [l.owner + '|' + l.key, l]));
    const text = (owner, key) => { const l = lbl[owner + '|' + key]; return `<text class="${l.cls}" x="${l.x}" y="${l.y}" text-anchor="${l.anchor}">${esc(l.text)}</text>`; };
    out.push(text(boardIid, 'title'), text(boardIid, 'sub'));
    board.pins.forEach(p => {
      const x = p.side === 'L' ? 0 : BOARD_W;
      const ref = `${boardIid}.${p.name}`;
      const on = usedBoard.has(p.name);
      const lv = issues[ref];
      const kind = p.caps.includes('ground') ? ' gnd' : p.caps.includes('power') ? ' pwr' : '';
      out.push(`<g class="bpin${on ? ' on' : ''}${kind}" data-ref="${esc(ref)}">` +
        (lv ? `<circle class="ring is-${lv}" cx="${x}" cy="${p.y}" r="8"/>` : '') +
        `<rect class="pad" x="${x - 4.5}" y="${p.y - 4.5}" width="9" height="9" rx="1.5"/>` +
        text(boardIid, `pin:${p.side}:${p.idx}`) +
        `<title>${esc(p.name + (p.alias ? ' (' + p.alias + ')' : '') + (p.note ? ' — ' + p.note : ''))}</title></g>`);
    });
    out.push('</g>');

    // parts
    Object.values(inst).forEach(c => {
      const left = c.side === 'L';
      out.push(`<g class="inst col${c.col}" data-iid="${esc(c.iid)}">`);
      out.push(`<rect class="box" x="${c.x}" y="${c.y}" width="${c.w}" height="${c.h}" rx="7"/>`);
      out.push(`<title>${esc(c.iid + ' — ' + c.comp.name)}</title>`, text(c.iid, 'iid'), text(c.iid, 'cname'));
      pinRows(c).forEach(({ p, face, row }) => {
        const onRight = (face === 'inner') === left;
        const y = c.y + BOX_HEAD + row * PIN_ROW + PIN_ROW / 2;
        const xs = face === 'both' ? [c.x, c.x + c.w] : [onRight ? c.x + c.w : c.x];
        const ref = `${c.iid}.${p.name}`, lv = issues[ref];
        out.push(`<g class="cpin${p.used ? ' on' : ' missing'}" data-ref="${esc(ref)}">` +
          xs.map(x => (lv ? `<circle class="ring is-${lv}" cx="${x}" cy="${y}" r="7"/>` : '') +
            `<circle class="cpad" cx="${x}" cy="${y}" r="3.4"/>`).join('') +
          text(c.iid, `pin:${p.name}`) + '</g>');
      });
      out.push('</g>');
    });
    const b = L.box;
    return `<svg xmlns="http://www.w3.org/2000/svg" class="wiring" viewBox="${b.x} ${b.y} ${b.w} ${b.h}" role="img" aria-label="${esc(t('diagramAria'))}">${out.join('')}</svg>`;
  }

  // ------------------------------------------------------------------------------------------
  // Controller: render, hover, select, zoom/pan, export
  // ------------------------------------------------------------------------------------------
  function render(host, { resp, pinout, catalog, t, describeWire, onSelect }) {
    if (host._wwAbort) host._wwAbort.abort();  // drop the window listeners of the previous render
    const ac = (host._wwAbort = new AbortController());
    const m = buildModel(resp, pinout, catalog);
    const L = layout(m);
    const issues = checkLayout(m, L);
    host.innerHTML = draw(m, L, resp, t) + '<div class="tip" hidden></div>';
    const svg = host.querySelector('svg'), tip = host.querySelector('.tip');
    const home = { ...L.box };
    let vb = { ...home };
    const setVB = () => svg.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);

    const byId = Object.fromEntries(m.edges.map(e => [e.id, e]));
    const wiresAt = ref => [...svg.querySelectorAll('.wire')].filter(w => w.dataset.a === ref || w.dataset.b === ref);
    const clear = () => svg.querySelectorAll('.hot,.dim').forEach(el => el.classList.remove('hot', 'dim'));
    const light = (wires, pins) => {
      clear();
      if (!wires.length && !pins.length) return;
      svg.classList.add('focus');
      wires.forEach(w => w.classList.add('hot'));
      const refs = new Set(pins.concat(wires.flatMap(w => [w.dataset.a, w.dataset.b])));
      svg.querySelectorAll('[data-ref]').forEach(p => { if (refs.has(p.dataset.ref)) p.classList.add('hot'); });
    };
    const unfocus = () => { clear(); svg.classList.remove('focus'); };
    const showTip = (ev, text) => {
      tip.textContent = text; tip.hidden = false;
      const r = host.getBoundingClientRect();
      tip.style.left = Math.min(ev.clientX - r.left + 14, r.width - 260) + 'px';
      tip.style.top = (ev.clientY - r.top + 14) + 'px';
    };
    let pinned = null;
    svg.addEventListener('pointerover', ev => {
      if (pinned) return;
      const w = ev.target.closest('.wire'), p = ev.target.closest('[data-ref]');
      if (w) { light([w], []); showTip(ev, describeWire(byId[w.dataset.id])); }
      else if (p) { const ws = wiresAt(p.dataset.ref); light(ws, [p.dataset.ref]); showTip(ev, ws.length ? ws.map(x => describeWire(byId[x.dataset.id])).join('\n') : p.dataset.ref); }
    });
    svg.addEventListener('pointermove', ev => { if (!tip.hidden && !pinned) showTip(ev, tip.textContent); });
    svg.addEventListener('pointerout', ev => { if (!pinned && !ev.relatedTarget?.closest?.('.wire,[data-ref]')) { unfocus(); tip.hidden = true; } });
    svg.addEventListener('click', ev => {
      if (moved) return;
      const g = ev.target.closest('.inst');
      if (g) { select(g.dataset.iid); onSelect && onSelect(g.dataset.iid); }
      else if (!ev.target.closest('.wire')) { pinned = null; unfocus(); tip.hidden = true; onSelect && onSelect(null); }
    });
    function select(iid) {
      pinned = iid;
      tip.hidden = true;
      if (!iid) { unfocus(); return; }
      const ws = [...svg.querySelectorAll('.wire')].filter(w => w.dataset.a.startsWith(iid + '.') || w.dataset.b.startsWith(iid + '.'));
      light(ws, []);
    }
    function selectWire(id) {
      const w = svg.querySelector(`.wire[data-id="${id}"]`);
      pinned = id;
      if (w) light([w], []);
    }

    // zoom & pan
    let drag = null, moved = false;
    svg.addEventListener('wheel', ev => {
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      const k = Math.exp(ev.deltaY * 0.0015);
      const s = Math.max(vb.w / r.width, vb.h / r.height);
      const px = vb.x + (ev.clientX - r.left - (r.width - vb.w / s) / 2) * s, py = vb.y + (ev.clientY - r.top - (r.height - vb.h / s) / 2) * s;
      const nw = Math.min(home.w * 3, Math.max(home.w / 8, vb.w * k)), f = nw / vb.w;
      vb = { x: px - (px - vb.x) * f, y: py - (py - vb.y) * f, w: nw, h: vb.h * f };
      setVB();
    }, { passive: false });
    svg.addEventListener('pointerdown', ev => { drag = { x: ev.clientX, y: ev.clientY, vb: { ...vb } }; moved = false; });
    window.addEventListener('pointermove', ev => {
      if (!drag) return;
      const r = svg.getBoundingClientRect(), s = Math.max(vb.w / r.width, vb.h / r.height);
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) { moved = true; svg.classList.add('panning'); }
      vb = { ...drag.vb, x: drag.vb.x - dx * s, y: drag.vb.y - dy * s };
      setVB();
    }, { signal: ac.signal });
    window.addEventListener('pointerup', () => { drag = null; svg.classList.remove('panning'); setTimeout(() => (moved = false), 0); }, { signal: ac.signal });

    function standalone() {
      // Copy computed styles inline so the file looks the same outside the page.
      const clone = svg.cloneNode(true);
      const src = svg.querySelectorAll('*'), dst = clone.querySelectorAll('*');
      const props = ['fill', 'stroke', 'stroke-width', 'opacity', 'font-family', 'font-size', 'font-weight', 'stroke-linecap', 'stroke-linejoin', 'display'];
      src.forEach((el, k) => {
        const cs = getComputedStyle(el);
        dst[k].setAttribute('style', props.map(p => `${p}:${cs.getPropertyValue(p)}`).join(';'));
      });
      clone.querySelectorAll('.hit').forEach(n => n.remove());
      clone.setAttribute('viewBox', `${home.x} ${home.y} ${home.w} ${home.h}`);
      clone.setAttribute('width', home.w); clone.setAttribute('height', home.h);
      const bg = getComputedStyle(host).backgroundColor;
      clone.insertAdjacentHTML('afterbegin', `<rect x="${home.x}" y="${home.y}" width="${home.w}" height="${home.h}" fill="${bg}"/>`);
      return new XMLSerializer().serializeToString(clone);
    }
    return {
      issues,
      fit() { vb = { ...home }; setVB(); },
      select, selectWire,
      svgText: standalone,
      png(scale = 2) {
        return new Promise((resolve, reject) => {
          const img = new Image();
          img.onload = () => {
            const c = document.createElement('canvas');
            c.width = home.w * scale; c.height = home.h * scale;
            c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
            c.toBlob(resolve, 'image/png');
          };
          img.onerror = reject;
          img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(standalone());
        });
      },
    };
  }

  // `window` in the page; globalThis lets tests/js/check_layout.js load the file in Node.
  (typeof window !== 'undefined' ? window : globalThis).WirewiseDiagram = { render, check, checkLayout, WIRE_HEX, SIGNAL_COLOR };
})();
