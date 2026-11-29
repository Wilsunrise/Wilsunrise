// Voiture (DrivAer) et lignes de courant d'un calcul OpenFOAM, rendues image par image.
// Piloté par generator/render_cfd.py : await window.setup(opts) puis window.renderFrame(t).
// Données (dossier data/) : cfd.json, cfd-car.bin, cfd-lines.bin (voir generator/cfd/export.py).
// Repère du calcul : x vers l'arrière de la voiture, y latéral, z vers le haut (mètres).
// Repère three.js : Y vers le haut ; on passe de (x, y, z) à (x, z, −y).

import * as THREE from "three";
import { toCreasedNormals } from "three/addons/utils/BufferGeometryUtils.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

// Échelle des vitesses : bleu, cyan, vert, jaune, rouge (|U|/U∞ de 0,2 à 1,25).
const RAMP = ["#1f4fff", "#16c8f0", "#2fe07a", "#ffd630", "#ff3b2a"].map((c) => new THREE.Color(c));
function ramp(x, out) {
  const t = Math.min(Math.max(x, 0), 1) * (RAMP.length - 1);
  const i = Math.min(Math.floor(t), RAMP.length - 2);
  return out.copy(RAMP[i]).lerp(RAMP[i + 1], t - i);
}

let O, renderer, scene, camera, composer, bloom, lineGeo, lineMat, L;

async function bin(name) {
  return await (await fetch("data/" + name)).arrayBuffer();
}

function half(buf, off, n) {           // float16 → float32
  const h = new Uint16Array(buf, off, n), out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const x = h[i], s = x & 0x8000 ? -1 : 1, e = (x >> 10) & 0x1f, m = x & 0x3ff;
    out[i] = s * (e === 0 ? m * 2 ** -24 : e === 31 ? Infinity : (1 + m / 1024) * 2 ** (e - 15));
  }
  return out;
}

function buildCar(meta, buf) {
  const nv = meta.car.vertices, nf = meta.car.faces;
  const v = new Float32Array(buf, 0, nv * 3);
  const f = new Uint32Array(buf, nv * 12, nf * 3);
  const cp = half(buf, nv * 12 + nf * 12, nv);
  const pos = new Float32Array(nv * 3);
  for (let i = 0; i < nv; i++) { pos[3 * i] = v[3 * i]; pos[3 * i + 1] = v[3 * i + 2]; pos[3 * i + 2] = -v[3 * i + 1]; }
  let g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  // pression en reflet discret : teinte de la surface selon Cp (−1 bleu … +1 rouge), très faible
  const col = new Float32Array(nv * 3), c = new THREE.Color(), base = new THREE.Color(O.carColor);
  for (let i = 0; i < nv; i++) {
    ramp((cp[i] + 1.0) / 2.0, c);
    c.lerp(base, 1 - O.cpTint);
    col[3 * i] = c.r; col[3 * i + 1] = c.g; col[3 * i + 2] = c.b;
  }
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  g.setIndex(new THREE.BufferAttribute(f, 1));
  g = toCreasedNormals(g, O.crease * Math.PI / 180);
  const mat = new THREE.MeshPhysicalMaterial({
    color: 0xffffff, vertexColors: true, metalness: O.metal, roughness: O.rough,
    clearcoat: 1, clearcoatRoughness: 0.04, envMapIntensity: O.envCar,
  });
  return new THREE.Mesh(g, mat);
}

// Grille d'occupation de la carrosserie (pas h), dilatée de r : « cette ligne passe-t-elle près de la voiture ? »
function nearCarTest(carPos, r, h = 0.05) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < carPos.length; i += 3) for (let c = 0; c < 3; c++) {
    lo[c] = Math.min(lo[c], carPos[i + c] - r); hi[c] = Math.max(hi[c], carPos[i + c] + r);
  }
  const n = lo.map((l, c) => Math.ceil((hi[c] - l) / h) + 1);
  const g = new Uint8Array(n[0] * n[1] * n[2]), k = Math.ceil(r / h);
  for (let i = 0; i < carPos.length; i += 3) {
    const ix = Math.round((carPos[i] - lo[0]) / h), iy = Math.round((carPos[i + 1] - lo[1]) / h), iz = Math.round((carPos[i + 2] - lo[2]) / h);
    for (let a = -k; a <= k; a++) for (let b = -k; b <= k; b++) for (let c = -k; c <= k; c++) {
      if (a * a + b * b + c * c > k * k) continue;
      const x = ix + a, y = iy + b, z = iz + c;
      if (x >= 0 && y >= 0 && z >= 0 && x < n[0] && y < n[1] && z < n[2]) g[(x * n[1] + y) * n[2] + z] = 1;
    }
  }
  return (x, y, z) => {
    const ix = Math.round((x - lo[0]) / h), iy = Math.round((y - lo[1]) / h), iz = Math.round((z - lo[2]) / h);
    return ix >= 0 && iy >= 0 && iz >= 0 && ix < n[0] && iy < n[1] && iz < n[2] && g[(ix * n[1] + iy) * n[2] + iz] === 1;
  };
}

function buildLines(meta, buf, carRaw) {
  const np = meta.lines.points, offs = meta.lines.offsets, nl = meta.lines.count;
  const P = new Float32Array(buf, 0, np * 3);
  const S = half(buf, np * 12, np);
  // on garde les lignes qui passent près de la carrosserie (et une sur `every`)
  const near = nearCarTest(carRaw, O.nearCar);
  const keep = [];
  for (let l = 0; l < nl; l++) {
    if (l % O.every !== 0) continue;
    let ok = false, ySum = 0;
    for (let i = offs[l]; i < offs[l + 1] && !ok; i += 2) ok = near(P[3 * i], P[3 * i + 1], P[3 * i + 2]);
    for (let i = offs[l]; i < offs[l + 1]; i++) ySum += P[3 * i + 1];
    // flanc côté caméra (y > sideCut en moyenne) : laissé libre pour que la carrosserie se lise
    if (ok && ySum / (offs[l + 1] - offs[l]) <= O.sideCut) keep.push(l);
  }
  let nseg = 0;
  for (const l of keep) nseg += offs[l + 1] - offs[l] - 1;
  const seg = new Float32Array(nseg * 6);
  const speedA = new Float32Array(nseg * 2), tauA = new Float32Array(nseg * 2), phase = new Float32Array(nseg);
  const pulsed = new Uint8Array(nseg);
  let k = 0;
  for (const l of keep) {
    let tau = 0;
    const ph = ((l * 0.618034) % 1);                   // décalage par ligne : pas d'impulsions alignées
    const on = keep.indexOf(l) % O.pulseEvery === 0 ? 1 : 0;   // une ligne sur pulseEvery porte des impulsions
    for (let i = offs[l]; i < offs[l + 1] - 1; i++) {
      const a = i, b = i + 1;
      const ds = Math.hypot(P[3 * b] - P[3 * a], P[3 * b + 1] - P[3 * a + 1], P[3 * b + 2] - P[3 * a + 2]);
      const t1 = tau + ds / Math.max(0.5 * (S[a] + S[b]), 0.05);   // temps de transit × U∞ (m)
      seg.set([P[3 * a], P[3 * a + 2], -P[3 * a + 1], P[3 * b], P[3 * b + 2], -P[3 * b + 1]], 6 * k);
      speedA[2 * k] = S[a]; speedA[2 * k + 1] = S[b];
      tauA[2 * k] = tau; tauA[2 * k + 1] = t1;
      phase[k] = ph; pulsed[k] = on;
      tau = t1; k++;
    }
  }
  const g = new LineSegmentsGeometry();
  g.setPositions(seg);
  g.setColors(new Float32Array(nseg * 6));
  const m = new LineMaterial({ vertexColors: true, linewidth: O.lineWidth * O.scale, transparent: true,
                               opacity: O.lineOpacity, depthWrite: false, worldUnits: false,
                               blending: O.additive ? THREE.AdditiveBlending : THREE.NormalBlending });
  m.resolution.set(O.width * O.scale, O.height * O.scale);
  L = { nseg, speedA, tauA, phase, pulsed, colors: new Float32Array(nseg * 6), kept: keep.length };
  return [new LineSegments2(g, m), g, m];
}

function updatePulses(u) {
  // u ∈ [0, 1) : instant dans la boucle ; impulsions périodiques (k cycles par boucle)
  const c = new THREE.Color(), col = L.colors;
  const lam = O.pulseSpacing, w = O.pulseWidth, k = O.pulseCycles;
  for (let s = 0; s < L.nseg; s++) {
    for (let e = 0; e < 2; e++) {
      const j = 2 * s + e;
      let x = L.tauA[j] / lam - k * u + L.phase[s];
      x -= Math.floor(x);
      const d = (x - 0.5) / w;
      const pulse = L.pulsed[s] ? Math.exp(-d * d) : 0;
      ramp((L.speedA[j] - O.vMin) / (O.vMax - O.vMin), c);
      const g = O.lineBase + O.pulseGain * pulse;
      const wh = O.pulseWhite * pulse;                  // cœur de l'impulsion un peu plus blanc
      col[6 * s + 3 * e] = (c.r * (1 - wh) + wh) * g;
      col[6 * s + 3 * e + 1] = (c.g * (1 - wh) + wh) * g;
      col[6 * s + 3 * e + 2] = (c.b * (1 - wh) + wh) * g;
    }
  }
  const a1 = lineGeo.attributes.instanceColorStart.data;
  a1.array.set(col); a1.needsUpdate = true;
}

// Fond : dégradé radial très sombre, un peu plus clair derrière la voiture pour détacher sa silhouette.
function backdrop() {
  const c = document.createElement("canvas");
  c.width = 1024; c.height = 384;
  const g = c.getContext("2d");
  const gr = g.createRadialGradient(512 * O.glowX, 384 * O.glowY, 10, 512 * O.glowX, 384 * O.glowY, 560);
  gr.addColorStop(0, O.glow); gr.addColorStop(1, O.bg);
  g.fillStyle = gr; g.fillRect(0, 0, 1024, 384);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// Studio pour les reflets : fond noir, trois bandes lumineuses longues (au-dessus, côté, arrière),
// comme les boîtes à lumière d'un studio photo automobile. Reflets en traits nets, pas en taches.
function studio() {
  const s = new THREE.Scene();
  s.background = new THREE.Color("#000000");
  const strip = (w, h, x, y, z, rx, ry, i, col = "#ffffff") => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(col).multiplyScalar(i), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.rotation.set(rx, ry, 0); s.add(m);
  };
  strip(14, 3.0, 1.5, 7, 0, Math.PI / 2, 0, O.stripTop);            // bande longue au plafond (capot, toit)
  strip(14, 0.6, 1.5, 3.2, -7, 0, 0, O.stripSide);                  // bande latérale haute, côté caméra
  strip(16, 1.4, 1.5, -0.6, -6, -0.35, 0, O.stripLow);              // bande basse : trait de reflet sur le flanc
  strip(0.8, 5, -7, 3, 0, 0, Math.PI / 2, O.stripSide * 0.6, "#cfe0ff");   // bande froide à l'avant
  return s;
}

window.setup = async (opts) => {
  O = opts;
  const meta = await (await fetch("data/cfd.json")).json();
  const [carBuf, lineBuf] = await Promise.all([bin("cfd-car.bin"), bin("cfd-lines.bin")]);
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(O.scale);
  renderer.setSize(O.width, O.height);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = O.exposure;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.appendChild(renderer.domElement);
  scene = new THREE.Scene();
  scene.background = backdrop();
  const pm = new THREE.PMREMGenerator(renderer);
  scene.environment = pm.fromScene(studio(), 0.02).texture;
  scene.environmentIntensity = O.env;

  const car = buildCar(meta, carBuf);
  scene.add(car);
  const [lines, g, m] = buildLines(meta, lineBuf, new Float32Array(carBuf, 0, meta.car.vertices * 3));
  lineGeo = g; lineMat = m;
  scene.add(lines);

  // sol : très sombre, légère tache de lumière sous la voiture (dégradé radial)
  const fl = new THREE.Mesh(new THREE.CircleGeometry(30, 96), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: { c: { value: new THREE.Color(O.floor) }, r: { value: O.floorRadius } },
    vertexShader: "varying vec2 p; void main(){ p = position.xy; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "uniform vec3 c; uniform float r; varying vec2 p; void main(){ float a = exp(-dot(p,p)/(r*r)); gl_FragColor = vec4(c, a); }",
  }));
  fl.rotation.x = -Math.PI / 2;
  fl.position.set(1.6, -0.318, 0);
  scene.add(fl);

  // ombre de contact : ellipse sombre et floue sous la caisse (la voiture ne flotte pas)
  const sh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: { a: { value: O.shadow } },
    vertexShader: "varying vec2 p; void main(){ p = position.xy * 2.; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "uniform float a; varying vec2 p; void main(){ float d = dot(p,p); gl_FragColor = vec4(0.,0.,0., a*exp(-3.*d)); }",
  }));
  sh.rotation.x = -Math.PI / 2;
  sh.scale.set(5.6, 2.6, 1);
  sh.position.set(1.59, -0.316, 0);
  scene.add(sh);

  const key = new THREE.DirectionalLight(0xffffff, O.key);
  key.position.set(-3, 6, 4);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x9fc4ff, O.rim);
  rim.position.set(6, 2.5, -5);
  scene.add(rim);

  camera = new THREE.PerspectiveCamera(O.fov, O.width / O.height, 0.1, 200);
  composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  bloom = new UnrealBloomPass(new THREE.Vector2(O.width * O.scale, O.height * O.scale), O.bloom, O.bloomRadius, O.bloomThreshold);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
  window.meta = meta;
  return { lines: L.nseg, kept: L.kept, total: meta.lines.count, verts: meta.car.vertices };
};

window.renderFrame = (u) => {
  // orbite lente en aller-retour (cosinus) : la boucle raccorde exactement
  const az = (O.camAz + O.camSwing * Math.cos(2 * Math.PI * u)) * Math.PI / 180;
  const el = O.camEl * Math.PI / 180;
  const t = new THREE.Vector3(...O.target);
  camera.position.set(t.x + O.camDist * Math.cos(el) * Math.cos(az), t.y + O.camDist * Math.sin(el),
                      t.z + O.camDist * Math.cos(el) * Math.sin(az));
  camera.lookAt(t);
  updatePulses(u);
  composer.render();
  return renderer.domElement.toDataURL("image/png");
};

window.ready = true;
