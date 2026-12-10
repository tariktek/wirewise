import * as THREE from 'three';

export function makeTextureFactory(anisotropy = 4) {
  return (width: number, height: number, draw: (g: CanvasRenderingContext2D, w: number, h: number) => void) => {
    const c = document.createElement('canvas'); c.width = width; c.height = height;
    const g = c.getContext('2d')!;
    draw(g, width, height);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = anisotropy;
    return { t, c, g };
  };
}

export function disposeObject(object: THREE.Object3D) {
  const textures = new Set<THREE.Texture>();
  const materials = new Set<THREE.Material>();
  object.traverse(child => {
    if (child instanceof THREE.Mesh || child instanceof THREE.Sprite) {
      if (child instanceof THREE.Mesh) child.geometry.dispose();
      for (const material of Array.isArray(child.material) ? child.material : [child.material]) {
        materials.add(material);
        Object.values(material).forEach(value => { if (value instanceof THREE.Texture) textures.add(value); });
      }
    }
    if (child instanceof THREE.Light && 'shadow' in child) (child as THREE.DirectionalLight).shadow?.map?.dispose();
  });
  textures.forEach(texture => texture.dispose()); materials.forEach(material => material.dispose());
}
