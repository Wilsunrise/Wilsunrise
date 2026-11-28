# DESIGN.md — direction artistique du profil Wilsunrise

Thème : **sunrise**. Direction retenue et figée : **Épure**.

Le profil montre une seule scène à deux heures différentes :

- le **mode clair** est le lever du soleil ;
- le **mode sombre** est la fin d'une nuit étoilée, à l'aube nautique.

Un même horizon traverse tout le README.

## 1. Principe

Le profil est un dessin technique au lever du jour :

- un trait fin et un fond papier ;
- le soleil est dessiné comme une pièce cotée : des cercles concentriques comme des lignes de niveau, une grille de construction en pointillés, une cote sous l'horizon ;
- chaque image porte un cartouche, comme une feuille de plan (`WILSUNRISE / 01`) ;
- la nuit, la scène est la même : le soleil est sous l'horizon, ses arcs dépassent à peine, l'horizon devient une ligne orange et une lueur monte du bas du ciel.

Les données affichées sont vraies : heure du lever, aube nautique, langages, rythme. Le dessin en traits fins sur fond uni les garde lisibles.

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

Ciel de nuit (bannière seulement), du haut vers l'horizon : `#0A0F1E` → `#121A33` (55 %) → `#3A2A3A` (à l'horizon). Sous l'horizon, le fond est `#0A0F1E` uni. Une lueur radiale `sun` à 22 % d'opacité, centrée sur le soleil, chauffe le bas du ciel.

### Règles

- Le texte utilise seulement `ink`, `muted` et `sun-text`, toujours avec un contraste d'au moins 4,5:1.
- Les formes porteuses d'information ont un contraste d'au moins 3:1. `line` reste purement décoratif.
- Une carte utilise au plus 3 couleurs de données : `sun`, puis `rose`, puis `sky`. Au-delà, on regroupe les valeurs en « autres », dessiné avec `muted`.
- Chaque fichier existe en `-light` et `-dark`. Seules les valeurs changent : la géométrie et la mise en page restent identiques.
- Chaque image a son propre fond (`paper` ou `night`) avec un bord `line` de 1 px et un rayon de 6.

## 3. Typographie

Deux familles libres sous licence SIL Open Font License 1.1 (fichiers et licence dans `generator/fonts/`) :

- **IBM Plex Sans** (400, 600) : nom, titres, texte ;
- **IBM Plex Mono** (400) : cotes, cartouches, chiffres, axes.

### Intégration dans les SVG

- Chaque graisse est déclarée avec `@font-face` (famille **et** `font-weight` explicites, sinon WebKit applique un faux gras) dans le `<style>` du SVG. La source est `url(data:font/woff2;base64,…)`.
- Le sous-ensemble est fait par fontTools au moment de la génération. Il ne contient que les glyphes réellement écrits dans le fichier, plus les chiffres pour la police mono. Fonctionnalités gardées : `kern`, `liga`, `tnum`.
- **Budget : moins de 60 Ko par fichier SVG.** La bannière pèse environ 16 Ko.
- Pile de secours : `'Plex Sans', system-ui, sans-serif` et `'Plex Mono', ui-monospace, monospace`.

### Échelle

Les tailles sont en unités du `viewBox`, sur une largeur de 840. Sur mobile (environ 360 px), elles sont multipliées par environ 0,43.

| Niveau | Police | Taille | Usage |
|---|---|---|---|
| display | Plex Sans 600 | 56 | nom dans la bannière |
| h1 | Plex Sans 600 | 32 | titre de carte |
| h2 | Plex Sans 400 | 22 | sous-titre, légende principale |
| body | Plex Sans 400 | 18 | étiquettes de données |
| mono | Plex Mono 400 | 16 | axes, valeurs, cotes chiffrées |
| annot | Plex Mono 400 | 13 | cartouche, coordonnées (facultatif) |

- Une information essentielle n'est jamais écrite en dessous de 16. Le niveau 13 ne sert qu'à des éléments facultatifs.
- La lettre-espacement est de +1,5 sur les capitales mono (cartouches) et de −0,5 sur le niveau display.

## 4. Motifs récurrents

1. **Horizon.** Une ligne de 1,5 px qui traverse toute la largeur. Sur la bannière, elle est à y = 190 sur 260. Elle est `ink` le jour et `sun` la nuit, et sert de ligne de base aux graphiques.
2. **Lignes de niveau.** Le soleil est entouré de cercles concentriques dont l'espacement grandit (rayons 46, 62, 80, 100) et dont l'opacité baisse (100, 55, 30, 15 %). La nuit, le centre est 40 unités sous l'horizon, avec les rayons 62, 80, 100 et 124. Les cercles sont tracés en arcs `<path>` pour un rendu identique dans tous les moteurs. Ce même motif sert pour les anneaux et les jauges.
3. **Cote.** Toujours **sous l'horizon**, jamais sur le dessin : lignes de rappel, ligne de cote et pointes ouvertes en `muted`, avec une valeur mono 16. Au plus une cote par image.
4. **Grille de construction.** Pointillés de 1 px (`2 6`) en `line`. Les lignes sont posées dans les blancs de la composition et ne croisent jamais un texte. Sur la bannière, il y a deux horizontales (y = 60 et y = 162) et deux verticales, tangentes au cercle extérieur du soleil.
5. **Cartouche.** En haut à gauche de chaque image : `WILSUNRISE / 0n`, en mono 13, capitales, couleur `sun-text`. En haut à droite, on peut ajouter le lieu ou la date. Les numéros suivent l'ordre du README.
6. **Étoiles** (nuit seulement). Des points de rayon 0,9 à 1,6 en `star`, à des positions fixes et reproductibles (graine), au-dessus de l'horizon et hors des zones de texte.
7. **Lueur d'aube** (nuit seulement). C'est le seul dégradé autorisé.

Interdits :

- le grain et les filtres ;
- les ombres portées ;
- le glassmorphism ;
- les emojis dans les images.

## 5. Animation

- **CSS `@keyframes` seulement**, dans le `<style>` du SVG, sans JavaScript ni SMIL.
- **Propriétés animées :** seuls `opacity`, `transform: translate` et `stroke-dashoffset` (tracé des lignes, avec `pathLength="1"`).
- **Le texte n'est jamais animé**, et il n'y a pas de clignotement.
- **Bannière :** la mise en place est jouée une seule fois, et tout est en place à 4 s au plus :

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
- **Nuit :** la valeur « soleil −12° · aube nautique » est alignée à droite sous l'horizon, sans ligne de rappel.
- **Cartes de données et ville :** statiques.
- **`prefers-reduced-motion` :** toutes les animations sont déclarées dans `@media (prefers-reduced-motion: no-preference)`. Sans animation, les styles par défaut donnent l'**état final** : la scène est complète et figée.

## 6. Maquette du README

Largeur cible : 840 px. Toutes les images sont en pleine largeur (`width="100%"`) et empilées, sans colonnes. Sur mobile, elles se réduisent proportionnellement.

```
┌────────────────────────────────────────────────────────────┐  01 bannière 840×260
│ WILSUNRISE / 01             BIDART · 43.44°N 1.55°W · date │  jour : soleil levant
│ Wilson Sevou                         ( ( (●) ) )           │  nuit : arcs sous l'horizon
│ Étudiant ingénieur · ESTIA           ( (   ) )             │
│━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━│
│ mécatronique — ia — outils et logiciels  |←── lever ──→|   │
└────────────────────────────────────────────────────────────┘
  Présentation (Markdown, texte sélectionnable)
  3 à 5 lignes en français, puis 1 ligne en anglais en italique.

┌──────────────────────── 02 langages du moment  840×200 ────┐  barre empilée sur 90 jours
│ ████████████████▓▓▓▓▓▓▓▓░░░░░░  Python 46 · HTML 28 · …    │  au plus 3 couleurs + autres
└────────────────────────────────────────────────────────────┘
┌──────────────────────── 03 frise des périodes  840×220 ────┐  une colonne par mois,
│  2024 ▕▁▂▅▃▁ ……  2025 ▕▂▃▆▇▅▂……  2026 ▕▃▅▇█▆              │  hauteur = commits,
│  ─ projets perso ─── cours ─── outils ───                  │  bandes = domaines (sans nom de dépôt)
└────────────────────────────────────────────────────────────┘
┌──────────────────────── 04 rythme             840×220 ────┐  7 jours × 24 h,
│ lun ░░░░░░▒▒▓▓█▓▒▒▒▓▓▒░░                                   │  axe x avec marque du lever
│ …            ↑ lever                                       │  et du coucher à Bidart
└────────────────────────────────────────────────────────────┘
┌──────────────────────── 05 WakaTime           840×180 ────┐  7 derniers jours :
│ 14 h 20 · Python ███████ · HTML ███ · éditeurs …           │  durée, langages, éditeurs
└────────────────────────────────────────────────────────────┘
┌──────────────────────── 06 ville              840×360 ────┐  ville isométrique fixe :
│        ▟▙   ▟█▙  ▟▙▟▙        ▟███▙                         │  1 bâtiment par semaine,
│ ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ │  hauteur = contributions
└────────────────────────────────────────────────────────────┘  jour : ombres longues, nuit : fenêtres allumées
  Projets (dépôts publics seulement)
  [ carte 07a ] [ carte 07b ] chacune 840×120, entourée d'un lien Markdown
  Contact (Markdown) : LinkedIn · portfolio
┌──────────────────────── 08 pied de page       840×64  ────┐  horizon + cartouche
│━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━│
│ WILSUNRISE / 08 · feuille 8/8                              │
└────────────────────────────────────────────────────────────┘
```

### Intégration

Chaque image est insérée ainsi :

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/banner-light.svg">
  <img src="assets/banner-light.svg" width="100%" alt="…">
</picture>
```

- **Liens :** ils ne fonctionnent pas à l'intérieur d'un SVG affiché comme image. Chaque carte de projet est donc enveloppée dans un `<a>` en Markdown.
- **Texte alternatif :** chaque `alt` décrit l'image et résume la donnée.

### Données

- La bannière est recalculée chaque jour par `generator/banner.py`, avec astral, pour l'ESTIA à Bidart (43.44°N, 1.55°W, fuseau Europe/Paris).
- Les cartes 02 à 06 sont générées par des scripts du dépôt, lancés par GitHub Actions.
- Les cartes ne contiennent que des **agrégats** : langages, heures, nombre de commits par mois. Les noms et descriptions des dépôts privés n'apparaissent jamais.
- Les commits de mise à jour sont signés par `github-actions[bot]`, jamais au nom de Wilson. Ils ne gonflent donc pas son graphe de contributions.
- **WakaTime :** clé API dans un secret du dépôt. Sans clé, la carte 05 est retirée du README.
- **La ville 06** utilise le calendrier de contributions public de GitHub, avec la palette ci-dessus.

## 7. Fichiers SVG à produire

Tous sont dans `assets/` et existent en `-light.svg` et `-dark.svg`.

| N° | Fichier | Taille (viewBox) | Animé | Générateur | État |
|---|---|---|---|---|---|
| 01 | `banner` | 840×260 | oui | `generator/banner.py` | fait |
| 02 | `card-languages` | 840×200 | non | à écrire | — |
| 03 | `card-timeline` | 840×220 | non | à écrire | — |
| 04 | `card-rhythm` | 840×220 | non | à écrire | — |
| 05 | `card-wakatime` | 840×180 | non | à écrire | — |
| 06 | `city` | 840×360 | non | à écrire | — |
| 07 | `project-<slug>` | 840×120 | non | à écrire | — |
| 08 | `footer` | 840×64 | scintillement léger la nuit | à écrire | — |

## 8. Vérification

`generator/preview.py` fait des captures avec Playwright, comme sur GitHub (image dans un `<img>` de 840 px) :

- moteurs Chromium et WebKit ;
- thèmes clair et sombre ;
- instants 0,5 s, 2 s et 4 s ;
- une capture « mouvement réduit », prise en ouvrant le SVG directement, car l'émulation de Playwright n'atteint pas un SVG chargé par `<img>`.
