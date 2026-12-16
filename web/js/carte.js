// Carte Leaflet : fond, zones cliquables (un carré pour une zone sans contour ; un clic dans le
// vide désélectionne), choix du mode, flux pondérés et gouttes des personnes nées et mortes dans
// la même zone, demi-cercles aux deux bouts, étiquettes des plus gros cercles, recentrage sur la
// zone choisie, réglages (gouttes, flux et cercles tracés ou non, seuil, nombre maximum de flux,
// apparence ; chaque curseur a son champ, pour taper une valeur exacte), tableau des flux
// affichés dont le survol allume le flux, replié quand les flux ne sont pas tracés. Tout ce qui est affiché part du même
// filtre (`affichage` dans flux.js). Cercles et personnes animées sont dessinés par animation.js,
// les infobulles « ? » par aide.js ; les calculs sont dans flux.js. Ce module ne fait que dessiner
// et relier les commandes.
//
// Vocabulaire de l'interface : flux, personnes, zone (jamais « arc », « paquet » ni « point »).

import { boutonAide, brancherAides } from "./aide.js";
import { creerAnimation } from "./animation.js";
import {
  affichage,
  APPARENCE,
  autreBout,
  borner,
  cadre,
  cercles,
  courbe,
  courbeDeGoutte,
  cransDuMaximum,
  cransDuSeuil,
  ecrireEtat,
  epaisseur,
  etatParDefaut,
  formater,
  formaterPart,
  GOUTTE,
  lireEtat,
  lireSaisie,
  placerEtiquettes,
  rangDuCran,
  rayon,
  reperes,
  roleDansZone,
  sensParDefaut,
  seuilParDefaut,
  total,
  trierFlux,
  valeursDeLegende,
  verifierExport,
} from "./flux.js";

const L = window.L;
const FICHIER_PAQUETS = "data/paquets-2026-m11.json";
const FICHIER_ZONES = "data/zones.geojson";
const RAYON_MIN = 3; // px, plus petit cercle ; le plus grand est un réglage d'apparence
const RENFORT_GOUTTE = 1.25; // les gouttes, courtes, sont un peu plus opaques que les flux
// En vue d'ensemble sans zone choisie, chaque zone a sa goutte, presque toujours plus forte que
// le flux le plus fort : plafonnées, elles couvriraient la France. Elles y sont en trait fin.
const GOUTTE_ENSEMBLE = { epaisseur: 1.25, opacite: 0.45 };
const ESTOMPE = 0.35; // facteur d'opacité des flux pendant l'animation
const TOLERANCE = 5; // px ajoutés autour des tracés pour le survol et le clic
const COTE_CARRE = 4; // px, demi-côté du carré d'une zone sans contour
const PART_CADREE = 0.95; // part des personnes dont l'autre bout entre dans le cadre
const ZOOM_CADRE_MAX = 7;
const CONTOUR_CADRE_MAX = 15; // degrés : un contour plus large ou plus haut (Algérie…) n'est pas cadré, son ancre l'est
const CANDIDATS_MAX = 40; // cercles visibles essayés pour les étiquettes, les plus gros d'abord
const NOMS_A_PART = { INCONNU: "Lieu inconnu", NON_RENSEIGNE: "Lieu non renseigné", "PAYS:INCONNU": "Pays inconnu" };
// Personnes écartées avant la carte, par motif : [singulier, pluriel], après le nombre.
const MOTIFS = {
  doublon: ["inscrite en double", "inscrites en double"],
  opposition: ["dont le décès fait l'objet d'une opposition à la diffusion", "dont le décès fait l'objet d'une opposition à la diffusion"],
  annee_inconnue: ["à l'année de naissance ou de décès inconnue", "à l'année de naissance ou de décès inconnue"],
  date_invalide: ["à la date impossible", "aux dates impossibles"],
  naissance_apres_deces: ["née après son décès selon le fichier", "nées après leur décès selon le fichier"],
  age_improbable: ["morte à plus de 120 ans selon le fichier", "mortes à plus de 120 ans selon le fichier"],
};
const AIDE_CERCLES =
  "La surface d'un demi-cercle est proportionnelle au nombre de personnes : à gauche celles nées dans la zone, à droite celles qui y sont mortes. Pendant la lecture, le bleu se vide à chaque naissance et l'orange se remplit à chaque décès.";
// Cases à cocher des réglages : identifiant → clé de l'état.
const CASES = { boucles: "boucles", tracer: "tracer", "tracer-cercles": "tracerCercles" };
const GROUPES = [
  ["DEP:", "Départements"],
  ["COM:", "Collectivités d'outre-mer"],
  ["PAYS:", "Pays et territoires"],
];

/**
 * Carré d'une zone sans contour : un CircleMarker (même survol, même clic) tracé en carré,
 * pour qu'on le lise comme un bout de terre et non comme un cercle proportionnel. Passe par
 * l'API interne du rendu canvas de Leaflet 1.9.4 (_ctx, _drawing, _fillStroke).
 */
const Carre = L.CircleMarker.extend({
  _updatePath() {
    const rendu = this._renderer;
    if (!rendu._drawing || this._empty()) return;
    const p = this._point;
    const c = Math.max(Math.round(this._radius), 1);
    rendu._ctx.beginPath();
    rendu._ctx.rect(p.x - c, p.y - c, 2 * c, 2 * c);
    rendu._fillStroke(rendu._ctx, this);
  },
});

const etat = lireEtat(location.hash);
const zones = new Map(); // identifiant → { nom, ancre, couche }
const coucheFlux = L.layerGroup();
let donnees;
let rangs; // identifiant → rang de la zone dans l'export
let carte;
let coucheZones;
let coucheFond;
let coucheCarres;
let calqueEtiquettes;
let animation;
let ancresMetres = []; // par rang de zone de l'export : [x, y] en Web Mercator, ou null
let gouttes = []; // { couche, ancre } : à replacer à chaque zoom
let traces = []; // { couche, opacite } : flux et gouttes, estompés pendant l'animation
let traitsParCouple = new Map(); // « naissance|décès » → tracé (sur la carte ou non), pour le survol du tableau
let surligne = null; // { couche, style, ajoutee } : le tracé allumé, son style d'origine, ajouté pour l'occasion
let dernierDessin = null;
let tri = { cle: "poids", croissant: false };
let couleurs = {};
let personnesRetenues = 0; // toutes les personnes de l'export
let crans = { seuil: [1], max: [Infinity] }; // valeurs des positions des deux curseurs, refaites à chaque dessin
let tracerSuivi = true; // « Tracer les flux » tel que le panneau des flux l'a suivi (ouvert au chargement)
// Bornes des valeurs tapées au clavier ; celles de l'apparence sont dans APPARENCE. Le seuil va
// jusqu'au plus fort flux candidat (refait à chaque dessin), le maximum n'a pas de plafond.
const limites = { seuil: { min: 1, max: Infinity }, max: { min: 1, tous: true } };

// --- Outils -----------------------------------------------------------------------------

function element(nom, classe, ...enfants) {
  const el = document.createElement(nom);
  if (classe) el.className = classe;
  el.append(...enfants); // texte inséré comme nœud de texte, jamais comme HTML
  return el;
}

function chiffre(n, classe = "") {
  return element("span", `chiffre ${classe}`.trim(), formater(n));
}

function pluriel(n, singulier, plurielle) {
  return n > 1 ? plurielle : singulier;
}

function nomDe(zone) {
  return zones.get(zone)?.nom ?? NOMS_A_PART[zone] ?? zone;
}

function estFrancaise(zone) {
  return zone.startsWith("DEP:") || zone.startsWith("COM:");
}

function cleDe(f) {
  return `${f.naissance}|${f.deces}`;
}

/** Infobulle de la carte : le titre en gras, puis le nombre de personnes et sa précision. */
function infobulle(titre, personnes, precision = "") {
  if (personnes === undefined) return element("span", "", titre);
  const nombre = `${formater(personnes)} ${pluriel(personnes, "personne", "personnes")}`;
  return element("span", "", element("strong", "", titre), ` : ${nombre}${precision ? ` ${precision}` : ""}`);
}

function lireCouleurs() {
  const style = getComputedStyle(document.documentElement);
  const v = (nom) => style.getPropertyValue(nom).trim();
  couleurs = {
    terre: v("--terre"),
    france: v("--terre-france"),
    survol: v("--terre-survol"),
    franceSurvol: v("--france-survol"),
    frontiere: v("--frontiere"),
    choisie: v("--zone-choisie"),
    contour: v("--contour-choisi"),
    carre: v("--trait-carre"),
    naissance: v("--naissance"),
    deces: v("--deces"),
    rail: v("--rail"),
    vivant: v("--vivant"),
    surface: v("--surface"),
    texte2: v("--texte-2"),
  };
}

// --- Fond et zones -------------------------------------------------------------------

function terreDe(zone) {
  return estFrancaise(zone) ? couleurs.france : couleurs.terre;
}

function styleFond() {
  return { fillColor: couleurs.terre, fillOpacity: 1, color: couleurs.frontiere, weight: 1 };
}

function styleZone(entite) {
  const zone = entite.properties.zone;
  const choisie = zone === etat.zone;
  return {
    fillColor: choisie ? couleurs.choisie : terreDe(zone),
    fillOpacity: 1,
    color: choisie ? couleurs.contour : couleurs.frontiere,
    weight: choisie ? 1.5 : 1,
  };
}

function styleCarre(zone) {
  const choisie = zone === etat.zone;
  return {
    radius: COTE_CARRE,
    fillColor: choisie ? couleurs.choisie : terreDe(zone),
    fillOpacity: 1,
    color: choisie ? couleurs.contour : couleurs.carre,
    weight: choisie ? 1.5 : 1,
  };
}

function collection(entites) {
  return { type: "FeatureCollection", features: entites };
}

function creerCarte(geojson) {
  carte = L.map("carte", {
    renderer: L.canvas({ tolerance: TOLERANCE }),
    minZoom: 2,
    maxZoom: 10,
    zoomSnap: 0.5,
    maxBounds: [[-85, -240], [85, 240]],
    maxBoundsViscosity: 0.8,
  }).setView([43.5, 4], 4.5);
  carte.attributionControl.addAttribution("Contours : Etalab et IGN (ODbL), Natural Earth");

  for (const entite of geojson.features) {
    const { zone, nom, ancre } = entite.properties;
    if (zone && ancre) zones.set(zone, { nom, ancre: L.latLng(ancre[1], ancre[0]), couche: null });
  }
  const projection = L.Projection.SphericalMercator;
  ancresMetres = donnees.zones.map((zone) => {
    if (!zones.has(zone)) return null;
    const p = projection.project(zones.get(zone).ancre);
    return [p.x, p.y];
  });
  rangs = new Map(donnees.zones.map((zone, rang) => [zone, rang]));

  const dessinees = geojson.features.filter((e) => e.geometry);
  coucheFond = L.geoJSON(collection(dessinees.filter((e) => !e.properties.zone)), {
    style: styleFond,
    interactive: false,
  }).addTo(carte);

  coucheZones = L.geoJSON(collection(dessinees.filter((e) => e.properties.zone)), {
    style: styleZone,
    onEachFeature(entite, couche) {
      const zone = entite.properties.zone;
      zones.get(zone).couche = couche;
      couche.bindTooltip(() => infobulle(entite.properties.nom), { sticky: true });
      couche.on({
        click: (e) => choisirZone(zone, e),
        mouseover: () => zone !== etat.zone && couche.setStyle({ fillColor: estFrancaise(zone) ? couleurs.franceSurvol : couleurs.survol }),
        mouseout: () => coucheZones.resetStyle(couche),
      });
    },
  }).addTo(carte);

  // Zones sans contour (ancre seule) : un petit carré cliquable, couleur de terre.
  coucheCarres = L.layerGroup().addTo(carte);
  for (const entite of geojson.features.filter((e) => e.properties.zone && !e.geometry)) {
    const zone = entite.properties.zone;
    const carre = new Carre(zones.get(zone).ancre, styleCarre(zone));
    carre.bindTooltip(() => infobulle(entite.properties.nom));
    carre.on("click", (e) => choisirZone(zone, e));
    carre.zone = zone;
    coucheCarres.addLayer(carre);
  }

  coucheFlux.addTo(carte);
  const calque = carte.createPane("etiquettes");
  calque.style.zIndex = 460; // au-dessus de l'animation (450), sous les infobulles (650)
  calque.style.pointerEvents = "none";
  calqueEtiquettes = L.DomUtil.create("div", "leaflet-zoom-hide", calque);
  carte.on("click", deselectionner); // la mer, le fond de carte, le vide
  carte.on("zoomend", placerGouttes);
  carte.on("moveend resize", poserEtiquettes);
  animation = creerAnimation(carte, { surAvancement: estomper });
}

/** Styles des zones ; la zone choisie passe devant ses voisines, les carrés devant elle, les flux devant tout. */
function restylerZones() {
  coucheFond.setStyle(styleFond);
  coucheZones.setStyle(styleZone);
  zones.get(etat.zone)?.couche?.bringToFront();
  coucheCarres.eachLayer((carre) => {
    carre.setStyle(styleCarre(carre.zone));
    carre.bringToFront();
  });
}

// --- Flux ------------------------------------------------------------------------------

/** Le tracé d'un flux de a à b : une courbe calculée en Web Mercator, ramenée en latitude et longitude. */
function arc(a, b) {
  const projection = L.Projection.SphericalMercator;
  const [pa, pb] = [projection.project(a), projection.project(b)];
  return courbe([pa.x, pa.y], [pb.x, pb.y], etat.apparence.courbure / 100).map(([x, y]) => projection.unproject(L.point(x, y)));
}

/** La goutte posée sur l'ancre, en coordonnées géographiques pour le zoom courant. */
function goutte(ancre) {
  const p = carte.latLngToLayerPoint(ancre);
  return courbeDeGoutte([p.x, p.y]).map(([x, y]) => carte.layerPointToLatLng(L.point(x, y)));
}

function placerGouttes() {
  for (const { couche, ancre } of gouttes) couche.setLatLngs(goutte(ancre));
}

/** Pendant l'animation, flux et gouttes s'estompent : ils ne servent plus que de rails aux personnes. */
function estomper(enCours) {
  for (const { couche, opacite } of traces) couche.setStyle({ opacity: enCours ? opacite * ESTOMPE : opacite });
}

/** Arrête le clic : sans cela, il atteindrait la carte, qui désélectionnerait la zone. */
function garderLeClic(e) {
  L.DomEvent.stopPropagation(e);
}

/**
 * Prépare les flux et les gouttes affichés (sur la carte seulement si « Tracer les flux » est
 * coché) et les cibles (transparentes) des demi-cercles, que l'animation dessine ; rend ce qu'il
 * faut pour le panneau et l'animation. Tout part de `affichage` : flux, gouttes, cercles,
 * tableau, légende, résumé, personnes animées et compteurs suivent le même filtre.
 * En vue d'ensemble, une zone choisie ne garde que ses flux : ceux qui en partent en bleu,
 * ceux qui y arrivent en orange.
 */
function dessinerFlux() {
  effacerSurlignage();
  coucheFlux.clearLayers();
  gouttes = [];
  traces = [];
  traitsParCouple = new Map();
  if (etat.mode !== "ensemble" && !etat.zone) return null;

  const { tous, candidats, auSeuil, flux, paquets } = affichage(donnees, etat, (zone) => zones.has(zone));
  const arcs = flux.filter((f) => f.naissance !== f.deces);
  const enBoucle = flux.filter((f) => f.naissance === f.deces);
  const anneaux = ["naissance", "deces"]
    .flatMap((bout) => cercles(flux, bout).map((c) => ({ ...c, bout })))
    .sort((a, b) => b.poids - a.poids);
  const sansAncre = total(tous.filter((f) => !zones.has(f.naissance) || !zones.has(f.deces)));
  // L'échelle des épaisseurs suit les flux entre zones seuls : une goutte forte (le Nord, 1 411
  // personnes, contre 164 pour son flux le plus fort) ne les écrase pas ; elle est plafonnée.
  const maxTrait = Math.max(0, ...arcs.map((f) => f.poids)) || Math.max(0, ...enBoucle.map((f) => f.poids));
  const maxCercle = anneaux.length ? anneaux[0].poids : 0;
  const { epaisseur: epaisseurMax, opacite, cercles: rayonMax } = etat.apparence;
  const opaciteFlux = opacite / 100;
  const ensemble = etat.mode === "ensemble";
  const role = (f) => (ensemble ? roleDansZone(f, etat.zone) : null);
  const couleurDuRole = { part: couleurs.naissance, arrive: couleurs.deces };
  const garder = (f, couche, opaciteCouche) => {
    couche.on("click", garderLeClic);
    traces.push({ couche, opacite: opaciteCouche });
    traitsParCouple.set(cleDe(f), couche);
    if (etat.tracer) coucheFlux.addLayer(couche);
  };

  // Les plus forts dessus.
  for (const f of [...arcs].reverse()) {
    const trait = L.polyline(arc(zones.get(f.naissance).ancre, zones.get(f.deces).ancre), {
      color: couleurDuRole[role(f)] ?? couleurs.rail,
      weight: epaisseur(f.poids, maxTrait, epaisseurMax),
      opacity: opaciteFlux,
      lineCap: "round",
    });
    trait.bindTooltip(() => infobulle(`${nomDe(f.naissance)} → ${nomDe(f.deces)}`, f.poids), { sticky: true });
    garder(f, trait, opaciteFlux);
  }
  const fines = ensemble && !etat.zone;
  const opaciteGoutte = fines ? GOUTTE_ENSEMBLE.opacite : Math.min(1, opaciteFlux * RENFORT_GOUTTE);
  for (const f of enBoucle) {
    const ancre = zones.get(f.naissance).ancre;
    const couche = L.polyline(goutte(ancre), {
      color: couleurs.rail,
      weight: fines ? GOUTTE_ENSEMBLE.epaisseur : epaisseur(f.poids, maxTrait, epaisseurMax),
      opacity: opaciteGoutte,
      lineJoin: "round",
    });
    couche.bindTooltip(() => infobulle(nomDe(f.naissance), f.poids, "nées et mortes dans la zone"), { sticky: true });
    gouttes.push({ couche, ancre });
    garder(f, couche, opaciteGoutte);
  }
  // Les demi-cercles sont dessinés par animation.js ; ici, un cercle transparent par zone, du
  // rayon du plus grand de ses deux demi-cercles, porte l'infobulle et le clic (les plus petits,
  // ajoutés en dernier, passent devant). Sans cercles tracés, ni cible ni infobulle.
  const parZone = new Map();
  for (const a of etat.tracerCercles ? anneaux : []) parZone.set(a.zone, { ...parZone.get(a.zone), [a.bout]: a.poids });
  for (const [zone, t] of [...parZone].sort((p, q) => Math.max(q[1].naissance ?? 0, q[1].deces ?? 0) - Math.max(p[1].naissance ?? 0, p[1].deces ?? 0))) {
    const cible = L.circleMarker(zones.get(zone).ancre, {
      radius: rayon(Math.max(t.naissance ?? 0, t.deces ?? 0), maxCercle, rayonMax, RAYON_MIN),
      stroke: false,
      fillOpacity: 0,
    });
    const morceaux = [t.naissance && `${formater(t.naissance)} nées ici`, t.deces && `${formater(t.deces)} mortes ici`].filter(Boolean);
    cible.bindTooltip(() => element("span", "", element("strong", "", nomDe(zone)), ` : ${morceaux.join(", ")}`));
    cible.on("click", (e) => choisirZone(zone, e));
    coucheFlux.addLayer(cible);
  }
  return { tous, candidats, auSeuil, flux, paquets, arcs, enBoucle, anneaux, sansAncre, maxTrait, maxCercle };
}

// --- Surlignage d'un flux, au survol du tableau ----------------------------------------

function styleSurligne(epaisseurDeBase) {
  return { color: couleurs.contour, opacity: 1, weight: Math.max(3, epaisseurDeBase + 2) };
}

/** Allume le tracé du flux (chaque ligne du tableau est un flux affiché), même si les flux ne sont pas tracés. */
function surligner(f) {
  effacerSurlignage();
  const trace = traitsParCouple.get(cleDe(f));
  if (!trace) return;
  const { color, opacity, weight } = trace.options;
  const ajoutee = !coucheFlux.hasLayer(trace);
  if (ajoutee) coucheFlux.addLayer(trace);
  trace.setStyle(styleSurligne(weight));
  trace.bringToFront();
  surligne = { couche: trace, style: { color, opacity, weight }, ajoutee };
}

function effacerSurlignage() {
  if (!surligne) return;
  surligne.couche.setStyle(surligne.style);
  if (surligne.ajoutee) coucheFlux.removeLayer(surligne.couche);
  surligne = null;
}

// --- Étiquettes ---------------------------------------------------------------------------

/**
 * Étiquettes des plus gros cercles visibles : nom de la zone et totaux (losange bleu pour
 * les naissances, orange pour les décès). Replacées à chaque déplacement ou zoom : plus on
 * zoome, plus il y a de place. Leur nombre maximum est un réglage d'apparence ; sans cercles
 * tracés, pas d'étiquettes.
 */
function poserEtiquettes() {
  calqueEtiquettes.replaceChildren();
  const limite = etat.apparence.noms;
  if (!dernierDessin || dernierDessin.maxCercle === 0 || limite === 0 || !etat.tracerCercles) return;
  const taille = carte.getSize();
  const totaux = new Map();
  for (const { zone, bout, poids } of dernierDessin.anneaux) {
    const t = totaux.get(zone) ?? { naissance: 0, deces: 0, max: 0 };
    t[bout] = poids;
    t.max = Math.max(t.max, poids);
    totaux.set(zone, t);
  }
  const candidats = [];
  for (const [zone, t] of [...totaux].sort((a, b) => b[1].max - a[1].max)) {
    const p = carte.latLngToContainerPoint(zones.get(zone).ancre);
    if (p.x < 0 || p.y < 0 || p.x > taille.x || p.y > taille.y) continue;
    const div = element("div", "etiquette", element("span", "nom", nomDe(zone)));
    if (t.naissance) div.append(" ", chiffre(t.naissance, "cle-naissance"));
    if (t.deces) div.append(" ", chiffre(t.deces, "cle-deces"));
    calqueEtiquettes.append(div);
    candidats.push({ div, x: p.x, y: p.y, r: rayon(t.max, dernierDessin.maxCercle, etat.apparence.cercles, RAYON_MIN) });
    if (candidats.length >= Math.max(CANDIDATS_MAX, 3 * limite)) break;
  }
  for (const c of candidats) {
    c.largeur = c.div.offsetWidth;
    c.hauteur = c.div.offsetHeight;
  }
  const placees = placerEtiquettes(candidats, [taille.x, taille.y], limite);
  const gardees = new Set(placees.map((p) => p.div));
  for (const c of candidats) if (!gardees.has(c.div)) c.div.remove();
  for (const p of placees) L.DomUtil.setPosition(p.div, carte.containerPointToLayerPoint([p.gauche, p.haut]));
}

/** Recentre la carte sur la zone choisie et les autres bouts de ses flux (95 % des personnes). */
function recentrer(dessin) {
  if (!dessin || etat.mode === "ensemble" || !etat.zone) return;
  const cadrees = cadre(dessin.flux, etat.mode, etat.zone, PART_CADREE);
  const bornes = L.latLngBounds(cadrees.map((zone) => zones.get(zone).ancre));
  const contour = zones.get(etat.zone).couche?.getBounds();
  if (contour && contour.getEast() - contour.getWest() < CONTOUR_CADRE_MAX && contour.getNorth() - contour.getSouth() < CONTOUR_CADRE_MAX) {
    bornes.extend(contour);
  }
  carte.fitBounds(bornes, { padding: [40, 40], maxZoom: ZOOM_CADRE_MAX });
}

// --- Panneau ---------------------------------------------------------------------------

/** « a, b et c ». */
function enumerer(morceaux) {
  return morceaux.length < 2 ? morceaux.join("") : `${morceaux.slice(0, -1).join(", ")} et ${morceaux.at(-1)}`;
}

/** L'explication du total des personnes : celles du fichier, moins celles écartées avant la carte. */
function aideRetenues() {
  const ecartees = Object.entries(donnees.comptes)
    .filter(([, n]) => n > 0)
    .map(([motif, n]) => `${formater(n)} ${MOTIFS[motif] ? pluriel(n, ...MOTIFS[motif]) : motif}`);
  return ecartees.length ? `Toutes les personnes du fichier, sauf ${enumerer(ecartees)}.` : "Toutes les personnes du fichier.";
}

/** Le résumé décrit ce qui est affiché, avec le même filtre que la carte. */
function ecrireResume(dessin) {
  const resume = document.getElementById("resume");
  const morceaux = [];
  const zone = etat.zone ? nomDe(etat.zone) : null;

  if (etat.mode === "ensemble") {
    const r = reperes(dessin.flux);
    if (zone) {
      const part = total(dessin.flux.filter((f) => roleDansZone(f, etat.zone) === "part"));
      const arrive = total(dessin.flux.filter((f) => roleDansZone(f, etat.zone) === "arrive"));
      const reste = total(dessin.enBoucle);
      morceaux.push(element("h2", "", zone));
      const phrase = element("p", "", chiffre(r.personnes), pluriel(r.personnes, " personne sur ", " personnes sur "), chiffre(dessin.flux.length),
        " flux : ", chiffre(part, "cle-naissance"), " en partent, ", chiffre(arrive, "cle-deces"), " y arrivent");
      if (reste) phrase.append(", ", chiffre(reste), pluriel(reste, " y est née et morte", " y sont nées et mortes"));
      phrase.append(".");
      morceaux.push(phrase);
    } else {
      morceaux.push(element("h2", "", "Vue d'ensemble"));
      morceaux.push(element("p", "", chiffre(r.personnes), pluriel(r.personnes, " personne sur ", " personnes sur "), chiffre(dessin.flux.length),
        " flux, parmi ", chiffre(personnesRetenues), " personnes ", boutonAide(aideRetenues())));
    }
    if (r.personnes > 0) {
      const repere = (texte, n) => element("li", "", `${texte} : `, chiffre(n), ` (${formaterPart(n / r.personnes)})`);
      const liste = element("ul", "reperes", repere("nées hors de France", r.neesALEtranger), repere("mortes hors de France", r.mortesALEtranger));
      if (etat.boucles) liste.append(repere("nées et mortes dans la même zone", r.memeZone));
      morceaux.push(liste);
    }
  } else if (!dessin) {
    morceaux.push(element("p", "", "Cliquer une zone de la carte, ou la choisir dans la liste."));
  } else {
    const nesIci = etat.mode === "nes_ici";
    const n = total(dessin.flux);
    const ailleurs = total(dessin.arcs);
    const ici = total(dessin.enBoucle);
    const autres = cercles(dessin.arcs, autreBout(etat.mode)).length;
    morceaux.push(element("h2", "", zone));
    if (n === 0) {
      morceaux.push(element("p", "", nesIci ? "Aucune personne née ici n'est affichée." : "Aucune personne morte ici n'est affichée."));
    } else {
      const [ici1, ici2, autre1, autre2] = nesIci ? ["née ici", "nées ici", "morte", "mortes"] : ["morte ici", "mortes ici", "née", "nées"];
      const phrase = element("p", "", chiffre(n), ` ${pluriel(n, "personne", "personnes")} ${pluriel(n, ici1, ici2)}`);
      const versAutres = [`${pluriel(ailleurs, autre1, autre2)} dans `, chiffre(autres), ` ${pluriel(autres, "autre zone", "autres zones")}`];
      if (ici && ailleurs) phrase.append(" : ", chiffre(ailleurs), " ", ...versAutres, ", ", chiffre(ici), ` ${pluriel(ici, autre1, autre2)} ici.`);
      else if (ici) phrase.append(` et ${pluriel(n, autre1, autre2)} ici.`);
      else phrase.append(", ", ...versAutres, ".");
      morceaux.push(phrase);
    }
  }

  if (dessin && dessin.sansAncre > 0) {
    morceaux.push(element("p", "note", formater(dessin.sansAncre), pluriel(dessin.sansAncre,
      " personne au lieu inconnu n'est pas sur la carte.", " personnes au lieu inconnu ne sont pas sur la carte.")));
  }
  resume.replaceChildren(...morceaux);
}

function svg(nom, attributs) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", nom);
  for (const [cle, valeur] of Object.entries(attributs)) el.setAttribute(cle, valeur);
  return el;
}

function texteSvg(x, y, contenu) {
  const texte = svg("text", { x, y });
  texte.textContent = contenu;
  return texte;
}

const SYMBOLE = { largeur: 28, hauteur: 20 };

/** Demi-cercle de la légende : à gauche pour les naissances, à droite pour les décès ; plein ou en trait. */
function demiCercle(bout, plein) {
  const [cx, cy, r] = [SYMBOLE.largeur / 2, SYMBOLE.hauteur / 2, 8];
  const d = bout === "naissance" ? `M ${cx} ${cy - r} A ${r} ${r} 0 0 0 ${cx} ${cy + r} Z` : `M ${cx} ${cy - r} A ${r} ${r} 0 0 1 ${cx} ${cy + r} Z`;
  return plein ? svg("path", { d, fill: couleurs[bout], "fill-opacity": 0.55 }) : svg("path", { d, fill: "none", stroke: couleurs[bout], "stroke-width": 1.5 });
}

/** Une ligne de la légende : un symbole, puis son libellé. */
function ligneDeLegende(formes, ...libelle) {
  const dessin = svg("svg", { width: SYMBOLE.largeur, height: SYMBOLE.hauteur, "aria-hidden": "true" });
  dessin.append(...formes);
  return element("li", "", dessin, element("span", "", ...libelle));
}

function trait(couleur) {
  return svg("path", { d: "M 3 15 Q 14 1 25 15", fill: "none", stroke: couleur, "stroke-opacity": etat.apparence.opacite / 100, "stroke-width": 2.5, "stroke-linecap": "round" });
}

/** Tailles des demi-cercles : valeurs rondes, à la même échelle pour les naissances et les décès. */
function legendeCercles(maxCercle) {
  const rayonMax = etat.apparence.cercles;
  const valeurs = valeursDeLegende(maxCercle);
  const hauteur = 2 * rayonMax + 4;
  const dessin = svg("svg", { width: 220, height: hauteur, role: "img", "aria-label": "Tailles des cercles" });
  const cx = rayonMax + 2;
  let basEtiquette = -14; // les étiquettes descendent d'au moins 14 px l'une après l'autre
  for (const valeur of valeurs) {
    const r = rayon(valeur, maxCercle, rayonMax, RAYON_MIN);
    const cy = hauteur - 2 - r;
    const y = Math.max(cy - r + 4, basEtiquette + 14);
    basEtiquette = y;
    dessin.append(svg("circle", { cx, cy, r, fill: "none", stroke: couleurs.texte2, "stroke-width": 1 }));
    dessin.append(texteSvg(2 * rayonMax + 12, y, formater(valeur)));
  }
  return dessin;
}

/** Épaisseurs des flux : valeurs rondes. */
function legendeEpaisseurs(maxTrait) {
  const { epaisseur: epaisseurMax, opacite } = etat.apparence;
  const valeurs = valeursDeLegende(maxTrait);
  const pas = Math.max(18, epaisseurMax + 6);
  const dessin = svg("svg", { width: 220, height: pas * valeurs.length, role: "img", "aria-label": "Épaisseurs des flux" });
  valeurs.forEach((valeur, i) => {
    const y = pas / 2 + pas * i;
    dessin.append(svg("line", { x1: 4, y1: y, x2: 40, y2: y, stroke: couleurs.rail, "stroke-opacity": opacite / 100, "stroke-width": epaisseur(valeur, maxTrait, epaisseurMax), "stroke-linecap": "round" }));
    dessin.append(texteSvg(52, y + 4, formater(valeur)));
  });
  return dessin;
}

/** Légende sobre : les symboles affichés (cercles et flux s'ils sont tracés), puis les tailles et les épaisseurs en valeurs rondes. */
function ecrireLegende(dessin) {
  const legende = document.getElementById("legende");
  if (!dessin || dessin.maxCercle === 0) {
    legende.replaceChildren();
    return;
  }
  const symboles = element("ul", "symboles");
  if (etat.tracerCercles) {
    symboles.append(
      ligneDeLegende([demiCercle("naissance", false)], "Personnes nées dans la zone"),
      ligneDeLegende([demiCercle("deces", false)], "Personnes mortes dans la zone"),
      ligneDeLegende([demiCercle("naissance", true)], "Pas encore nées à cette date"),
      ligneDeLegende([demiCercle("deces", true)], "Déjà mortes à cette date"),
    );
  }
  symboles.append(ligneDeLegende([svg("circle", { cx: 14, cy: 10, r: 3, fill: couleurs.vivant, stroke: couleurs.surface, "stroke-width": 1 })], "Personnes en vie"));
  if (etat.tracer) {
    if (etat.mode === "ensemble" && etat.zone) {
      if (dessin.arcs.some((f) => roleDansZone(f, etat.zone) === "part")) symboles.append(ligneDeLegende([trait(couleurs.naissance)], "Flux qui partent de la zone"));
      if (dessin.arcs.some((f) => roleDansZone(f, etat.zone) === "arrive")) symboles.append(ligneDeLegende([trait(couleurs.deces)], "Flux qui arrivent dans la zone"));
    } else if (dessin.arcs.length) {
      symboles.append(ligneDeLegende([trait(couleurs.rail)], "Flux, de la zone de naissance à la zone de décès"));
    }
    if (dessin.enBoucle.length) {
      const forme = { ...GOUTTE, longueur: 13, largeur: 9 };
      const points = courbeDeGoutte([14, 18], forme).map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
      symboles.append(ligneDeLegende([svg("polyline", { points, fill: "none", stroke: couleurs.rail, "stroke-opacity": 0.7, "stroke-width": 1.5, "stroke-linejoin": "round" })], "Nées et mortes dans la même zone"));
    }
  }
  const morceaux = [symboles];
  if (etat.tracerCercles) morceaux.push(element("p", "legende-titre", "Personnes par zone ", boutonAide(AIDE_CERCLES)), legendeCercles(dessin.maxCercle));
  if (etat.tracer && dessin.maxTrait > 0) morceaux.push(element("p", "legende-titre", "Personnes par flux"), legendeEpaisseurs(dessin.maxTrait));
  legende.replaceChildren(...morceaux);
}

/** Le tableau montre exactement les flux affichés, gouttes comprises. */
function ecrireTableau(dessin) {
  const tableau = document.getElementById("tableau");
  const flux = dessin ? dessin.flux : [];
  const lignes = trierFlux(flux, tri.cle, tri.croissant, nomDe);
  tableau.caption.textContent = `${formater(flux.length)} flux, ${formater(total(flux))} ${pluriel(total(flux), "personne", "personnes")}`;
  for (const th of tableau.tHead.rows[0].cells) {
    const cle = th.querySelector("button").dataset.tri;
    th.setAttribute("aria-sort", cle !== tri.cle ? "none" : tri.croissant ? "ascending" : "descending");
  }
  tableau.tBodies[0].replaceChildren(
    ...lignes.map((f) => {
      const ligne = element("tr", "", element("td", "", nomDe(f.naissance)), element("td", "", nomDe(f.deces)), element("td", "nombre", formater(f.poids)));
      ligne.tabIndex = 0;
      ligne.addEventListener("mouseenter", () => surligner(f));
      ligne.addEventListener("focus", () => surligner(f));
      ligne.addEventListener("mouseleave", effacerSurlignage);
      ligne.addEventListener("blur", effacerSurlignage);
      return ligne;
    }),
  );
}

/** Place un curseur du filtre sur le cran de la valeur ; curseur et champ attendent une zone dans les modes par zone. */
function regler(id, valeurs, valeur, actif) {
  const curseur = document.getElementById(id);
  curseur.max = String(valeurs.length - 1);
  curseur.value = String(rangDuCran(valeurs, valeur));
  curseur.disabled = !actif || valeurs.length < 2;
  document.getElementById(`saisie-${id}`).disabled = !actif;
}

/**
 * Curseurs du seuil et du nombre maximum de flux : leurs crans suivent les données (jusqu'au
 * plus fort flux, jusqu'au nombre de flux qui passent le seuil) et comptent la valeur choisie,
 * même tapée entre deux crans ; puis le nombre de flux affichés.
 */
function ecrireFiltre(dessin) {
  const candidats = dessin ? dessin.candidats : [];
  const plusFort = candidats.length ? candidats[0].poids : 1;
  limites.seuil.max = plusFort;
  crans = {
    seuil: cransDuSeuil(plusFort, etat.seuil),
    max: cransDuMaximum(dessin ? dessin.auSeuil.length : 0, etat.max),
  };
  regler("seuil", crans.seuil, etat.seuil, Boolean(dessin));
  regler("max", crans.max, etat.max, Boolean(dessin));
  const nombre = document.getElementById("nombre-flux");
  nombre.replaceChildren();
  if (dessin) nombre.append(chiffre(dessin.flux.length), " flux affichés sur ", chiffre(candidats.length));
}

// --- Commandes et état ---------------------------------------------------------------

function remplirChoix() {
  const choix = document.getElementById("choix-zone");
  const presentes = donnees.zones.filter((z) => zones.has(z));
  for (const [prefixe, titre] of GROUPES) {
    const groupe = element("optgroup", "");
    groupe.label = titre;
    const options = presentes
      .filter((z) => z.startsWith(prefixe))
      .sort((a, b) => nomDe(a).localeCompare(nomDe(b), "fr"))
      .map((z) => {
        const option = element("option", "", nomDe(z));
        option.value = z;
        return option;
      });
    groupe.append(...options);
    choix.append(groupe);
  }
  for (const curseur of document.querySelectorAll("[data-apparence]")) {
    const { min, max, pas } = APPARENCE[curseur.dataset.apparence];
    Object.assign(curseur, { min: String(min), max: String(max), step: String(pas) });
  }
}

// --- Réglages au clavier --------------------------------------------------------------
// Chaque curseur a son champ : on y tape une valeur exacte, même entre deux crans, validée par
// Entrée ou en quittant le champ (Échap l'annule). Hors limites, elle est ramenée au minimum ou
// au maximum ; une saisie qui n'est pas un nombre rend l'ancienne valeur. Comme le curseur, le
// champ change l'état, donc l'adresse.

function valeurDe(cle) {
  return cle in APPARENCE ? etat.apparence[cle] : etat[cle];
}

/** Écrit la valeur dans le champ, aussi comme valeur d'origine : elle se lit alors dans la page. */
function afficher(champ, valeur) {
  champ.defaultValue = valeur === Infinity ? "tous" : formater(valeur);
  champ.value = champ.defaultValue;
}

function validerSaisie(champ) {
  const cle = champ.dataset.reglage;
  const valeur = lireSaisie(champ.value, APPARENCE[cle] ?? limites[cle]);
  if (valeur === null || valeur === valeurDe(cle)) {
    afficher(champ, valeurDe(cle));
    return;
  }
  if (cle in APPARENCE) etat.apparence[cle] = valeur;
  else etat[cle] = valeur;
  mettreAJour();
}

function brancherSaisies() {
  for (const champ of document.querySelectorAll("[data-reglage]")) {
    champ.addEventListener("keydown", (evenement) => {
      if (evenement.key === "Enter") {
        evenement.preventDefault();
        validerSaisie(champ);
      } else if (evenement.key === "Escape") {
        afficher(champ, valeurDe(champ.dataset.reglage));
      }
    });
    champ.addEventListener("blur", () => validerSaisie(champ));
  }
}

/** Les commandes reprennent l'état : celui de l'adresse, sinon les valeurs par défaut. */
function synchroniserCommandes() {
  for (const radio of document.querySelectorAll('input[name="mode"]')) radio.checked = radio.value === etat.mode;
  for (const [id, cle] of Object.entries(CASES)) document.getElementById(id).checked = etat[cle];
  document.getElementById("choix-zone").value = zones.has(etat.zone) ? etat.zone : "";
  document.getElementById("sens").value = etat.sens;
  for (const curseur of document.querySelectorAll("[data-apparence]")) curseur.value = String(etat.apparence[curseur.dataset.apparence]);
  for (const champ of document.querySelectorAll("[data-reglage]")) afficher(champ, valeurDe(champ.dataset.reglage));
}

/** Redessine tout l'état ; `recentrer` après le choix d'une zone ou d'un mode. */
function mettreAJour({ recentrer: aRecentrer = false } = {}) {
  if (etat.zone && !zones.has(etat.zone)) etat.zone = null;
  history.replaceState(null, "", ecrireEtat(etat));
  synchroniserCommandes();
  // Le tableau des flux suit « Tracer les flux » quand il change : replié sans flux, rouvert avec.
  if (etat.tracer !== tracerSuivi) {
    tracerSuivi = etat.tracer;
    ouvrirPanneauFlux(etat.tracer);
  }
  restylerZones();
  const dessin = dessinerFlux();
  dernierDessin = dessin;
  ecrireResume(dessin);
  ecrireLegende(dessin);
  ecrireTableau(dessin);
  ecrireFiltre(dessin);
  animation.preparer({
    cle: `${etat.mode}|${etat.zone}|${etat.sens}`,
    paquets: dessin ? dessin.paquets : [],
    maille: donnees.maille,
    ancres: ancresMetres,
    anneaux: dessin ? dessin.anneaux.map(({ zone, bout, poids }) => ({ rang: rangs.get(zone), bout, poids })) : [],
    cercles: etat.tracerCercles,
    sens: etat.sens,
    rayonDe: (poids) => rayon(poids, dessin.maxCercle, etat.apparence.cercles, RAYON_MIN),
    rayonPersonne: etat.apparence.personnes,
    courbure: etat.apparence.courbure / 100,
    couleurs,
  });
  poserEtiquettes();
  if (aRecentrer) recentrer(dessin);
}

/** Choisit la zone ; en vue d'ensemble, seuls ses flux restent, sans changer de mode. */
function choisirZone(zone, evenement) {
  if (evenement) garderLeClic(evenement);
  etat.zone = zone;
  mettreAJour({ recentrer: true });
}

/** Un clic dans la mer, sur le fond de carte ou dans le vide désélectionne la zone. */
function deselectionner() {
  if (!etat.zone) return;
  etat.zone = null;
  mettreAJour();
}

/** Ouvre ou replie le panneau des flux ; la carte reprend la place libérée. */
function ouvrirPanneauFlux(ouvert) {
  const bouton = document.getElementById("replier-flux");
  bouton.setAttribute("aria-expanded", String(ouvert));
  bouton.textContent = ouvert ? "Replier ›" : "Flux ‹";
  bouton.title = ouvert ? "Replier le tableau des flux" : "Ouvrir le tableau des flux";
  document.getElementById("panneau-flux").classList.toggle("replie", !ouvert);
  document.getElementById("contenu-flux").hidden = !ouvert;
  carte.invalidateSize();
}

/** Le bouton du panneau des flux le replie et le rouvre, quel que soit le réglage des flux. */
function brancherPanneauFlux() {
  const bouton = document.getElementById("replier-flux");
  bouton.addEventListener("click", () => {
    ouvrirPanneauFlux(bouton.getAttribute("aria-expanded") !== "true");
    poserEtiquettes();
  });
}

function brancherCommandes() {
  for (const radio of document.querySelectorAll('input[name="mode"]')) {
    radio.addEventListener("change", () => {
      etat.mode = radio.value;
      etat.sens = sensParDefaut(etat.mode);
      etat.seuil = seuilParDefaut(etat.mode);
      mettreAJour({ recentrer: true });
    });
  }
  for (const [id, cle] of Object.entries(CASES)) {
    document.getElementById(id).addEventListener("change", (evenement) => {
      etat[cle] = evenement.target.checked;
      mettreAJour();
    });
  }
  document.getElementById("choix-zone").addEventListener("change", (evenement) => {
    etat.zone = evenement.target.value || null;
    mettreAJour({ recentrer: true });
  });
  for (const id of ["seuil", "max"]) {
    document.getElementById(id).addEventListener("input", (evenement) => {
      etat[id] = crans[id][Number(evenement.target.value)];
      mettreAJour();
    });
  }
  for (const curseur of document.querySelectorAll("[data-apparence]")) {
    curseur.addEventListener("input", () => {
      const cle = curseur.dataset.apparence;
      etat.apparence[cle] = borner(curseur.value, APPARENCE[cle]);
      mettreAJour();
    });
  }
  brancherSaisies();
  document.getElementById("par-defaut").addEventListener("click", () => {
    const { boucles, tracer, tracerCercles, seuil, max, apparence } = etatParDefaut(etat.mode);
    Object.assign(etat, { boucles, tracer, tracerCercles, seuil, max, apparence });
    mettreAJour();
  });
  document.getElementById("sens").addEventListener("change", (evenement) => {
    etat.sens = evenement.target.value;
    mettreAJour();
  });
  for (const bouton of document.querySelectorAll("#tableau thead button")) {
    bouton.addEventListener("click", () => {
      const cle = bouton.dataset.tri;
      // Même colonne : l'ordre s'inverse ; autre colonne : noms de A à Z, nombres du plus grand au plus petit.
      tri = cle === tri.cle ? { cle, croissant: !tri.croissant } : { cle, croissant: cle !== "poids" };
      ecrireTableau(dernierDessin);
    });
  }
  brancherPanneauFlux();
  window.addEventListener("hashchange", () => {
    Object.assign(etat, lireEtat(location.hash));
    mettreAJour({ recentrer: true });
  });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    lireCouleurs();
    mettreAJour();
  });
}

// --- Démarrage -----------------------------------------------------------------------

async function lireJson(url) {
  const reponse = await fetch(url);
  if (!reponse.ok) throw new Error(`${url} : HTTP ${reponse.status}`);
  return reponse.json();
}

async function demarrer() {
  brancherAides();
  try {
    const [paquets, geojson] = await Promise.all([lireJson(FICHIER_PAQUETS), lireJson(FICHIER_ZONES)]);
    donnees = verifierExport(paquets);
    personnesRetenues = donnees.paquets.reduce((somme, p) => somme + p[5], 0);
    lireCouleurs();
    creerCarte(geojson);
    remplirChoix();
    brancherCommandes();
    mettreAJour({ recentrer: true });
  } catch (erreur) {
    document.getElementById("erreur").textContent =
      `Chargement impossible (${erreur.message}). Générer web/data/ et servir le dossier web/ : python scripts/servir.py`;
    throw erreur;
  }
}

demarrer();
