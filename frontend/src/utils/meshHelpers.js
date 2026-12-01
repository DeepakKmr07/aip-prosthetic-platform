import { BufferAttribute, BufferGeometry, Vector3 } from 'three';

/**
 * Pure 90-degree rotation mapping clinical (X=Ant, Y=Med, Z=Prox) <-> Three.js (X, Y=Up, Z).
 */
export function clinicalToThree(pt) {
  return new Vector3(pt[0], pt[2], -pt[1]);
}

export function threeToClinical(vec) {
  return [
    Math.round(vec.x * 100) / 100,
    Math.round(-vec.z * 100) / 100,
    Math.round(vec.y * 100) / 100,
  ];
}

/**
 * Clinical displacement heatmap colormap (-6 mm compression blue -> 0 mm teal-mint -> +6 mm relief amber-red).
 */
export function scalarToColor(val, maxAbs = 6.0) {
  const t = Math.max(-1.0, Math.min(1.0, val / maxAbs));
  let r, g, b;
  if (t < -0.35) {
    // Deep blue -> sky cyan
    const u = (t + 1.0) / 0.65;
    r = 0.11 + u * (0.06 - 0.11);
    g = 0.30 + u * (0.68 - 0.30);
    b = 0.85 + u * (0.93 - 0.85);
  } else if (t < 0.0) {
    // Sky cyan -> neutral teal-mint
    const u = (t + 0.35) / 0.35;
    r = 0.06 + u * (0.78 - 0.06);
    g = 0.68 + u * (0.92 - 0.68);
    b = 0.93 + u * (0.86 - 0.93);
  } else if (t < 0.35) {
    // Neutral mint -> warm amber
    const u = t / 0.35;
    r = 0.78 + u * (0.96 - 0.78);
    g = 0.92 + u * (0.65 - 0.92);
    b = 0.86 + u * (0.14 - 0.86);
  } else {
    // Warm amber -> relief crimson
    const u = (t - 0.35) / 0.65;
    r = 0.96 + u * (0.86 - 0.96);
    g = 0.65 + u * (0.15 - 0.65);
    b = 0.14 + u * (0.15 - 0.14);
  }
  return [r, g, b];
}

/**
 * Build a Three.js BufferGeometry from backend mesh JSON payload.
 */
export function buildBufferGeometry(payload, heatmapRange = 6.0) {
  const nVerts = payload.vertex_count;
  const pos = new Float32Array(nVerts * 3);
  const norm = new Float32Array(nVerts * 3);
  const vSrc = payload.vertices;
  const nSrc = payload.normals;

  for (let i = 0; i < nVerts; i++) {
    const idx = i * 3;
    // (X, Y, Z)_clin -> (X, Z, -Y)_three
    pos[idx] = vSrc[idx];
    pos[idx + 1] = vSrc[idx + 2];
    pos[idx + 2] = -vSrc[idx + 1];

    norm[idx] = nSrc[idx];
    norm[idx + 1] = nSrc[idx + 2];
    norm[idx + 2] = -nSrc[idx + 1];
  }

  const geom = new BufferGeometry();
  geom.setAttribute('position', new BufferAttribute(pos, 3));
  geom.setAttribute('normal', new BufferAttribute(norm, 3));
  geom.setIndex(payload.indices);

  if (payload.scalars_mm && payload.scalars_mm.length === nVerts) {
    const colors = new Float32Array(nVerts * 3);
    for (let i = 0; i < nVerts; i++) {
      const [r, g, b] = scalarToColor(payload.scalars_mm[i], heatmapRange);
      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }
    geom.setAttribute('color', new BufferAttribute(colors, 3));
  }

  geom.computeBoundingBox();
  geom.computeBoundingSphere();
  return geom;
}
