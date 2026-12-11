import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import type { Bom, Wiring, Part, Connection, CatalogPart } from '../api/types';
import { connections } from '../api/types';
import { makeTextureFactory } from './textures';

export const wireColors: Record<string, string> = { red: '#e5484d', black: '#2b2f36', purple: '#a78bfa', green: '#46e3c8', teal: '#46e3c8', blue: '#3b82f6', yellow: '#ffcf55', orange: '#f79446', white: '#f4f4f4', brown: '#a17750', gray: '#94a3b8' };
export function wireColor(wire: Connection) {
  if (wire.wire_color && wireColors[wire.wire_color.toLowerCase()]) return wireColors[wire.wire_color.toLowerCase()];
  const signal = wire.signal ?? '';
  if (/ground|gnd/i.test(signal)) return wireColors.black;
  if (/power|vcc|3v3|5v/i.test(signal)) return wireColors.red;
  if (/analog/i.test(signal)) return wireColors.purple;
  if (/scl|sck|clock/i.test(signal)) return wireColors.yellow;
  if (/i2c|spi/i.test(signal)) return wireColors.blue;
  return wireColors.teal;
}
const material = (color: number) => new THREE.MeshStandardMaterial({ color, roughness: 0.5, metalness: 0.2 });
function box(group: THREE.Group, w: number, h: number, d: number, color: number, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 2, 0.001), material(color));
  mesh.position.set(x, y, z); group.add(mesh); return mesh;
}
type Builder = (g: THREE.Group) => void;
const board: Builder = g => {
  box(g, 0.052, 0.002, 0.028, 0x1b1f26, 0, 0.006);
  box(g, 0.019, 0.004, 0.017, 0xc8cdd3, -0.006, 0.009);
  box(g, 0.007, 0.004, 0.012, 0x555555, 0.024, 0.007);
  for (const z of [-0.012, 0.012]) box(g, 0.048, 0.005, 0.0025, 0x111111, 0, 0.003, z);
};
const sensor: Builder = g => {
  box(g, 0.02, 0.002, 0.05, 0x15171b, 0, 0.004);
  box(g, 0.008, 0.003, 0.008, 0x333333, 0, 0.007, -0.014);
  box(g, 0.012, 0.004, 0.004, 0xffffff, 0, 0.006, -0.022);
};
const relay: Builder = g => {
  box(g, 0.026, 0.002, 0.034, 0x1f4f9e, 0, 0.003);
  box(g, 0.015, 0.016, 0.019, 0x2b63c6, 0, 0.012, -0.004);
  box(g, 0.014, 0.008, 0.007, 0x2a9d6a, 0, 0.007, 0.012);
};
export const partRegistry: Record<string, Builder> = { esp32_devkitc: board, esp32_s3_devkitc: board, soil_moisture_cap: sensor, relay_1ch: relay };
function label(text: string) {
  const { t } = makeTextureFactory()(512, 80, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h); ctx.fillStyle = '#f4f5f8'; ctx.font = '500 24px Inter, sans-serif';
    ctx.textAlign = 'center'; ctx.fillText(text.slice(0, 32), w / 2, 45);
  });
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false, transparent: true }));
  sprite.scale.set(0.075, 0.012, 1); sprite.position.y = 0.037; return sprite;
}

export function buildProjectModel(bom: Bom, wiring?: Wiring | null, catalog: CatalogPart[] = []) {
  const group = new THREE.Group();
  const wires = connections(wiring);
  const degree = (part: Part) => wires.filter(w => w.from.instance_id === part.instance_id || w.to.instance_id === part.instance_id).length;
  const first = (part: Part) => part.instance_id === 'board' || part.category === 'board';
  const parts = [...bom.components].sort((a, b) => (first(a) ? -1 : first(b) ? 1 : degree(b) - degree(a)));
  const columns = Math.max(3, Math.ceil(Math.sqrt(parts.length * 1.6))), rows = Math.ceil(parts.length / columns);
  const width = columns * 0.09, depth = Math.max(0.09, rows * 0.085);
  const tex = makeTextureFactory()(1000, 500, (ctx, w, h) => {
    ctx.fillStyle = '#f2efe6'; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#d33'; ctx.fillRect(0, 12, w, 3); ctx.fillStyle = '#35c'; ctx.fillRect(0, h - 15, w, 3);
    ctx.fillStyle = '#8a8173'; for (let x = 12; x < w; x += 16) for (let y = 36; y < h - 36; y += 16) ctx.fillRect(x, y, 4, 4);
  }).t;
  const breadboard = box(group, width, 0.009, depth, 0xf2efe6, 0, 0.0045);
  breadboard.material.map = tex;
  const positions = new Map<string, THREE.Vector3>(), pinPositions = new Map<string, THREE.Vector3>();
  const models: THREE.Group[] = [];
  parts.forEach((part, i) => {
    const g = new THREE.Group(); g.position.set((i % columns - (columns - 1) / 2) * 0.09, 0.009, (Math.floor(i / columns) - (rows - 1) / 2) * 0.085);
    const builder = partRegistry[part.id] ?? (part.category === 'board' ? board : (module => { box(module, 0.042, 0.003, 0.032, 0x267457, 0, 0.005); box(module, 0.018, 0.01, 0.018, 0x303641, 0, 0.011); }));
    builder(g); g.add(label(`${part.name ?? part.id}${part.quantity > 1 ? ` ×${part.quantity}` : ''}`));
    group.add(g); models.push(g); positions.set(part.instance_id, g.position.clone().add(new THREE.Vector3(0, 0.014, 0)));
    const used = [...new Set(wires.flatMap(w => [w.from, w.to]).filter(p => p.instance_id === part.instance_id).map(p => p.pin))];
    const known = catalog.find(c => c.id === part.id)?.pins.map(pin => pin.name) ?? [];
    const pins = [...new Set([...known, ...used])];
    pins.forEach((pin, j) => {
      const side = j % 2 ? 1 : -1;
      const offset = new THREE.Vector3((Math.floor(j / 2) / Math.max(1, Math.ceil(pins.length / 2) - 1) - 0.5) * 0.04, 0.014, side * 0.015);
      const pinMesh = box(g, 0.0016, 0.004, 0.0016, 0xd4b56a, offset.x, offset.y, offset.z);
      pinMesh.name = pin;
      pinPositions.set(`${part.instance_id}.${pin}`, g.position.clone().add(offset));
    });
  });
  const wireModels: THREE.Mesh<THREE.TubeGeometry, THREE.MeshStandardMaterial>[] = [];
  wires.forEach((wire, i) => {
    const from = pinPositions.get(`${wire.from.instance_id}.${wire.from.pin}`), to = pinPositions.get(`${wire.to.instance_id}.${wire.to.pin}`);
    if (!from || !to) return;
    const via = (wire.via ?? []).map(v => positions.get(v.instance_id)).filter((p): p is THREE.Vector3 => !!p);
    const points = [from.clone(), from.clone().add(new THREE.Vector3(0, 0.02 + i % 5 * 0.003, 0)), ...via.map(v => v.clone().add(new THREE.Vector3(0, 0.01, 0))), to.clone().add(new THREE.Vector3(0, 0.02 + i % 5 * 0.003, 0)), to.clone()];
    const geometry = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), 48, 0.0011, 8);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: wireColor(wire), roughness: 0.4 }));
    mesh.userData.full = geometry.index!.count; mesh.name = `${wire.from.instance_id}.${wire.from.pin} → ${wire.to.instance_id}.${wire.to.pin}`;
    group.add(mesh); wireModels.push(mesh);
  });
  return { group, parts: models, wires: wireModels, size: Math.max(width, depth) };
}
