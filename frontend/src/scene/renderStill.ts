import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { buildDesk, type DeskLabels } from './buildDesk';
import { disposeObject } from './textures';
import type { Quad } from './quad';

export type Point = [number, number];
export type Anchors = { screen: Quad; scope: Quad; paperBase: (x: number, y: number) => Point };

type DeskMeshes = Pick<ReturnType<typeof buildDesk>, 'screenMesh' | 'scopeMesh' | 'paperPivot'>;

/** Monitor, scope and paper anchors from the scene's own geometry; `toScreen` maps a projected point
 * (normalised device coordinates) to device pixels. */
function anchorsFor(meshes: DeskMeshes, camera: THREE.Camera, toScreen: (x: number, y: number) => Point): Anchors {
  const project = (v: THREE.Vector3): Point => { const p = v.project(camera); return toScreen(p.x, p.y); };
  const screen = (x: number, y: number) => project(meshes.screenMesh.localToWorld(new THREE.Vector3(x, y, 0.001)));
  const scope = (x: number, y: number) => project(meshes.scopeMesh.localToWorld(new THREE.Vector3(x, y, 0.0001)));
  return { screen: [screen(-0.3, 0.175), screen(0.3, 0.175), screen(-0.3, -0.175), screen(0.3, -0.175)], scope: [scope(-0.085, 0.053), scope(0.085, 0.053), scope(-0.085, -0.053), scope(0.085, -0.053)], paperBase: (x, y) => project(meshes.paperPivot.localToWorld(new THREE.Vector3(x, y, 0))) };
}

const FALLBACK = { width: 2160, height: 1350 }; // public/desk-fallback.jpg, a still of this scene and camera
const CAMERA = new THREE.Vector3(0, 1.37, 1.32);

/** Without WebGL the desk is the captured still (CSS `cover`). The scene is built without rendering
 * and projected with the still's camera, so the monitor, scope and paper still line up with it. */
export function fallbackAnchors(labels: DeskLabels): () => Anchors {
  const desk = buildDesk(labels);
  desk.scene.updateMatrixWorld(true);
  const camera = new THREE.PerspectiveCamera(44, FALLBACK.width / FALLBACK.height, 0.01, 20);
  camera.position.copy(CAMERA); camera.updateProjectionMatrix(); camera.lookAt(0, 0.98, -0.2); camera.updateMatrixWorld(true);
  disposeObject(desk.scene); // only the transforms are needed
  return () => {
    const w = innerWidth, h = innerHeight, k = Math.max(w / FALLBACK.width, h / FALLBACK.height);
    const ox = (w - FALLBACK.width * k) / 2, oy = (h - FALLBACK.height * k) / 2;
    return anchorsFor(desk, camera, (x, y) => [(ox + (x + 1) / 2 * FALLBACK.width * k) * devicePixelRatio, (oy + (1 - y) / 2 * FALLBACK.height * k) * devicePixelRatio]);
  };
}

/** Renders the desk on demand only (first paint, resize, a language change); returns `dispose` and `setLabels`. */
export function renderDesk(canvas: HTMLCanvasElement, onAnchors: (anchors: Anchors) => void, labels: DeskLabels) {
  let renderer: THREE.WebGLRenderer | undefined, msaa = false;
  for (const options of [{ antialias: true }, { antialias: false, powerPreference: 'default' as const }, { antialias: false, powerPreference: 'low-power' as const }]) {
    try { renderer = new THREE.WebGLRenderer({ canvas, preserveDrawingBuffer: true, ...options }); msaa = options.antialias; break; } catch { /* Try the next context configuration. */ }
  }
  if (!renderer) throw new Error('WebGL unavailable');
  const r = renderer;
  r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
  r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
  r.shadowMap.autoUpdate = false;
  const { scene, screenMesh, scopeMesh, paperPivot, setLabels } = buildDesk(labels);
  const environment = new RoomEnvironment();
  const pmrem = new THREE.PMREMGenerator(r);
  const env = pmrem.fromScene(environment, 0.04);
  scene.environment = env.texture;
  const camera = new THREE.PerspectiveCamera(44, 1, 0.01, 20);
  camera.position.copy(CAMERA);
  const still = () => {
    const w = innerWidth, h = innerHeight;
    // The still stays on screen as a composited layer behind blurred glass: a canvas larger than the
    // screen costs memory and GPU time on every frame (and a slow resize). With MSAA the screen's own
    // resolution is enough; without it, a little supersampling smooths the edges.
    r.setPixelRatio(Math.min(devicePixelRatio * (msaa ? 1 : 1.5), 2)); r.setSize(w, h, false);
    camera.aspect = w / h; camera.fov = w / h < 1.3 ? 58 : 44;
    camera.updateProjectionMatrix(); camera.lookAt(0, 0.98, -0.2);
    r.shadowMap.needsUpdate = true; r.render(scene, camera); scene.updateMatrixWorld(true);
    onAnchors(anchorsFor({ screenMesh, scopeMesh, paperPivot }, camera, (x, y) => [(x + 1) / 2 * w * devicePixelRatio, (1 - y) / 2 * h * devicePixelRatio]));
    canvas.dataset.renderCount = String(Number(canvas.dataset.renderCount ?? 0) + 1);
  };
  let timer: ReturnType<typeof setTimeout>;
  const resize = () => { clearTimeout(timer); timer = setTimeout(still, 200); };
  still(); still(); window.addEventListener('resize', resize);
  return {
    dispose: () => {
      clearTimeout(timer); window.removeEventListener('resize', resize);
      disposeObject(scene); environment.dispose(); env.dispose(); pmrem.dispose(); r.dispose();
    },
    setLabels: (next: DeskLabels) => { setLabels(next); still(); },
  };
}
