// Carte Leaflet : fond, zones cliquables, choix du mode, cercles et arcs pondérés, boucles
// pour les personnes nées et mortes dans la même zone, recentrage sur la zone choisie, seuil
// de la vue d'ensemble. L'animation dans le temps est dans animation.js ; les calculs dans flux.js.
// Ce module ne fait que dessiner et relier les commandes.

import { creerAnimation } from "./animation.js";
import {
  agreger,
  auDessusDuSeuil,
  autreBout,
  boutDArrivee,
  cadre,
  centreDeBoucle,
  cercles,
  courbe,
  ecrireEtat,
  epaisseur,
  formater,
  lireEtat,
  paquetsDe,
  rayon,
  SEUILS,
  sensParDefaut,
  total,
  valeursDeLegende,
  verifierExport,
} from "./flux.js";

const L = window.L;
const FICHIER_PAQUETS = "data/paquets-2026-m11.json";
const FICHIER_ZONES = "data/zones.geojson";
const LIGNES_ENSEMBLE = 100; // lignes du tableau en vue d'ensemble
const RAYON_MAX = 20; // px, plus grand cercle
const RAYON_MIN = 3;
const EPAISSEUR_MAX = 9; // px, arc le plus fort
const RAYON_BOUCLE = 9; // px
const OPACITE_ARC = 0.55;
const OPACITE_BOUCLE = 0.7;
const ESTOMPE = 0.35; // facteur d'opacité des arcs pendant l'animation
const TOLERANCE = 5; // px ajoutés autour des tracés pour le survol et le clic
const PART_CADREE = 0.95; // part des personnes dont l'autre bout entre dans le cadre
const ZOOM_CADRE_MAX = 7;
const CONTOUR_CADRE_MAX = 15; // degrés : un contour plus large ou plus haut (Algérie…) n'est pas cadré, son ancre l'est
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

const etat = lireEtat(location.hash);
const zones = new Map(); // identifiant → { nom, ancre, couche }
const coucheFlux = L.layerGroup();
let donnees;
let carte;
let coucheZones;
let coucheFond;
let coucheAncres;
let animation;
let ancresMetres = []; // par rang de zone de l'export : [x, y] en Web Mercator, ou null
let boucles = []; // { couche, ancre } : à replacer à chaque zoom
let traces = []; // { couche, opacite } : arcs et boucles, estompés pendant l'animation
let couleurs = {};

// --- Outils -----------------------------------------------------------------------------

function element(nom, classe, ...enfants) {
  const el = document.createElement(nom);
  if (classe) el.className = classe;
  el.append(...enfants); // texte inséré comme nœud de texte, jamais comme HTML
  return el;
}

function chiffre(n) {
  return element("span", "chiffre", formater(n));
}

function nomDe(zone) {
  return zones.get(zone)?.nom ?? NOMS_A_PART[zone] ?? zone;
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
    survol: v("--terre-survol"),
    frontiere: v("--frontiere"),
    choisie: v("--zone-choisie"),
    contour: v("--contour-choisi"),
    flux: v("--flux"),
    surface: v("--surface"),
  };
}

// --- Fond et zones -------------------------------------------------------------------

function styleFond() {
  return { fillColor: couleurs.terre, fillOpacity: 1, color: couleurs.frontiere, weight: 0.6 };
}

function styleZone(entite) {
  const choisie = entite.properties.zone === etat.zone;
  return {
    fillColor: choisie ? couleurs.choisie : couleurs.terre,
    fillOpacity: 1,
    color: choisie ? couleurs.contour : couleurs.frontiere,
    weight: choisie ? 1.5 : 0.6,
  };
}

function styleAncre(zone) {
  const choisie = zone === etat.zone;
  return { radius: 4, fillColor: choisie ? couleurs.choisie : couleurs.terre, fillOpacity: 1, color: couleurs.contour, weight: 1 };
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
        mouseover: () => zone !== etat.zone && couche.setStyle({ fillColor: couleurs.survol }),
        mouseout: () => coucheZones.resetStyle(couche),
      });
    },
  }).addTo(carte);

  // Zones sans contour (ancre seule) : un point cliquable.
  coucheAncres = L.layerGroup().addTo(carte);
  for (const entite of geojson.features.filter((e) => e.properties.zone && !e.geometry)) {
    const zone = entite.properties.zone;
    const point = L.circleMarker(zones.get(zone).ancre, styleAncre(zone));
    point.bindTooltip(() => infobulle(entite.properties.nom));
    point.on("click", () => choisirZone(zone));
    point.zone = zone;
    coucheAncres.addLayer(point);
  }

  coucheFlux.addTo(carte);
  carte.on("zoomend", placerBoucles);
  animation = creerAnimation(carte, { rayonBoucle: RAYON_BOUCLE, surAvancement: estomper });
}

function restylerZones() {
  coucheFond.setStyle(styleFond);
  coucheZones.setStyle(styleZone);
  coucheAncres.eachLayer((point) => point.setStyle(styleAncre(point.zone)));
  zones.get(etat.zone)?.couche?.bringToFront();
}

// --- Flux ------------------------------------------------------------------------------

function arc(a, b) {
  const projection = L.Projection.SphericalMercator;
  const [pa, pb] = [projection.project(a), projection.project(b)];
  return courbe([pa.x, pa.y], [pb.x, pb.y]).map(([x, y]) => projection.unproject(L.point(x, y)));
}

function placerBoucles() {
  for (const { couche, ancre } of boucles) {
    const p = carte.latLngToLayerPoint(ancre);
    const [x, y] = centreDeBoucle([p.x, p.y], RAYON_BOUCLE);
    couche.setLatLng(carte.layerPointToLatLng(L.point(x, y)));
  }
}

/** Pendant l'animation, les arcs et les boucles s'estompent : ils ne servent plus que de rails aux points. */
function estomper(enCours) {
  for (const { couche, opacite } of traces) couche.setStyle({ opacity: enCours ? opacite * ESTOMPE : opacite });
}

/**
 * Dessine les flux de l'état courant et rend ce qu'il faut pour le panneau. Les cercles sont
 * des anneaux : ils donnent les totaux au bout de la lecture, et l'animation les remplit.
 */
function dessinerFlux() {
  coucheFlux.clearLayers();
  boucles = [];
  traces = [];
  if (etat.mode !== "ensemble" && !etat.zone) return null;

  const flux = agreger(donnees, etat.mode, etat.zone, etat.boucles);
  const dessinables = flux.filter((f) => zones.has(f.naissance) && zones.has(f.deces));
  const entreZones = dessinables.filter((f) => f.naissance !== f.deces);
  const arcs = etat.mode === "ensemble" ? auDessusDuSeuil(dessinables, etat.seuil) : entreZones;
  const enBoucle = dessinables.filter((f) => f.naissance === f.deces);
  const ronds = cercles(dessinables, boutDArrivee(etat.sens));
  const maxTrait = Math.max(0, ...arcs.map((f) => f.poids), ...enBoucle.map((f) => f.poids));
  const maxCercle = Math.max(0, ...ronds.map((c) => c.poids));

  for (const f of [...arcs].reverse()) {
    const trait = L.polyline(arc(zones.get(f.naissance).ancre, zones.get(f.deces).ancre), {
      color: couleurs.flux,
      weight: epaisseur(f.poids, maxTrait, EPAISSEUR_MAX),
      opacity: OPACITE_ARC,
      lineCap: "round",
    });
    trait.bindTooltip(() => infobulle(`${nomDe(f.naissance)} → ${nomDe(f.deces)}`, f.poids), { sticky: true });
    traces.push({ couche: trait, opacite: OPACITE_ARC });
    coucheFlux.addLayer(trait);
  }
  for (const f of enBoucle) {
    const ancre = zones.get(f.naissance).ancre;
    const couche = L.circleMarker(ancre, {
      radius: RAYON_BOUCLE,
      fill: false,
      color: couleurs.flux,
      weight: epaisseur(f.poids, maxTrait, EPAISSEUR_MAX),
      opacity: OPACITE_BOUCLE,
    });
    couche.bindTooltip(() => infobulle(`nées et mortes : ${nomDe(f.naissance)}`, f.poids));
    boucles.push({ couche, ancre });
    traces.push({ couche, opacite: OPACITE_BOUCLE });
    coucheFlux.addLayer(couche);
  }
  placerBoucles();
  for (const c of ronds) {
    const anneau = L.circleMarker(zones.get(c.zone).ancre, {
      radius: rayon(c.poids, maxCercle, RAYON_MAX, RAYON_MIN),
      fill: false,
      color: couleurs.flux,
      weight: 1,
      opacity: 0.9,
    });
    anneau.bindTooltip(() => infobulle(nomDe(c.zone), c.poids));
    anneau.on("click", () => choisirZone(c.zone));
    coucheFlux.addLayer(anneau);
  }
  return { flux, dessinables, entreZones, arcs, enBoucle, ronds, maxTrait, maxCercle };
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
    const n = total(dessin.flux);
    morceaux.push(element("h2", "", "Vue d'ensemble"));
    morceaux.push(element("p", "", chiffre(n), etat.boucles ? " personnes." : " personnes nées et mortes dans des zones différentes."));
    morceaux.push(
      element("p", "", "Arcs : les ", chiffre(dessin.arcs.length), " flux d'au moins ", chiffre(etat.seuil), etat.seuil > 1 ? " personnes" : " personne",
        " entre zones différentes, sur ", chiffre(dessin.entreZones.length), ". Cercles : ", boutDArrivee(etat.sens) === "deces" ? "décès par zone." : "naissances par zone."),
    );
    if (zone) {
      const nes = total(agreger(donnees, "nes_ici", etat.zone, true));
      const morts = total(agreger(donnees, "morts_ici", etat.zone, true));
      morceaux.push(element("p", "", `${zone} : `, chiffre(nes), " nées ici, ", chiffre(morts), " mortes ici. Choisir un mode pour voir ses flux."));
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
        morceaux.push(element("p", "", "Dont ", chiffre(total(restes)), nesIci ? " mortes dans la zone même (boucle)." : " nées dans la zone même (boucle)."));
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
    dessin.append(svg("circle", { cx, cy, r, fill: couleurs.flux, "fill-opacity": 0.45, stroke: couleurs.flux, "stroke-width": 1 }));
    dessin.append(svg("polyline", { points: `${cx},${cy - r} ${2 * RAYON_MAX + 6},${cy - r} ${2 * RAYON_MAX + 12},${y}`, fill: "none", stroke: couleurs.contour, "stroke-width": 0.5 }));
    const texte = svg("text", { x: 2 * RAYON_MAX + 16, y: y + 4 });
    texte.textContent = formater(valeur);
    dessin.append(texte);
  }
  return dessin;
}

function legendeArcs(maxTrait) {
  const valeurs = valeursDeLegende(maxTrait).slice(0, 2);
  const dessin = svg("svg", { width: 220, height: 22 * valeurs.length, role: "img", "aria-label": "Épaisseurs des arcs" });
  valeurs.forEach((valeur, i) => {
    const y = 11 + 22 * i;
    dessin.append(svg("line", { x1: 4, y1: y, x2: 2 * RAYON_MAX, y2: y, stroke: couleurs.flux, "stroke-opacity": OPACITE_ARC, "stroke-width": epaisseur(valeur, maxTrait, EPAISSEUR_MAX), "stroke-linecap": "round" }));
    const texte = svg("text", { x: 2 * RAYON_MAX + 16, y: y + 4 });
    texte.textContent = formater(valeur);
    dessin.append(texte);
  });
  return dessin;
}

function ecrireLegende(dessin) {
  const legende = document.getElementById("legende");
  if (!dessin || dessin.maxCercle === 0) {
    legende.replaceChildren();
    return;
  }
  const qui = etat.sens === "avancer" ? "personnes déjà mortes, par lieu de décès" : "personnes pas encore nées, par lieu de naissance";
  const morceaux = [
    element("p", "note", `Cercles : à la date de la frise, ${qui} ; l'anneau donne le total. Surface proportionnelle au nombre de personnes.`),
    legendeCercles(dessin.maxCercle),
    element("p", "note", "Points : personnes en vie à cette date, sur l'arc de leur lieu de naissance à leur lieu de décès, à proportion de leur vie écoulée. Un point par paquet (même trajet, même mois de naissance et de décès, même sexe), de surface proportionnelle à son effectif."),
  ];
  if (dessin.maxTrait > 0) {
    morceaux.push(element("p", "note", "Arcs et boucles : épaisseur proportionnelle à la racine du nombre de personnes ; un arc bombe à gauche de son trajet. Ils s'estompent pendant l'animation."));
    morceaux.push(legendeArcs(dessin.maxTrait));
  }
  legende.replaceChildren(...morceaux);
}

function ecrireTableau(dessin) {
  const tableau = document.getElementById("tableau");
  const flux = dessin ? dessin.flux : [];
  const lignes = etat.mode === "ensemble" ? flux.slice(0, LIGNES_ENSEMBLE) : flux;
  tableau.caption.textContent =
    lignes.length < flux.length ? `Les ${formater(lignes.length)} flux les plus forts, sur ${formater(flux.length)}` : `${formater(flux.length)} flux`;
  tableau.tBodies[0].replaceChildren(
    ...lignes.map((f) => element("tr", "", element("td", "", nomDe(f.naissance)), element("td", "", nomDe(f.deces)), element("td", "nombre", formater(f.poids)))),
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
  ecrireResume(dessin);
  ecrireLegende(dessin);
  ecrireTableau(dessin);
  ecrireSeuil(dessin);
  animation.preparer({
    cle: `${etat.mode}|${etat.zone}|${etat.sens}`,
    paquets: dessin ? paquetsDe(donnees, etat.mode, etat.zone, etat.boucles) : [],
    maille: donnees.maille,
    ancres: ancresMetres,
    sens: etat.sens,
    rayonDe: (poids) => rayon(poids, dessin.maxCercle, RAYON_MAX, RAYON_MIN),
    couleurs,
  });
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
