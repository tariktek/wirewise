import type { Point } from './renderStill';

/** Corners of a projected rectangle: top left, top right, bottom left, bottom right (device pixels). */
export type Quad = [Point, Point, Point, Point];
/** A pixel box: left, top, right, bottom. */
export type Box = [number, number, number, number];

const mix = (a: Point, b: Point, k: number): Point => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];

/** The pixel box around some points, with a small margin for antialiased edges. */
export function boxOf(points: Point[]): Box {
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  return [Math.floor(Math.min(...xs)) - 2, Math.floor(Math.min(...ys)) - 2, Math.ceil(Math.max(...xs)) + 2, Math.ceil(Math.max(...ys)) + 2];
}

/** Draw the top `sw`×`sh` of `img` onto a quad seen in perspective. One affine transform can only
 *  follow three corners, so the fourth would miss the bezel; narrow strips follow all four, and the
 *  clip keeps every pixel inside them. */
export function drawQuad(ctx: CanvasRenderingContext2D, img: CanvasImageSource, sw: number, sh: number, [tl, tr, bl, br]: Quad, strips = 16) {
  ctx.save();
  ctx.beginPath(); ctx.moveTo(...tl); ctx.lineTo(...tr); ctx.lineTo(...br); ctx.lineTo(...bl); ctx.closePath(); ctx.clip();
  const w = sw / strips;
  for (let i = 0; i < strips; i++) {
    const a = mix(tl, tr, i / strips), b = mix(tl, tr, (i + 1) / strips), c = mix(bl, br, i / strips);
    // One source pixel of overlap hides the seams between strips.
    const width = Math.min(w + 1, sw - i * w);
    ctx.setTransform((b[0] - a[0]) / w, (b[1] - a[1]) / w, (c[0] - a[0]) / sh, (c[1] - a[1]) / sh, a[0], a[1]);
    ctx.drawImage(img, i * w, 0, width, sh, 0, 0, width, sh);
  }
  ctx.restore();
}
