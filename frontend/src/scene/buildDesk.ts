import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { makeTextureFactory } from './textures';

/** Words drawn on the desk's screens (the laptop's code folder and the 3D printer), in the page language. */
export type DeskLabels = { codeTitle: string; codeFolder: string; codeSub: string; soon: string; printing: (percent: number) => string };

/** Geometry and coordinates ported directly from ui-prototype.html. */
export function buildDesk(labels: DeskLabels) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x120f0c);
  scene.fog = new THREE.Fog(0x120f0c, 2.4, 5);
  const canvasTex = makeTextureFactory();
  const M = (p: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial(Object.assign({ envMapIntensity: 0.45 }, p));
  function mesh(geo: THREE.BufferGeometry, mat: THREE.Material, x = 0, y = 0, z = 0, parent: THREE.Object3D = scene, shadow = true) {
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z);
    m.castShadow = shadow; m.receiveShadow = true; parent.add(m); return m;
  }
  function grp(x: number, y: number, z: number, ry = 0, parent: THREE.Object3D = scene) { const g = new THREE.Group(); g.position.set(x, y, z); g.rotation.y = ry; parent.add(g); return g; }
  const rand = (a: number, b: number) => a + Math.random() * (b - a);
  const RB = (w: number, h: number, d: number, r = 0.004, s = 3) => new RoundedBoxGeometry(w, h, d, s, r);
  const DESK = 0.75;

  /* ---------- Lights ---------- */
  scene.add(new THREE.HemisphereLight(0xc9d8ff, 0x2a1c10, 0.32));
  const fill = new THREE.DirectionalLight(0xffe6c8, 0.5); fill.position.set(1.4, 2.4, 1.8);
  fill.castShadow = true; fill.shadow.mapSize.set(2048, 2048); fill.shadow.radius = 8; fill.shadow.bias = -0.0004;
  Object.assign(fill.shadow.camera, { left: -1.3, right: 1.3, top: 1.3, bottom: -1.3, near: 0.5, far: 6 });
  scene.add(fill);

  /* ---------- Room ---------- */
  mesh(new THREE.PlaneGeometry(8, 8), M({ color: 0x1b1612, roughness: 0.95 })).rotation.x = -Math.PI / 2;
  const wood = canvasTex(2048, 1024, (g, w, h) => {
    g.fillStyle = '#7d5133'; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 560; i++) {
      const y = Math.random() * h;
      g.strokeStyle = `hsla(${rand(20, 30)},${rand(35, 50)}%,${rand(18, 40)}%,${rand(0.15, 0.4)})`;
      g.lineWidth = rand(1, 4); g.beginPath(); g.moveTo(0, y);
      for (let x = 0; x <= w; x += 128) g.lineTo(x, y + Math.sin(x * 0.004 + i) * rand(2, 9));
      g.stroke();
    }
  });
  mesh(RB(3.0, 0.05, 1.0, 0.012, 4), M({ map: wood.t, roughness: 0.55 }), 0, DESK - 0.025, -0.02);
  const peg = canvasTex(2048, 1366, (g, w, h) => {
    g.fillStyle = '#b9966c'; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 9000; i++) { g.fillStyle = `rgba(80,55,30,${rand(0.02, 0.07)})`; g.fillRect(Math.random() * w, Math.random() * h, 2, 2); }
    g.fillStyle = '#3a2b1e';
    for (let y = 34; y < h; y += 54) for (let x = 34; x < w; x += 54) { g.beginPath(); g.arc(x, y, 7, 0, Math.PI * 2); g.fill(); }
  });
  mesh(new THREE.PlaneGeometry(3.4, 1.9), M({ map: peg.t, roughness: 0.9 }), 0, 1.7, -0.5);

  /* ---------- Cutting mat ---------- */
  const matTex = canvasTex(2000, 1100, (g, w, h) => {
    g.fillStyle = '#2f6a4c'; g.fillRect(0, 0, w, h);
    g.strokeStyle = 'rgba(220,255,230,.22)'; g.lineWidth = 2;
    for (let x = 40; x < w; x += 40) { g.beginPath(); g.moveTo(x, 40); g.lineTo(x, h - 40); g.stroke(); }
    for (let y = 40; y < h; y += 40) { g.beginPath(); g.moveTo(40, y); g.lineTo(w - 40, y); g.stroke(); }
    g.strokeStyle = 'rgba(240,255,245,.5)'; g.lineWidth = 3;
    for (let x = 40; x < w; x += 200) { g.beginPath(); g.moveTo(x, 40); g.lineTo(x, h - 40); g.stroke(); }
    for (let y = 40; y < h; y += 200) { g.beginPath(); g.moveTo(40, y); g.lineTo(w - 40, y); g.stroke(); }
    g.strokeStyle = 'rgba(240,255,245,.35)'; g.lineWidth = 2;
    for (const a of [Math.PI / 4, -Math.PI / 4]) { g.beginPath(); g.moveTo(w / 2 - Math.cos(a) * 500, h / 2 - Math.sin(a) * 500); g.lineTo(w / 2 + Math.cos(a) * 500, h / 2 + Math.sin(a) * 500); g.stroke(); }
    g.fillStyle = 'rgba(240,255,245,.75)'; g.font = '500 22px "JetBrains Mono", monospace';
    for (let i = 1; i < 48; i++) { g.fillText(String(i), 40 + i * 40 - 8, 30); g.fillRect(40 + i * 40, h - 40, 2, i % 5 ? 10 : 22); }
    g.font = '700 30px Inter, sans-serif'; g.fillText('SELF HEALING CUTTING MAT · A2', 60, h - 60);
  });
  mesh(RB(1.08, 0.003, 0.6, 0.004, 2), M({ map: matTex.t, roughness: 0.85 }), -0.04, DESK + 0.0015, 0.04, scene, false);
  const MAT = DESK + 0.003;

  /* ---------- Wall: drawer cabinet, tools, spools ---------- */
  const cab = grp(-0.8, 1.12, -0.44);
  mesh(RB(0.46, 0.36, 0.1, 0.008), M({ color: 0x2a2f38, roughness: 0.5 }), 0, 0.18, 0, cab);
  const drawerCols = [0x9fc3e8, 0xe8d39f, 0xbfe8c3, 0xe8a9a9, 0xc8b8ea];
  // Glossy plastic, not `transmission`: a transmissive material makes three.js draw the whole scene a
  // second time on every frame, which halved the frame rate of the opening camera move.
  const drawerMats = drawerCols.map(color => M({ color, roughness: 0.2, envMapIntensity: 0.6 }));
  for (let r = 0; r < 4; r++) for (let c = 0; c < 5; c++) {
    const d = mesh(RB(0.078, 0.07, 0.02, 0.004, 2), drawerMats[(r + c) % 5], -0.17 + c * 0.085, 0.045 + r * 0.084, 0.052, cab);
    mesh(new THREE.BoxGeometry(0.026, 0.006, 0.008), M({ color: 0x222222 }), 0, -0.02, 0.012, d);
    mesh(new THREE.PlaneGeometry(0.04, 0.012), M({ color: 0xf4f1e8, roughness: 0.9 }), 0, 0.015, 0.0105, d, false);
  }
  function hangDriver(x: number, y: number, col: number) {
    mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.1, 12), M({ color: 0xb8bec6, metalness: 1, roughness: 0.25 }), x, y - 0.05, -0.485);
    mesh(new THREE.CylinderGeometry(0.012, 0.01, 0.09, 20), M({ color: col, roughness: 0.4 }), x, y + 0.04, -0.485);
  }
  mesh(new THREE.BoxGeometry(0.34, 0.012, 0.03), M({ color: 0x5a3c26 }), 0.62, 1.42, -0.48);
  [0xd8383d, 0x2f6fe0, 0xf2c230, 0x2a9d6a, 0x1c1c1f].forEach((c, i) => hangDriver(0.52 + i * 0.065, 1.36, c));
  function pliers(x: number, y: number, rot: number, col: number) {
    const p = grp(x, y, -0.485); p.rotation.z = rot;
    mesh(new THREE.BoxGeometry(0.012, 0.1, 0.006), M({ color: col, roughness: 0.5 }), -0.012, -0.06, 0, p).rotation.z = 0.12;
    mesh(new THREE.BoxGeometry(0.012, 0.1, 0.006), M({ color: col, roughness: 0.5 }), 0.012, -0.06, 0, p).rotation.z = -0.12;
    mesh(new THREE.BoxGeometry(0.016, 0.05, 0.007), M({ color: 0x9aa1a9, metalness: 1, roughness: 0.3 }), 0, 0.02, 0, p);
  }
  pliers(0.36, 1.38, 0.05, 0xd8383d); pliers(0.42, 1.37, -0.06, 0xf2c230);
  mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.42, 12), M({ color: 0x9aa0a6, metalness: 0.9, roughness: 0.3 }), 0.68, 1.5, -0.44).rotation.z = Math.PI / 2;
  [0xd8383d, 0x1c1c1f, 0x2f6fe0, 0xf2c230].forEach((c, i) => {
    const s = mesh(new THREE.CylinderGeometry(0.042, 0.042, 0.045, 32), M({ color: c, roughness: 0.45 }), 0.53 + i * 0.1, 1.5, -0.44);
    s.rotation.z = Math.PI / 2;
    for (const yy of [0.024, -0.024]) mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.006, 32), M({ color: 0x2a2a2a }), 0, yy, 0, s);
  });

  /* ---------- Monitor ---------- */
  const mon = grp(0, 1.14, -0.34);
  mesh(RB(0.64, 0.39, 0.03, 0.012, 4), M({ color: 0x121418, roughness: 0.35, metalness: 0.3 }), 0, 0, 0, mon);
  const screenMesh = mesh(new THREE.PlaneGeometry(0.6, 0.35), new THREE.MeshBasicMaterial({ color: 0x0b1a17, toneMapped: false }), 0, 0.004, 0.0158, mon, false);
  mesh(new THREE.BoxGeometry(0.05, 0.2, 0.03), M({ color: 0x8d939b, metalness: 0.85, roughness: 0.3 }), 0, 0.86, -0.365);
  mesh(RB(0.24, 0.012, 0.16, 0.005), M({ color: 0x8d939b, metalness: 0.85, roughness: 0.3 }), 0, DESK + 0.006, -0.35);
  const monGlow = new THREE.PointLight(0x5fe0d0, 0.45, 1.3, 2); monGlow.position.set(0, 1.12, -0.18); scene.add(monGlow);

  /* ---------- Keyboard, mouse, mug, bowl ---------- */
  const kb = mesh(RB(0.44, 0.02, 0.15, 0.007), M({ color: 0x2b2e33, roughness: 0.5 }), 0, MAT + 0.01, 0.17);
  const keys = new THREE.InstancedMesh(RB(0.024, 0.01, 0.024, 0.003, 2), M({ color: 0xd9dadc, roughness: 0.6 }), 75);
  const dm = new THREE.Object3D(); let ki = 0;
  for (let r = 0; r < 5; r++) for (let c = 0; c < 15; c++) { dm.position.set(-0.193 + c * 0.0275, 0.016, -0.055 + r * 0.0275); dm.updateMatrix(); keys.setMatrixAt(ki++, dm.matrix); }
  keys.castShadow = true; kb.add(keys);
  const ms = mesh(new THREE.SphereGeometry(1, 32, 16), M({ color: 0x2b2e33, roughness: 0.4 }), 0.33, MAT + 0.008, 0.19); ms.scale.set(0.034, 0.016, 0.055);
  const mug = mesh(new THREE.CylinderGeometry(0.04, 0.036, 0.1, 40), M({ color: 0xece6db, roughness: 0.3 }), -0.5, MAT + 0.05, 0.24);
  mesh(new THREE.CylinderGeometry(0.036, 0.036, 0.004, 40), M({ color: 0x2a160b, roughness: 0.15 }), 0, 0.044, 0, mug);
  mesh(new THREE.TorusGeometry(0.025, 0.007, 12, 28), M({ color: 0xece6db, roughness: 0.3 }), 0.043, 0, 0, mug);
  const bowl = mesh(new THREE.CylinderGeometry(0.05, 0.04, 0.018, 40), M({ color: 0x9aa1a9, metalness: 0.9, roughness: 0.3 }), 0.08, MAT + 0.009, -0.13);
  const ledCols = [0xe5484d, 0x46e3c8, 0xffb547, 0x3b82f6, 0xf4f4f4];
  const ledMats = ledCols.map(color => new THREE.MeshPhysicalMaterial({ color, roughness: 0.1, clearcoat: 1, clearcoatRoughness: 0.05 }));
  for (let i = 0; i < 12; i++) {
    const a = rand(0, Math.PI * 2), r = rand(0, 0.032);
    mesh(new THREE.SphereGeometry(0.0045, 12, 10), ledMats[i % 5], Math.cos(a) * r, 0.011, Math.sin(a) * r, bowl);
  }
  const sd = grp(-0.22, MAT + 0.008, 0.33, 0.35);
  mesh(new THREE.CylinderGeometry(0.009, 0.008, 0.08, 16), M({ color: 0xd8383d, roughness: 0.4 }), 0, 0, 0, sd).rotation.z = Math.PI / 2;
  mesh(new THREE.CylinderGeometry(0.0025, 0.0025, 0.07, 10), M({ color: 0xb8bec6, metalness: 1, roughness: 0.25 }), 0.075, 0, 0, sd).rotation.z = Math.PI / 2;

  /* ---------- Multimeter ---------- */
  const mm = grp(0.2, MAT, -0.06, -0.45);
  mesh(RB(0.085, 0.03, 0.15, 0.01), M({ color: 0xf2c230, roughness: 0.55 }), 0, 0.015, 0, mm);
  const mmScr = canvasTex(256, 128, (g) => { g.fillStyle = '#c9d6b8'; g.fillRect(0, 0, 256, 128); g.fillStyle = '#1d2418'; g.font = '700 72px "JetBrains Mono", monospace'; g.fillText('3.30', 30, 92); });
  mesh(new THREE.PlaneGeometry(0.06, 0.03), M({ map: mmScr.t, roughness: 0.3 }), 0, 0.0305, -0.035, mm, false).rotation.x = -Math.PI / 2;
  mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.01, 32), M({ color: 0x222222 }), 0, 0.032, 0.025, mm);
  for (const [x, c] of [[-0.02, 0xd8383d], [0.02, 0x1c1c1f]] as const) {
    const cv = new THREE.CatmullRomCurve3([new THREE.Vector3(x, 0.03, 0.07), new THREE.Vector3(x * 2, 0.02, 0.14), new THREE.Vector3(x * 4 + 0.03, 0.004, 0.2), new THREE.Vector3(x * 3 + 0.08, 0.004, 0.24)]);
    mesh(new THREE.TubeGeometry(cv, 40, 0.0022, 8), M({ color: c, roughness: 0.5 }), 0, 0, 0, mm);
  }

  /* ---------- Oscilloscope ---------- */
  const osc = grp(-0.75, DESK, -0.05, 0.45);
  mesh(RB(0.31, 0.16, 0.14, 0.012), M({ color: 0x3b4452, roughness: 0.45 }), 0, 0.08, 0, osc);
  mesh(RB(0.31, 0.005, 0.14, 0.002), M({ color: 0x1b1f25 }), 0, 0.003, 0, osc);
  const oscTex = canvasTex(640, 400, (g, w, h) => {
    g.fillStyle = '#071019'; g.fillRect(0, 0, w, h);
    g.strokeStyle = '#18324a'; g.lineWidth = 2;
    for (let x = 0; x <= w; x += 64) { g.beginPath(); g.moveTo(x, 40); g.lineTo(x, h); g.stroke(); }
    for (let y = 40; y <= h; y += 45) { g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke(); }
    g.lineWidth = 4; g.strokeStyle = '#ffd23f'; g.shadowColor = '#ffd23f'; g.shadowBlur = 12; g.beginPath();
    for (let x = 0; x <= w; x += 4) { const y = 150 + Math.sin(x / w * Math.PI * 6) * 60; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
    g.strokeStyle = '#4ee6ff'; g.shadowColor = '#4ee6ff'; g.beginPath();
    for (let x = 0; x <= w; x += 4) { const y = (Math.floor(x / (w / 8)) % 2) ? 280 : 340; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
    g.shadowBlur = 0; g.fillStyle = '#0d1b28'; g.fillRect(0, 0, w, 36);
    g.font = '600 22px "JetBrains Mono", monospace'; g.fillStyle = '#ffd23f'; g.fillText('CH1 2V', 14, 26); g.fillStyle = '#4ee6ff'; g.fillText('CH2 5V', 140, 26); g.fillStyle = '#c9d6e8'; g.fillText('1ms  RUN', 470, 26);
  });
  const scopeMesh = mesh(new THREE.PlaneGeometry(0.17, 0.106), new THREE.MeshBasicMaterial({ map: oscTex.t, toneMapped: false }), -0.055, 0.088, 0.0712, osc, false);
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) {
    const k = mesh(new THREE.CylinderGeometry(0.009, 0.01, 0.012, 20), M({ color: r === 0 && c === 0 ? 0xffd23f : 0x1d2229, roughness: 0.4 }), 0.075 + c * 0.03, 0.125 - r * 0.035, 0.074, osc);
    k.rotation.x = Math.PI / 2;
  }
  for (const [x, c] of [[0.08, 0xffd23f], [0.12, 0x4ee6ff]] as const) {
    const b = mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.012, 16), M({ color: 0xc8cdd3, metalness: 1, roughness: 0.3 }), x, 0.022, 0.074, osc); b.rotation.x = Math.PI / 2;
    mesh(new THREE.TorusGeometry(0.008, 0.002, 8, 20), M({ color: c }), x, 0.022, 0.072, osc);
  }
  { // probe cable from scope to breadboard
    const a = new THREE.Vector3(); osc.updateMatrixWorld(); osc.localToWorld(a.set(0.08, 0.022, 0.08));
    const cv = new THREE.CatmullRomCurve3([a.clone(), a.clone().add(new THREE.Vector3(0.04, -0.012, 0.06)), new THREE.Vector3(-0.45, MAT + 0.004, 0.06), new THREE.Vector3(-0.34, MAT + 0.02, -0.02)]);
    mesh(new THREE.TubeGeometry(cv, 60, 0.0025, 8), M({ color: 0x1d2229, roughness: 0.5 }));
  }

  /* ---------- Laptop on a stand (left of the monitor): the code folder, coming soon ---------- */
  const drawLaptop = (g: CanvasRenderingContext2D, w: number, h: number) => {
    const bg = g.createLinearGradient(0, 0, w, h); bg.addColorStop(0, '#171a2b'); bg.addColorStop(1, '#0c0d14');
    g.fillStyle = bg; g.fillRect(0, 0, w, h);
    const cx = w * 0.6, cy = h * 0.47;
    const glow = g.createRadialGradient(cx, cy - 120, 10, cx, cy - 120, 420);
    glow.addColorStop(0, 'rgba(255,138,61,.38)'); glow.addColorStop(1, 'rgba(255,138,61,0)');
    g.fillStyle = glow; g.fillRect(0, 0, w, h);
    // window chrome
    g.fillStyle = 'rgba(255,255,255,.05)'; g.fillRect(0, 0, w, 56);
    ([['#ff5f57', 30], ['#febc2e', 62], ['#28c840', 94]] as const).forEach(([c, x]) => { g.fillStyle = c; g.beginPath(); g.arc(x, 28, 10, 0, Math.PI * 2); g.fill(); });
    g.fillStyle = 'rgba(255,255,255,.55)'; g.font = '600 26px Inter, sans-serif'; g.textAlign = 'center'; g.fillText(labels.codeTitle, w / 2, 37);
    // faint sidebar
    g.fillStyle = 'rgba(255,255,255,.035)'; g.fillRect(0, 56, 230, h - 56);
    g.fillStyle = 'rgba(255,255,255,.12)';
    [96, 146, 196, 246].forEach((y, i) => { g.beginPath(); g.roundRect(30, y, i ? 150 : 120, 18, 9); g.fill(); });
    // folder icon
    const fw = 260, fh = 190, fx = cx - fw / 2, fy = cy - 250;
    const fg = g.createLinearGradient(0, fy, 0, fy + fh); fg.addColorStop(0, '#ffb066'); fg.addColorStop(1, '#ff7a2f');
    g.fillStyle = '#e0651f'; g.beginPath(); g.roundRect(fx, fy, fw * 0.42, 50, 16); g.fill();
    g.shadowColor = 'rgba(255,122,47,.55)'; g.shadowBlur = 50;
    g.fillStyle = fg; g.beginPath(); g.roundRect(fx, fy + 28, fw, fh - 28, 22); g.fill(); g.shadowBlur = 0;
    g.fillStyle = '#2a1405'; g.font = '800 84px "JetBrains Mono", monospace'; g.fillText('</>', cx, fy + 140);
    // text
    g.fillStyle = '#ffffff'; g.font = '800 96px Inter, sans-serif'; g.fillText(labels.codeFolder, cx, cy + 70);
    g.fillStyle = '#b9bfcc'; g.font = '500 42px Inter, sans-serif'; g.fillText(labels.codeSub, cx, cy + 135);
    // pill, as wide as its word
    g.font = '800 40px Inter, sans-serif';
    const pw = Math.max(300, g.measureText(labels.soon).width + 90), ph = 78, px = cx - pw / 2, py = cy + 180;
    const pg = g.createLinearGradient(px, 0, px + pw, 0); pg.addColorStop(0, '#ff9a52'); pg.addColorStop(1, '#ff6a2a');
    g.shadowColor = 'rgba(255,122,47,.6)'; g.shadowBlur = 30;
    g.fillStyle = pg; g.beginPath(); g.roundRect(px, py, pw, ph, ph / 2); g.fill(); g.shadowBlur = 0;
    g.fillStyle = '#1c0d03'; g.fillText(labels.soon, cx, py + 53);
    g.textAlign = 'left';
  };
  const lapTex = canvasTex(1280, 800, drawLaptop);
  const lap = grp(-0.45, MAT, -0.24, 0.4);
  const alu = M({ color: 0xc3c8cf, metalness: 0.85, roughness: 0.28 });
  function beam(a: THREE.Vector3, b: THREE.Vector3, w = 0.012, d = 0.006, parent: THREE.Object3D = lap) {
    const dir = new THREE.Vector3().subVectors(b, a); const len = dir.length();
    const m = mesh(new THREE.BoxGeometry(w, len, d), alu, 0, 0, 0, parent);
    m.position.copy(a).addScaledVector(dir, 0.5); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize()); return m;
  }
  const TILT = 0.4, TY = 0.085;
  const trayPt = (z: number) => new THREE.Vector3(0, TY - Math.sin(TILT) * z, Math.cos(TILT) * z);
  for (const x of [-0.115, 0.115]) {
    const v = (p: THREE.Vector3) => p.clone().setX(x);
    mesh(RB(0.016, 0.006, 0.22, 0.002, 2), alu, x, 0.003, -0.005, lap);
    beam(v(new THREE.Vector3(0, 0.006, 0.1)), v(trayPt(-0.07)));
    beam(v(new THREE.Vector3(0, 0.006, -0.11)), v(trayPt(0.06)));
    mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.01, 16), alu, x + Math.sign(x) * 0.006, TY - 0.03, -0.01, lap).rotation.z = Math.PI / 2;
    beam(v(trayPt(-0.1)), v(trayPt(0.1)), 0.02, 0.006);
  }
  const lt = grp(0, TY + 0.006, 0, 0, lap); lt.rotation.x = TILT;
  for (const x of [-0.115, 0.115]) mesh(RB(0.024, 0.012, 0.014, 0.003, 2), M({ color: 0x55595f, roughness: 0.6 }), x, 0.004, 0.103, lt);
  const shell = M({ color: 0x9a9fa7, metalness: 0.8, roughness: 0.33 });
  mesh(RB(0.34, 0.014, 0.23, 0.007, 3), shell, 0, 0.007, -0.01, lt);
  mesh(RB(0.3, 0.002, 0.115, 0.002, 2), M({ color: 0x141518, roughness: 0.7 }), 0, 0.0145, -0.045, lt, false);
  {
    const lk = new THREE.InstancedMesh(RB(0.0165, 0.003, 0.0165, 0.002, 2), M({ color: 0x232428, roughness: 0.55 }), 70);
    const o = new THREE.Object3D(); let n = 0;
    for (let r = 0; r < 5; r++) for (let c = 0; c < 14; c++) { o.position.set(-0.1365 + c * 0.021, 0.0165, -0.09 + r * 0.021); o.updateMatrix(); lk.setMatrixAt(n++, o.matrix); }
    lk.castShadow = true; lt.add(lk);
  }
  mesh(RB(0.12, 0.001, 0.07, 0.004, 2), M({ color: 0x8a8f97, roughness: 0.25, metalness: 0.6 }), 0, 0.0145, 0.058, lt, false);
  const hinge = grp(0, 0.014, -0.123, 0, lt); hinge.rotation.x = -0.6;
  mesh(RB(0.34, 0.225, 0.008, 0.007, 3), shell, 0, 0.1125, -0.004, hinge);
  mesh(new THREE.PlaneGeometry(0.332, 0.217), M({ color: 0x0b0b0d, roughness: 0.2 }), 0, 0.1125, 0.0003, hinge, false);
  mesh(new THREE.PlaneGeometry(0.316, 0.1975), new THREE.MeshBasicMaterial({ map: lapTex.t, toneMapped: false }), 0, 0.115, 0.0006, hinge, false);
  const lapGlow = new THREE.PointLight(0x8fb4ff, 0.2, 0.7, 2); lapGlow.position.set(-0.4, 1.02, -0.1); scene.add(lapGlow);

  /* ---------- Soldering station ---------- */
  const ss = grp(0.54, MAT, 0.14, -0.5);
  mesh(RB(0.12, 0.07, 0.13, 0.01), M({ color: 0x23272e, roughness: 0.5 }), 0, 0.035, 0, ss);
  const ssTex = canvasTex(256, 128, (g) => { g.fillStyle = '#100604'; g.fillRect(0, 0, 256, 128); g.fillStyle = '#ff5a2a'; g.font = '700 74px "JetBrains Mono", monospace'; g.fillText('350°', 22, 92); });
  mesh(new THREE.PlaneGeometry(0.07, 0.035), new THREE.MeshBasicMaterial({ map: ssTex.t, toneMapped: false }), 0, 0.045, 0.0655, ss, false);
  const holder = grp(-0.12, 0, 0.02, 0, ss);
  mesh(new THREE.CylinderGeometry(0.035, 0.04, 0.012, 32), M({ color: 0x2a2e35, roughness: 0.4 }), 0, 0.006, 0, holder);
  mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.006, 32), M({ color: 0xd9c37a, roughness: 0.9 }), 0.03, 0.015, 0.02, holder);
  const coil = new THREE.Mesh(new THREE.TorusKnotGeometry(0.014, 0.0016, 120, 8, 1, 8), M({ color: 0xc8cdd3, metalness: 1, roughness: 0.25 }));
  coil.position.set(0, 0.06, 0); coil.rotation.x = 0.9; coil.scale.set(1, 1, 3); coil.castShadow = true; holder.add(coil);
  const iron = grp(0, 0.06, 0, 0, holder); iron.rotation.x = 0.9;
  mesh(new THREE.CylinderGeometry(0.009, 0.011, 0.1, 20), M({ color: 0x1d2229, roughness: 0.5 }), 0, 0.03, 0, iron);
  mesh(new THREE.CylinderGeometry(0.0025, 0.0015, 0.06, 12), M({ color: 0xc8cdd3, metalness: 1, roughness: 0.25 }), 0, -0.05, 0, iron);
  mesh(new THREE.TorusGeometry(0.018, 0.008, 16, 32), M({ color: 0xcfd4da, metalness: 1, roughness: 0.3 }), 0.07, 0.008, 0.07, ss).rotation.x = Math.PI / 2;

  /* ---------- Lamp ---------- */
  const metal = M({ color: 0x2c2f35, metalness: 0.7, roughness: 0.35 });
  function rod(a: THREE.Vector3, b: THREE.Vector3, r = 0.008) {
    const d = new THREE.Vector3().subVectors(b, a); const len = d.length();
    const m = mesh(new THREE.CylinderGeometry(r, r, len, 16), metal);
    m.position.copy(a).addScaledVector(d, 0.5); m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize()); return m;
  }
  const lb = new THREE.Vector3(-0.7, DESK + 0.02, -0.4), le = new THREE.Vector3(-0.64, 1.3, -0.42), lh = new THREE.Vector3(-0.36, 1.42, -0.12);
  mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.022, 40), metal, lb.x, DESK + 0.011, lb.z);
  rod(lb, le); rod(le, lh);
  mesh(new THREE.SphereGeometry(0.014, 16, 16), metal, le.x, le.y, le.z);
  const lampTarget = new THREE.Vector3(-0.15, DESK, 0.0);
  const head = new THREE.Mesh(new THREE.ConeGeometry(0.075, 0.11, 40, 1, true), M({ color: 0x2c2f35, metalness: 0.6, roughness: 0.4, side: THREE.DoubleSide }));
  head.position.copy(lh); head.lookAt(lampTarget); head.rotateX(-Math.PI / 2); scene.add(head);
  const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.026, 24, 16), new THREE.MeshBasicMaterial({ color: 0xffe2b0, toneMapped: false }));
  bulb.position.copy(lh).lerp(lampTarget, 0.04); scene.add(bulb);
  const spot = new THREE.SpotLight(0xffc98a, 13, 4, 0.85, 0.7, 2);
  spot.position.copy(lh).lerp(lampTarget, 0.06); spot.target.position.copy(lampTarget);
  spot.castShadow = true; spot.shadow.mapSize.set(4096, 4096); spot.shadow.bias = -0.0003; spot.shadow.radius = 6;
  scene.add(spot, spot.target);

  /* ---------- Project model ---------- */
  function holesTex() {
    return canvasTex(660, 220, (g, w, h) => {
      g.fillStyle = '#f2efe6'; g.fillRect(0, 0, w, h);
      g.fillStyle = '#d33'; g.fillRect(0, 8, w, 3); g.fillStyle = '#35c'; g.fillRect(0, h - 11, w, 3);
      g.fillStyle = '#c9c3b5'; g.fillRect(0, h / 2 - 6, w, 12); g.fillStyle = '#5c584f';
      for (let x = 12; x < w; x += 16) {
        for (const y of [24, 38, h - 42, h - 28]) g.fillRect(x, y, 5, 5);
        for (let y = 58; y < h / 2 - 10; y += 15) g.fillRect(x, y, 5, 5);
        for (let y = h / 2 + 14; y < h - 50; y += 15) g.fillRect(x, y, 5, 5);
      }
    }).t;
  }
  function buildProject() {
    const g = new THREE.Group();
    mesh(RB(0.165, 0.009, 0.055, 0.002, 2), M({ map: holesTex(), roughness: 0.7 }), 0, 0.0045, 0, g);
    const parts = [];
    const esp = grp(-0.038, 0.009, 0, 0, g);
    mesh(new THREE.BoxGeometry(0.052, 0.0016, 0.028), M({ color: 0x1b1f26, roughness: 0.5 }), 0, 0.006, 0, esp);
    mesh(new THREE.BoxGeometry(0.019, 0.003, 0.017), M({ color: 0xc8cdd3, metalness: 1, roughness: 0.25 }), -0.006, 0.0085, 0, esp);
    mesh(new THREE.BoxGeometry(0.007, 0.002, 0.012), M({ color: 0x2c2c2c }), 0.02, 0.0078, 0, esp);
    for (const z of [-0.0115, 0.0115]) mesh(new THREE.BoxGeometry(0.048, 0.005, 0.0025), M({ color: 0x111111 }), 0, 0.0028, z, esp);
    parts.push(esp);
    const sen = grp(0.028, 0.009, -0.006, 0, g);
    mesh(new THREE.BoxGeometry(0.02, 0.0016, 0.05), M({ color: 0x15171b, roughness: 0.5 }), 0, 0.004, 0.004, sen);
    mesh(new THREE.BoxGeometry(0.008, 0.0025, 0.008), M({ color: 0x333333 }), 0, 0.0055, -0.014, sen);
    mesh(new THREE.BoxGeometry(0.012, 0.004, 0.004), M({ color: 0xffffff, roughness: 0.4 }), 0, 0.0035, -0.022, sen);
    parts.push(sen);
    const rel = grp(0.064, 0.009, 0.004, 0, g);
    mesh(new THREE.BoxGeometry(0.026, 0.0016, 0.034), M({ color: 0x1f4f9e, roughness: 0.5 }), 0, 0.003, 0, rel);
    mesh(RB(0.015, 0.016, 0.019, 0.0015, 2), M({ color: 0x2b63c6, roughness: 0.35 }), 0, 0.0115, -0.004, rel);
    mesh(new THREE.BoxGeometry(0.014, 0.008, 0.007), M({ color: 0x2a9d6a }), 0, 0.0075, 0.012, rel);
    parts.push(rel);
    const defs: [number, [number, number, number][]][] = [
      [0xe5484d, [[-0.05, 0.013, 0.012], [-0.03, 0.03, 0.02], [0.02, 0.028, 0.016], [0.028, 0.012, 0.012]]],
      [0x2b2f36, [[-0.054, 0.013, 0.012], [-0.03, 0.026, 0.026], [0.05, 0.026, 0.024], [0.064, 0.013, 0.018]]],
      [0xa78bfa, [[-0.025, 0.013, -0.012], [-0.005, 0.03, -0.022], [0.02, 0.026, -0.02], [0.028, 0.012, -0.014]]],
      [0x46e3c8, [[-0.015, 0.013, 0.012], [0.01, 0.035, 0.03], [0.05, 0.03, 0.03], [0.06, 0.013, 0.017]]],
    ];
    const wires = defs.map(([c, pts]) => {
      const geo = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map((p) => new THREE.Vector3(...p))), 48, 0.0011, 8, false);
      const m = mesh(geo, M({ color: c, roughness: 0.4 }), 0, 0, 0, g); m.userData.full = geo.index!.count; return m;
    });
    return { g, parts, wires };
  }
  const deskProj = buildProject();
  deskProj.g.position.set(-0.28, MAT, -0.04); deskProj.g.rotation.y = 0.25; deskProj.g.scale.setScalar(1.6); scene.add(deskProj.g);

  /* ---------- 3D printer (bed-slinger, mid-print) ---------- */
  const p3 = grp(0.86, DESK, -0.27, -0.6);
  const p3dark = M({ color: 0x3b3f47, roughness: 0.42 });
  const steel = M({ color: 0xc8cdd3, metalness: 1, roughness: 0.25 });
  mesh(RB(0.3, 0.05, 0.2, 0.01), p3dark, 0, 0.025, 0, p3);
  const drawP3Screen = (g: CanvasRenderingContext2D) => {
    g.fillStyle = '#0b0f14'; g.fillRect(0, 0, 256, 128);
    g.fillStyle = '#46e3c8'; g.font = '700 30px "JetBrains Mono", monospace'; g.fillText(labels.printing(62), 18, 50, 220);
    g.fillStyle = '#1d2a33'; g.fillRect(18, 74, 220, 16); g.fillStyle = '#ff8a3d'; g.fillRect(18, 74, 136, 16);
  };
  const p3Scr = canvasTex(256, 128, drawP3Screen);
  mesh(new THREE.PlaneGeometry(0.064, 0.032), new THREE.MeshBasicMaterial({ map: p3Scr.t, toneMapped: false }), 0.085, 0.026, 0.1005, p3, false);
  mesh(new THREE.BoxGeometry(0.03, 0.01, 0.2), M({ color: 0x9aa1a9, metalness: 0.9, roughness: 0.3 }), 0.02, 0.055, 0, p3);
  const bedTex = canvasTex(256, 256, (g, w, h) => {
    g.fillStyle = '#2c2b2e'; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 3000; i++) { g.fillStyle = `rgba(255,240,220,${rand(0.02, 0.08)})`; g.fillRect(Math.random() * w, Math.random() * h, 2, 2); }
    g.strokeStyle = 'rgba(255,255,255,.22)'; g.lineWidth = 2; g.strokeRect(12, 12, w - 24, h - 24);
  });
  mesh(RB(0.18, 0.008, 0.18, 0.003, 2), M({ map: bedTex.t, roughness: 0.6 }), 0.02, 0.064, 0, p3);
  const layerTex = canvasTex(128, 128, (g, w, h) => { g.fillStyle = '#ff7a2f'; g.fillRect(0, 0, w, h); for (let y = 0; y < h; y += 5) { g.fillStyle = 'rgba(110,35,0,.28)'; g.fillRect(0, y, w, 2); } });
  const pm = M({ map: layerTex.t, roughness: 0.5 });
  const part = grp(0.03, 0.068, 0.0, 0.15, p3);
  mesh(new THREE.BoxGeometry(0.075, 0.003, 0.055), pm, 0, 0.0015, 0, part);
  for (const [x, z, sx, sz] of [[0, -0.0255, 0.075, 0.004], [0, 0.0255, 0.075, 0.004], [-0.0355, 0, 0.004, 0.055], [0.0355, 0, 0.004, 0.055]]) mesh(new THREE.BoxGeometry(sx, 0.03, sz), pm, x, 0.015, z, part);
  mesh(RB(0.04, 0.28, 0.05, 0.006), p3dark, -0.13, 0.19, -0.06, p3);
  mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.26, 10), steel, -0.104, 0.19, -0.06, p3);
  mesh(RB(0.25, 0.026, 0.04, 0.006), p3dark, 0.0, 0.2, -0.06, p3);
  mesh(new THREE.CylinderGeometry(0.003, 0.003, 0.22, 10), steel, 0.01, 0.2, -0.037, p3).rotation.z = Math.PI / 2;
  const th = grp(0.03, 0.15, 0.0, 0, p3);
  mesh(RB(0.05, 0.06, 0.05, 0.008), M({ color: 0xdfe3e8, roughness: 0.4 }), 0, 0.005, 0, th);
  mesh(RB(0.03, 0.025, 0.006, 0.004), M({ color: 0xff7a2f, roughness: 0.45 }), 0, 0.0, 0.026, th);
  mesh(new THREE.ConeGeometry(0.006, 0.014, 16), M({ color: 0xd4a64a, metalness: 1, roughness: 0.3 }), 0, -0.032, 0, th).rotation.x = Math.PI;
  mesh(new THREE.SphereGeometry(0.003, 10, 10), new THREE.MeshBasicMaterial({ color: 0x46e3c8, toneMapped: false }), 0.018, 0.02, 0.026, th, false);
  const spool = grp(-0.13, 0.395, -0.06, 0, p3); spool.rotation.z = Math.PI / 2;
  mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.042, 40), M({ color: 0xff7a2f, roughness: 0.55 }), 0, 0, 0, spool);
  for (const yy of [0.023, -0.023]) mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.004, 40), M({ color: 0x1c1d21, roughness: 0.4 }), 0, yy, 0, spool);
  mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.06, 16), steel, 0, 0, 0, spool);
  {
    const cv = new THREE.CatmullRomCurve3([new THREE.Vector3(-0.13, 0.35, -0.02), new THREE.Vector3(-0.07, 0.33, 0.04), new THREE.Vector3(0.02, 0.27, 0.03), new THREE.Vector3(0.03, 0.185, 0.0)]);
    mesh(new THREE.TubeGeometry(cv, 40, 0.0028, 8), M({ color: 0xeef0f2, roughness: 0.35, transparent: true, opacity: 0.85 }), 0, 0, 0, p3);
  }

  /* ---------- Printer (paper is drawn as an overlay) ---------- */
  const printer = grp(0.41, DESK, -0.19, -0.22); printer.scale.setScalar(0.88);
  mesh(RB(0.34, 0.13, 0.27, 0.02, 4), M({ color: 0xdfe2e6, roughness: 0.45 }), 0, 0.065, 0, printer);
  mesh(new THREE.BoxGeometry(0.25, 0.004, 0.022), M({ color: 0x1b1d21 }), 0, 0.1305, -0.075, printer, false);
  mesh(RB(0.2, 0.012, 0.1, 0.004, 2), M({ color: 0xc9cdd3, roughness: 0.5 }), 0, 0.03, 0.17, printer);
  mesh(new THREE.SphereGeometry(0.005, 12, 12), new THREE.MeshBasicMaterial({ color: 0x46e3c8, toneMapped: false }), 0.14, 0.1, 0.136, printer, false);
  const paperPivot = new THREE.Object3D(); paperPivot.position.set(0, 0.13, -0.075); paperPivot.rotation.x = -0.32; printer.add(paperPivot);
  const PW = 0.2, PH = 0.26;


  /** Redraw the screens' words, e.g. when the page language changes. */
  const setLabels = (next: DeskLabels) => {
    labels = next;
    drawLaptop(lapTex.g, lapTex.c.width, lapTex.c.height); lapTex.t.needsUpdate = true;
    drawP3Screen(p3Scr.g); p3Scr.t.needsUpdate = true;
  };

  return { scene, screenMesh, scopeMesh, paperPivot, setLabels };
}
