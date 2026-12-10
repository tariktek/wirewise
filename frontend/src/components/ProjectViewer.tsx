import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Bom, Wiring, CatalogPart } from '../api/types';
import { buildProjectModel } from '../scene/projectModel';
import { animate, ease } from '../scene/tween';
import { disposeObject } from '../scene/textures';
import { useI18n } from '../i18n';

export function ProjectViewer({ bom, wiring, catalog, onUnavailable }: { bom: Bom | null; wiring: Wiring | null; catalog: CatalogPart[]; onUnavailable: (value: boolean) => void }) {
  const { L } = useI18n();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const previousBom = useRef('');
  const bomKey = JSON.stringify(bom), wiringKey = JSON.stringify(wiring);
  useEffect(() => {
    if (!canvas.current) return;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ canvas: canvas.current, antialias: true, alpha: true }); }
    catch { setFailed(true); onUnavailable(true); return; }
    setFailed(false); onUnavailable(false);
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.toneMapping = THREE.ACESFilmicToneMapping;
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(35, 1, 0.001, 20);
    const light = new THREE.DirectionalLight(0xffffff, 1.6); light.position.set(0.3, 0.5, 0.3);
    scene.add(light, new THREE.HemisphereLight(0xffffff, 0x333333, 1.6));
    const model = bom ? buildProjectModel(bom, wiring, catalog) : null;
    canvas.current.dataset.parts = String(model?.parts.length ?? 0);
    canvas.current.dataset.wires = String(model?.wires.length ?? 0);
    if (model) scene.add(model.group);
    const size = model?.size ?? 0.2;
    camera.position.set(size * 0.8, size * 0.85, size * 1.4);
    const controls = new OrbitControls(camera, canvas.current);
    controls.target.set(0, 0.01, 0); controls.enablePan = false; controls.minDistance = size * 0.7; controls.maxDistance = size * 4;
    controls.update();
    const render = () => { renderer.render(scene, camera); };
    controls.addEventListener('change', render);
    const resize = () => { const rect = canvas.current!.parentElement!.getBoundingClientRect(); if (!rect.width || !rect.height) return; renderer.setSize(rect.width, rect.height, false); camera.aspect = rect.width / rect.height; camera.updateProjectionMatrix(); render(); };
    const observer = new ResizeObserver(resize); observer.observe(canvas.current.parentElement!); resize();
    let cancel = () => {};
    if (model) {
      const dropParts = previousBom.current !== bomKey;
      previousBom.current = bomKey;
      const total = Math.max(450, (dropParts ? model.parts.length * 450 : 0) + model.wires.length * 220 + 700);
      cancel = animate(total, progress => {
        const time = progress * total;
        model.parts.forEach((part, i) => {
          const k = dropParts ? Math.min(1, Math.max(0, (time - i * 450) / 450)) : 1;
          part.position.y = 0.009 + (1 - ease(k)) * 0.06; part.visible = k > 0;
        });
        model.wires.forEach((wire, i) => {
          const k = Math.min(1, Math.max(0, (time - (dropParts ? model.parts.length * 450 : 0) - i * 220) / 700));
          wire.geometry.setDrawRange(0, Math.floor(wire.userData.full * k / 3) * 3);
        }); render();
      });
    }
    return () => { cancel(); observer.disconnect(); controls.dispose(); disposeObject(scene); renderer.dispose(); };
    // Data signatures prevent rebuilding the model for duplicate SSE snapshots.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bomKey, wiringKey, catalog]);
  return <><canvas ref={canvas} id="proj" aria-label={L.viewer.aria} tabIndex={0} />
    {failed && <div className="viewer-fallback"><p>{L.viewer.unavailable}</p>{bom ? <ul>{bom.components.map(p => <li key={p.instance_id}>{p.quantity} × {p.name ?? p.id}</li>)}</ul> : <p>{L.viewer.partsHere}</p>}<p>{L.viewer.useSchematic}</p></div>}</>;
}
