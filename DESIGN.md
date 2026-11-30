# DESIGN.md — direction artistique du profil Wilsunrise

Thème : **sunrise**. Direction retenue et figée : **Épure**.

Depuis le 29.11.2026, le haut du profil est un fil continu de rendus d'écoulement sur fond nuit : la bannière (le nom pris dans un écoulement calculé), puis la voiture, puis l'avion. Ce fond est le même en mode clair et en mode sombre.

Les palettes jour et nuit ci-dessous, le dessin technique (soleil coté, cartouche, étoiles) et les motifs de la section 4 restent la référence des cartes et des générateurs qui ne sont plus affichés.

## 1. Principe

**Bannière (depuis le 29.11.2026).** Le nom, « Wilson Sevou », est un obstacle dans un vrai écoulement 2D, calculé : une centaine de lignes de courant le contournent de gauche à droite et se troublent dans son sillage, colorées par la vitesse avec l'échelle de la voiture. Fond, échelle et comètes sont ceux des rendus CFD : la bannière s'enchaîne sans couture avec la voiture. Détail en section 13.

**Ancien principe (cartes, générateurs retirés).** Le profil était un dessin technique au lever du jour :

- un trait fin et un fond papier ;
- le soleil est dessiné comme une pièce cotée : des cercles concentriques comme des lignes de niveau, une grille de construction en pointillés, une cote sous l'horizon ;
- chaque image porte un cartouche, comme une feuille de plan (`WILSUNRISE / 01`) ;
- la nuit, la scène est la même : le soleil est sous l'horizon, ses arcs dépassent à peine, l'horizon devient une ligne orange et une lueur monte du bas du ciel.

Le profil montre le métier visé : la **simulation numérique** (mécanique des fluides, thermique). Les données affichées sont vraies : la simulation est réellement calculée chaque nuit, et sa légende dit comment. Aucun lieu n'est affiché. Le dessin en traits fins sur fond uni garde le tout lisible.

## 2. Palettes

Les rapports de contraste suivent la norme WCAG 2.x et ont été calculés. Ils sont donnés sur le fond de GitHub et sur le fond propre des images.

### Jour

| Rôle | Hex | sur `#FFFFFF` | sur `#FBF6EF` | Usage |
|---|---|---|---|---|
| paper | `#FBF6EF` | — | — | fond des cartes et de la bannière |
| ink | `#1C1F26` | 16.5 | 15.3 | titres, texte principal, horizon |
| muted | `#5B6170` | 6.2 | 5.8 | texte secondaire, cotes |
| sun | `#E2551B` | 3.8 | 3.5 | soleil, formes, barres (jamais du texte) |
| sun-text | `#B23E0E` | 5.9 | 5.4 | texte d'accent, cartouche |
| rose | `#B8395F` | 5.5 | 5.2 | 2ᵉ série de données |
| sky | `#2D5FA8` | 6.3 | 5.9 | 3ᵉ série de données |
| line | `#C9BBAA` | 1.9 | 1.8 | grille, construction, bord (décoratif) |

### Nuit

| Rôle | Hex | sur `#0D1117` | sur `#0A0F1E` | Usage |
|---|---|---|---|---|
| night | `#0A0F1E` | — | — | fond des cartes et de la bannière |
| ink | `#E8ECF2` | 16.0 | 16.1 | titres, texte principal |
| muted | `#8F9AAD` | 6.7 | 6.7 | texte secondaire, cotes |
| sun | `#F59A4A` | 8.7 | 8.7 | horizon, arcs, barres |
| sun-text | `#F7AE6B` | 10.1 | 10.2 | texte d'accent, cartouche |
| rose | `#E58AA6` | 7.7 | 7.7 | 2ᵉ série |
| sky | `#86A8E7` | 7.9 | 8.0 | 3ᵉ série |
| star | `#F3E7C9` | 15.4 | 15.5 | étoiles |
| line | `#2C3752` | 1.6 | 1.6 | grille, construction, bord |

### Bannière et rendus CFD (version unique, clair comme sombre)

| Rôle | Hex | Contraste | Usage |
|---|---|---|---|
| fond, haut | `#0F1626` | — | bleu nuit, halo des rendus CFD |
| fond, bas | `#03050A` | — | noir des rendus CFD, bord commun avec la voiture |
| nom | `#F2EEE6` | 15,6 à 17,6 | blanc cassé |
| sous-titre | `#B4BDCC` | 9,5 à 10,8 | |
| vitesse | `#1a3cff` → `#2484ff` → `#12d4f0` → `#2be07a` → `#d8f03a` → `#ffc21f` → `#ff6a1a` → `#ff1f2a` | — | lignes de courant, du plus lent au plus rapide (`scene.js`) |

Contrastes mesurés sur les deux extrémités du fond.

Ancien ciel de nuit (bannière retirée), du haut vers l'horizon : `#0A0F1E` → `#121A33` (55 %) → `#3A2A3A` (à l'horizon). Sous l'horizon, le fond est `#0A0F1E` uni. Une lueur radiale `sun` à 22 % d'opacité, centrée sur le soleil, chauffe le bas du ciel.

### Règles

- Le texte utilise seulement `ink`, `muted` et `sun-text`, toujours avec un contraste d'au moins 4,5:1.
- Les formes porteuses d'information ont un contraste d'au moins 3:1. `line` reste purement décoratif.
- Une carte utilise au plus 3 couleurs de données : `sun`, puis `rose`, puis `sky`. Au-delà, on regroupe les valeurs en « autres », dessiné avec `muted`.
- Chaque carte existe en `-light` et `-dark`. Seules les valeurs changent : la géométrie et la mise en page restent identiques. Exception : la bannière et les rendus CFD, en version unique sur fond nuit.
- Chaque carte a son propre fond (`paper` ou `night`) avec un bord `line` de 1 px et un rayon de 6. La bannière n'a ni bord ni coins arrondis : elle touche la voiture.

## 3. Typographie

Deux familles libres sous licence SIL Open Font License 1.1 (fichiers et licence dans `generator/fonts/`) :

- **IBM Plex Sans** (400, 600, 700) : nom, titres, texte. Le 700 (Bold) sert au nom de la bannière ;
- **IBM Plex Mono** (400) : cotes, cartouches, chiffres, axes.

### Intégration dans les SVG

- Chaque graisse est déclarée avec `@font-face` (famille **et** `font-weight` explicites, sinon WebKit applique un faux gras) dans le `<style>` du SVG. La source est `url(data:font/woff2;base64,…)`.
- Le sous-ensemble est fait par fontTools au moment de la génération. Il ne contient que les glyphes réellement écrits dans le fichier, plus les chiffres pour la police mono. Fonctionnalités gardées : `kern`, `liga`, `tnum`.
- **Budget : moins de 60 Ko par fichier SVG**, sauf la bannière (moins de 150 Ko : une centaine de tracés et leurs dégradés).
- **Bannière :** aucune police embarquée. Le texte est mis en forme par HarfBuzz (crénage compris) et écrit en tracés vectoriels : ce sont exactement les contours qui servent d'obstacle au calcul.
- Pile de secours : `'Plex Sans', system-ui, sans-serif` et `'Plex Mono', ui-monospace, monospace`.

### Échelle

Les tailles sont en unités du `viewBox`, sur une largeur de 840. Sur mobile (environ 360 px), elles sont multipliées par environ 0,43.

| Niveau | Police | Taille | Usage |
|---|---|---|---|
| display | Plex Sans 700 | 88 | nom dans la bannière (tracés) |
| sous-titre | Plex Sans 400 | 22 | ligne sous le nom (tracés) |
| h1 | Plex Sans 600 | 32 | titre de carte |
| h2 | Plex Sans 400 | 22 | sous-titre, légende principale |
| body | Plex Sans 400 | 18 | étiquettes de données |
| mono | Plex Mono 400 | 16 | axes, valeurs, cotes chiffrées |
| annot | Plex Mono 400 | 13 | cartouche, coordonnées (facultatif) |

- Une information essentielle n'est jamais écrite en dessous de 16. Le niveau 13 ne sert qu'à des éléments facultatifs.
- La lettre-espacement est de +1,5 sur les capitales mono (cartouches) et de −0,5 sur le niveau display.

## 4. Motifs récurrents

Ces motifs ne concernent plus la bannière (section 13). Ils restent ceux des cartes.

1. **Horizon.** Une ligne de 1,5 px qui traverse toute la largeur. Sur la bannière, elle est à y = 190 sur 260. Elle est `ink` le jour et `sun` la nuit, et sert de ligne de base aux graphiques.
2. **Lignes de niveau.** Le soleil est entouré de cercles concentriques dont l'espacement grandit (rayons 46, 62, 80, 100) et dont l'opacité baisse (100, 55, 30, 15 %). La nuit, le centre est 40 unités sous l'horizon, avec les rayons 62, 80, 100 et 124. Les cercles sont tracés en arcs `<path>` pour un rendu identique dans tous les moteurs. Ce même motif sert pour les anneaux et les jauges.
3. **Cote.** Toujours **sous l'horizon**, jamais sur le dessin : lignes de rappel, ligne de cote et pointes ouvertes en `muted`, avec une valeur mono 16. Au plus une cote par image.
4. **Grille de construction.** Pointillés de 1 px (`2 6`) en `line`. Les lignes sont posées dans les blancs de la composition et ne croisent jamais un texte. Sur la bannière, il y a deux horizontales (y = 60 et y = 162) et deux verticales, tangentes au cercle extérieur du soleil.
5. **Cartouche.** En haut à gauche de chaque image : `WILSUNRISE / 0n`, en mono 13, capitales, couleur `sun-text`. En haut à droite, on peut ajouter la date ou la nature de l'image. Jamais de lieu. Les numéros suivent l'ordre du README.
6. **Étoiles** (nuit seulement). Des points de rayon 0,9 à 1,6 en `star`, à des positions fixes et reproductibles (graine), au-dessus de l'horizon et hors des zones de texte.
7. **Lueur d'aube** (nuit seulement). C'est le seul dégradé autorisé.

Interdits :

- le grain et les filtres (les traceurs de la simulation ne sont pas un grain : ce sont des données, des particules réellement advectées) ;
- les ombres portées ;
- le glassmorphism ;
- les emojis dans les images.

## 5. Animation

- **CSS `@keyframes` seulement**, dans le `<style>` du SVG, sans JavaScript ni SMIL.
- **Propriétés animées :** seuls `opacity`, `transform: translate` et `stroke-dashoffset` (tracé des lignes, avec `pathLength="1"`).
- **Le texte n'est jamais animé**, et il n'y a pas de clignotement.
- **Bannière (depuis le 29.11.2026) :** des comètes avancent le long des lignes de courant (`stroke-dashoffset`, `pathLength="1"`), trois par ligne, boucle de 5 s qui raccorde exactement (décalage d'une période du motif). Aucune mise en place : l'image est complète dès la première image. Le texte ne bouge pas. Détail en section 13.
- **Ancienne bannière :** la mise en place était jouée une seule fois, et tout était en place à 4 s au plus :

  | Instant | Ce qui se passe |
  |---|---|
  | 0 à 1,2 s | l'horizon se trace ; le soleil et l'horizon sont visibles dès 0,5 s |
  | 0 à 2,6 s | le soleil monte jusqu'à sa position (jour : 70 unités de course ; nuit : 50) |
  | 0,2 à 1,8 s | la grille pointillée se trace (révélée par un masque) |
  | 2 à 3 s | la cote se trace (jour) |
  | 2,7 à 3,6 s | la valeur de la cote apparaît |

  Ensuite, seuls deux mouvements continuent en boucle :
  - de jour, une lueur très lente autour du soleil (opacité de 0,5 à 1, 12 s) ;
  - de nuit, le scintillement des étoiles (opacité de 0,25 à 0,95, cycles de 6, 7 et 9 s, décalés).
- **Cote de l'ancienne bannière :** « ø 200 », le diamètre du cercle extérieur, de jour seulement. C'est une cote de dessin, pas une donnée de lieu.
- **Simulation 02 :** WebP animé (voir section 10), boucle de 7 s ; deux périodes du sillage quand il est périodique, sinon raccord par un fondu de 0,5 s.
- **`prefers-reduced-motion` :** toutes les animations sont déclarées dans `@media (prefers-reduced-motion: no-preference)`. Sans animation, les styles par défaut donnent l'**état final** : la scène est complète et figée (bannière : les comètes restent arrêtées à leur place).

## 6. Maquette du README

Largeur cible : 840 px. Le profil est un fil d'animations, purement visuel : sous la bannière, la voiture en pleine largeur (pièce maîtresse), puis l'avion en pleine largeur. Images bord à bord, `align="top"`, une balise par ligne.

```
┌────────────────────────────────────────────────────────────┐  bannière 840×260 (SVG, version unique)
│≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈│  lignes de courant calculées autour du nom
│≈≈ Wilson Sevou ≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈~∿~∿~∿≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈≈│  sillage troublé derrière les lettres
│≈≈ simulation numérique — mécanique des fluides — thermique│  fond bleu nuit → noir, comme la voiture
└────────────────────────────────────────────────────────────┘
┌────────────────────────────────────────────────────────────┐  voiture 1600×600 (WebP, live-assets/cfd)
│        ≈≈≈≈≈≈≈≈≈≈≈≈╲▁▁▁▁▁▁╱≈≈≈≈≈≈≈≈≈≈                       │  lignes de courant OpenFOAM, version unique
│     ≈≈≈≈≈≈≈≈≈ (●)▔▔▔▔▔▔(●) ≈≈≈≈                            │  (fond noir, clair comme sombre)
├────────────────────────────────────────────────────────────┤
│   @@@≈≈≈≈≈≈≈╲════════╦═══════════╱≈≈≈≈≈@@@                 │  avion 1600×600 (WebP, live-assets/cfd/plane)
│      @@≈≈≈≈≈≈≈≈≈≈≈≈≈≈╨≈≈≈≈≈≈≈≈≈≈≈≈≈≈@@                     │  tourbillons de bout d'aile en spirale
└────────────────────────────────────────────────────────────┘
  ▸ Comment c'est calculé   (voiture, avion, crédits)
  ( LinkedIn ↗ )
```

- **Tuiles :** pas de cadre ni de coins arrondis (elles se touchent), pas de cartouche ni de bande de légende. Une seule ligne de légende, courte, en Plex Mono 26 (13 px à l'écran sur 840), `ink` à 82 % sur un fond translucide, en bas à gauche.
- **Bouton LinkedIn :** pastille 132 × 36, bord `line`, texte Plex Mono 15 en `ink`, flèche sortante en `sun` (tracé). Généré par `generator/button.py`, statique.

Les cartes de statistiques de code (langages, périodes, rythme, ville) ne sont plus affichées. Leurs générateurs restent dans `generator/` pour l'instant.

### Intégration

Chaque image est insérée ainsi, **une balise `picture` par ligne**, écrite sur une seule ligne :

```html
<picture><source media="(prefers-color-scheme: dark)" srcset="assets/card-now-dark.svg"><source media="(prefers-color-scheme: light)" srcset="assets/card-now-light.svg"><img src="assets/card-now-light.svg" width="100%" align="top" alt="…"></picture>
```

La bannière, en version unique, est écrite `<picture><img src="assets/banner.svg" width="100%" align="top" alt="…"></picture>`, sur sa propre ligne. Le `<picture>` sans `<source>` est voulu : une ligne qui commence par `<img>` ouvre un bloc HTML séparé, et GitHub laisse alors 16 px entre la bannière et la voiture ; avec `<picture>`, les trois images restent dans un même paragraphe et se touchent (constaté sur la PR de la bannière).

- **Une par ligne, sauf une rangée de tuiles :** si une balise `picture` écrite sur plusieurs lignes suit une autre image sur la même ligne, GitHub la vide et ne garde que l'image claire (constaté sur la PR #8). Les deux tuiles d'une rangée sont donc chacune écrites sur une seule ligne, collées l'une à l'autre ; vérifier dans le HTML rendu que chaque `srcset` sombre est présent.

- **Liens :** ils ne fonctionnent pas à l'intérieur d'un SVG affiché comme image. Chaque carte de projet est donc enveloppée dans un `<a>` en Markdown.
- **Texte alternatif :** chaque `alt` décrit l'image et résume la donnée.

### Données

- La bannière n'est pas datée et ne dépend pas du jour : `generator/banner.py` est lancé à la main, une fois, et son SVG est commité. Elle n'affiche aucun lieu.
- La nuit, seul le README est mis à jour. La voiture (section 11) et l'avion (section 12) sont calculés à la demande. La capsule et le gros plan (`generator/reentry.py`, section 10) et l'aile (`generator/flow.py`, section 9) ne sont plus affichés ni calculés ; leurs générateurs restent dans le dépôt.
- **Stockage :** les WebP ne sont jamais commités sur `main`. Le workflow les publie sur la branche `live-assets`, réécrite à chaque calcul (un seul commit, sans historique). Le README les lit sur `raw.githubusercontent.com/…/live-assets/…?v=AAAA-MM-JJ` : la date change chaque jour, ce qui force le cache d'images de GitHub à recharger. Sur `main`, le bot ne commite que du texte : `data/*.json`, README.
- Les commits de mise à jour sont signés par `github-actions[bot]`, jamais au nom de Wilson. Ils ne gonflent donc pas son graphe de contributions.
- Rien ne vient des dépôts privés : ni nom, ni description, ni contenu.

## 7. Images à produire

Toutes sont dans `assets/` et existent en `-light` et `-dark`.

| N° | Fichier | Taille | Animé | Générateur | État |
|---|---|---|---|---|---|
| — | `banner.svg` | 840×260 | oui (CSS) | `generator/banner.py` (à la main) | fait, version unique |
| — | `cfd/cfd-car-3d.webp` | 1600×600 | oui (WebP, 6 s) | `generator/render_cfd.py` | voiture, badge « 3D interactif », sur live-assets |
| — | `cfd/plane/plane-3d.webp` | 1600×600 | oui (WebP, 9 s) | `generator/render_cfd.py --piece avion` | avion, badge « 3D interactif », sur live-assets |
| — | `reentry-*.webp` | 1600×600 | oui (WebP, 7 s) | `generator/reentry.py` | plus affichée |
| — | `flow-*.webp` | 800×600 | oui (WebP, 7 s) | `generator/flow.py` | plus affichée |
| — | `shock-*.webp` | 800×600 | oui (WebP, 7 s) | `generator/reentry.py` | plus affichée |
| — | `linkedin-*.svg` | 132×36 | non | `generator/button.py` | fait |

## 8. Vérification

`generator/preview.py` fait des captures avec Playwright, comme sur GitHub (image dans un `<img>` de 840 px) :

- moteurs Chromium et WebKit ;
- thèmes clair et sombre ;
- instants 0,5 s, 2 s et 4 s ;
- une capture « mouvement réduit », prise en ouvrant le SVG directement, car l'émulation de Playwright n'atteint pas un SVG chargé par `<img>`.

## 9. Tuile : aile (`flow.py`)

### Calcul

- **Méthode :** Boltzmann sur réseau, D2Q9, collision BGK régularisée (stable à τ ≈ 0,54). numpy seul, float32.
- **Domaine :** 800 × 300 mailles. Profil NACA 0012, corde de 110 mailles, Reynolds 600 sur la corde, vitesse amont 0,08 (unités du réseau).
- **Limites :** entrée Zou-He à vitesse imposée (avec une rampe au démarrage), sortie libre (gradient nul), haut et bas à l'équilibre amont, rebond sur le profil.
- **Incidence :** entre 15,0° et 21,0°, tirée de l'empreinte SHA-256 de la date. L'image change vraiment chaque jour.
- **Boucle :** 22 000 pas de mise en régime (en dessous, le sillage évolue encore : raccord de 3,5 % de U en partant à 12 000 pas, 0,5 % au-delà de 22 000), puis 8 000 pas de mesure : période de lâcher (autocorrélation d'une sonde dans le sillage) et champ réduit tous les 10 pas. À Re = 600, le lâcher varie un peu d'un cycle à l'autre : on choisit donc la paire (départ, fin), espacée d'environ deux périodes, dont les champs se ressemblent le plus. Le calcul, déterministe, repart de l'état sauvegardé et enregistre cette boucle en 168 images. Pas de fondu : l'écart de raccord est mesuré et écrit dans `data/flow.json`.
- **Traceurs :** naissance à une image tirée au hasard, durée de vie finie, vitesse lue dans les champs enregistrés modulo la boucle : leurs trajectoires raccordent aussi.
- Les paramètres et les mesures (période, écart de raccord, temps de calcul) sont écrits dans `data/flow.json`, qui fournit aussi le texte alternatif.

### Rendu

- **Vorticité :** sens horaire en bleu (`#2D5FA8` → `#86A8E7`), sens anti-horaire en orange (`#E2551B`, `#F59A4A`), sur le fond `night` ou `paper`. Même échelle pour toutes les images d'une boucle (99ᵉ centile de |ω| dans le sillage).
- **Traceurs :** traînées fines en `ink`, très transparentes, par-dessus la vorticité.
- **Profil :** dessiné comme un plan coté : plein au fond, contour net en `ink`, corde en trait mixte, arc d'incidence α, et une seule cote (la corde), côté intrados, en `muted`.
- **Légende :** une ligne (section 6) : profil, incidence, Reynolds. Plus de cartouche, de bande ni de clé des couleurs : le détail est dans la section dépliable du README.
- **Cadre :** bord `line` et coins arrondis comme les SVG (coins transparents).
- **Fichier :** tuile WebP animée 800 × 600 : fenêtre de 400 × 300 mailles autour du profil et du sillage proche, 24 images/s, moins de 5 Mo. Encodé image par image (encodeur WebP de Pillow, version fixée) : la mémoire ne dépend pas du nombre d'images (pic mesuré d'environ 0,7 Go). Qualité 45 ; si un fichier dépasse 4,9 Mo, le rendu recommence à 35 puis 25.
- **Traceurs :** 8 000 particules. Plus de traceurs rend le fichier nettement plus lourd (36 000 : plus de 9 Mo).

## 10. Tuiles : capsule en rentrée atmosphérique et gros plan du choc

### Calcul

- **Équations :** Euler 2D compressibles, gaz parfait (γ = 1,4). Volumes finis sur maillage cartésien, numpy seul, float32. Section plane d'une capsule, pas un calcul axisymétrique : la légende dit « section 2D ».
- **Schéma :** flux HLLC (Toro), remplacé par HLL dans les mailles voisines d'un choc fort (rapport de pression > 3 sur 3 × 3 mailles), le remède classique au « carbuncle » du choc détaché sur maillage aligné. Reconstruction MUSCL des variables primitives avec limiteur de van Leer, retour à l'ordre 1 sur une face si la reconstruction donne une densité ou une pression négative. Runge-Kutta SSP d'ordre 3 (Shu-Osher), CFL 0,45.
- **Capsule :** forme type Apollo, diamètre D : bouclier en calotte sphérique de rayon 1,2 D, épaulement torique de 0,05 D, arrière conique à 33°, culot plat de rayon 0,12 D. Frontière immergée à cellules fantômes : chaque cellule fantôme reçoit l'état interpolé à son image miroir par rapport à la paroi, vitesse normale inversée (paroi glissante).
- **Domaine :** 640 × 240 mailles (8 D × 3 D), D = 80 mailles. Entrée supersonique à gauche, sorties à gradient nul ailleurs.
- **Jour :** Mach entre 6,0 et 10,0, incidence entre 2,0° et 8,0°, tirés de l'empreinte SHA-256 de la date.
- **Déroulé :** 25 D/u∞ de mise en régime sur la grille grossière (320 × 120), passage sur la grille fine, 2 D/u∞ de réajustement, 5 D/u∞ de mesure de la période du sillage (autocorrélation de la vitesse transverse sur l'axe, 2,3 D derrière le nez). Si le pic d'autocorrélation dépasse 0,8, la boucle couvre deux périodes ; sinon 3,7 D/u∞. L'écart de raccord est mesuré ; s'il dépasse trois fois l'écart entre deux images voisines (ou sans période nette), la boucle se raccorde par un fondu de 12 images (0,5 s).
- **Validation, chaque nuit :** cylindre au même Mach, sur deux maillages (R = 20 et 40 mailles), jusqu'à l'état stationnaire. Distance de détachement du choc sur la ligne d'arrêt (densité à mi-chemin du saut d'un choc droit), comparée à la corrélation de Billig (1967) pour un cylindre : Δ/R = 0,386 exp(4,67/M²). La pression d'arrêt est aussi comparée à la formule de Rayleigh (tube de Pitot). L'écart sur la grille fine est écrit dans la légende. Billig n'est pas appliqué à la capsule elle-même : la corrélation vaut pour un cylindre ou une sphère, pas pour une calotte de grand rayon dont le point sonique est à l'épaulement.
- Tout est écrit dans `data/reentry.json` : paramètres, période, raccord, détachement du choc sur la capsule, validation, temps de calcul, pic de mémoire, poids des fichiers, texte alternatif.

### Rendu

- **Strioscopie numérique :** log(1 + |∇ρ| / 0,8 ρ∞/D), échelle fixée sur la première image (99,7ᵉ centile), en tons dorés : nuit `#0A0F1E` → `#4A3A1E` → `#C99A45` → `#F6E3B4` ; jour `#FBF6EF` → `#E6D3A8` → `#A8792A` → `#5C3E0C`.
- **Température :** T/T₀ (T₀ : température d'arrêt), seulement dans le gaz de choc devant le bouclier (moins de 0,62 D de la paroi, en avant de l'épaulement). Orange incandescent : nuit `#E2551B` → `#F59A4A` (plus chaud = plus clair), jour `#F59A4A` → `#E2551B`.
- **Capsule :** plan coté : plein au fond, contour net en `ink`, axe en trait mixte, arc d'incidence « i » à l'intérieur, une seule cote (le diamètre, « D = 80 ») en arrière du culot, lignes de rappel parallèles à l'axe.
- **Légende :** une ligne : capsule type Apollo, Mach, incidence, date. Aucun logo, aucune mention d'agence spatiale. Méthode et validation sont dans la section dépliable du README.
- **Gros plan :** même calcul, fenêtre de 2 D × 1,5 D autour du bouclier (de 0,85 D devant le nez à 1,15 D derrière), rendu séparé en 800 × 600. Une seule cote : le détachement du choc, sur la ligne amont qui passe par le nez. Pour que la paroi ne crée pas un faux saut de densité, la strioscopie lit l'état des cellules fantômes dans le solide.
- **Fichiers :** WebP animés, vedette 1600 × 600 et gros plan 800 × 600, 24 images/s, 7 s, moins de 5 Mo chacun, encodés image par image. Qualité 50 ; au-delà de 4,9 Mo, nouveau rendu de la vue concernée à 40 puis 30.

## 11. Pièce maîtresse : voiture en 3D, lignes de courant OpenFOAM

### Calcul (à la demande, jamais la nuit)

- **Géométrie :** DrivAer, voiture de recherche sans marque ni logo, jeu de données DrivAerML (N. Ashton et al., 2024, course 1), licence CC BY-SA 4.0. STL de 753 k triangles, décimé à 500 k pour le maillage et 120 k pour le rendu. Sol à z = −0,3176 m ; A_ref = 2,223 m², empattement 2,972 m (`geo_ref_1.csv`).
- **Cas :** demi-voiture (plan de symétrie y = 0), 100 km/h, air ν = 1,5·10⁻⁵ m²/s (Re ≈ 8,7·10⁶ sur la longueur). Entrée à vitesse imposée, sortie à pression nulle, sol mobile à la vitesse de l'air, haut et côté glissants, roues fixes.
- **Maillage :** snappyHexMesh, maille de base 0,32 m, carrosserie aux niveaux 4 à 5 (2 et 1 cm), trois boîtes de raffinement (niveaux 2, 3, 4) autour de la voiture et du sillage, sans couches de prisme (lois de paroi). 1,31 million de mailles pour la demi-voiture.
- **Solveur :** simpleFoam (SIMPLEC), k-ω SST, lois de paroi, départ potentialFoam. Un garde-fou écrit l'état et arrête le solveur à 49 min, pour tenir le délai de 60 min.
- **Sorties :** Cx et Cz (moyenne des 200 dernières itérations, comparés au Cx de DrivAerML), 396 graines de lignes de courant dans un plan amont (792 lignes avec le miroir), pression sur la carrosserie. Export compact sur `live-assets/cfd/`.
- **Déclenchement :** tâche `voiture` du workflow `profile.yml` (lancement manuel). `voiture-essai` éprouve le pipeline sur un maillage grossier sans rien publier ; `voiture-rendu` refait seulement le rendu.

### Rendu

- three.js 0.187 dans Chromium (Playwright), image par image, suréchantillonnage ×2 (`generator/cfd3d/`, `generator/render_cfd.py`).
- **Voiture :** graphite verni (`#1C222C`, métal 0,6, rugosité 0,22, vernis), reflets d'un studio construit pour l'occasion (bandes lumineuses longues, environnement flouté pour des reflets doux et diffus, sans lumière directionnelle : aucun reflet brûlé sur les vitres ni les portières), liseré de lumière froide (Fresnel, `#BCD4FF`) qui détache la silhouette du fond, ombre de contact douce et reflet au sol (la carrosserie retournée sous le sol, 38 % estompés avec la profondeur). Elle occupe environ 70 % de la largeur (de 63 à 73 % selon l'angle).
- **Pression :** vraie carte en dégradé, sous le vernis : rouge-orangé `#E0461E` seulement au point d'arrêt (Cp ≈ 1), orange `#E87A2A` (Cp 0,65), jaune `#E2B734` (Cp 0,35), puis fondu vers la teinte de la carrosserie entre Cp 0,28 et 0,08. Poids plafonné à 72 % et légère lueur, pour rester lisible sur le graphite sans effet de peinture. Les zones d'aspiration (Cp < 0) prennent un bleu très discret.
- **Lignes :** celles qui passent à moins de 18 cm de la carrosserie, sauf le long du flanc côté caméra (la carrosserie doit se lire). Base fine et discrète : 0,7 px, 25 % de la couleur. Échelle de couleur du bleu profond (air lent, sillage) au cyan, vert, jaune, orange et rouge (air rapide), étalée sur les percentiles 2, 15, 40, 65, 88 et 99 des vitesses affichées (environ 0,42 à 1,22 U∞) : toute l'échelle sert, et l'ordre des vitesses est conservé.
- **Comètes :** sur chaque ligne, des traînées lumineuses (tête nette, traîne exponentielle) qui avancent selon le temps de transit réel (∫ ds/|U|) : leur vitesse à l'écran est proportionnelle à la vitesse locale de l'air. Trois périodes par boucle, une phase par ligne. Fusion « max » : les bouts de segments ne s'additionnent pas.
- **Fond :** dégradé radial du bleu nuit `#0F1626` au noir `#03050A`, halo (bloom) réservé aux têtes des comètes.
- **Caméra :** orbite lente en aller-retour de 36° (de 208° à 244°, du trois-quarts avant au profil), en cosinus : départ et retour adoucis, la boucle de 6 s raccorde exactement. Distance fixe.
- **Fichier :** WebP 1600 × 600, 90 images (15 images/s), moins de 5 Mo (qualité 42, puis 40, 37, 34, 30 si besoin). À 20 images/s, le détail en mouvement imposait une qualité inférieure à 30. Version unique, valable en clair comme en sombre.

## 12. Deuxième pièce : avion de ligne en 3D, tourbillons de bout d'aile

### Calcul (à la demande, jamais la nuit)

- **Géométrie :** NASA Common Research Model, configuration aile-fuselage-empennage du 4ᵉ AIAA Drag Prediction Workshop (`DPW4_wbt_ih+0_v03`, empennage horizontal calé à 0°, IGES en pouces, demi-avion y ≥ 0), diffusée par la NASA. Avion de ligne de recherche, sans marque ni livrée. Cette configuration n'a ni dérive ni moteurs : on n'ajoute aucune pièce qui ne serait pas calculée. Surfaces maillées par gmsh (OpenCASCADE, faces cousues à 1 mm), 542 k triangles, décimés à 250 k (500 k avec le miroir) pour snappyHexMesh et à 120 k (avion complet) pour le rendu. Le fichier contient aussi un bouchon plan du profil d'emplanture (12,9 m², à y ≈ 3,05 m), noyé dans le fuselage et l'aile : ses bords sont les seules arêtes libres, et snappyHexMesh ignore une surface intérieure. Références : S_ref = 594 720 in² (383,7 m²), c_ref = 275,8 in (7,005 m), point de référence des moments (1325,9 ; 0 ; 177,95) in.
- **Cas :** l'avion est cabré de 8° autour du point de référence des moments ; l'air arrive selon x, la portance est selon z. Vol libre à 80 m/s (288 km/h, décollage), air ν = 1,5·10⁻⁵ m²/s (Re ≈ 3,7·10⁷ sur c_ref). Demi-modèle, plan de symétrie y = 0 ; entrée à vitesse imposée, sortie à pression nulle, autres faces glissantes.
- **Maillage :** snappyHexMesh, maille de base 5,12 m, surface aux niveaux 5 et 6 (16 et 8 cm), arêtes vives au niveau 7 (4 cm). Boîtes : sillage lointain (niveau 2), proche (3), aile, empennage et sillage du bout d'aile jusqu'à 45 m derrière l'avion (4), tourbillon sur 40 m derrière le bout d'aile (5, 16 cm), bout d'aile (6, 8 cm). Sans couches de prisme (lois de paroi). 1,53 million de mailles pour le demi-avion.
- **Solveur :** simpleFoam (SIMPLEC), k-ω SST, lois de paroi, départ potentialFoam, garde-fou à 49 min. Calcul du 29.11.2026 : 1 031 itérations, Cz 0,815, Cx 0,0611 (moyennes des 200 dernières, stables).
- **Lignes de courant :** trois familles de graines (demi-envergure, miroir à l'export), toutes suivies dans les deux sens, de l'entrée du domaine à la sortie : `Surf`, au ras du bord d'attaque (13 stations d'envergure) et autour du fuselage avant (5 points, de dessus à dessous) ; `Tip`, grille de 48 points juste devant le bout d'aile, surtout sous l'aile ; `Core`, 50 points en anneaux (rayons de 0,15 à 1,2 m) autour du cœur estimé du tourbillon, 2 m derrière le bout d'aile. L'export remet chaque moitié dans le sens de l'air et note sa famille ; la scène recolle les deux moitiés de chaque ligne. Enroulement mesuré sur 35 m : 58 lignes font au moins 1 tour, 23 au moins 2 (jusqu'à 2,8).
- **Déclenchement :** tâche `avion` du workflow `profile.yml` ; `avion-essai` (même maillage, 120 itérations, rien n'est publié) ; `avion-rendu` (rendu seul, sur les données du dernier calcul). Hors de `main`, rien n'est publié : le WebP reste un artefact du run.

### Rendu

Même style que la voiture (section 11) : comètes, échelle de vitesse, fond, halo, liseré et carte de pression en dégradé. Différences :

- **À plat :** la scène entière (avion et lignes) est tournée de l'incidence du calcul. L'avion apparaît en vol horizontal, comme sur les visuels de constructeurs, et l'air arrive par en dessous. Pas de sol ; l'avion est symétrisé.
- **Matériau :** métal satiné gris clair (`#B0B8C2`, métal 0,3, rugosité 0,45, vernis presque nul), pour qu'il se détache du fond. Lumière principale de face haute, du côté de la caméra ; contre-jour froid ; appoint doux par en dessous, qui éclaire le dessous des ailes.
- **Caméra :** téléobjectif (champ vertical de 14°), qui évite que la perspective grossisse le nez et efface l'aile lointaine. Le départ est en trois-quarts avant (20° du nez), 14° par en dessous. L'orbite lente passe au-dessus (+23° de profil, on voit toute la voilure) jusqu'au trois-quarts arrière (35° de la queue, +12°), où les spirales se révèlent, puis revient. Azimut et élévation suivent un cosinus, ce qui adoucit les deux bouts. **Cadrage automatique** à chaque image : l'avion occupe 75 % de la largeur, centré, sauf si les lignes du tourbillon sortiraient du cadre ; elles restent alors dans 94 % de la largeur et 90 % de la hauteur, et la caméra recule. Mesuré : l'avion occupe 77 % de la largeur devant, 68 % de profil et 61 % derrière, et les deux tourbillons restent dans le cadre aux quatre instants de la planche.
- **Lignes :** longues, de 12 m devant le nez (8 m devant le bout d'aile pour les familles `Tip` et `Core`, qui sinon forment un faisceau serré) jusqu'à 24 m derrière l'avion, en fondu sur 12 m aux deux bouts. Dans le sillage du bout d'aile, seules les lignes qui font au moins un demi-tour autour du cœur sont gardées (172 sur 196). Le cœur est estimé tranche par tranche.
- **Fichier :** WebP 1600 × 600, boucle de 9 s raccord, 12 images/s (108 images), 4,8 Mo (qualité 42), sous `live-assets/cfd/plane/plane-3d.webp` (badge « 3D interactif » compris, section 14). La caméra bouge, donc chaque image change entièrement : à 15 images/s et 10 s, le fichier dépassait 5 Mo même à la qualité 30.

## 13. Bannière : le nom dans un écoulement (`banner.py`, `banner_lbm.py`)

### Calcul (à la main, sur GitHub Actions, une fois)

- **Obstacle :** « Wilson Sevou » (IBM Plex Sans Bold, 88, interlettrage +5 pour que l'air passe entre les lettres) et le sous-titre (Plex Sans 22). HarfBuzz met le texte en forme ; les contours des glyphes servent à la fois au dessin (tracés vectoriels) et au masque du solveur : lettres pleines (trous des o et e bouchés), marge d'une maille (0,35 unité) autour du nom : l'obstacle du calcul est presque exactement le dessin. Le sous-titre est épaissi de 1,6 unité puis fermé (4 unités) en une seule bande : le calcul passe autour, jamais au travers.
- **Solveur :** Boltzmann sur réseau D2Q9, BGK régularisée, entrée Zou-He, sortie libre, haut et bas à l'équilibre amont, rebond sur les obstacles. Même schéma que `flow.py` (classe `LBM`), mais compilé (numba, parallèle) dans `banner_lbm.py` : `tests/test_banner.py` compare les deux sur une petite grille (écart de l'ordre de 3·10⁻⁷ sur une vitesse de 0,13). C'est ce qui rend la grille fine possible : 125 à 150 millions de mailles par seconde sur les 4 cœurs d'un runner GitHub, contre quelques millions pour numpy.
- **Grille :** 3 mailles par unité du viewBox (la première version : 1). Un jambage de Plex Bold, d'environ 13 unités, fait une quarantaine de mailles ; la hauteur des capitales (61 unités) en fait 184. Domaine de 3 060 × 1 080 mailles (1 020 × 360 unités : 70 devant, 110 derrière, 50 au-dessus et au-dessous de l'image), soit 3,3 millions de mailles.
- **Régime :** Reynolds 500 sur la hauteur des capitales (comme la première version), vitesse amont 0,1 (Mach 0,17), τ = 0,611. 91 800 pas (trois traversées du domaine), vitesse d'entrée montée en 4 500 pas. **Durée mesurée (30.11.2026) : 2 483 s (41 min) de solveur.**
- **Champ moyen (depuis le 30.11.2026) :** la vitesse est moyennée dans le temps à partir de 1,4 traversée (pas 42 840) jusqu'au dernier pas, un échantillon tous les 20 pas (2 449 instants, plus de cinq périodes du lâcher de tourbillons). Le sillage oscillant devient son écoulement moyen : le fond est calme, mais les tourbillons qui restent en place (creux des lettres, entre W et i, bulle derrière le mot) restent. Le champ instantané (le dernier pas) est gardé aussi, option `--instant`. Les deux sont dans l'artefact `banniere-champ` (90 jours) : `champ_run` refait le rendu sans recalcul.
- **Première ligne de chaque lettre :** le contour exact du glyphe (tracés de la police, sans les trous des o et e), décalé de 0,9 unité (shapely, joints arrondis). Près d'une paroi, les lignes de courant lui sont parallèles : la plus proche suit le contour et ne s'en écarte qu'aux points d'arrêt et de décollement. Le contour décalé est échantillonné tous les 0,35 unité ; on garde les tronçons d'au moins 5 unités où la vitesse est alignée sur lui (|u·t| ≥ 0,55 |u|), orientés dans le sens de l'air : il se coupe là où l'air s'arrête, se retourne ou part vers le large. 76 tronçons. Couleur : la vitesse de l'air qui longe la lettre, lue 4 unités plus au large (à 0,9 unité, l'air est presque arrêté : colorée par sa propre vitesse, la ligne était bleue partout et ressemblait à un liseré de texte). Même trait que les autres lignes.
- **Lignes suivantes :** espacement variable (Jobard et Lefer, 1997, avec une densité locale), intégration RK4 dans les deux sens, pas de 0,35 unité. Graines : de part et d'autre de chaque tronçon de paroi, puis le bord d'entrée, puis de part et d'autre de chaque ligne acceptée, à l'espacement local. Une ligne s'arrête au bord de l'image, contre un obstacle, là où l'air est presque arrêté, ou à moins de la moitié de l'espacement local d'une autre ligne. Espacement de base : 2,0 unités contre le nom, qui s'élargit de 0,16 par unité de distance jusqu'à 3 au large (bandes rapides denses, comme sur la version instantanée) ; 2,8 dans le sillage du nom ; 3,0 contre le sous-titre, et 5,0 juste derrière lui. Les lignes ne s'approchent pas à moins de 2,6 unités des lettres du sous-titre. Facteur d'échelle fixé à ×1,8 (fond calme) ; il n'est relevé que si le SVG dépasse 150 Ko.
- Paramètres, temps de calcul et poids du fichier sont écrits dans `data/banner.json`, qui fournit aussi le texte alternatif.
- **Pas chaque nuit :** l'image ne dépend pas de la date. Lancer la tâche `banniere` du workflow `profile.yml` (« Run workflow », option `banniere`, champ `banniere_args` pour `--cell`, `--traversals`…) ; `banniere-essai` ne mesure que la vitesse du solveur. Rien n'est publié : le SVG, le JSON et le champ (`banniere-champ`, qui permet de ne refaire que le rendu avec `champ_run`) sont des artefacts du run ; commiter `assets/banner.svg` et `data/banner.json`. Jamais sur un portable.

### Rendu

- **SVG unique** 840 × 260, sans JavaScript, sans police embarquée ni ressource externe, **102,9 Ko** (maximum : 150 Ko). 227 lignes, dont 76 tronçons de paroi.
- **Fond :** dégradé vertical `#0F1626` → `#03050A`, les couleurs du fond des rendus CFD. Le bas est noir, comme le haut de la voiture.
- **Couleur :** chaque ligne porte un dégradé horizontal qui suit la vitesse locale (les lignes vont de gauche à droite), avec l'échelle de la voiture (`scene.js`). Les nœuds de vitesse sont recalés à chaque rendu sur les lignes elles-mêmes (quantiles de la vitesse le long des tracés, pondérés par la longueur) pour retrouver la répartition des couleurs de la bannière instantanée du 30.11.2026 : part de longueur sous chaque nœud 1,7 / 15,5 / 40,1 / 54,6 / 80,4 %. Mesuré (`level_share`, longueur par bande bleu, cyan, vert, jaune, orange-rouge) : main 15,5 / 24,5 / 14,5 / 25,8 / 19,7 % ; champ moyen 16,5 / 22,2 / 16,1 / 27,3 / 17,9 %. Nœuds obtenus : 0,054 ; 0,331 ; 1,196 ; 1,458 ; 1,587 ; 1,806 fois U∞. Dégradés mutualisés : deux lignes dont le niveau diffère de moins de 0,07 partagent le même (75 dégradés pour 227 lignes).
- **Traits :** ligne de base de 0,7 px à 45 % ; comète de 70 unités en trois couches (traîne à 35 %, milieu à 65 %, tête de 9 unités, 2,4 px, pleine). Tracés simplifiés à 0,16 unité (Douglas-Peucker) et écrits en coordonnées relatives.
- **Comètes (depuis le 30.11.2026) :** 58 lignes animées (60 au plus) au lieu de 187 ; les autres sont fixes. Réparties par zone, à tour de rôle et la plus visible d'abord (longueur × (0,4 + niveau de vitesse)) : haut 30 %, bas 30 %, sillage 23 %, creux 17 % ; jamais deux lignes animées sur les mêmes cases de 5 unités, jamais une ligne de paroi, ni une ligne dont plus de 5 % du tracé passe à moins de 2,5 unités du nom ou de 6 du sous-titre. Une comète tous les 340 unités le long de la ligne, comme avant (environ 150 traits visibles) ; sur les lignes courtes des creux (moins de 260 unités), comète courte (34 unités) tous les 160. Phase tirée au hasard (graine fixe), vitesse : 75 unités/s fois la vitesse moyenne de la ligne. Les comètes avancent par pas (`steps`) de 1/24 s, durées et retards calés au millionième sur une horloge commune : entre deux pas rien ne change, et le navigateur redessine l'image 24 fois par seconde au lieu de 60 (la voiture tourne à 15 images/s, l'avion à 12). Arrondir le retard à 4 chiffres significatifs suffisait à désaligner les pas (+13 % de coût). Une boucle décale le motif d'exactement une période : raccord parfait.
- **Raccord avec la voiture :** sur les 60 dernières unités, un voile de la couleur du fond (dégradé, jusqu'à 78 % d'opacité) atténue les lignes jusqu'à 22 %. Un voile plutôt qu'un masque : un masque oblige à recomposer toute la scène hors écran à chaque image. Pas de bord ni de coins arrondis.
- **Texte :** nom `#F2EEE6`, sous-titre `#B4BDCC`, posés directement sur les lignes, sans liseré ni halo (supprimé le 30.11.2026) : la première ligne passe à 0,9 unité du bord des lettres et dessine leur contour.
- **Coût de rendu (Chrome sans fenêtre, 30.11.2026, ms de travail par seconde, médiane de 3 × 10 s) :** page bannière + voiture + avion 675 → 398 ; bannière seule 448 → 256 (d'une série à l'autre : 310 à 317). Sans aucune ligne fixe, la bannière coûtait encore 369 : c'est le fait de redessiner l'image à chaque rafraîchissement qui coûte, d'où les pas à 24 images/s.
- **Piège :** les `<use>` clonent le tracé, mais une règle CSS sur le `<path>` de `<defs>` n'atteint pas le clone. `fill:none` et les `stroke-*` sont donc posés sur les `<use>` (propriétés héritées), sinon chaque ligne est remplie en noir. À l'inverse, une règle `path{fill:none}` viderait aussi les lettres : elle vise les classes des lignes (`.b`, `.w`).
- **Vérification :** captures Chromium et WebKit dans un `<img>` de 840 px (deux instants, l'animation doit bouger) et SVG ouvert directement avec `prefers-reduced-motion: reduce` (comètes figées) ; puis la page de la branche sur GitHub, en clair, en sombre et à 390 px de large.

## 14. Lien vers la soufflerie 3D (depuis le 30.11.2026)

- **Badge dans les WebP :** « ↻ 3D interactif » incrusté au rendu (`render_cfd.py`, `badge_layer`) dans le coin bas droit de chaque image de la voiture et de l'avion, comme le bouton lecture d'une vidéo : pastille nuit à 70 %, liseré `#8F9AAD` à 47 %, flèche circulaire vectorielle en `#F59A4A`, texte IBM Plex Sans SemiBold `#E8ECF2`, 25 px dans l'image (≈ 13 px affichés). Dessiné × 4 puis réduit. Les fichiers prennent le suffixe `-3d` (`cfd-car-3d.webp`, `plane-3d.webp`) : un rendu lancé depuis une branche n'ajoute que son WebP sur `live-assets`, sans rien remplacer de ce qu'affiche `main`.
- **Bouton :** « Ouvrir la soufflerie 3D », SVG statique dans le style du bouton LinkedIn (`button.py`, `assets/cfd3d-{light,dark}.svg`, 267 × 36), à la place de la ligne de texte sous les images. Lien : https://wilsunrise.github.io/cfd/.
