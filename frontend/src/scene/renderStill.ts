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

const LOOK = new THREE.Vector3(0, 0.98, -0.2);
const easeInOut = (k: number) => k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;

/** Renders the desk on demand only (first paint, resize, a language change, the opening camera move);
 *  returns `dispose`, `setLabels` and `flyIn`. With `closeUp` the camera starts on the monitor, its
 *  screen filling the window: the landing page sits on that screen, and `flyIn` pulls back to the desk. */
export function renderDesk(canvas: HTMLCanvasElement, onAnchors: (anchors: Anchors) => void, labels: DeskLabels, closeUp = false, shot?: HTMLCanvasElement) {
  let renderer: THREE.WebGLRenderer | undefined, msaa = false;
  for (const options of [{ antialias: true }, { antialias: false, powerPreference: 'default' as const }, { antialias: false, powerPreference: 'low-power' as const }]) {
    try { renderer = new THREE.WebGLRenderer({ canvas, preserveDrawingBuffer: true, ...options }); msaa = options.antialias; break; } catch { /* Try the next context configuration. */ }
  }
  if (!renderer) throw new Error('WebGL unavailable');
  const r = renderer;
  // Software WebGL (no usable GPU) draws a frame in about a second: no camera move is drawn there.
  const info = r.getContext().getExtension('WEBGL_debug_renderer_info');
  const software = /swiftshader|llvmpipe|software|basic render/i.test(info ? String(r.getContext().getParameter(info.UNMASKED_RENDERER_WEBGL)) : '');
  r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
  r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
  r.shadowMap.autoUpdate = false;
  const { scene, screenMesh, scopeMesh, paperPivot, setLabels } = buildDesk(labels);
  const environment = new RoomEnvironment();
  const pmrem = new THREE.PMREMGenerator(r);
  const env = pmrem.fromScene(environment, 0.04);
  scene.environment = env.texture;
  scene.updateMatrixWorld(true);
  const screenCenter = screenMesh.getWorldPosition(new THREE.Vector3());
  const camera = new THREE.PerspectiveCamera(44, 1, 0.01, 20);
  // 0: the camera faces the monitor's screen; 1: the usual desk view.
  let k = closeUp ? 0 : 1, flying: (() => void) | null = null;
  const near = new THREE.Vector3(), target = new THREE.Vector3();
  const pose = (aspect: number) => {
    camera.aspect = aspect; camera.fov = aspect < 1.3 ? 58 : 44; camera.updateProjectionMatrix();
    // Close enough that the 0.6 × 0.35 m screen covers the whole window, whatever its shape.
    const t = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    near.copy(screenCenter).setZ(screenCenter.z + Math.min(0.175 / t, 0.3 / (t * aspect)) * 0.97);
    const e = easeInOut(k);
    camera.position.lerpVectors(near, CAMERA, e); camera.lookAt(target.lerpVectors(screenCenter, LOOK, e));
    camera.updateMatrixWorld();
  };
  let size = '', shadowsDrawn = false;
  const frame = (ratio: number) => {
    const w = innerWidth, h = innerHeight;
    // Resizing the drawing buffer reallocates and clears it: only when the size really changes.
    if (size !== `${w}x${h}@${ratio}`) { size = `${w}x${h}@${ratio}`; r.setPixelRatio(ratio); r.setSize(w, h, false); }
    pose(w / h);
    r.render(scene, camera);
    onAnchors(anchorsFor({ screenMesh, scopeMesh, paperPivot }, camera, (x, y) => [(x + 1) / 2 * w * devicePixelRatio, (1 - y) / 2 * h * devicePixelRatio]));
  };
  // While the camera waits on the screen, `shot` keeps a copy of the desk view and its anchors: a GPU
  // too slow for the move shows it zoomed out instead (DeskScene), with no frame drawn in between.
  let final: Anchors | null = null, shotShown = false;
  const keep = (anchors: Anchors) => { final = anchors; };
  const snapshot = () => {
    if (!shot) return;
    k = 1; const report = onAnchors; onAnchors = keep; still(); onAnchors = report; k = 0;
    shot.width = canvas.width; shot.height = canvas.height; shot.getContext('2d')!.drawImage(canvas, 0, 0);
  };
  const still = () => {
    // The still stays on screen as a composited layer behind blurred glass: a canvas larger than the
    // screen costs memory and GPU time on every frame (and a slow resize). With MSAA the screen's own
    // resolution is enough; without it, a little supersampling smooths the edges.
    // Lights and objects never move: the shadow maps are drawn with the first still only.
    if (!shadowsDrawn) { r.shadowMap.needsUpdate = true; shadowsDrawn = true; }
    frame(Math.min(devicePixelRatio * (msaa ? 1 : 1.5), 2));
    canvas.dataset.renderCount = String(Number(canvas.dataset.renderCount ?? 0) + 1);
    // The live canvas is current again: the copy steps aside.
    if (shotShown && k === 1) { shotShown = false; shot!.hidden = true; delete canvas.dataset.shot; }
  };
  let timer: ReturnType<typeof setTimeout>;
  const resize = () => { clearTimeout(timer); timer = setTimeout(() => { if (flying) return; if (k === 0) snapshot(); still(); }, 200); };
  // From the close-up only the screen is in view, so the rest of the desk's shaders and textures would
  // compile and upload in the middle of the camera move (3 s of stalls on integrated graphics). One
  // frame of the desk view first, hidden under the landing page, prepares them all.
  // That frame is also the copy kept for slow GPUs.
  if (closeUp) { if (shot) snapshot(); else { k = 1; still(); k = 0; } }
  still(); still(); window.addEventListener('resize', resize);
  /** Show the kept desk view in place of the canvas and let `slow` zoom it out. */
  const handOver = (slow: (done: () => void, to: Anchors) => void, done: () => void) => {
    flying = null; k = 1; shotShown = true; shot!.hidden = false; canvas.dataset.shot = ''; canvas.dataset.flight = 'zoom';
    onAnchors(final!); slow(done, final!);
  };
  return {
    dispose: () => {
      flying?.(); clearTimeout(timer); window.removeEventListener('resize', resize);
      disposeObject(scene); environment.dispose(); env.dispose(); pmrem.dispose(); r.dispose();
    },
    setLabels: (next: DeskLabels) => { setLabels(next); if (!flying) still(); },
    /** Pull the camera back from the screen to the desk (at once with reduced motion), then one full
     *  still. When the GPU is too slow to draw the move (software WebGL, a busy GPU), `slow` takes over
     *  after a few frames with the final still: it zooms the picture out instead (see DeskScene). */
    flyIn: (done: () => void, slow?: (done: () => void, to: Anchors) => void) => {
      if (k === 1 || flying) { if (k === 1) done(); return; }
      // Moving frames at 60% of the screen's resolution: integrated graphics keep up, the motion hides
      // the softness, and the final still is full quality.
      const moving = Math.min(devicePixelRatio, 1) * 0.6;
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) { k = 1; still(); done(); return; }
      const canZoom = !!slow && !!shot && !!final;
      if (canZoom && software) { handOver(slow!, done); return; }
      // Each frame moves the camera by its own time, but by no more than 1/30 s: a slow or stalled
      // frame (a busy GPU) slows the move down instead of skipping it, so it is always seen whole.
      let frames = 0, last = performance.now(), id = 0;
      const began = last;
      canvas.dataset.flight = '3d';
      const step = (now: number) => {
        k = Math.min(1, k + Math.max(0, Math.min(now - last, 1000 / 30)) / 2200); last = Math.max(last, now);
        frame(moving); canvas.dataset.flightFrames = String(++frames);
        // Under ~10 frames a second the move would crawl: hand it to the zoom.
        if (canZoom && frames === 2 && (performance.now() - began) / 2 > 100) { handOver(slow!, done); return; }
        if (k < 1) { id = requestAnimationFrame(step); return; }
        flying = null; still(); done();
      };
      id = requestAnimationFrame(step);
      flying = () => cancelAnimationFrame(id);
    },
  };
}
