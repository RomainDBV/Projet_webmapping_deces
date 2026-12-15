// Calculs de la carte, sans Leaflet ni DOM : agrégation des paquets, filtre de l'affichage,
// échelles et cadrage, géométrie des arcs et des gouttes, passage des mètres aux pixels, temps de la
// frise, étiquettes, tri du tableau, état de l'adresse.
// Testé par tests/web/test_flux.html.

export const VERSION = 1;
export const COLONNES = [
  "zone_naissance",
  "zone_deces",
  "periode_naissance",
  "periode_deces",
  "sexe",
  "poids",
];
export const MODES = ["nes_ici", "morts_ici", "ensemble"];
export const SENS = ["avancer", "remonter"];
/** Seuils proposés pour les arcs de la vue d'ensemble, en personnes par flux. */
export const SEUILS = [1, 2, 3, 5, 10, 20, 50, 100];
export const SEUIL_DEFAUT = 10;
const NOMBRE = new Intl.NumberFormat("fr-FR");
const POURCENTAGE = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 0 });
const RAYON_TERRE = 6378137; // m, sphère de Web Mercator (Leaflet : L.Projection.SphericalMercator.R)
const K_MERCATOR = 0.5 / (Math.PI * RAYON_TERRE); // coefficient de la transformation EPSG:3857 de Leaflet
const MOIS = [
  "janvier", "février", "mars", "avril", "mai", "juin",
  "juillet", "août", "septembre", "octobre", "novembre", "décembre",
];

/** Refuse un export d'une autre version ou aux colonnes inattendues. */
export function verifierExport(donnees) {
  if (donnees.version !== VERSION) {
    throw new Error(`export en version ${donnees.version}, attendu ${VERSION}`);
  }
  if (JSON.stringify(donnees.colonnes) !== JSON.stringify(COLONNES)) {
    throw new Error(`colonnes inattendues : ${donnees.colonnes}`);
  }
  return donnees;
}

/**
 * Paquets du mode : « nes_ici » garde ceux nés dans la zone, « morts_ici » ceux morts dans
 * la zone, « ensemble » tous. Sans boucles, les personnes nées et mortes dans la même zone
 * sont écartées. La zone est un identifiant ('DEP:75'), pas un rang.
 */
export function paquetsDe(donnees, mode, zone, avecBoucles) {
  if (!MODES.includes(mode)) throw new Error(`mode inconnu : ${mode}`);
  const rang = donnees.zones.indexOf(zone);
  return donnees.paquets.filter(
    ([n, d]) =>
      (mode !== "nes_ici" || n === rang) && (mode !== "morts_ici" || d === rang) && (avecBoucles || n !== d),
  );
}

/** Flux (zone de naissance, zone de décès) → poids, toutes périodes et sexes confondus. */
export function agreger(donnees, mode, zone, avecBoucles) {
  const parCouple = new Map();
  for (const [n, d, , , , poids] of paquetsDe(donnees, mode, zone, avecBoucles)) {
    const cle = n * donnees.zones.length + d;
    parCouple.set(cle, (parCouple.get(cle) ?? 0) + poids);
  }
  const flux = [];
  for (const [cle, poids] of parCouple) {
    const n = Math.floor(cle / donnees.zones.length);
    const d = cle % donnees.zones.length;
    flux.push({ naissance: donnees.zones[n], deces: donnees.zones[d], poids });
  }
  return flux.sort(
    (a, b) => b.poids - a.poids || a.naissance.localeCompare(b.naissance) || a.deces.localeCompare(b.deces),
  );
}

/**
 * Repères de la vue d'ensemble : personnes, nées dans un pays étranger, mortes dans un pays
 * étranger, nées et mortes dans la même zone.
 */
export function reperes(flux) {
  const r = { personnes: 0, neesALEtranger: 0, mortesALEtranger: 0, memeZone: 0 };
  for (const f of flux) {
    r.personnes += f.poids;
    if (f.naissance.startsWith("PAYS:")) r.neesALEtranger += f.poids;
    if (f.deces.startsWith("PAYS:")) r.mortesALEtranger += f.poids;
    if (f.naissance === f.deces) r.memeZone += f.poids;
  }
  return r;
}

/**
 * Flux triés pour le tableau : par nom de zone de naissance ou de décès (`nomDe` donne le
 * nom), ou par nombre de personnes ; à égalité, les plus forts d'abord.
 */
export function trierFlux(flux, cle, croissant, nomDe = (zone) => zone) {
  const signe = croissant ? 1 : -1;
  return [...flux].sort((a, b) => {
    const ordre = cle === "poids" ? a.poids - b.poids : nomDe(a[cle]).localeCompare(nomDe(b[cle]), "fr");
    return signe * ordre || b.poids - a.poids;
  });
}

/** Le bout des trajets qui n'est pas la zone choisie : décès pour « nes_ici » et la vue d'ensemble. */
export function autreBout(mode) {
  return mode === "morts_ici" ? "naissance" : "deces";
}

/** « nes_ici » se lit en avançant, « morts_ici » en remontant, la vue d'ensemble en avançant. */
export function sensParDefaut(mode) {
  return mode === "morts_ici" ? "remonter" : "avancer";
}

/** Cercles : le poids de chaque zone au bout demandé ('naissance' ou 'deces'). */
export function cercles(flux, bout) {
  const parZone = new Map();
  for (const f of flux) parZone.set(f[bout], (parZone.get(f[bout]) ?? 0) + f.poids);
  return [...parZone]
    .map(([zone, poids]) => ({ zone, poids }))
    .sort((a, b) => b.poids - a.poids || a.zone.localeCompare(b.zone));
}

export function total(flux) {
  return flux.reduce((somme, f) => somme + f.poids, 0);
}

/**
 * Ce que la carte affiche, sous un seul filtre : les flux du mode et de la zone, sans les
 * gouttes si elles sont masquées, dont les deux bouts sont dessinables (`dessinable(zone)`),
 * et en vue d'ensemble d'au moins `etat.seuil` personnes. Arcs, gouttes, cercles, tableau,
 * légende, points animés et compteurs partent tous de `flux` et de `paquets`.
 * `tous` : les flux du mode avant ce filtre ; `entreZones` : ses flux dessinables entre zones différentes.
 */
export function affichage(donnees, etat, dessinable) {
  const tous = agreger(donnees, etat.mode, etat.zone, etat.boucles);
  const dessinables = tous.filter((f) => dessinable(f.naissance) && dessinable(f.deces));
  const flux = etat.mode === "ensemble" ? dessinables.filter((f) => f.poids >= etat.seuil) : dessinables;
  const gardes = new Set(flux.map((f) => `${f.naissance}|${f.deces}`));
  const paquets = paquetsDe(donnees, etat.mode, etat.zone, etat.boucles).filter(([n, d]) =>
    gardes.has(`${donnees.zones[n]}|${donnees.zones[d]}`),
  );
  const entreZones = dessinables.filter((f) => f.naissance !== f.deces).length;
  return { tous, flux, paquets, entreZones };
}

/** Rôle d'un flux pour une zone mise en évidence : « part » (né là, mort ailleurs), « arrive » (l'inverse), sinon null. */
export function roleDansZone(f, zone) {
  if (!zone || f.naissance === f.deces) return null;
  if (f.naissance === zone) return "part";
  return f.deces === zone ? "arrive" : null;
}

/**
 * Zones à cadrer quand une zone est choisie : la zone, puis les autres bouts de ses flux, des
 * plus forts aux plus faibles, jusqu'à couvrir la part demandée des personnes. Rien en vue
 * d'ensemble.
 */
export function cadre(flux, mode, zone, part = 0.95) {
  if (mode === "ensemble" || !zone) return [];
  const bouts = cercles(flux, autreBout(mode));
  const objectif = part * total(flux);
  const retenues = [zone];
  let couvert = 0;
  for (const { zone: bout, poids } of bouts) {
    if (couvert >= objectif) break;
    if (!retenues.includes(bout)) retenues.push(bout);
    couvert += poids;
  }
  return retenues;
}

/** Rayon d'un cercle à surface proportionnelle au poids. */
export function rayon(poids, poidsMax, rayonMax, rayonMin = 2) {
  if (poidsMax <= 0) return rayonMin;
  return Math.max(rayonMin, rayonMax * Math.sqrt(poids / poidsMax));
}

/**
 * Épaisseur d'un arc, proportionnelle à la racine du poids, plafonnée à `epaisseurMax` : une
 * goutte plus forte que l'arc le plus fort ne dépasse pas son épaisseur.
 */
export function epaisseur(poids, poidsMax, epaisseurMax, epaisseurMin = 0.75) {
  if (poidsMax <= 0) return epaisseurMin;
  return Math.min(epaisseurMax, Math.max(epaisseurMin, epaisseurMax * Math.sqrt(poids / poidsMax)));
}

/**
 * Point de contrôle de l'arc de a à b, dans un plan où y croît vers le nord : décalé à
 * gauche du trajet, de courbure × la longueur.
 */
export function controle(a, b, courbure = 0.2) {
  return [(a[0] + b[0]) / 2 - (b[1] - a[1]) * courbure, (a[1] + b[1]) / 2 + (b[0] - a[0]) * courbure];
}

/** Point de la courbe de Bézier quadratique a → c → b à la fraction f, écrit dans `sortie`. */
export function pointBezier(a, c, b, f, sortie = [0, 0]) {
  const u = 1 - f;
  sortie[0] = u * u * a[0] + 2 * u * f * c[0] + f * f * b[0];
  sortie[1] = u * u * a[1] + 2 * u * f * c[1] + f * f * b[1];
  return sortie;
}

/** Arc de a à b : n + 1 points de la courbe, de a à b compris. */
export function courbe(a, b, courbure = 0.2, n = 24) {
  const c = controle(a, b, courbure);
  const points = [];
  for (let i = 0; i <= n; i++) points.push(pointBezier(a, c, b, i / n));
  return points;
}

/**
 * Goutte des personnes nées et mortes dans la même zone, en pixels (y écran vers le bas) :
 * une courbe de Bézier cubique qui part de l'ancre et y revient, pointe sur l'ancre,
 * renflée vers le haut et penchée à gauche. Sa hauteur est les trois quarts de `longueur`,
 * sa demi-largeur environ 0,29 × `largeur`.
 */
export const GOUTTE = { longueur: 52, largeur: 34, inclinaison: Math.PI / 6 };

/** Les deux points de contrôle de la goutte posée sur l'ancre. */
export function controlesDeGoutte(ancre, goutte = GOUTTE) {
  const ux = -Math.sin(goutte.inclinaison); // axe de la goutte : vers le haut, penché à gauche
  const uy = -Math.cos(goutte.inclinaison);
  const [vx, vy] = [-uy, ux]; // perpendiculaire à l'axe
  const { longueur: l, largeur: w } = goutte;
  return [
    [ancre[0] + l * ux + w * vx, ancre[1] + l * uy + w * vy],
    [ancre[0] + l * ux - w * vx, ancre[1] + l * uy - w * vy],
  ];
}

/** Point de la goutte à la fraction f : part de l'ancre (f = 0) et y revient (f = 1). */
export function pointDeGoutte(ancre, f, goutte = GOUTTE, sortie = [0, 0]) {
  const [c1, c2] = controlesDeGoutte(ancre, goutte);
  const u = 1 - f;
  const a = u * u * u + f * f * f; // les deux extrémités sont l'ancre
  const b = 3 * u * u * f;
  const c = 3 * u * f * f;
  sortie[0] = a * ancre[0] + b * c1[0] + c * c2[0];
  sortie[1] = a * ancre[1] + b * c1[1] + c * c2[1];
  return sortie;
}

/** La goutte posée sur l'ancre : n + 1 points, de l'ancre à l'ancre. */
export function courbeDeGoutte(ancre, goutte = GOUTTE, n = 32) {
  const points = [];
  for (let i = 0; i <= n; i++) points.push(pointDeGoutte(ancre, i / n, goutte));
  return points;
}

// --- Des mètres de Web Mercator aux pixels -------------------------------------------------

/**
 * Pixel du « monde » d'un point de Web Mercator (mètres), à l'échelle de Leaflet
 * (256 × 2^zoom) : la même transformation que L.CRS.EPSG3857, sans arrondi.
 */
export function pixelDuMonde(m, echelle, sortie = [0, 0]) {
  sortie[0] = echelle * (K_MERCATOR * m[0] + 0.5);
  sortie[1] = echelle * (-K_MERCATOR * m[1] + 0.5);
  return sortie;
}

/**
 * Pixel du conteneur de la carte d'un point de Web Mercator. `vue.echelle` est l'échelle du
 * zoom, `vue.decalage` l'origine des pixels de Leaflet (getPixelOrigin) plus la position, dans
 * le calque, du coin du conteneur (containerPointToLayerPoint([0, 0])). Sans arrondi, pour des
 * points qui glissent ; avec, le pixel du monde est arrondi comme Leaflet le fait pour ses
 * propres tracés.
 */
export function versConteneur(m, vue, arrondi = false, sortie = [0, 0]) {
  pixelDuMonde(m, vue.echelle, sortie);
  if (arrondi) {
    sortie[0] = Math.round(sortie[0]);
    sortie[1] = Math.round(sortie[1]);
  }
  sortie[0] -= vue.decalage[0];
  sortie[1] -= vue.decalage[1];
  return sortie;
}

// --- Temps -----------------------------------------------------------------------------
// Les dates sont des index de mois (année × 12 + mois − 1), en nombres réels : 24310,5 est
// le milieu de novembre 2025.

/** Milieu d'une période qui commence à l'index `periode` et dure `pas` mois. */
export function milieu(periode, pas) {
  return periode + pas / 2;
}

/**
 * Bornes de la frise : un mois entier avant la première naissance, un mois entier après le
 * dernier décès, de sorte qu'au début personne ne soit né et qu'à la fin tout le monde soit mort.
 */
export function bornesTemps(paquets, maille) {
  if (paquets.length === 0) return null;
  let premiere = Infinity;
  let derniere = -Infinity;
  for (const [, , pn, pd] of paquets) {
    premiere = Math.min(premiere, milieu(pn, maille.naissance));
    derniere = Math.max(derniere, milieu(pd, maille.deces));
  }
  return [Math.ceil(premiere) - 1, Math.floor(derniere) + 1];
}

/** Part de la vie écoulée à la date t, entre 0 (naissance b) et 1 (décès d). */
export function fraction(t, b, d) {
  if (d <= b) return t >= d ? 1 : 0;
  return Math.min(1, Math.max(0, (t - b) / (d - b)));
}

/** « a_naitre » avant la naissance, « morte » dès le décès, « en_vie » entre les deux. */
export function etatA(t, b, d) {
  if (t >= d) return "morte";
  return t < b ? "a_naitre" : "en_vie";
}

/** Personnes pas encore nées, en vie et mortes à la date t. */
export function comptesA(paquets, maille, t) {
  const comptes = { aNaitre: 0, enVie: 0, mortes: 0 };
  const cles = { a_naitre: "aNaitre", en_vie: "enVie", morte: "mortes" };
  for (const [, , pn, pd, , poids] of paquets) {
    comptes[cles[etatA(t, milieu(pn, maille.naissance), milieu(pd, maille.deces))]] += poids;
  }
  return comptes;
}

/**
 * Disques des deux bouts à la date t, par rang de zone, quel que soit le sens de lecture : les
 * personnes pas encore nées à leur zone de naissance, les mortes à leur zone de décès. En
 * avançant, les premiers se vident et les seconds se remplissent ; en remontant, l'inverse.
 */
export function cumulsA(paquets, maille, t) {
  const naissance = new Map();
  const deces = new Map();
  for (const [n, d, pn, pd, , poids] of paquets) {
    const etat = etatA(t, milieu(pn, maille.naissance), milieu(pd, maille.deces));
    if (etat === "a_naitre") naissance.set(n, (naissance.get(n) ?? 0) + poids);
    else if (etat === "morte") deces.set(d, (deces.get(d) ?? 0) + poids);
  }
  return { naissance, deces };
}

/** « novembre 2026 » : le mois qui contient la date t. */
export function formaterMois(t) {
  const index = Math.floor(t);
  const annee = Math.floor(index / 12);
  return `${MOIS[index - 12 * annee]} ${annee}`;
}

/** La plus grande valeur de la suite 1, 2, 5, 10, 20, 50, 100… qui ne dépasse pas v ; 1 au moins. */
export function arrondi125(v) {
  if (v < 1) return 1;
  let puissance = 10 ** Math.floor(Math.log10(v));
  if (puissance * 10 <= v) puissance *= 10; // Math.log10 peut tomber juste sous l'entier
  if (puissance > v) puissance /= 10;
  const m = v / puissance;
  return (m >= 5 ? 5 : m >= 2 ? 2 : 1) * puissance;
}

/** Valeurs rondes de la suite 1-2-5 pour la légende : sous le maximum, puis sous son quart et son seizième. */
export function valeursDeLegende(poidsMax) {
  if (poidsMax < 1) return [];
  return [...new Set([poidsMax, poidsMax / 4, poidsMax / 16].map(arrondi125))];
}

/** « 13 % », avec une espace insécable. */
export function formaterPart(part) {
  return POURCENTAGE.format(part).replace(/[\u202f\u00a0 ]/g, "\u00a0");
}

// --- Étiquettes ----------------------------------------------------------------------------

function chevauchent(a, b) {
  return a.gauche < b.droite && b.gauche < a.droite && a.haut < b.bas && b.haut < a.bas;
}

/**
 * Place les étiquettes des cercles sans qu'elles se chevauchent, en pixels du conteneur.
 * Chaque candidat { x, y, r, largeur, hauteur } (centre et rayon du cercle, taille du texte),
 * dans l'ordre reçu (le plus gros d'abord), prend la première place libre, à droite puis à
 * gauche de son cercle, entièrement dans le cadre [largeur, hauteur]. Au plus `limite`
 * étiquettes ; rend les candidats placés, avec `gauche` et `haut`.
 */
export function placerEtiquettes(candidats, cadre, limite = 12, marge = 3) {
  const posees = [];
  for (const c of candidats) {
    if (posees.length >= limite) break;
    const haut = c.y - c.hauteur / 2;
    for (const gauche of [c.x + c.r + marge, c.x - c.r - marge - c.largeur]) {
      const boite = { gauche, haut, droite: gauche + c.largeur, bas: haut + c.hauteur };
      const dedans = boite.gauche >= 0 && boite.haut >= 0 && boite.droite <= cadre[0] && boite.bas <= cadre[1];
      if (dedans && !posees.some((p) => chevauchent(p.boite, boite))) {
        posees.push({ ...c, gauche, haut, boite });
        break;
      }
    }
  }
  return posees.map(({ boite, ...placee }) => placee);
}

export function formater(n) {
  return NOMBRE.format(n).replace(/ /g, " ");
}

/**
 * État de la carte lu dans l'adresse : #mode=nes_ici&zone=DEP:75&boucles=1&seuil=50&sens=remonter.
 * Vue d'ensemble par défaut, gouttes masquées sauf `boucles=1` ; un seuil hors de SEUILS donne
 * SEUIL_DEFAUT ; sans sens valide, celui du mode.
 */
export function lireEtat(hash) {
  const parametres = new URLSearchParams(hash.replace(/^#/, ""));
  const mode = MODES.includes(parametres.get("mode")) ? parametres.get("mode") : "ensemble";
  const seuil = Number(parametres.get("seuil"));
  const sens = parametres.get("sens");
  return {
    mode,
    zone: parametres.get("zone") || null,
    boucles: parametres.get("boucles") === "1",
    seuil: SEUILS.includes(seuil) ? seuil : SEUIL_DEFAUT,
    sens: SENS.includes(sens) ? sens : sensParDefaut(mode),
  };
}

/** L'adresse de l'état ; les valeurs par défaut n'y sont pas écrites. */
export function ecrireEtat(etat) {
  const parametres = new URLSearchParams({ mode: etat.mode });
  if (etat.zone) parametres.set("zone", etat.zone);
  if (etat.boucles) parametres.set("boucles", "1");
  if (etat.seuil !== SEUIL_DEFAUT) parametres.set("seuil", String(etat.seuil));
  if (etat.sens !== sensParDefaut(etat.mode)) parametres.set("sens", etat.sens);
  return `#${parametres.toString().replace(/%3A/g, ":")}`;
}
