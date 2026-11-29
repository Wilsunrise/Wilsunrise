// Voiture (DrivAer) ou avion (NASA CRM) et lignes de courant d'un calcul OpenFOAM, rendus image par image.
// Piloté par generator/render_cfd.py : await window.setup(opts) puis window.renderFrame(t).
// Données (dossier data/, noms dans opts.files) : méta JSON, surface et lignes (voir generator/cfd/export.py).
// Repère du calcul : x dans le sens de l'air (vers l'arrière), y latéral, z vers le haut (mètres).
// opts.ground = null : pas de sol (avion en vol) ; sans reflet, sans ombre de contact.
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

// Échelle des vitesses : bleu profond (air lent, sillage), cyan, vert, jaune, rouge (air rapide).
// Elle est étalée sur la vraie plage des vitesses affichées : percentiles calculés dans buildLines.
const RAMP = ["#1a3cff", "#2484ff", "#12d4f0", "#2be07a", "#d8f03a", "#ffc21f", "#ff6a1a", "#ff1f2a"].map((c) => new THREE.Color(c));
function ramp(x, out) {
  const t = Math.min(Math.max(x, 0), 1) * (RAMP.length - 1);
  const i = Math.min(Math.floor(t), RAMP.length - 2);
  return out.copy(RAMP[i]).lerp(RAMP[i + 1], t - i);
}

let O, renderer, scene, camera, composer, bloom, cometGeo, L, BOX, BODY, DIST, TARGET;

async function bin(name) {
  return await (await fetch("data/" + name)).arrayBuffer();
}

// avion à plat pour l'image (O.level) : le calcul cabre l'avion de alpha et fait venir l'air selon x ;
// on annule ce cabré pour toute la scène (avion et lignes), autour du point de référence des moments.
// Simple changement de point de vue : l'air arrive alors par en dessous, avec l'incidence du calcul.
let LEVEL = null;
function levelXZ(x, z) {
  if (!LEVEL) return [x, z];
  const [cx, cz, c, s] = LEVEL, rx = x - cx, rz = z - cz;
  return [cx + rx * c - rz * s, cz + rx * s + rz * c];
}

function half(buf, off, n) {           // float16 → float32
  const h = new Uint16Array(buf, off, n), out = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const x = h[i], s = x & 0x8000 ? -1 : 1, e = (x >> 10) & 0x1f, m = x & 0x3ff;
    out[i] = s * (e === 0 ? m * 2 ** -24 : e === 31 ? Infinity : (1 + m / 1024) * 2 ** (e - 15));
  }
  return out;
}

// Matériau de carrosserie : couleur par sommet (pression), liseré de lumière (Fresnel) qui détache
// la silhouette, pression positive (air qui frappe l'avant) un peu émissive pour rester lisible.
// mirror : version reflétée sous le sol, transparente et estompée avec la profondeur.
function carMaterial(mirror) {
  const mat = new THREE.MeshPhysicalMaterial({
    color: 0xffffff, vertexColors: true, metalness: O.metal, roughness: O.rough,
    clearcoat: O.clearcoat ?? 1, clearcoatRoughness: O.clearcoatRough ?? 0.04, envMapIntensity: O.envCar,
    transparent: mirror, depthWrite: !mirror,
  });
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.rimColor = { value: new THREE.Color(O.rimColor) };
    sh.uniforms.rimGain = { value: O.rimGain };
    sh.uniforms.rimPow = { value: O.rimPow };
    sh.uniforms.hotGlow = { value: O.cpGlow };
    sh.uniforms.reflA = { value: mirror ? O.reflection : 1 };
    sh.uniforms.ground = { value: O.ground };
    sh.vertexShader = "attribute float hot; varying float vHot; varying float vWY;\n" + sh.vertexShader.replace(
      "#include <begin_vertex>",
      "#include <begin_vertex>\n vHot = hot; vWY = (modelMatrix * vec4(transformed, 1.0)).y;");
    sh.fragmentShader = "uniform vec3 rimColor; uniform float rimGain, rimPow, hotGlow, reflA, ground; varying float vHot; varying float vWY;\n"
      + sh.fragmentShader.replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
        float fr = pow(1.0 - clamp(abs(dot(normal, normalize(vViewPosition))), 0.0, 1.0), rimPow);
        totalEmissiveRadiance += rimColor * rimGain * fr + vColor.rgb * vHot * hotGlow;`)
      .replace("#include <dithering_fragment>", mirror
        ? "#include <dithering_fragment>\n gl_FragColor.a = reflA * exp(-(ground - vWY) * 3.0);" : "#include <dithering_fragment>");
  };
  return mat;
}

function buildCar(meta, buf) {
  const nv = (meta.body || meta.car).vertices, nf = (meta.body || meta.car).faces;
  const v = new Float32Array(buf, 0, nv * 3);
  const f = new Uint32Array(buf, nv * 12, nf * 3);
  const cp = half(buf, nv * 12 + nf * 12, nv);
  const pos = new Float32Array(nv * 3);
  for (let i = 0; i < nv; i++) {
    const [x, z] = levelXZ(v[3 * i], v[3 * i + 2]);
    pos[3 * i] = x; pos[3 * i + 1] = z; pos[3 * i + 2] = -v[3 * i + 1];
  }
  let g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  // pression : vraie carte en dégradé. Rouge-orangé seulement au point d'arrêt (Cp ≈ 1), orange, puis jaune,
  // puis retour à la teinte de la carrosserie vers Cp ≈ cpFrom ; poids plafonné (cpTint) pour rester sous le vernis.
  // Cp < 0 (aspiration) : bleu très discret.
  const col = new Float32Array(nv * 3), hot = new Float32Array(nv), c = new THREE.Color(), base = new THREE.Color(O.carColor);
  const stops = O.cpStops.map(([p, h]) => [p, new THREE.Color(h)]), cool = new THREE.Color(O.cpCold), hue = new THREE.Color();
  for (let i = 0; i < nv; i++) {
    const p = cp[i];
    if (p > O.cpFrom) {
      const t = Math.min((p - O.cpFrom) / O.cpFade, 1);   // fondu sur cpFade au-dessus de cpFrom
      let k = 1;
      while (k < stops.length - 1 && p > stops[k][0]) k++;
      const [p0, c0] = stops[k - 1], [p1, c1] = stops[k];
      hue.copy(c0).lerp(c1, Math.min(Math.max((p - p0) / (p1 - p0), 0), 1));
      const w = t * t * (3 - 2 * t);                      // entrée douce depuis la teinte de la carrosserie
      c.copy(base).lerp(hue, O.cpTint * w); hot[i] = w * (0.6 + 0.4 * Math.min(p, 1));   // légère lueur : la carte reste lisible sur le graphite
    } else {
      c.copy(base).lerp(cool, O.cpTintCold * Math.min(Math.max(-p, 0) / 1.5, 1)); hot[i] = 0;
    }
    col[3 * i] = c.r; col[3 * i + 1] = c.g; col[3 * i + 2] = c.b;
  }
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  g.setAttribute("hot", new THREE.BufferAttribute(hot, 1));
  g.setIndex(new THREE.BufferAttribute(f, 1));
  g = toCreasedNormals(g, O.crease * Math.PI / 180);
  g.computeBoundingBox();
  BODY = g;
  BOX = g.boundingBox.clone();
  const car = new THREE.Mesh(g, carMaterial(false));
  // reflet au sol : la même carrosserie, retournée sous le plan du sol
  const refl = new THREE.Mesh(g, carMaterial(true));
  refl.scale.y = -1;
  refl.position.y = 2 * O.ground;
  refl.renderOrder = -1;
  return [car, refl];
}

// Grille d'occupation de la carrosserie (pas h), dilatée de r : « cette ligne passe-t-elle près de la voiture ? »
function nearCarTest(carPos, r, h) {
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

function quantile(a, q) {
  const b = Float32Array.from(a).sort();
  return b[Math.min(b.length - 1, Math.floor(q * b.length))];
}

// Lignes suivies dans les deux sens (avion) : OpenFOAM écrit deux moitiés, vers l'amont et vers l'aval de
// la graine. On recolle chaque paire (fin de l'une à moins de `tol` m du début de l'autre, même famille) en
// une seule ligne continue. Une ligne recollée est masquée si l'une de ses moitiés l'est (hideLines).
function joinHalves(meta, P0, S0, tol = 0.2) {
  const offs0 = meta.lines.offsets, n0 = meta.lines.count, fam0 = meta.lines.family;
  const hidden0 = new Set(O.hideLines || []);
  const key = (x, y, z) => `${Math.round(x / tol)},${Math.round(y / tol)},${Math.round(z / tol)}`;
  const firsts = new Map();
  for (let l = 0; l < n0; l++) {
    const i = offs0[l];
    for (const dx of [-tol, 0, tol]) for (const dy of [-tol, 0, tol]) for (const dz of [-tol, 0, tol]) {
      const k = key(P0[3 * i] + dx, P0[3 * i + 1] + dy, P0[3 * i + 2] + dz);
      if (!firsts.has(k)) firsts.set(k, []);
      firsts.get(k).push(l);
    }
  }
  const next = new Int32Array(n0).fill(-1), prev = new Uint8Array(n0);
  for (let l = 0; l < n0; l++) {
    const i = offs0[l + 1] - 1;
    for (const m of firsts.get(key(P0[3 * i], P0[3 * i + 1], P0[3 * i + 2])) || []) {
      const j = offs0[m];
      if (m === l || prev[m] || fam0[m] !== fam0[l]) continue;
      if (Math.hypot(P0[3 * i] - P0[3 * j], P0[3 * i + 1] - P0[3 * j + 1], P0[3 * i + 2] - P0[3 * j + 2]) > tol) continue;
      next[l] = m; prev[m] = 1; break;
    }
  }
  const P = new Float32Array(P0.length), S = new Float32Array(S0.length), offs = [0], family = [], hide = [];
  let k = 0;
  for (let l = 0; l < n0; l++) {
    if (prev[l]) continue;
    let hid = false;
    for (let m = l; m >= 0; m = next[m]) {
      hid = hid || hidden0.has(m);
      for (let i = offs0[m]; i < offs0[m + 1]; i++, k++) {
        P[3 * k] = P0[3 * i]; P[3 * k + 1] = P0[3 * i + 1]; P[3 * k + 2] = P0[3 * i + 2]; S[k] = S0[i];
      }
    }
    if (hid) hide.push(offs.length - 1);
    offs.push(k); family.push(fam0[l]);
  }
  return { P, S, offs, nl: offs.length - 1, family, hide, joined: n0 - (offs.length - 1) };
}

function buildLines(meta, buf, carRaw) {
  let np = meta.lines.points, offs = meta.lines.offsets, nl = meta.lines.count;
  let P = new Float32Array(buf, 0, np * 3);
  let S = half(buf, np * 12, np);
  let joined = 0;
  if (O.joinHalves && meta.lines.family) {
    const J = joinHalves(meta, P, S);
    ({ P, S, offs, nl } = J);
    meta.lines.family = J.family;
    O.hideLines = J.hide;
    joined = J.joined;
  }
  // on garde les lignes qui passent près de la carrosserie (et une sur `every`)
  const near = O.nearCar > 0 ? nearCarTest(carRaw, O.nearCar, O.nearGrid ?? 0.05) : () => true;
  const sideCut = O.sideCut ?? Infinity;
  const keep = [], hidden = new Set(O.hideLines || []);   // hideLines : lignes écartées par render_cfd.py
  for (let l = 0; l < nl; l++) {
    if (l % O.every !== 0 || hidden.has(l)) continue;
    let ok = false, ySum = 0;
    for (let i = offs[l]; i < offs[l + 1] && !ok; i += 2) ok = near(P[3 * i], P[3 * i + 1], P[3 * i + 2]);
    for (let i = offs[l]; i < offs[l + 1]; i++) ySum += P[3 * i + 1];
    // flanc côté caméra (y > sideCut en moyenne) : laissé libre pour que la carrosserie se lise
    if (ok && ySum / (offs[l + 1] - offs[l]) <= sideCut) keep.push(l);
  }
  // fenêtre d'affichage (avion) : les lignes, suivies dans les deux sens, partent de l'entrée du domaine ;
  // on les montre de `lead` mètres devant le nez (lignes du bout d'aile : `tipLead` mètres devant le bord
  // d'attaque du bout d'aile, sinon elles forment un faisceau serré) jusqu'à `trail` mètres derrière l'avion,
  // avec un fondu sur `fade` mètres aux deux extrémités. vis[i] : poids d'affichage de chaque point (1 = plein).
  const start = new Int32Array(nl + 1), end = new Int32Array(nl + 1), vis = new Float32Array(np).fill(1);
  for (let l = 0; l < nl; l++) { start[l] = offs[l]; end[l] = offs[l + 1]; }
  const fam = meta.lines.family, names = meta.lines.families || [];
  const tipFam = new Set((O.tipFamilies || []).map((n) => names.indexOf(n)));
  const isTip = (l) => !!fam && tipFam.has(fam[l]);
  if (O.lead != null && meta.case) {
    const xNose = meta.case.bbox[0][0] - O.lead, xTip = meta.case.landmarks.tip_le[0] - O.tipLead;
    const xTo = meta.case.bbox[1][0] + O.trail;
    const len = (i) => Math.hypot(P[3 * i] - P[3 * i - 3], P[3 * i + 1] - P[3 * i - 2], P[3 * i + 2] - P[3 * i - 1]);
    for (const l of keep) {
      const xFrom = isTip(l) ? xTip : xNose;
      let i = offs[l];
      while (i < offs[l + 1] - 2 && P[3 * i] < xFrom) i++;
      start[l] = i;
      let e = offs[l + 1];
      while (e > i + 2 && P[3 * (e - 1)] > xTo) e--;
      end[l] = e;
      let s = 0;
      for (let j = start[l]; j < end[l] && s <= O.fade; j++) {          // fondu d'entrée
        if (j > start[l]) s += len(j);
        vis[j] = Math.min(s / O.fade, 1) ** 1.5;
      }
      s = 0;
      for (let j = end[l] - 1; j > start[l] && s <= O.fade; j--) {      // fondu de sortie
        vis[j] = Math.min(vis[j], Math.min(s / O.fade, 1) ** 1.5);
        s += len(j);
      }
    }
  }
  let nseg = 0;
  for (const l of keep) nseg += end[l] - start[l] - 1;
  const seg = new Float32Array(nseg * 6);
  const speedA = new Float32Array(nseg * 2), tauA = new Float32Array(nseg * 2), phase = new Float32Array(nseg);
  const visA = new Float32Array(nseg * 2), tipA = new Uint8Array(nseg);
  let k = 0;
  keep.forEach((l, n) => {
    let tau = 0;
    const ph = (n * 0.618034) % 1;                       // décalage par ligne : comètes jamais alignées
    for (let i = start[l]; i < end[l] - 1; i++) {
      const a = i, b = i + 1;
      const ds = Math.hypot(P[3 * b] - P[3 * a], P[3 * b + 1] - P[3 * a + 1], P[3 * b + 2] - P[3 * a + 2]);
      const t1 = tau + ds / Math.max(0.5 * (S[a] + S[b]), 0.05);   // temps de transit × U∞ (m)
      const [xa, za] = levelXZ(P[3 * a], P[3 * a + 2]), [xb, zb] = levelXZ(P[3 * b], P[3 * b + 2]);
      seg.set([xa, za, -P[3 * a + 1], xb, zb, -P[3 * b + 1]], 6 * k);
      speedA[2 * k] = S[a]; speedA[2 * k + 1] = S[b];
      visA[2 * k] = vis[a]; visA[2 * k + 1] = vis[b]; tipA[k] = isTip(l) ? 1 : 0;
      tauA[2 * k] = tau; tauA[2 * k + 1] = t1;
      phase[k] = ph;
      tau = t1; k++;
    }
  });
  // échelle de couleur étalée sur les percentiles des vitesses affichées (O.pKnots, du plus lent au plus
  // rapide) : chaque nœud tombe sur un palier régulier de l'échelle, l'ordre des vitesses est conservé.
  const q = O.pKnots.map((p) => quantile(speedA, p));
  const level = (s) => {
    if (s <= q[0]) return 0;
    for (let i = 1; i < q.length; i++) if (s < q[i]) return (i - 1 + (s - q[i - 1]) / (q[i] - q[i - 1])) / (q.length - 1);
    return 1;
  };
  const hue = new Float32Array(nseg * 6), base = new Float32Array(nseg * 6), c = new THREE.Color();
  for (let j = 0; j < 2 * nseg; j++) {
    ramp(level(speedA[j]), c).multiplyScalar(visA[j]);
    hue.set([c.r, c.g, c.b], 3 * j);
    base.set([c.r * O.lineBase, c.g * O.lineBase, c.b * O.lineBase], 3 * j);
  }
  const make = (colors, width, opacity, additive) => {   // additive : couche des comètes, noir = invisible
    const g = new LineSegmentsGeometry();
    g.setPositions(seg);
    g.setColors(colors);
    const m = new LineMaterial({ vertexColors: true, linewidth: width * O.scale, transparent: true, opacity,
                                 depthWrite: false, worldUnits: false });
    if (additive) {                                       // max : les bouts arrondis qui se chevauchent ne s'additionnent pas
      m.blending = THREE.CustomBlending;
      m.blendEquation = THREE.MaxEquation;
    }
    m.resolution.set(O.width * O.scale, O.height * O.scale);
    return [new LineSegments2(g, m), g];
  };
  // base fine et discrète, puis comètes par-dessus
  const [baseLines] = make(base, O.lineWidth, O.lineOpacity, false);
  const [comets, cg] = make(new Float32Array(nseg * 6), O.cometWidth, 1, true);
  comets.renderOrder = 2;
  L = { nseg, tauA, phase, hue, colors: new Float32Array(nseg * 6), kept: keep.length, q, seg, vis: visA, tip: tipA, joined, nl };
  return [baseLines, comets, cg];
}

function updateComets(u) {
  // u ∈ [0, 1) : instant dans la boucle. Le motif avance de cometCycles périodes (entier) par boucle :
  // l'image u = 1 est l'image u = 0. Le motif est réglé en temps de transit, donc chaque comète file
  // à la vitesse locale de l'air (rapide au-dessus du toit, lente dans le sillage).
  const col = L.colors, hue = L.hue, lam = O.cometSpacing, tail = O.cometTail, k = O.cometCycles;
  const gain = O.cometGain, wh = O.cometWhite;
  for (let s = 0; s < L.nseg; s++) {
    for (let e = 0; e < 2; e++) {
      const j = 2 * s + e;
      let f = k * u - L.tauA[j] / lam + L.phase[s];      // distance derrière la tête, en périodes
      f -= Math.floor(f);
      const head = Math.min(f / 0.012, 1);                // tête nette, sans débord vers l'aval
      const a = head * Math.exp(-f / tail) * gain;
      const w = wh * Math.exp(-f / (0.25 * tail));        // cœur un peu blanc
      col[3 * j] = (hue[3 * j] * (1 - w) + w) * a;
      col[3 * j + 1] = (hue[3 * j + 1] * (1 - w) + w) * a;
      col[3 * j + 2] = (hue[3 * j + 2] * (1 - w) + w) * a;
    }
  }
  const a1 = cometGeo.attributes.instanceColorStart.data;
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
  const F = O.files || { meta: "cfd.json", body: "cfd-car.bin", lines: "cfd-lines.bin" };
  const meta = await (await fetch("data/" + F.meta)).json();
  const [carBuf, lineBuf] = await Promise.all([bin(F.body), bin(F.lines)]);
  const nBody = (meta.body || meta.car).vertices;
  if (O.level && meta.case && meta.case.alpha_deg) {
    const a = meta.case.alpha_deg * Math.PI / 180;   // rotation (x, z) de +alpha : le nez redescend
    LEVEL = [meta.case.mrc[0], meta.case.mrc[2], Math.cos(a), Math.sin(a)];
  }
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
  scene.environment = pm.fromScene(studio(), O.envBlur).texture;   // flou : reflets diffus, jamais brûlés
  scene.environmentIntensity = O.env;

  const [car, refl] = buildCar(meta, carBuf);
  scene.add(car);
  const [baseLines, comets, cg] = buildLines(meta, lineBuf, new Float32Array(carBuf, 0, nBody * 3));
  cometGeo = cg;
  scene.add(baseLines, comets);
  if (O.ground !== null) { scene.add(refl); addGround(); }

  const key = new THREE.DirectionalLight(0xffffff, O.key);
  key.position.set(-3, 6, 4);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x9fc4ff, O.rim);
  rim.position.set(6, 2.5, -5);
  scene.add(rim);
  if (O.under) {                                          // avion : appoint doux par en dessous (dessous des ailes)
    const under = new THREE.DirectionalLight(0xdfe8ff, O.under);
    under.position.set(...O.underPos);
    scene.add(under);
  }

  camera = new THREE.PerspectiveCamera(O.fov, O.width / O.height, O.near ?? 0.1, O.far ?? 200);
  composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  bloom = new UnrealBloomPass(new THREE.Vector2(O.width * O.scale, O.height * O.scale), O.bloom, O.bloomRadius, O.bloomThreshold);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
  // distance fixe : la voiture occupe en moyenne `fill` de la largeur aux deux bouts de l'orbite
  DIST = Math.sqrt(fitDist(O.camAz - O.camSwing) * fitDist(O.camAz + O.camSwing));
  // avion : lumière directe en plus du studio (une principale de face haute, une de contre froide)
  key.position.set(...(O.keyPos || [-3, 6, 4]));
  rim.position.set(...(O.rimPos || [6, 2.5, -5]));
  window.meta = meta;
  return { lines: L.nseg, kept: L.kept, total: L.nl, joined: L.joined, verts: nBody, q: L.q,
           dist: DIST, fill: [carWidth(O.camAz - O.camSwing, DIST), carWidth(O.camAz, DIST), carWidth(O.camAz + O.camSwing, DIST)] };
};

// sol, ombre de contact (voiture seulement)
function addGround() {
  // sol : très sombre, légère tache de lumière sous la voiture (dégradé radial)
  const fl = new THREE.Mesh(new THREE.CircleGeometry(30, 96), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: { c: { value: new THREE.Color(O.floor) }, r: { value: O.floorRadius } },
    vertexShader: "varying vec2 p; void main(){ p = position.xy; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "uniform vec3 c; uniform float r; varying vec2 p; void main(){ float a = exp(-dot(p,p)/(r*r)); gl_FragColor = vec4(c, a * 0.85); }",
  }));
  fl.rotation.x = -Math.PI / 2;
  fl.position.set(1.6, O.ground - 0.001, 0);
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
  sh.position.set(1.59, O.ground + 0.001, 0);
  scene.add(sh);
}

function place(azDeg, dist, elDeg = O.camEl) {
  const az = azDeg * Math.PI / 180, el = elDeg * Math.PI / 180;
  const t = new THREE.Vector3(...(TARGET || O.target));
  camera.position.set(t.x + dist * Math.cos(el) * Math.cos(az), t.y + dist * Math.sin(el),
                      t.z + dist * Math.cos(el) * Math.sin(az));
  camera.lookAt(t);
  camera.updateMatrixWorld();
}

// part de la largeur de l'image occupée par la carrosserie : coins de sa boîte englobante (voiture) ou,
// avec fitVerts, un sommet sur 40 de la surface (avion : la boîte surestime l'aile en flèche)
function carWidth(azDeg, dist, elDeg = O.camEl) {
  place(azDeg, dist, elDeg);
  let lo = Infinity, hi = -Infinity;
  const v = new THREE.Vector3();
  if (O.fitVerts) {
    const a = BODY.attributes.position.array;
    for (let i = 0; i < a.length; i += 3 * 40) {
      v.set(a[i], a[i + 1], a[i + 2]).project(camera);
      lo = Math.min(lo, v.x); hi = Math.max(hi, v.x);
    }
    return (hi - lo) / 2;
  }
  for (let i = 0; i < 8; i++) {
    v.set(i & 1 ? BOX.max.x : BOX.min.x, i & 2 ? BOX.max.y : BOX.min.y, i & 4 ? BOX.max.z : BOX.min.z).project(camera);
    lo = Math.min(lo, v.x); hi = Math.max(hi, v.x);
  }
  return (hi - lo) / 2;
}

function fitDist(azDeg, elDeg = O.camEl, fill = O.fill) {
  let d = O.distGuess ?? 8;
  for (let i = 0; i < 6; i++) d *= carWidth(azDeg, d, elDeg) / fill;
  return d;
}

// cadrage automatique (avion) : la distance et la cible sont ajustées pour que l'avion occupe `fill` de la
// largeur, centré, sauf si les lignes du tourbillon (poids > 0,3) sortiraient du cadre : elles restent dans
// 94 % de la largeur et 90 % de la hauteur, quitte à reculer la caméra.
function framePoints() {
  if (L.frame) return L.frame;
  const body = [], vortex = [], a = BODY.attributes.position.array;
  for (let i = 0; i < a.length; i += 3 * 40) body.push(new THREE.Vector3(a[i], a[i + 1], a[i + 2]));
  for (let k = 0; k < L.nseg; k += 3) {
    if (L.tip[k] && L.vis[2 * k] > 0.3) vortex.push(new THREE.Vector3(L.seg[6 * k], L.seg[6 * k + 1], L.seg[6 * k + 2]));
  }
  return (L.frame = { body, vortex });
}

function fitFrame(az, el, fill) {
  const { body, vortex } = framePoints(), v = new THREE.Vector3();
  const box = (pts) => {
    const b = [Infinity, -Infinity, Infinity, -Infinity];
    for (const p of pts) { v.copy(p).project(camera); b[0] = Math.min(b[0], v.x); b[1] = Math.max(b[1], v.x); b[2] = Math.min(b[2], v.y); b[3] = Math.max(b[3], v.y); }
    return b;
  };
  const tv = Math.tan(O.fov * Math.PI / 360), th = tv * O.width / O.height;
  let d = O.distGuess ?? 8;
  TARGET = [...O.target];
  for (let it = 0; it < 12; it++) {
    place(az, d, el);
    const b = box(body), w = vortex.length ? box(vortex) : b;
    const u = [Math.min(b[0], w[0]), Math.max(b[1], w[1]), Math.min(b[2], w[2]), Math.max(b[3], w[3])];
    const s = Math.max((b[1] - b[0]) / 2 / fill, (u[1] - u[0]) / 2 / 0.94, (u[3] - u[2]) / 2 / 0.90);
    const cx = (u[0] + u[1]) / 2, cy = (u[2] + u[3]) / 2;
    const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
    const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
    const t = new THREE.Vector3(...TARGET).addScaledVector(right, cx * d * th).addScaledVector(up, cy * d * tv);
    TARGET = [t.x, t.y, t.z];
    d *= s;
  }
  return d;
}

// position de la caméra à l'instant u : orbite en aller-retour (cosinus, adoucie aux deux bouts) en azimut
// et, si camElSwing, en élévation ; avec fitEach, la distance est recalculée pour que l'avion occupe
// fill (+ fillSwing · cos) de la largeur
function view(u) {
  const c = Math.cos(2 * Math.PI * u), s2 = Math.sin(2 * Math.PI * u) ** 2;
  const az = O.camAz + O.camSwing * c, el = O.camEl + (O.camElSwing || 0) * c + (O.camElMid || 0) * s2;
  if (O.fitEach) return [az, fitFrame(az, el, O.fill + (O.fillSwing || 0) * c), el];
  return [az, DIST, el];
}

// vérification : boîte (coordonnées normalisées, −1 à 1) des lignes affichées (poids > 0,3) et de l'avion
window.bounds = (u) => {
  place(...view(u));
  const box = () => [Infinity, -Infinity, Infinity, -Infinity], v = new THREE.Vector3();
  const add = (b, x, y, z) => { v.set(x, y, z).project(camera); b[0] = Math.min(b[0], v.x); b[1] = Math.max(b[1], v.x); b[2] = Math.min(b[2], v.y); b[3] = Math.max(b[3], v.y); };
  const lines = box(), body = box(), vortex = box(), seg = L.seg;
  for (let j = 0; j < 2 * L.nseg; j += 3) {
    if (L.vis[j] <= 0.3) continue;
    add(lines, seg[3 * j], seg[3 * j + 1], seg[3 * j + 2]);
    if (L.tip[j >> 1]) add(vortex, seg[3 * j], seg[3 * j + 1], seg[3 * j + 2]);
  }
  const a = BODY.attributes.position.array;
  for (let i = 0; i < a.length; i += 3 * 20) add(body, a[i], a[i + 1], a[i + 2]);
  return { lines, body, vortex, view: view(u) };
};

window.renderFrame = (u) => {
  place(...view(u));
  updateComets(u);
  composer.render();
  return renderer.domElement.toDataURL("image/png");
};

window.ready = true;
