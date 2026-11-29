// Suiveur solaire à deux axes, rendu image par image (pas de temps réel).
// Piloté par generator/render3d.py : window.setup(opts) puis window.renderFrame(p).
// Unités : mètres. Repère : Y vers le haut, nord = -Z, est = +X.

import * as THREE from "three";

const DEG = Math.PI / 180;

// Palette DESIGN.md (soleil, nuit) et teintes de ciel dérivées.
const PAL = {
  day: {
    zenith: "#5F82B8", mid: "#B9B7CF", horizon: "#F4C29C", anti: "#E39AAE",
    glow: "#F59A4A", ground: "#4A4038", fog: "#E6B9B0", soil: "#CDB89C",
    exposure: 1.0,
  },
  night: {
    zenith: "#0A0F1E", mid: "#121A33", horizon: "#3A2A3A", anti: "#3A2A3A",
    glow: "#F59A4A", ground: "#07090F", fog: "#241D2C", soil: "#4A4A58",
    exposure: 1.25,
  },
};
const SUN = { day: "#E2551B", night: "#F59A4A" };

// --------------------------------------------------------------------------- outils

function sunVector(azDeg, elDeg) {
  const a = azDeg * DEG, e = elDeg * DEG;
  return new THREE.Vector3(Math.sin(a) * Math.cos(e), Math.sin(e), -Math.cos(a) * Math.cos(e));
}

// Bruit doux déterministe pour les textures (aucune image externe).
function rng(seed) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

function noiseTexture(size, base, spread, seed, repeat = 1) {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const g = c.getContext("2d");
  const img = g.createImageData(size, size);
  const r = rng(seed);
  const col = new THREE.Color(base);
  for (let i = 0; i < size * size; i++) {
    const n = (r() - 0.5) * spread + (r() < 0.02 ? (r() - 0.5) * spread * 3 : 0);
    img.data[i * 4] = Math.max(0, Math.min(255, col.r * 255 * (1 + n)));
    img.data[i * 4 + 1] = Math.max(0, Math.min(255, col.g * 255 * (1 + n)));
    img.data[i * 4 + 2] = Math.max(0, Math.min(255, col.b * 255 * (1 + n)));
    img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(repeat, repeat);
  return t;
}

// Sol : grain fin + grandes taches douces (évite l'effet plan uni).
function groundTexture(base, seed) {
  const S = 1024, c = document.createElement("canvas");
  c.width = c.height = S;
  const g = c.getContext("2d"), r = rng(seed);
  g.fillStyle = "#fff"; g.fillRect(0, 0, S, S);
  for (let i = 0; i < 90; i++) {
    const x = r() * S, y = r() * S, rad = 40 + r() * 220, v = r() < 0.5 ? "0,0,0" : "255,255,255";
    for (const [dx, dy] of [[0, 0], [S, 0], [-S, 0], [0, S], [0, -S]]) {   // raccord de tuile
      const gr = g.createRadialGradient(x + dx, y + dy, 0, x + dx, y + dy, rad);
      gr.addColorStop(0, `rgba(${v},0.10)`); gr.addColorStop(1, `rgba(${v},0)`);
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }
  }
  const img = g.getImageData(0, 0, S, S), col = new THREE.Color(base);
  for (let i = 0; i < S * S; i++) {
    const n = 1 + (r() - 0.5) * 0.4 + (r() < 0.03 ? (r() - 0.5) * 0.8 : 0);
    img.data[i * 4] *= col.r * n; img.data[i * 4 + 1] *= col.g * n; img.data[i * 4 + 2] *= col.b * n;
  }
  g.putImageData(img, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(150, 150);
  t.anisotropy = 16;
  return t;
}

// Module photovoltaïque 60 cellules monocristallines (6 × 10), 1 px = 1 mm.
function cellTexture() {
  const W = 1000, H = 1650, cols = 6, rows = 10, cell = 156, gap = 3;
  const mx = (W - cols * cell - (cols - 1) * gap) / 2;
  const my = (H - rows * cell - (rows - 1) * gap) / 2;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "#D9DDE3"; g.fillRect(0, 0, W, H);            // fond blanc (backsheet)
  const r = rng(7);
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
    const x = mx + i * (cell + gap), y = my + j * (cell + gap), k = 20;  // coins chanfreinés
    const v = 0.9 + r() * 0.2;
    g.fillStyle = `rgb(${18 * v | 0},${27 * v | 0},${48 * v | 0})`;
    g.beginPath();
    g.moveTo(x + k, y); g.lineTo(x + cell - k, y); g.lineTo(x + cell, y + k);
    g.lineTo(x + cell, y + cell - k); g.lineTo(x + cell - k, y + cell); g.lineTo(x + k, y + cell);
    g.lineTo(x, y + cell - k); g.lineTo(x, y + k); g.closePath(); g.fill();
    g.fillStyle = "rgba(150,160,175,.22)";                      // doigts de collecte
    for (let f = 4; f < cell; f += 6) g.fillRect(x + 2, y + f, cell - 4, 0.8);
    g.fillStyle = "#AEB6C0";                                     // 5 busbars
    for (let b = 1; b <= 5; b++) g.fillRect(x + (b * cell) / 6 - 1, y, 2, cell);
  }
  g.fillStyle = "#C9CED6";                                       // rubans d'interconnexion
  for (let i = 0; i < cols; i++) g.fillRect(mx + i * (cell + gap) + 10, my - 14, cell - 20, 6);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 16;
  return t;
}

// Profil de denture simple (trapèzes), extrudé.
function gearGeometry(teeth, rRoot, rTip, holeR, depth) {
  const s = new THREE.Shape();
  const p = (Math.PI * 2) / teeth;
  for (let i = 0; i < teeth; i++) {
    const a = i * p;
    const pts = [[rRoot, a], [rRoot, a + 0.12 * p], [rTip, a + 0.32 * p], [rTip, a + 0.55 * p], [rRoot, a + 0.75 * p]];
    pts.forEach(([r, t], k) => {
      const x = r * Math.cos(t), y = r * Math.sin(t);
      i === 0 && k === 0 ? s.moveTo(x, y) : s.lineTo(x, y);
    });
  }
  s.closePath();
  if (holeR) {
    const h = new THREE.Path();
    h.absarc(0, 0, holeR, 0, Math.PI * 2, true);
    s.holes.push(h);
  }
  const g = new THREE.ExtrudeGeometry(s, {
    depth, bevelEnabled: true, bevelThickness: 0.0015, bevelSize: 0.0015, bevelSegments: 1, curveSegments: 32,
  });
  g.translate(0, 0, -depth / 2);
  return g;
}

function mesh(geo, mat, parent, pos = [0, 0, 0], rot = [0, 0, 0]) {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(...pos);
  m.rotation.set(...rot);
  m.castShadow = m.receiveShadow = true;
  parent.add(m);
  return m;
}

// Boulon à tête hexagonale + rondelle ; axe le long de Y local.
function bolt(parent, mat, pos, rot = [0, 0, 0], r = 0.011) {
  const g = new THREE.Group();
  g.position.set(...pos); g.rotation.set(...rot);
  mesh(new THREE.CylinderGeometry(r * 1.5, r * 1.5, 0.002, 20), mat, g, [0, 0.001, 0]);
  mesh(new THREE.CylinderGeometry(r, r, r * 0.7, 6), mat, g, [0, 0.002 + r * 0.35, 0]);
  mesh(new THREE.CylinderGeometry(r * 0.55, r * 0.55, r * 0.5, 12), mat, g, [0, 0.002 + r * 0.95, 0]);
  parent.add(g);
  return g;
}

// --------------------------------------------------------------------------- scène

let renderer, scene, camera, envScene, pmrem, envRT, sky, skyEnv, stars, sunLight, hemi, led;
let yaw, pitch, ringGear, pinion, elevGear, cable, cableMat, opts, ledMat;
const cableAnchors = {};

function skyMaterial(pal) {
  const C = (h) => new THREE.Color(h);
  return new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: {
      sunDir: { value: new THREE.Vector3(0, 0, -1) },
      cZenith: { value: C(pal.zenith) }, cMid: { value: C(pal.mid) }, cHorizon: { value: C(pal.horizon) },
      cAnti: { value: C(pal.anti) }, cGlow: { value: C(pal.glow) }, cGround: { value: C(pal.ground) },
      glowAmp: { value: 1 }, warmAmp: { value: 1 }, beltAmt: { value: 1 }, discAmt: { value: 1 },
    },
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = normalize((modelMatrix * vec4(position, 0.0)).xyz);
        vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_Position = p.xyww;
      }`,
    fragmentShader: `
      uniform vec3 sunDir, cZenith, cMid, cHorizon, cAnti, cGlow, cGround;
      uniform float glowAmp, warmAmp, beltAmt, discAmt;
      varying vec3 vDir;
      void main() {
        vec3 d = normalize(vDir);
        float y = d.y, t = clamp(y, 0.0, 1.0);
        vec3 c = mix(cHorizon, cMid, smoothstep(0.0, 0.14, t));
        c = mix(c, cZenith, smoothstep(0.1, 0.65, t));
        vec2 dh = normalize(d.xz + 1e-5), sh = normalize(sunDir.xz + 1e-5);
        float side = dot(dh, sh) * 0.5 + 0.5;
        float belt = pow(1.0 - side, 2.0) * exp(-pow((y - 0.06) / 0.07, 2.0));
        c = mix(c, cAnti, belt * beltAmt);
        float ca = dot(d, sunDir);
        float glow = pow(max(ca, 0.0), 6.0) * 0.35 + pow(max(ca, 0.0), 60.0) * 0.8;
        c += cGlow * (glow * glowAmp + side * side * exp(-max(y, 0.0) * 7.0) * 0.25 * warmAmp);
        float disc = smoothstep(cos(0.03), cos(0.026), ca);
        c += vec3(6.0, 4.6, 3.2) * disc * discAmt * step(0.0, y);
        c = mix(c, cGround, smoothstep(0.0, -0.06, y));
        gl_FragColor = vec4(c, 1.0);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  });
}

function starField() {
  const n = 1400, r = rng(1952);
  const pos = new Float32Array(n * 3), size = new Float32Array(n), ph = new Float32Array(n), k = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    let v;
    do { v = new THREE.Vector3(r() * 2 - 1, r(), r() * 2 - 1); } while (v.length() > 1 || v.y < 0.04);
    v.normalize().multiplyScalar(800);
    pos.set([v.x, v.y, v.z], i * 3);
    size[i] = 0.9 + Math.pow(r(), 3) * 2.6;
    ph[i] = r(); k[i] = 1 + Math.floor(r() * 3);      // fréquences entières : boucle raccord
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("size", new THREE.BufferAttribute(size, 1));
  g.setAttribute("phase", new THREE.BufferAttribute(ph, 1));
  g.setAttribute("freq", new THREE.BufferAttribute(k, 1));
  const m = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, fog: false, blending: THREE.AdditiveBlending,
    uniforms: { u: { value: 0 }, px: { value: 1 }, color: { value: new THREE.Color("#F3E7C9") } },
    vertexShader: `
      attribute float size, phase, freq;
      uniform float u, px;
      varying float vA;
      void main() {
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        gl_Position = projectionMatrix * mv;
        gl_Position.z = gl_Position.w * 0.9999;
        float h = normalize(position).y;
        vA = smoothstep(0.04, 0.22, h) * (0.65 + 0.35 * sin(6.2831853 * (freq * u + phase)));
        gl_PointSize = size * px;
      }`,
    fragmentShader: `
      uniform vec3 color;
      varying float vA;
      void main() {
        float d = length(gl_PointCoord - 0.5);
        gl_FragColor = vec4(color * vA * smoothstep(0.5, 0.1, d), 1.0);
        #include <colorspace_fragment>
      }`,
  });
  const p = new THREE.Points(g, m);
  p.frustumCulled = false;
  p.renderOrder = 1;
  return p;
}

function buildTracker(variant) {
  const galv = new THREE.MeshStandardMaterial({
    color: "#A9AFB5", metalness: 1, roughness: 0.48, map: noiseTexture(256, "#ffffff", 0.18, 3, 4),
  });
  const steelDark = new THREE.MeshStandardMaterial({ color: "#6E747B", metalness: 1, roughness: 0.32 });
  const zinc = new THREE.MeshStandardMaterial({ color: "#C6CACF", metalness: 1, roughness: 0.28 });
  const coat = new THREE.MeshStandardMaterial({ color: "#3A3E45", metalness: 0.1, roughness: 0.55 });
  const paint = new THREE.MeshStandardMaterial({ color: SUN.day, metalness: 0.05, roughness: 0.42 });
  const alu = new THREE.MeshStandardMaterial({ color: "#B9BEC4", metalness: 1, roughness: 0.3 });
  const plastic = new THREE.MeshStandardMaterial({ color: "#16181C", metalness: 0, roughness: 0.6 });
  const enclosure = new THREE.MeshStandardMaterial({ color: "#D5D7D9", metalness: 0, roughness: 0.5 });
  const concrete = new THREE.MeshStandardMaterial({
    color: "#B4AFA6", roughness: 0.95, map: noiseTexture(256, "#ffffff", 0.25, 9, 2),
  });
  cableMat = new THREE.MeshStandardMaterial({ color: "#17191D", metalness: 0, roughness: 0.55 });

  const root = new THREE.Group();
  scene.add(root);

  // Massif béton et platine de pied, 8 tiges d'ancrage.
  mesh(new THREE.CylinderGeometry(0.55, 0.58, 0.36, 64), concrete, root, [0, 0.12, 0]);
  mesh(new THREE.CylinderGeometry(0.26, 0.26, 0.025, 48), galv, root, [0, 0.3125, 0]);
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + Math.PI / 8, x = 0.215 * Math.cos(a), z = 0.215 * Math.sin(a);
    mesh(new THREE.CylinderGeometry(0.009, 0.009, 0.07, 12), zinc, root, [x, 0.34, z]);
    bolt(root, zinc, [x, 0.325, z], [0, a, 0], 0.014);
  }
  // Mât et goussets.
  const MAST_R = 0.14, TOP = 2.6;
  mesh(new THREE.CylinderGeometry(MAST_R, MAST_R, TOP - 0.325, 48), galv, root, [0, (TOP + 0.325) / 2, 0]);
  const gs = new THREE.Shape();
  gs.moveTo(0, 0); gs.lineTo(0.11, 0); gs.lineTo(0.11, 0.03); gs.lineTo(0, 0.28); gs.closePath();
  const gusset = new THREE.ExtrudeGeometry(gs, { depth: 0.012, bevelEnabled: false });
  gusset.translate(MAST_R - 0.002, 0, -0.006);
  for (let i = 0; i < 4; i++) mesh(gusset, galv, root, [0, 0.325, 0], [0, (i / 4) * Math.PI * 2, 0]);

  // Coffret de commande sur le mât, avec voyant.
  const box = new THREE.Group();
  box.position.set(0, 1.05, 0);
  root.add(box);
  mesh(new THREE.BoxGeometry(0.06, 0.05, 0.05), galv, box, [0, 0.12, MAST_R + 0.02]);
  mesh(new THREE.BoxGeometry(0.06, 0.05, 0.05), galv, box, [0, -0.12, MAST_R + 0.02]);
  mesh(new THREE.BoxGeometry(0.3, 0.38, 0.14), enclosure, box, [0, 0, MAST_R + 0.115]);
  mesh(new THREE.BoxGeometry(0.31, 0.012, 0.15), enclosure, box, [0, 0.19, MAST_R + 0.115]);
  mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.03, 16), plastic, box, [0.08, -0.205, MAST_R + 0.115]);
  mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.03, 16), plastic, box, [-0.08, -0.205, MAST_R + 0.115]);
  ledMat = new THREE.MeshStandardMaterial({ color: "#2a1a10", emissive: new THREE.Color(SUN.night), emissiveIntensity: 2 });
  led = mesh(new THREE.SphereGeometry(0.009, 16, 8), ledMat, box, [0.1, 0.13, MAST_R + 0.186]);
  led.castShadow = false;
  box.rotation.y = opts.boxAngle;

  // Entraînement azimutal : couronne dentée 72 dents, pignon 14 dents, motoréducteur.
  mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.02, 48), galv, root, [0, TOP + 0.01, 0]);
  mesh(new THREE.CylinderGeometry(0.205, 0.215, 0.1, 64), coat, root, [0, TOP + 0.07, 0]);
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    bolt(root, zinc, [0.185 * Math.cos(a), TOP + 0.02, 0.185 * Math.sin(a)], [0, 0, 0], 0.009);
  }
  const RING_Z = TOP + 0.145;
  ringGear = mesh(gearGeometry(72, 0.2, 0.226, 0.09, 0.05), steelDark, root, [0, RING_Z, 0], [-Math.PI / 2, 0, 0]);
  const drive = new THREE.Group();
  drive.rotation.y = opts.driveAngle;
  root.add(drive);
  const D = 0.213 + 0.0415;
  pinion = mesh(gearGeometry(14, 0.034, 0.05, 0.008, 0.05), steelDark, drive, [D, RING_Z, 0], [-Math.PI / 2, 0, 0]);
  mesh(new THREE.BoxGeometry(0.16, 0.02, 0.1), coat, drive, [D - 0.02, RING_Z - 0.04, 0]);
  mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.09, 32), coat, drive, [D, RING_Z - 0.095, 0]);
  mesh(new THREE.CylinderGeometry(0.056, 0.056, 0.2, 32), paint, drive, [D, RING_Z - 0.24, 0]);
  for (let f = 0; f < 6; f++) mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.006, 32), paint, drive, [D, RING_Z - 0.18 - f * 0.022, 0]);
  mesh(new THREE.CylinderGeometry(0.04, 0.05, 0.02, 32), coat, drive, [D, RING_Z - 0.35, 0]);
  mesh(new THREE.BoxGeometry(0.04, 0.05, 0.05), plastic, drive, [D + 0.06, RING_Z - 0.22, 0]);

  // Tête orientable (lacet).
  yaw = new THREE.Group();
  yaw.position.set(0, RING_Z + 0.025, 0);
  root.add(yaw);
  mesh(new THREE.BoxGeometry(0.56, 0.03, 0.34), coat, yaw, [0, 0.015, 0]);
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) bolt(yaw, zinc, [sx * 0.24, 0.03, sz * 0.13], [0, 0, 0], 0.01);
  const AXLE_Y = 0.3;
  const ys = new THREE.Shape();
  ys.moveTo(-0.12, 0); ys.lineTo(0.12, 0); ys.lineTo(0.12, AXLE_Y); ys.absarc(0, AXLE_Y, 0.12, 0, Math.PI, false);
  ys.lineTo(-0.12, 0);
  const hole = new THREE.Path(); hole.absarc(0, AXLE_Y, 0.036, 0, Math.PI * 2, true); ys.holes.push(hole);
  const yokeGeo = new THREE.ExtrudeGeometry(ys, { depth: 0.02, bevelEnabled: true, bevelSize: 0.002, bevelThickness: 0.002, bevelSegments: 1, curveSegments: 24 });
  yokeGeo.translate(0, 0, -0.01);
  for (const sx of [-1, 1]) {
    mesh(yokeGeo, coat, yaw, [sx * 0.2, 0.03, 0], [0, Math.PI / 2, 0]);
    // palier à semelle
    mesh(new THREE.CylinderGeometry(0.065, 0.065, 0.05, 40), steelDark, yaw, [sx * 0.235, 0.03 + AXLE_Y, 0], [0, 0, Math.PI / 2]);
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
      bolt(yaw, zinc, [sx * 0.26, 0.03 + AXLE_Y + 0.045 * Math.sin(a), 0.045 * Math.cos(a)], [0, 0, -sx * Math.PI / 2], 0.007);
    }
  }
  // Entraînement d'élévation : roue 40 dents sous carter, moteur à l'arrière.
  mesh(new THREE.BoxGeometry(0.06, 0.16, 0.3), coat, yaw, [0.31, 0.03 + AXLE_Y - 0.1, 0]);
  mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.08, 32), coat, yaw, [0.31, 0.03 + AXLE_Y - 0.13, -0.19], [Math.PI / 2, 0, 0]);
  mesh(new THREE.CylinderGeometry(0.052, 0.052, 0.18, 32), paint, yaw, [0.31, 0.03 + AXLE_Y - 0.13, -0.32], [Math.PI / 2, 0, 0]);
  for (let f = 0; f < 5; f++)
    mesh(new THREE.CylinderGeometry(0.057, 0.057, 0.006, 32), paint, yaw, [0.31, 0.03 + AXLE_Y - 0.13, -0.27 - f * 0.022], [Math.PI / 2, 0, 0]);
  for (const z of [-0.12, 0.12]) bolt(yaw, zinc, [0.31, 0.03 + AXLE_Y - 0.02, z], [0, 0, 0], 0.008);

  // Partie basculante (tangage).
  pitch = new THREE.Group();
  pitch.position.set(0, 0.03 + AXLE_Y, 0);
  yaw.add(pitch);
  mesh(new THREE.CylinderGeometry(0.032, 0.032, 0.7, 32), zinc, pitch, [0, 0, 0], [0, 0, Math.PI / 2]);
  for (const sx of [-1, 1]) mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.02, 6), zinc, pitch, [sx * 0.345, 0, 0], [0, 0, Math.PI / 2]);
  elevGear = mesh(gearGeometry(40, 0.115, 0.135, 0.032, 0.026), steelDark, pitch, [0.31, 0, 0], [0, Math.PI / 2, 0]);
  const PZ = 0.34;                                     // plan des modules, devant l'axe
  for (const sx of [-1, 1]) {
    mesh(new THREE.BoxGeometry(0.05, 0.09, PZ - 0.06), galv, pitch, [sx * 0.13, 0, (PZ - 0.06) / 2 + 0.01]);
    mesh(new THREE.BoxGeometry(0.06, 2.9, 0.05), galv, pitch, [sx * 0.13, 0, PZ - 0.075]);
  }
  for (const y of [-1.25, -0.42, 0.42, 1.25]) {
    mesh(new THREE.BoxGeometry(1.96, 0.06, 0.045), galv, pitch, [0, y, PZ - 0.035]);
    for (const x of [-0.13, 0.13]) bolt(pitch, zinc, [x, y, PZ - 0.0125], [Math.PI / 2, 0, 0], 0.008);
  }
  // Quatre modules 1000 × 1650 mm (2 × 2), cadre alu 35 mm.
  const cells = cellTexture();
  const glass = new THREE.MeshPhysicalMaterial({
    map: cells, roughness: 0.32, metalness: 0, clearcoat: 1, clearcoatRoughness: 0.03, envMapIntensity: 1.2,
  });
  const back = new THREE.MeshStandardMaterial({ color: "#E6E7E9", roughness: 0.7 });
  const MW = 1.0, MH = 1.65, F = 0.035;
  for (const sx of [-1, 1]) for (const sy of [-1, 1]) {
    const cx = sx * (MW / 2 + 0.015), cy = sy * (MH / 2 + 0.015);
    mesh(new THREE.PlaneGeometry(MW - 0.01, MH - 0.01), glass, pitch, [cx, cy, PZ + 0.03]);
    mesh(new THREE.PlaneGeometry(MW - 0.01, MH - 0.01), back, pitch, [cx, cy, PZ + 0.004], [0, Math.PI, 0]);
    mesh(new THREE.BoxGeometry(MW, F, F), alu, pitch, [cx, cy + MH / 2 - F / 2, PZ + 0.0175]);
    mesh(new THREE.BoxGeometry(MW, F, F), alu, pitch, [cx, cy - MH / 2 + F / 2, PZ + 0.0175]);
    mesh(new THREE.BoxGeometry(F, MH, F), alu, pitch, [cx - MW / 2 + F / 2, cy, PZ + 0.0175]);
    mesh(new THREE.BoxGeometry(F, MH, F), alu, pitch, [cx + MW / 2 - F / 2, cy, PZ + 0.0175]);
    mesh(new THREE.BoxGeometry(0.11, 0.08, 0.022), plastic, pitch, [cx, cy + 0.6, PZ - 0.008]);
  }
  cableAnchors.panel = [new THREE.Vector3(-0.515, -0.28, PZ - 0.02), new THREE.Vector3(-0.3, -0.12, PZ - 0.06),
    new THREE.Vector3(-0.16, 0.06, PZ - 0.12)];
  cableAnchors.yaw = [new THREE.Vector3(-0.3, 0.05, -0.12), new THREE.Vector3(-0.24, 0.02, -0.17)];

  // Colliers de câble sur le mât et fourreau dans le massif.
  const ca = opts.cableAngle, cr = MAST_R + 0.012;
  cableAnchors.mast = [2.3, 1.8, 1.0, 0.55].map((y) => new THREE.Vector3(cr * Math.cos(ca), y, cr * Math.sin(ca)));
  for (const y of [2.3, 1.8, 1.0, 0.55]) mesh(new THREE.CylinderGeometry(MAST_R + 0.004, MAST_R + 0.004, 0.008, 48, 1, true), plastic, root, [0, y, 0]);
  const cx = 0.36 * Math.cos(ca), cz = 0.36 * Math.sin(ca);
  mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.05, 20), plastic, root, [cx, 0.32, cz]);
  cableAnchors.ground = [new THREE.Vector3(0.24 * Math.cos(ca), 0.36, 0.24 * Math.sin(ca)), new THREE.Vector3(cx, 0.36, cz)];
}

function updateCable() {
  scene.updateMatrixWorld(true);
  const pts = [
    ...cableAnchors.panel.map((p) => p.clone().applyMatrix4(pitch.matrixWorld)),
    ...cableAnchors.yaw.map((p) => p.clone().applyMatrix4(yaw.matrixWorld)),
    ...cableAnchors.mast, ...cableAnchors.ground,
  ];
  // boucle de mou entre la tête et le mât
  const a = pts[4], b = pts[5];
  pts.splice(5, 0, a.clone().lerp(b, 0.5).add(new THREE.Vector3(0, -0.12, 0)));
  const curve = new THREE.CatmullRomCurve3(pts, false, "centripetal");
  if (cable) { cable.geometry.dispose(); scene.remove(cable); }
  cable = mesh(new THREE.TubeGeometry(curve, 240, 0.009, 10, false), cableMat, scene);
}

// --------------------------------------------------------------------------- API

window.setup = (o) => {
  opts = o;
  const pal = PAL[o.variant];
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(o.scale);
  renderer.setSize(o.width, o.height);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = pal.exposure;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  document.body.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(pal.fog, o.variant === "day" ? 0.016 : 0.02);
  camera = new THREE.PerspectiveCamera(o.fov, o.width / o.height, 0.1, 2000);

  sky = new THREE.Mesh(new THREE.SphereGeometry(1000, 64, 32), skyMaterial(pal));
  sky.renderOrder = -1;
  scene.add(sky);
  envScene = new THREE.Scene();
  skyEnv = new THREE.Mesh(new THREE.SphereGeometry(50, 64, 32), sky.material);
  envScene.add(skyEnv);
  pmrem = new THREE.PMREMGenerator(renderer);
  if (o.variant === "night") {
    stars = starField();
    stars.material.uniforms.px.value = o.scale;
    scene.add(stars);
    sky.material.uniforms.beltAmt.value = 0;
    sky.material.uniforms.glowAmp.value = 0.22;
    sky.material.uniforms.warmAmp.value = 0.5;
    sky.material.uniforms.discAmt.value = 0;
  }

  const ground = new THREE.Mesh(
    new THREE.CircleGeometry(1500, 96),
    new THREE.MeshStandardMaterial({ roughness: 1, map: groundTexture(pal.soil, 5) }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  sunLight = new THREE.DirectionalLight("#ffffff", 0);
  sunLight.castShadow = true;
  sunLight.shadow.mapSize.set(4096, 4096);
  Object.assign(sunLight.shadow.camera, { left: -3.5, right: 3.5, top: 3.5, bottom: -3.5, near: 1, far: 400 });
  sunLight.shadow.bias = -0.0004;
  sunLight.shadow.normalBias = 0.02;
  sunLight.shadow.radius = 3;
  sunLight.target.position.set(0, 1.8, 0);
  scene.add(sunLight, sunLight.target);
  hemi = new THREE.HemisphereLight("#9FB6D6", "#5A4A3E", 0.4);
  scene.add(hemi);

  buildTracker(o.variant);
  return true;
};

let lastEnvSun = null;

window.renderFrame = (p) => {
  const sunDir = sunVector(p.sunAz, p.sunEl);
  sky.material.uniforms.sunDir.value.copy(sunDir);

  // Lumière directe : rougeoyante près de l'horizon, plus claire en montant.
  if (opts.variant === "day") {
    const k = THREE.MathUtils.smoothstep(p.sunEl, -0.8, 6);
    sunLight.color.set("#FF8A4C").lerp(new THREE.Color("#FFD2A0"), k);
    sunLight.intensity = 1.2 + 3.2 * k;
    sunLight.position.copy(sunDir).multiplyScalar(120).add(sunLight.target.position);
    hemi.intensity = 0.7 + 0.3 * k;
  } else {
    // Pas de soleil direct : lueur d'aube basse côté est, ciel froid.
    const glowDir = sunVector(p.sunAz, 6);
    sunLight.color.set("#E08A62");
    sunLight.intensity = 1.1;
    sunLight.position.copy(glowDir).multiplyScalar(120).add(sunLight.target.position);
    hemi.color.set("#2E4170"); hemi.groundColor.set("#0B0E18"); hemi.intensity = 1.1;
    stars.material.uniforms.u.value = p.u;
  }
  ledMat.emissiveIntensity = 1.5 + 1.5 * Math.sin(2 * Math.PI * (2 * p.u));

  // Environnement PBR recalculé depuis le ciel si le soleil a bougé.
  if (!lastEnvSun || lastEnvSun.angleTo(sunDir) > 0.002) {
    if (envRT) envRT.dispose();
    envRT = pmrem.fromScene(envScene, 0, 0.1, 100);
    scene.environment = envRT.texture;
    scene.environmentIntensity = opts.variant === "day" ? 1.2 : 0.6;
    lastEnvSun = sunDir.clone();
  }

  // Cinématique : azimut et élévation du panneau, engrenages solidaires.
  yaw.rotation.y = Math.PI - p.panelAz * DEG;
  pitch.rotation.x = -p.panelEl * DEG;
  ringGear.rotation.z = yaw.rotation.y;                // la couronne tourne avec la tête
  pinion.rotation.z = -yaw.rotation.y * (72 / 14);     // le pignon fixe roule dessus
  updateCable();

  // Caméra : orbite lente en aller-retour (cos → raccord en boucle).
  const ang = (opts.camAz + opts.camSwing * Math.cos(2 * Math.PI * p.u)) * DEG;
  const dist = opts.camDist + 0.4 * Math.sin(2 * Math.PI * p.u);
  camera.position.set(Math.sin(ang) * dist, opts.camH, -Math.cos(ang) * dist);
  // décalage latéral de la cible : le suiveur au tiers, le ciel de l'autre côté
  const side = new THREE.Vector3(Math.cos(ang), 0, Math.sin(ang)).multiplyScalar(opts.lookSide);
  camera.lookAt(side.x, opts.lookH, side.z);

  renderer.render(scene, camera);

  // Sous-échantillonnage ×scale → largeur finale, dans le navigateur.
  const out = document.createElement("canvas");
  out.width = opts.width; out.height = opts.height;
  const g = out.getContext("2d");
  g.imageSmoothingEnabled = true; g.imageSmoothingQuality = "high";
  g.drawImage(renderer.domElement, 0, 0, opts.width, opts.height);
  return out.toDataURL("image/png");
};

window.ready = true;
