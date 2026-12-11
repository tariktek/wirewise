// Runs the diagram's layout checks (static/diagram.js) in Node for tests/test_layout.py.
// stdin: a JSON list of jobs, each {resp, pinout, catalog} (full layout and drawing) or {model, layout} (checks only).
// stdout: a JSON list with the issues of each job. Full jobs are also drawn into a stub host (no DOM in Node), so a
// drawing error fails the test; the SVG text must contain one <g class="wire"> per drawn wire.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ctx = { window: { addEventListener() {} }, AbortController };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', '..', 'static', 'diagram.js'), 'utf8'), ctx);
const D = ctx.window.WirewiseDiagram;

function stubHost() {
  const el = () => ({ addEventListener() {}, setAttribute() {}, classList: { add() {}, remove() {} }, querySelectorAll: () => [] });
  return { innerHTML: '', querySelector: () => el() };
}

function draw(j) {
  const host = stubHost();
  const view = D.render(host, { resp: j.resp, pinout: j.pinout, catalog: j.catalog, t: k => k, describeWire: () => '',
    style: j.style || 'schematic', title: 'Test plan', date: '2026-12-08', boards: j.boards || {} });
  const wires = (host.innerHTML.match(/<g class="wire[ "]/g) || []).length;
  if (!host.innerHTML.startsWith('<svg') || host.innerHTML.includes('undefined')) throw new Error('bad SVG');
  return { issues: view.issues, wires };
}

const jobs = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = jobs.map(j => (j.model ? D.checkLayout(j.model, j.layout) : draw(j)));
process.stdout.write(JSON.stringify(out));
