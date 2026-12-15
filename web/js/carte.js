// Carte Leaflet : fond, zones cliquables (un carré pour une zone sans contour ; un clic dans le
// vide désélectionne), choix du mode, arcs pondérés et gouttes des personnes nées et mortes dans
// la même zone, demi-cercles aux deux bouts, étiquettes des plus gros cercles, recentrage sur la
// zone choisie, seuil de la vue d'ensemble et mise en évidence d'une zone, tableau des flux
// affichés dont le survol allume l'arc. Tout ce qui est affiché part du même filtre
// (`affichage` dans flux.js). Cercles et points sont dessinés par animation.js ; les calculs
// sont dans flux.js. Ce module ne fait que dessiner et relier les commandes.

import { creerAnimation } from "./animation.js";
import {
  affichage,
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
  placerEtiquettes,
  rayon,
  reperes,
  roleDansZone,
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
  age_improbable: "âges improbables (plus de 120 ans)",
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
let surligne = null; // { couche, style } : le tracé allumé et son style d'origine
let dernierDessin = null;
let tri = { cle: "poids", croissant: false };
let couleurs = {};
let personnesRetenues = 0; // toutes les personnes de l'export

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

/** Arrête le clic : sans cela, il atteindrait la carte, qui désélectionnerait la zone. */
function garderLeClic(e) {
  L.DomEvent.stopPropagation(e);
}

/**
 * Dessine les arcs et les gouttes affichés, et les cibles (transparentes) des demi-cercles, que
 * l'animation dessine ; rend ce qu'il faut pour le panneau et l'animation. Tout part de
 * `affichage` : arcs, gouttes, cercles, tableau, légende, points et compteurs suivent le même filtre.
 * En vue d'ensemble, une zone choisie est mise en évidence : ses flux qui partent en bleu, ceux
 * qui arrivent en orange, par-dessus les autres.
 */
function dessinerFlux() {
  effacerSurlignage();
  coucheFlux.clearLayers();
  gouttes = [];
  traces = [];
  traitsParCouple = new Map();
  if (etat.mode !== "ensemble" && !etat.zone) return null;

  const { tous, flux, paquets, entreZones } = affichage(donnees, etat, (zone) => zones.has(zone));
  const arcs = flux.filter((f) => f.naissance !== f.deces);
  const enBoucle = flux.filter((f) => f.naissance === f.deces);
  const anneaux = ["naissance", "deces"]
    .flatMap((bout) => cercles(flux, bout).map((c) => ({ ...c, bout })))
    .sort((a, b) => b.poids - a.poids);
  const sansAncre = total(tous.filter((f) => !zones.has(f.naissance) || !zones.has(f.deces)));
  // L'échelle des épaisseurs suit les arcs seuls : une goutte forte (le Nord, 1 411 personnes,
  // contre 164 pour son arc le plus fort) n'écrase plus les arcs ; elle est plafonnée.
  const maxTrait = Math.max(0, ...arcs.map((f) => f.poids)) || Math.max(0, ...enBoucle.map((f) => f.poids));
  const maxCercle = anneaux.length ? anneaux[0].poids : 0;
  const ensemble = etat.mode === "ensemble";
  const role = (f) => (ensemble ? roleDansZone(f, etat.zone) : null);
  const couleurDuRole = { part: couleurs.naissance, arrive: couleurs.deces };

  // Les plus forts dessus ; les flux de la zone mise en évidence par-dessus tout.
  const ordre = [...arcs].reverse().sort((p, q) => Number(role(p) !== null) - Number(role(q) !== null));
  for (const f of ordre) {
    const trait = L.polyline(arc(zones.get(f.naissance).ancre, zones.get(f.deces).ancre), {
      color: couleurDuRole[role(f)] ?? couleurs.rail,
      weight: epaisseur(f.poids, maxTrait, EPAISSEUR_MAX),
      opacity: OPACITE_ARC,
      lineCap: "round",
    });
    trait.bindTooltip(() => infobulle(`${nomDe(f.naissance)} → ${nomDe(f.deces)}`, f.poids), { sticky: true });
    trait.on("click", garderLeClic);
    traces.push({ couche: trait, opacite: OPACITE_ARC });
    traitsParCouple.set(cleDe(f), trait);
    coucheFlux.addLayer(trait);
  }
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
    couche.on("click", garderLeClic);
    gouttes.push({ couche, ancre });
    traces.push({ couche, opacite: opaciteGoutte });
    traitsParCouple.set(cleDe(f), couche);
    coucheFlux.addLayer(couche);
  }
  // Les demi-cercles sont dessinés par animation.js ; ici, un cercle transparent par zone, du
  // rayon du plus grand de ses deux demi-cercles, porte l'infobulle et le clic (les plus petits,
  // ajoutés en dernier, passent devant).
  const parZone = new Map();
  for (const a of anneaux) parZone.set(a.zone, { ...parZone.get(a.zone), [a.bout]: a.poids });
  for (const [zone, t] of [...parZone].sort((p, q) => Math.max(q[1].naissance ?? 0, q[1].deces ?? 0) - Math.max(p[1].naissance ?? 0, p[1].deces ?? 0))) {
    const cible = L.circleMarker(zones.get(zone).ancre, {
      radius: rayon(Math.max(t.naissance ?? 0, t.deces ?? 0), maxCercle, RAYON_MAX, RAYON_MIN),
      stroke: false,
      fillOpacity: 0,
    });
    const morceaux = [t.naissance && `${formater(t.naissance)} naissances`, t.deces && `${formater(t.deces)} décès`].filter(Boolean);
    cible.bindTooltip(() => element("span", "", element("strong", "", nomDe(zone)), ` : ${morceaux.join(", ")}`));
    cible.on("click", (e) => choisirZone(zone, e));
    coucheFlux.addLayer(cible);
  }
  return { tous, flux, paquets, entreZones, arcs, enBoucle, anneaux, sansAncre, maxTrait, maxCercle };
}

// --- Surlignage d'un flux, au survol du tableau ----------------------------------------

function styleSurligne(epaisseurDeBase) {
  return { color: couleurs.contour, opacity: 1, weight: Math.max(3, epaisseurDeBase + 2) };
}

/** Allume le tracé du flux : chaque ligne du tableau est un flux affiché. */
function surligner(f) {
  effacerSurlignage();
  const trace = traitsParCouple.get(cleDe(f));
  if (!trace) return;
  const { color, opacity, weight } = trace.options;
  trace.setStyle(styleSurligne(weight));
  trace.bringToFront();
  surligne = { couche: trace, style: { color, opacity, weight } };
}

function effacerSurlignage() {
  if (!surligne) return;
  surligne.couche.setStyle(surligne.style);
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
  const cadrees = cadre(dessin.flux, etat.mode, etat.zone, PART_CADREE);
  const bornes = L.latLngBounds(cadrees.map((zone) => zones.get(zone).ancre));
  const contour = zones.get(etat.zone).couche?.getBounds();
  if (contour && contour.getEast() - contour.getWest() < CONTOUR_CADRE_MAX && contour.getNorth() - contour.getSouth() < CONTOUR_CADRE_MAX) {
    bornes.extend(contour);
  }
  carte.fitBounds(bornes, { padding: [40, 40], maxZoom: ZOOM_CADRE_MAX });
}

// --- Panneau ---------------------------------------------------------------------------

function pluriel(n, singulier, plurielle) {
  return n > 1 ? plurielle : singulier;
}

/** Le résumé décrit ce qui est affiché, avec le même filtre que la carte. */
function ecrireResume(dessin) {
  const resume = document.getElementById("resume");
  const morceaux = [];
  const zone = etat.zone ? nomDe(etat.zone) : null;

  if (etat.mode === "ensemble") {
    const r = reperes(dessin.flux);
    morceaux.push(element("h2", "", "Vue d'ensemble"));
    morceaux.push(element("p", "", chiffre(r.personnes), pluriel(r.personnes, " personne sur ", " personnes sur "), chiffre(dessin.flux.length),
      pluriel(dessin.flux.length, " flux affiché", " flux affichés"), ", parmi ", chiffre(personnesRetenues), " personnes."));
    if (r.personnes > 0) {
      const repere = (texte, n) => element("li", "", `${texte} : `, chiffre(n), ` (${formaterPart(n / r.personnes)})`);
      const liste = element("ul", "reperes", repere("nées hors de France", r.neesALEtranger), repere("mortes hors de France", r.mortesALEtranger));
      if (etat.boucles) liste.append(repere("nées et mortes dans la même zone", r.memeZone));
      morceaux.push(liste);
    }
    if (zone) {
      const part = total(dessin.flux.filter((f) => roleDansZone(f, etat.zone) === "part"));
      const arrive = total(dessin.flux.filter((f) => roleDansZone(f, etat.zone) === "arrive"));
      morceaux.push(element("p", "", `${zone}, sur les flux affichés : `, chiffre(part, "cle-naissance"), " en partent, ",
        chiffre(arrive, "cle-deces"), " y arrivent. Choisir un mode pour voir tous ses flux."));
    }
  } else if (!dessin) {
    morceaux.push(element("p", "", "Cliquer une zone de la carte, ou la choisir dans la liste."));
  } else {
    const nesIci = etat.mode === "nes_ici";
    const n = total(dessin.flux);
    const autresBouts = cercles(dessin.flux, autreBout(etat.mode)).length;
    morceaux.push(element("h2", "", zone));
    if (n === 0) {
      morceaux.push(element("p", "", nesIci ? "Aucune personne née ici n'est dessinée." : "Aucune personne morte ici n'est dessinée."));
    } else {
      const sujet = nesIci ? (etat.boucles ? " nées ici" : " nées ici et mortes ailleurs") : etat.boucles ? " mortes ici" : " mortes ici et nées ailleurs";
      morceaux.push(element("p", "", chiffre(n), pluriel(n, " personne", " personnes"), sujet, nesIci ? ", mortes dans " : ", nées dans ",
        chiffre(autresBouts), pluriel(autresBouts, " zone.", " zones.")));
      if (dessin.enBoucle.length) {
        morceaux.push(element("p", "", "Dont ", chiffre(total(dessin.enBoucle)), nesIci ? " mortes dans la zone même (goutte)." : " nées dans la zone même (goutte)."));
      }
    }
  }

  if (dessin && dessin.sansAncre > 0) {
    morceaux.push(element("p", "note", formater(dessin.sansAncre), pluriel(dessin.sansAncre,
      " personne dont un lieu est inconnu ou non renseigné n'est pas dessinée.",
      " personnes dont un lieu est inconnu ou non renseigné ne sont pas dessinées.")));
  }
  const aPart = Object.entries(donnees.comptes).map(([motif, n]) => `${formater(n)} ${MOTIFS[motif] ?? motif}`);
  morceaux.push(element("p", "note", `Toutes périodes confondues. Comptés à part : ${aPart.join(", ")}.`));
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

function trait(couleur, opacite = OPACITE_ARC) {
  return svg("path", { d: "M 3 15 Q 14 1 25 15", fill: "none", stroke: couleur, "stroke-opacity": opacite, "stroke-width": 2.5, "stroke-linecap": "round" });
}

/** Tailles des demi-cercles : valeurs rondes, à la même échelle pour les naissances et les décès. */
function legendeCercles(maxCercle) {
  const valeurs = valeursDeLegende(maxCercle);
  const hauteur = 2 * RAYON_MAX + 4;
  const dessin = svg("svg", { width: 220, height: hauteur, role: "img", "aria-label": "Tailles des cercles" });
  const cx = RAYON_MAX + 2;
  let basEtiquette = -14; // les étiquettes descendent d'au moins 14 px l'une après l'autre
  for (const valeur of valeurs) {
    const r = rayon(valeur, maxCercle, RAYON_MAX, RAYON_MIN);
    const cy = hauteur - 2 - r;
    const y = Math.max(cy - r + 4, basEtiquette + 14);
    basEtiquette = y;
    dessin.append(svg("circle", { cx, cy, r, fill: "none", stroke: couleurs.texte2, "stroke-width": 1 }));
    dessin.append(texteSvg(2 * RAYON_MAX + 12, y, formater(valeur)));
  }
  return dessin;
}

/** Épaisseurs des arcs : valeurs rondes. */
function legendeArcs(maxTrait) {
  const valeurs = valeursDeLegende(maxTrait);
  const dessin = svg("svg", { width: 220, height: 18 * valeurs.length, role: "img", "aria-label": "Épaisseurs des arcs" });
  valeurs.forEach((valeur, i) => {
    const y = 9 + 18 * i;
    dessin.append(svg("line", { x1: 4, y1: y, x2: 2 * RAYON_MAX, y2: y, stroke: couleurs.rail, "stroke-opacity": OPACITE_ARC, "stroke-width": epaisseur(valeur, maxTrait, EPAISSEUR_MAX), "stroke-linecap": "round" }));
    dessin.append(texteSvg(2 * RAYON_MAX + 12, y + 4, formater(valeur)));
  });
  return dessin;
}

/** Légende sobre : les symboles affichés, puis les tailles et les épaisseurs en valeurs rondes. */
function ecrireLegende(dessin) {
  const legende = document.getElementById("legende");
  if (!dessin || dessin.maxCercle === 0) {
    legende.replaceChildren();
    return;
  }
  const symboles = element("ul", "symboles",
    ligneDeLegende([demiCercle("naissance", false)], "Naissances, total par zone"),
    ligneDeLegende([demiCercle("deces", false)], "Décès, total par zone"),
    ligneDeLegende([demiCercle("naissance", true)], "Pas encore nées, à la date de la frise"),
    ligneDeLegende([demiCercle("deces", true)], "Déjà mortes, à la date de la frise"),
    ligneDeLegende([svg("circle", { cx: 14, cy: 10, r: 3, fill: couleurs.vivant, stroke: couleurs.surface, "stroke-width": 1 })], "En vie, sur son trajet (un point par paquet)"),
  );
  if (dessin.arcs.length) symboles.append(ligneDeLegende([trait(couleurs.rail)], "Flux de la naissance au décès, bombé à gauche"));
  if (etat.mode === "ensemble" && etat.zone) {
    symboles.append(ligneDeLegende([trait(couleurs.naissance)], `Flux qui partent de ${nomDe(etat.zone)}`));
    symboles.append(ligneDeLegende([trait(couleurs.deces)], `Flux qui arrivent à ${nomDe(etat.zone)}`));
  }
  if (dessin.enBoucle.length) {
    const forme = { ...GOUTTE, longueur: 13, largeur: 9 };
    const points = courbeDeGoutte([14, 18], forme).map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    symboles.append(ligneDeLegende([svg("polyline", { points, fill: "none", stroke: couleurs.rail, "stroke-opacity": OPACITE_GOUTTE, "stroke-width": 1.5, "stroke-linejoin": "round" })], "Nées et mortes dans la même zone"));
  }
  const morceaux = [symboles, element("p", "legende-titre", "Personnes par zone"), legendeCercles(dessin.maxCercle)];
  if (dessin.maxTrait > 0) morceaux.push(element("p", "legende-titre", "Personnes par flux"), legendeArcs(dessin.maxTrait));
  legende.replaceChildren(...morceaux);
}

/** Le tableau montre exactement les flux affichés : arcs et gouttes. */
function ecrireTableau(dessin) {
  const tableau = document.getElementById("tableau");
  const flux = dessin ? dessin.flux : [];
  const lignes = trierFlux(flux, tri.cle, tri.croissant, nomDe);
  tableau.caption.textContent = `${formater(flux.length)} ${pluriel(flux.length, "flux affiché", "flux affichés")}, ${formater(total(flux))} ${pluriel(total(flux), "personne", "personnes")}`;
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
    nombre.append(chiffre(dessin.arcs.length), pluriel(dessin.arcs.length, " arc tracé sur ", " arcs tracés sur "), chiffre(dessin.entreZones), " flux entre zones différentes.");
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

/** Les commandes reprennent l'état : celui de l'adresse, sinon les valeurs par défaut. */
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
    paquets: dessin ? dessin.paquets : [],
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

/** Choisit la zone ; en vue d'ensemble, ses flux sont mis en évidence, sans changer de mode. */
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

/** Le panneau des flux se replie et se rouvre ; la carte reprend la place libérée. */
function brancherPanneauFlux() {
  const panneau = document.getElementById("panneau-flux");
  const bouton = document.getElementById("replier-flux");
  bouton.addEventListener("click", () => {
    const ouvert = bouton.getAttribute("aria-expanded") === "true";
    bouton.setAttribute("aria-expanded", String(!ouvert));
    bouton.textContent = ouvert ? "Flux ‹" : "Replier ›";
    bouton.title = ouvert ? "Ouvrir le tableau des flux" : "Replier le tableau des flux";
    panneau.classList.toggle("replie", ouvert);
    document.getElementById("contenu-flux").hidden = ouvert;
    carte.invalidateSize();
    poserEtiquettes();
  });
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
