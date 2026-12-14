// Calculs de la carte, sans Leaflet ni DOM : agrégation des paquets, échelles, seuil et
// cadrage, géométrie des arcs, temps de la frise, état de l'adresse.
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

/** Le bout des trajets qui n'est pas la zone choisie : décès pour « nes_ici » et la vue d'ensemble. */
export function autreBout(mode) {
  return mode === "morts_ici" ? "naissance" : "deces";
}

/** « nes_ici » se lit en avançant, « morts_ici » en remontant, la vue d'ensemble en avançant. */
export function sensParDefaut(mode) {
  return mode === "morts_ici" ? "remonter" : "avancer";
}

/** Où arrivent les personnes au bout de la lecture : au décès en avançant, à la naissance en remontant. */
export function boutDArrivee(sens) {
  return sens === "remonter" ? "naissance" : "deces";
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

/** Les flux entre zones différentes d'au moins `seuil` personnes, dans l'ordre reçu. */
export function auDessusDuSeuil(flux, seuil) {
  return flux.filter((f) => f.naissance !== f.deces && f.poids >= seuil);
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

/** Épaisseur d'un arc, proportionnelle à la racine du poids. */
export function epaisseur(poids, poidsMax, epaisseurMax, epaisseurMin = 0.75) {
  if (poidsMax <= 0) return epaisseurMin;
  return Math.max(epaisseurMin, epaisseurMax * Math.sqrt(poids / poidsMax));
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

/** Centre de la boucle d'une zone : un cercle de rayon r posé sur l'ancre, au-dessus (y écran vers le bas). */
export function centreDeBoucle(ancre, r) {
  return [ancre[0], ancre[1] - r];
}

/** Point de la boucle à la fraction f : part de l'ancre, passe par la gauche, revient à l'ancre. */
export function pointDeBoucle(ancre, r, f, sortie = [0, 0]) {
  const angle = 2 * Math.PI * f;
  sortie[0] = ancre[0] - r * Math.sin(angle);
  sortie[1] = ancre[1] - r + r * Math.cos(angle);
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
 * Personnes arrivées au bout de la lecture à la date t, par rang de zone : en avançant, les
 * mortes, à leur zone de décès ; en remontant, les pas encore nées, à leur zone de naissance.
 */
export function cumulsA(paquets, maille, t, sens) {
  const cumuls = new Map();
  for (const [n, d, pn, pd, , poids] of paquets) {
    const etat = etatA(t, milieu(pn, maille.naissance), milieu(pd, maille.deces));
    const rang = sens === "remonter" ? (etat === "a_naitre" ? n : -1) : etat === "morte" ? d : -1;
    if (rang >= 0) cumuls.set(rang, (cumuls.get(rang) ?? 0) + poids);
  }
  return cumuls;
}

/** « novembre 2026 » : le mois qui contient la date t. */
export function formaterMois(t) {
  const index = Math.floor(t);
  const annee = Math.floor(index / 12);
  return `${MOIS[index - 12 * annee]} ${annee}`;
}

/** Trois valeurs rondes pour la légende des cercles : le maximum, puis environ un quart et un seizième. */
export function valeursDeLegende(poidsMax) {
  if (poidsMax <= 0) return [];
  const arrondir = (v) => {
    const puissance = 10 ** Math.max(0, Math.floor(Math.log10(v)));
    return Math.max(1, Math.round(v / puissance) * puissance);
  };
  const valeurs = [poidsMax, arrondir(poidsMax / 4), arrondir(poidsMax / 16)];
  return [...new Set(valeurs)].filter((v) => v <= poidsMax);
}

export function formater(n) {
  return NOMBRE.format(n).replace(/ /g, " ");
}

/**
 * État de la carte lu dans l'adresse : #mode=nes_ici&zone=DEP:75&boucles=0&seuil=50&sens=remonter.
 * Vue d'ensemble par défaut ; un seuil hors de SEUILS donne SEUIL_DEFAUT ; sans sens valide,
 * celui du mode.
 */
export function lireEtat(hash) {
  const parametres = new URLSearchParams(hash.replace(/^#/, ""));
  const mode = MODES.includes(parametres.get("mode")) ? parametres.get("mode") : "ensemble";
  const seuil = Number(parametres.get("seuil"));
  const sens = parametres.get("sens");
  return {
    mode,
    zone: parametres.get("zone") || null,
    boucles: parametres.get("boucles") !== "0",
    seuil: SEUILS.includes(seuil) ? seuil : SEUIL_DEFAUT,
    sens: SENS.includes(sens) ? sens : sensParDefaut(mode),
  };
}

/** L'adresse de l'état ; les valeurs par défaut n'y sont pas écrites. */
export function ecrireEtat(etat) {
  const parametres = new URLSearchParams({ mode: etat.mode });
  if (etat.zone) parametres.set("zone", etat.zone);
  if (!etat.boucles) parametres.set("boucles", "0");
  if (etat.seuil !== SEUIL_DEFAUT) parametres.set("seuil", String(etat.seuil));
  if (etat.sens !== sensParDefaut(etat.mode)) parametres.set("sens", etat.sens);
  return `#${parametres.toString().replace(/%3A/g, ":")}`;
}
