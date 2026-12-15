// Carte Leaflet : fond, zones cliquables (un carré pour une zone sans contour), choix du mode,
// arcs pondérés et gouttes des personnes nées et mortes dans la même zone, cercles aux deux
// bouts, étiquettes des plus gros cercles, recentrage sur la zone choisie, seuil de la vue
// d'ensemble, tableau triable dont le survol allume l'arc. Les cercles et les points sont
// dessinés par animation.js ; les calculs sont dans flux.js. Ce module ne fait que dessiner et
// relier les commandes.

import { creerAnimation } from "./animation.js";
import {
  agreger,
  auDessusDuSeuil,
  autreBout,
  cadre,
  cercles,
  courbe,
  courbeDeGoutte,
  ecrireEtat,
  epaisseur,
  formater,
  formaterPart,
  GOUTTE,
  lireEtat,
  paquetsDe,
  placerEtiquettes,
  rayon,
  reperes,
  SEUILS,
  sensParDefaut,
  total,
  trierFlux,
  valeursDeLegende,
  verifierExport,
} from "./flux.js";

const L = window.L;
const FICHIER_PAQUETS = "data/paquets-2026-m11.json";
const FICHIER_ZONES = "data/zones.geojson";
const LIGNES_ENSEMBLE = 100; // lignes du tableau en vue d'ensemble
const RAYON_MAX = 20; // px, plus grand cercle
const RAYON_MIN = 3;
const EPAISSEUR_MAX = 9; // px, arc le plus fort ; les gouttes sont plafonnées à cette épaisseur
const OPACITE_ARC = 0.55;
const OPACITE_GOUTTE = 0.7;
// En vue d'ensemble, chaque zone a sa goutte, presque toujours plus forte que l'arc le plus
// fort : plafonnées, elles couvriraient la France. Elles y sont tracées en trait fin.
const GOUTTE_ENSEMBLE = { epaisseur: 1.25, opacite: 0.45 };
const ESTOMPE = 0.35; // facteur d'opacité des arcs pendant l'animation
const TOLERANCE = 5; // px ajoutés autour des tracés pour le survol et le clic
const COTE_CARRE = 4; // px, demi-côté du carré d'une zone sans contour
const PART_CADREE = 0.95; // part des personnes dont l'autre bout entre dans le cadre
const ZOOM_CADRE_MAX = 7;
const CONTOUR_CADRE_MAX = 15; // degrés : un contour plus large ou plus haut (Algérie…) n'est pas cadré, son ancre l'est
const ETIQUETTES_MAX = 12;
const CANDIDATS_MAX = 40; // cercles visibles essayés pour les étiquettes, les plus gros d'abord
const NOMS_A_PART = { INCONNU: "Lieu inconnu", NON_RENSEIGNE: "Lieu non renseigné", "PAYS:INCONNU": "Pays inconnu" };
const MOTIFS = {
  doublon: "doublons",
  opposition: "décès en opposition",
  annee_inconnue: "années inconnues",
  date_invalide: "dates impossibles",
  naissance_apres_deces: "naissances après le décès",
};
const GROUPES = [
  ["DEP:", "Départements"],
  ["COM:", "Collectivités d'outre-mer"],
  ["PAYS:", "Pays et territoires"],
];
const BOUTS = { naissance: "naissances", deces: "décès" };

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
let traces = []; // { couche, opacite } : arcs et gouttes, estompés pendant l'animation
let traitsParCouple = new Map(); // « naissance|décès » → tracé, pour le survol du tableau
let surligne = null; // { couche, temporaire, style }
let dernierDessin = null;
let tri = { cle: "poids", croissant: false };
let couleurs = {};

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

function nomDe(zone) {
  return zones.get(zone)?.nom ?? NOMS_A_PART[zone] ?? zone;
}

function estFrancaise(zone) {
  return zone.startsWith("DEP:") || zone.startsWith("COM:");
}

function cleDe(f) {
  return `${f.naissance}|${f.deces}`;
}

/** Infobulle : la valeur en gras d'abord, puis le libellé. */
function infobulle(libelle, valeur) {
  return valeur === undefined ? element("span", "", libelle) : element("span", "", element("strong", "", formater(valeur)), " ", libelle);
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
        click: () => choisirZone(zone),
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
    carre.on("click", () => choisirZone(zone));
    carre.zone = zone;
    coucheCarres.addLayer(carre);
  }

  coucheFlux.addTo(carte);
  const calque = carte.createPane("etiquettes");
  calque.style.zIndex = 460; // au-dessus de l'animation (450), sous les infobulles (650)
  calque.style.pointerEvents = "none";
  calqueEtiquettes = L.DomUtil.create("div", "leaflet-zoom-hide", calque);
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

function arc(a, b) {
  const projection = L.Projection.SphericalMercator;
  const [pa, pb] = [projection.project(a), projection.project(b)];
  return courbe([pa.x, pa.y], [pb.x, pb.y]).map(([x, y]) => projection.unproject(L.point(x, y)));
}

/** La goutte posée sur l'ancre, en coordonnées géographiques pour le zoom courant. */
function goutte(ancre) {
  const p = carte.latLngToLayerPoint(ancre);
  return courbeDeGoutte([p.x, p.y]).map(([x, y]) => carte.layerPointToLatLng(L.point(x, y)));
}

function placerGouttes() {
  for (const { couche, ancre } of gouttes) couche.setLatLngs(goutte(ancre));
}

/** Pendant l'animation, les arcs et les gouttes s'estompent : ils ne servent plus que de rails aux points. */
function estomper(enCours) {
  for (const { couche, opacite } of traces) couche.setStyle({ opacity: enCours ? opacite * ESTOMPE : opacite });
}

/**
 * Dessine les arcs et les gouttes de l'état courant, et les cibles (transparentes) des
 * anneaux, que l'animation dessine ; rend ce qu'il faut pour le panneau et l'animation.
 */
function dessinerFlux() {
  effacerSurlignage();
  coucheFlux.clearLayers();
  gouttes = [];
  traces = [];
  traitsParCouple = new Map();
  if (etat.mode !== "ensemble" && !etat.zone) return null;

  const flux = agreger(donnees, etat.mode, etat.zone, etat.boucles);
  const dessinables = flux.filter((f) => zones.has(f.naissance) && zones.has(f.deces));
  const entreZones = dessinables.filter((f) => f.naissance !== f.deces);
  const arcs = etat.mode === "ensemble" ? auDessusDuSeuil(dessinables, etat.seuil) : entreZones;
  const enBoucle = dessinables.filter((f) => f.naissance === f.deces);
  const anneaux = ["naissance", "deces"]
    .flatMap((bout) => cercles(dessinables, bout).map((c) => ({ ...c, bout })))
    .sort((a, b) => b.poids - a.poids);
  // L'échelle des épaisseurs suit les arcs seuls : une goutte forte (le Nord, 1 411 personnes,
  // contre 164 pour son arc le plus fort) n'écrase plus les arcs ; elle est plafonnée.
  const maxTrait = Math.max(0, ...arcs.map((f) => f.poids)) || Math.max(0, ...enBoucle.map((f) => f.poids));
  const maxCercle = anneaux.length ? anneaux[0].poids : 0;

  for (const f of [...arcs].reverse()) {
    const trait = L.polyline(arc(zones.get(f.naissance).ancre, zones.get(f.deces).ancre), {
      color: couleurs.rail,
      weight: epaisseur(f.poids, maxTrait, EPAISSEUR_MAX),
      opacity: OPACITE_ARC,
      lineCap: "round",
    });
    trait.bindTooltip(() => infobulle(`${nomDe(f.naissance)} → ${nomDe(f.deces)}`, f.poids), { sticky: true });
    traces.push({ couche: trait, opacite: OPACITE_ARC });
    traitsParCouple.set(cleDe(f), trait);
    coucheFlux.addLayer(trait);
  }
  const ensemble = etat.mode === "ensemble";
  const opaciteGoutte = ensemble ? GOUTTE_ENSEMBLE.opacite : OPACITE_GOUTTE;
  for (const f of enBoucle) {
    const ancre = zones.get(f.naissance).ancre;
    const couche = L.polyline(goutte(ancre), {
      color: couleurs.rail,
      weight: ensemble ? GOUTTE_ENSEMBLE.epaisseur : epaisseur(f.poids, maxTrait, EPAISSEUR_MAX),
      opacity: opaciteGoutte,
      lineJoin: "round",
    });
    couche.bindTooltip(() => infobulle(`nées et mortes : ${nomDe(f.naissance)}`, f.poids), { sticky: true });
    gouttes.push({ couche, ancre });
    traces.push({ couche, opacite: opaciteGoutte });
    traitsParCouple.set(cleDe(f), couche);
    coucheFlux.addLayer(couche);
  }
  // Les anneaux sont dessinés par animation.js ; ici, des cercles transparents de même
  // taille portent l'infobulle et le clic (les plus petits, ajoutés en dernier, passent devant).
  for (const a of anneaux) {
    const cible = L.circleMarker(zones.get(a.zone).ancre, {
      radius: rayon(a.poids, maxCercle, RAYON_MAX, RAYON_MIN),
      stroke: false,
      fillOpacity: 0,
    });
    cible.bindTooltip(() => infobulle(`${BOUTS[a.bout]} · ${nomDe(a.zone)}`, a.poids));
    cible.on("click", () => choisirZone(a.zone));
    coucheFlux.addLayer(cible);
  }
  return { flux, dessinables, entreZones, arcs, enBoucle, anneaux, maxTrait, maxCercle };
}

// --- Surlignage d'un flux, au survol du tableau ----------------------------------------

function styleSurligne(epaisseurDeBase) {
  return { color: couleurs.contour, opacity: 1, weight: Math.max(3, epaisseurDeBase + 2) };
}

/** Allume le tracé du flux ; s'il n'est pas tracé (sous le seuil), un tracé provisoire le montre. */
function surligner(f) {
  effacerSurlignage();
  const trace = traitsParCouple.get(cleDe(f));
  if (trace) {
    const { color, opacity, weight } = trace.options;
    trace.setStyle(styleSurligne(weight));
    trace.bringToFront();
    surligne = { couche: trace, temporaire: false, style: { color, opacity, weight } };
    return;
  }
  if (!zones.has(f.naissance) || !zones.has(f.deces)) return; // l'autre bout n'est pas dessiné
  const [a, b] = [zones.get(f.naissance).ancre, zones.get(f.deces).ancre];
  const couche = L.polyline(f.naissance === f.deces ? goutte(a) : arc(a, b), { ...styleSurligne(1), interactive: false });
  coucheFlux.addLayer(couche);
  surligne = { couche, temporaire: true };
}

function effacerSurlignage() {
  if (!surligne) return;
  if (surligne.temporaire) coucheFlux.removeLayer(surligne.couche);
  else surligne.couche.setStyle(surligne.style);
  surligne = null;
}

// --- Étiquettes ---------------------------------------------------------------------------

/**
 * Étiquettes des plus gros cercles visibles : nom de la zone et totaux (pastille bleue pour
 * les naissances, orange pour les décès). Replacées à chaque déplacement ou zoom : plus on
 * zoome, plus il y a de place.
 */
function poserEtiquettes() {
  calqueEtiquettes.replaceChildren();
  if (!dernierDessin || dernierDessin.maxCercle === 0) return;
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
    candidats.push({ div, x: p.x, y: p.y, r: rayon(t.max, dernierDessin.maxCercle, RAYON_MAX, RAYON_MIN) });
    if (candidats.length >= CANDIDATS_MAX) break;
  }
  for (const c of candidats) {
    c.largeur = c.div.offsetWidth;
    c.hauteur = c.div.offsetHeight;
  }
  const placees = placerEtiquettes(candidats, [taille.x, taille.y], ETIQUETTES_MAX);
  const gardees = new Set(placees.map((p) => p.div));
  for (const c of candidats) if (!gardees.has(c.div)) c.div.remove();
  for (const p of placees) L.DomUtil.setPosition(p.div, carte.containerPointToLayerPoint([p.gauche, p.haut]));
}

/** Recentre la carte sur la zone choisie et les autres bouts de ses flux (95 % des personnes). */
function recentrer(dessin) {
  if (!dessin || etat.mode === "ensemble" || !etat.zone) return;
  const cadrees = cadre(dessin.dessinables, etat.mode, etat.zone, PART_CADREE);
  const bornes = L.latLngBounds(cadrees.map((zone) => zones.get(zone).ancre));
  const contour = zones.get(etat.zone).couche?.getBounds();
  if (contour && contour.getEast() - contour.getWest() < CONTOUR_CADRE_MAX && contour.getNorth() - contour.getSouth() < CONTOUR_CADRE_MAX) {
    bornes.extend(contour);
  }
  carte.fitBounds(bornes, { padding: [40, 40], maxZoom: ZOOM_CADRE_MAX });
}

// --- Panneau ---------------------------------------------------------------------------

function ecrireResume(dessin) {
  const resume = document.getElementById("resume");
  const morceaux = [];
  const zone = etat.zone ? nomDe(etat.zone) : null;

  if (etat.mode === "ensemble") {
    const r = reperes(dessin.flux);
    morceaux.push(element("h2", "", "Vue d'ensemble"));
    morceaux.push(element("p", "grand-chiffre", formater(r.personnes)));
    morceaux.push(element("p", "", etat.boucles ? "personnes, de leur lieu de naissance à leur lieu de décès." : "personnes nées et mortes dans des zones différentes."));
    if (r.personnes > 0) {
      const repere = (n, texte) => element("li", "", chiffre(n), ` ${texte} (${formaterPart(n / r.personnes)})`);
      const liste = element("ul", "reperes", repere(r.neesALEtranger, "nées hors de France"), repere(r.mortesALEtranger, "mortes hors de France"));
      if (etat.boucles) liste.append(repere(r.memeZone, "mortes dans leur zone de naissance"));
      morceaux.push(liste);
    }
    morceaux.push(
      element("p", "", "Arcs : les ", chiffre(dessin.arcs.length), " flux d'au moins ", chiffre(etat.seuil), etat.seuil > 1 ? " personnes" : " personne",
        " entre zones différentes, sur ", chiffre(dessin.entreZones.length), "."),
    );
    if (zone) {
      const nes = total(agreger(donnees, "nes_ici", etat.zone, etat.boucles));
      const morts = total(agreger(donnees, "morts_ici", etat.zone, etat.boucles));
      const sansBoucle = etat.boucles ? "" : " (hors de la zone pour l'autre lieu)";
      morceaux.push(element("p", "zone-ensemble", `${zone} : `, chiffre(nes, "cle-naissance"), " nées ici, ", chiffre(morts, "cle-deces"), ` mortes ici${sansBoucle}. Choisir un mode pour voir ses flux.`));
    }
  } else if (!dessin) {
    morceaux.push(element("p", "", "Cliquer une zone de la carte, ou la choisir dans la liste."));
  } else {
    const nesIci = etat.mode === "nes_ici";
    const n = total(dessin.flux);
    const autresBouts = cercles(dessin.flux, autreBout(etat.mode)).length;
    const restes = dessin.flux.filter((f) => f.naissance === f.deces);
    morceaux.push(element("h2", "", zone));
    if (n === 0) {
      morceaux.push(element("p", "", nesIci ? "Aucune personne née ici." : "Aucune personne morte ici."));
    } else {
      const sujet = nesIci ? (etat.boucles ? " personnes nées ici" : " personnes nées ici et mortes ailleurs") : etat.boucles ? " personnes mortes ici" : " personnes mortes ici et nées ailleurs";
      morceaux.push(element("p", "", chiffre(n), sujet, nesIci ? ", mortes dans " : ", nées dans ", chiffre(autresBouts), autresBouts > 1 ? " zones." : " zone."));
      if (restes.length) {
        morceaux.push(element("p", "", "Dont ", chiffre(total(restes)), nesIci ? " mortes dans la zone même (goutte)." : " nées dans la zone même (goutte)."));
      }
    }
  }

  if (dessin) {
    const nonDessinees = total(dessin.flux) - total(dessin.dessinables);
    if (nonDessinees > 0) {
      morceaux.push(element("p", "", chiffre(nonDessinees), nonDessinees > 1 ? " personnes dont l'autre lieu est inconnu ou non renseigné ne sont pas dessinées." : " personne dont l'autre lieu est inconnu ou non renseigné n'est pas dessinée."));
    }
  }
  const aPart = Object.entries(donnees.comptes).map(([motif, n]) => `${formater(n)} ${MOTIFS[motif] ?? motif}`);
  morceaux.push(element("p", "note", `Arcs et anneaux : toutes périodes confondues. Comptés à part : ${aPart.join(", ")}.`));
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

/** Tailles des anneaux, en trait neutre : la même échelle sert aux naissances et aux décès. */
function legendeCercles(maxCercle) {
  const valeurs = valeursDeLegende(maxCercle);
  const hauteur = 2 * RAYON_MAX + 16; // marge pour les étiquettes
  const dessin = svg("svg", { width: 220, height: hauteur, role: "img", "aria-label": "Tailles des cercles" });
  const cx = RAYON_MAX + 2;
  let basEtiquette = -14; // les étiquettes descendent d'au moins 14 px l'une après l'autre
  for (const valeur of valeurs) {
    const r = rayon(valeur, maxCercle, RAYON_MAX, RAYON_MIN);
    const cy = hauteur - 2 - r;
    const y = Math.max(cy - r, basEtiquette + 14);
    basEtiquette = y;
    dessin.append(svg("circle", { cx, cy, r, fill: "none", stroke: couleurs.texte2, "stroke-width": 1.5 }));
    dessin.append(svg("polyline", { points: `${cx},${cy - r} ${2 * RAYON_MAX + 6},${cy - r} ${2 * RAYON_MAX + 12},${y}`, fill: "none", stroke: couleurs.texte2, "stroke-width": 0.5 }));
    dessin.append(texteSvg(2 * RAYON_MAX + 16, y + 4, formater(valeur)));
  }
  return dessin;
}

function legendeArcs(maxTrait, avecGoutte) {
  const valeurs = valeursDeLegende(maxTrait);
  const lignes = valeurs.length + (avecGoutte ? 1 : 0);
  const dessin = svg("svg", { width: 220, height: 22 * lignes + (avecGoutte ? 16 : 0), role: "img", "aria-label": "Épaisseurs des arcs" });
  valeurs.forEach((valeur, i) => {
    const y = 11 + 22 * i;
    dessin.append(svg("line", { x1: 4, y1: y, x2: 2 * RAYON_MAX, y2: y, stroke: couleurs.rail, "stroke-opacity": OPACITE_ARC, "stroke-width": epaisseur(valeur, maxTrait, EPAISSEUR_MAX), "stroke-linecap": "round" }));
    dessin.append(texteSvg(2 * RAYON_MAX + 16, y + 4, formater(valeur)));
  });
  if (avecGoutte) {
    const y = 22 * valeurs.length + 30;
    const forme = { ...GOUTTE, longueur: 26, largeur: 17 }; // goutte réduite de moitié
    const points = courbeDeGoutte([RAYON_MAX, y], forme).map(([x, yy]) => `${x.toFixed(1)},${yy.toFixed(1)}`).join(" ");
    dessin.append(svg("polyline", { points, fill: "none", stroke: couleurs.rail, "stroke-opacity": OPACITE_GOUTTE, "stroke-width": 2.5, "stroke-linejoin": "round" }));
    dessin.append(texteSvg(2 * RAYON_MAX + 16, y - 6, "nées et mortes dans la zone"));
  }
  return dessin;
}

function ecrireLegende(dessin) {
  const legende = document.getElementById("legende");
  if (!dessin || dessin.maxCercle === 0) {
    legende.replaceChildren();
    return;
  }
  const morceaux = [
    element("p", "note", element("span", "cle-naissance", "naissances"), " et ", element("span", "cle-deces", "décès"),
      " : un anneau par zone et par bout du trajet, de surface proportionnelle au nombre de personnes."),
    legendeCercles(dessin.maxCercle),
    element("p", "note", "À la date de la frise, le disque bleu compte les personnes pas encore nées, à leur lieu de naissance, et le disque orange les personnes déjà mortes, à leur lieu de décès. En avançant, les disques bleus se vident et les orange se remplissent ; en remontant, l'inverse."),
    element("p", "note", element("span", "cle-vivant", "Points"), " : personnes en vie à cette date, sur l'arc de leur lieu de naissance à leur lieu de décès, à proportion de leur vie écoulée. Un point par paquet (même trajet, même mois de naissance et de décès, même sexe), de surface proportionnelle à son effectif."),
  ];
  if (dessin.maxTrait > 0) {
    const epaisseurGoutte = etat.mode === "ensemble" ? "en trait fin dans la vue d'ensemble" : "d'épaisseur plafonnée à celle de l'arc le plus fort";
    morceaux.push(element("p", "note", `Arcs : épaisseur proportionnelle à la racine du nombre de personnes ; un arc bombe à gauche de son trajet. Goutte : personnes nées et mortes dans la même zone, ${epaisseurGoutte}. Arcs et gouttes s'estompent pendant l'animation.`));
    morceaux.push(legendeArcs(dessin.maxTrait, dessin.enBoucle.length > 0));
  }
  legende.replaceChildren(...morceaux);
}

function ecrireTableau(dessin) {
  const tableau = document.getElementById("tableau");
  const flux = dessin ? dessin.flux : [];
  const forts = etat.mode === "ensemble" ? flux.slice(0, LIGNES_ENSEMBLE) : flux; // flux triés par poids
  const lignes = trierFlux(forts, tri.cle, tri.croissant, nomDe);
  tableau.caption.textContent =
    forts.length < flux.length ? `Les ${formater(forts.length)} flux les plus forts, sur ${formater(flux.length)}` : `${formater(flux.length)} flux`;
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

function ecrireSeuil(dessin) {
  document.getElementById("valeur-seuil").textContent = formater(etat.seuil);
  const nombre = document.getElementById("nombre-arcs");
  nombre.replaceChildren();
  if (etat.mode === "ensemble" && dessin) {
    nombre.append(chiffre(dessin.arcs.length), dessin.arcs.length > 1 ? " arcs tracés sur " : " arc tracé sur ", chiffre(dessin.entreZones.length), " flux entre zones différentes.");
  }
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
  document.getElementById("seuil").max = String(SEUILS.length - 1);
}

function synchroniserCommandes() {
  for (const radio of document.querySelectorAll('input[name="mode"]')) radio.checked = radio.value === etat.mode;
  document.getElementById("boucles").checked = etat.boucles;
  document.getElementById("choix-zone").value = zones.has(etat.zone) ? etat.zone : "";
  document.getElementById("bloc-seuil").hidden = etat.mode !== "ensemble";
  document.getElementById("seuil").value = String(SEUILS.indexOf(etat.seuil));
  document.getElementById("sens").value = etat.sens;
}

/** Redessine tout l'état ; `recentrer` après le choix d'une zone ou d'un mode. */
function mettreAJour({ recentrer: aRecentrer = false } = {}) {
  if (etat.zone && !zones.has(etat.zone)) etat.zone = null;
  history.replaceState(null, "", ecrireEtat(etat));
  synchroniserCommandes();
  restylerZones();
  const dessin = dessinerFlux();
  dernierDessin = dessin;
  ecrireResume(dessin);
  ecrireLegende(dessin);
  ecrireTableau(dessin);
  ecrireSeuil(dessin);
  animation.preparer({
    cle: `${etat.mode}|${etat.zone}|${etat.sens}`,
    paquets: dessin ? paquetsDe(donnees, etat.mode, etat.zone, etat.boucles) : [],
    maille: donnees.maille,
    ancres: ancresMetres,
    anneaux: dessin ? dessin.anneaux.map(({ zone, bout, poids }) => ({ rang: rangs.get(zone), bout, poids })) : [],
    sens: etat.sens,
    rayonDe: (poids) => rayon(poids, dessin.maxCercle, RAYON_MAX, RAYON_MIN),
    couleurs,
  });
  poserEtiquettes();
  if (aRecentrer) recentrer(dessin);
}

function choisirZone(zone) {
  etat.zone = zone;
  mettreAJour({ recentrer: true });
}

function brancherCommandes() {
  for (const radio of document.querySelectorAll('input[name="mode"]')) {
    radio.addEventListener("change", () => {
      etat.mode = radio.value;
      etat.sens = sensParDefaut(etat.mode);
      mettreAJour({ recentrer: true });
    });
  }
  document.getElementById("boucles").addEventListener("change", (evenement) => {
    etat.boucles = evenement.target.checked;
    mettreAJour();
  });
  document.getElementById("choix-zone").addEventListener("change", (evenement) => {
    etat.zone = evenement.target.value || null;
    mettreAJour({ recentrer: true });
  });
  document.getElementById("seuil").addEventListener("input", (evenement) => {
    etat.seuil = SEUILS[Number(evenement.target.value)];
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
  try {
    const [paquets, geojson] = await Promise.all([lireJson(FICHIER_PAQUETS), lireJson(FICHIER_ZONES)]);
    donnees = verifierExport(paquets);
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
