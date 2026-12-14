// Frise du temps et animation des paquets. Chaque paquet est un point qui part de sa zone de
// naissance au milieu de sa période de naissance et arrive à sa zone de décès au milieu de sa
// période de décès, le long de l'arc de la carte (ou de sa boucle s'il reste dans sa zone).
// En avançant, les personnes mortes s'accumulent en cercles à leur zone de décès ; en
// remontant, les personnes pas encore nées s'accumulent à leur zone de naissance.
// Le dessin se fait sur un canvas posé au-dessus des flux, sans interaction : les infobulles
// et les clics restent ceux des couches de carte.js. Les calculs sont dans flux.js.

import {
  bornesTemps,
  comptesA,
  controle,
  cumulsA,
  formater,
  formaterMois,
  fraction,
  milieu,
  pointBezier,
  pointDeBoucle,
} from "./flux.js";

const L = window.L;
const RAYON_POINT = 2; // px, point d'un paquet d'une personne ; surface proportionnelle au poids
const HALO = 1; // px, liseré couleur du fond autour de chaque point
// Au-delà de ce nombre de trajets (vue d'ensemble), les points sont plus petits, translucides
// et sans liseré : leur densité se lit à l'intensité de la couleur.
const TRAJETS_DENSES = 5000;
const DENSE = { rayon: 1.25, opacite: 0.3 };
const BASE = 1e6; // m, pour passer des mètres de la projection aux pixels du conteneur

/**
 * Relie la frise (#lecture, #temps, #date, #vitesse, #compteurs) à un calque de la carte.
 * `surAvancement(enCours)` est appelé quand la lecture quitte son bout ou y revient :
 * carte.js estompe alors les arcs, qui servent de rails aux points.
 */
export function creerAnimation(carte, { rayonBoucle, surAvancement }) {
  const calque = carte.createPane("animation");
  calque.style.zIndex = 450; // au-dessus des flux (400), sous les infobulles (650)
  calque.style.pointerEvents = "none";
  const canvas = L.DomUtil.create("canvas", "leaflet-zoom-hide", calque);
  const ctx = canvas.getContext("2d");
  const el = Object.fromEntries(
    ["lecture", "temps", "date", "vitesse", "compteurs"].map((id) => [id, document.getElementById(id)]),
  );

  let selection = null; // { paquets, dessinables, maille, ancres, trajets, xs, ys, rs, rayonDe, couleurs }
  let cle = null;
  let sens = "avancer";
  let debut = 0;
  let fin = 0;
  let t = 0;
  let enLecture = false;
  let image = 0; // requête d'image en attente
  let precedent = null; // horodatage de l'image précédente
  let auBout = null;
  const point = [0, 0];
  const ancreEcran = [0, 0];

  const finDeLecture = () => (sens === "avancer" ? fin : debut);
  const debutDeLecture = () => (sens === "avancer" ? debut : fin);
  const estAuBout = () => (sens === "avancer" ? t >= fin : t <= debut);

  /**
   * Nouvelle sélection. La date est gardée si la clé (mode, zone, sens) ne change pas, par
   * exemple quand on masque les boucles ; sinon la lecture s'arrête et la date va au bout de
   * la lecture, où les cercles donnent les totaux.
   */
  function preparer({ cle: nouvelleCle, paquets, maille, ancres, sens: nouveauSens, rayonDe, couleurs }) {
    const nouvelle = nouvelleCle !== cle;
    cle = nouvelleCle;
    sens = nouveauSens;
    auBout = null; // carte.js vient de redessiner ses arcs : leur style est à redonner
    const bornes = bornesTemps(paquets, maille);
    if (!bornes) {
      selection = null;
      arreter();
      rafraichir();
      return;
    }
    const dessinables = paquets.filter(([n, d]) => ancres[n] && ancres[d]);
    const dense = dessinables.length > TRAJETS_DENSES;
    const trajets = dessinables.map(([n, d, pn, pd, , poids]) => ({
      tn: milieu(pn, maille.naissance),
      td: milieu(pd, maille.deces),
      a: ancres[n],
      z: ancres[d],
      c: n === d ? null : controle(ancres[n], ancres[d]),
      r: (dense ? DENSE.rayon : RAYON_POINT) * Math.sqrt(poids),
    }));
    const taille = trajets.length;
    selection = {
      paquets, dessinables, maille, ancres, trajets, rayonDe, couleurs, dense,
      xs: new Float32Array(taille), ys: new Float32Array(taille), rs: new Float32Array(taille),
    };
    [debut, fin] = bornes;
    el.temps.min = String(debut);
    el.temps.max = String(fin);
    if (nouvelle) {
      arreter();
      t = finDeLecture();
    } else {
      t = Math.min(fin, Math.max(debut, t));
    }
    rafraichir();
  }

  function lire() {
    if (!selection || enLecture) return;
    if (estAuBout()) t = debutDeLecture();
    enLecture = true;
    precedent = null;
    majBouton();
    image = requestAnimationFrame(pas);
  }

  function arreter() {
    enLecture = false;
    cancelAnimationFrame(image);
    majBouton();
  }

  function pas(horodatage) {
    if (precedent !== null) {
      const ecoule = Math.min(0.1, (horodatage - precedent) / 1000); // s, borné après un onglet caché
      t += (sens === "avancer" ? 12 : -12) * Number(el.vitesse.value) * ecoule;
    }
    precedent = horodatage;
    if (estAuBout()) {
      t = finDeLecture();
      arreter();
    }
    rafraichir();
    if (enLecture) image = requestAnimationFrame(pas);
  }

  function rafraichir() {
    dessiner();
    majFrise();
    const bout = !selection || estAuBout();
    if (bout !== auBout) {
      auBout = bout;
      surAvancement(!bout);
    }
  }

  function majBouton() {
    const icone = document.createElement("span");
    icone.setAttribute("aria-hidden", "true");
    icone.textContent = enLecture ? "❚❚" : "▶";
    el.lecture.replaceChildren(icone, enLecture ? " Pause" : " Lire");
  }

  function majFrise() {
    el.lecture.disabled = !selection;
    el.temps.disabled = !selection;
    if (!selection) {
      el.date.textContent = "—";
      el.compteurs.replaceChildren();
      return;
    }
    el.temps.value = String(Math.round(t));
    el.date.textContent = formaterMois(Math.min(t, fin - 0.5));
    const { aNaitre, enVie, mortes } = comptesA(selection.paquets, selection.maille, t);
    const chiffre = (n) => Object.assign(document.createElement("span"), { className: "chiffre", textContent: formater(n) });
    el.compteurs.replaceChildren(
      "À cette date : ", chiffre(enVie), " en vie, ", chiffre(mortes), " mortes, ", chiffre(aNaitre), " pas encore nées.",
    );
  }

  function dessiner() {
    const taille = carte.getSize();
    const ratio = window.devicePixelRatio || 1;
    const [largeur, hauteur] = [Math.round(taille.x * ratio), Math.round(taille.y * ratio)];
    if (canvas.width !== largeur || canvas.height !== hauteur) {
      canvas.width = largeur;
      canvas.height = hauteur;
      canvas.style.width = `${taille.x}px`;
      canvas.style.height = `${taille.y}px`;
    }
    // Le calque suit la carte quand on la fait glisser : on le recale sur le conteneur.
    L.DomUtil.setPosition(canvas, carte.containerPointToLayerPoint([0, 0]));
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, taille.x, taille.y);
    if (!selection) return;

    // Des mètres (Web Mercator) aux pixels du conteneur : une affinité, recalculée à chaque image.
    const o = carte.latLngToContainerPoint([0, 0]);
    const u = carte.latLngToContainerPoint(L.Projection.SphericalMercator.unproject(L.point(BASE, BASE)));
    const kx = (u.x - o.x) / BASE;
    const ky = (u.y - o.y) / BASE;
    const { ancres, couleurs, trajets, xs, ys, rs } = selection;

    // Cercles des personnes arrivées au bout de la lecture, les plus gros dessous.
    const cercles = [...cumulsA(selection.dessinables, selection.maille, t, sens)].sort((p, q) => q[1] - p[1]);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = couleurs.surface;
    ctx.fillStyle = couleurs.flux;
    for (const [rang, poids] of cercles) {
      ctx.beginPath();
      ctx.arc(o.x + kx * ancres[rang][0], o.y + ky * ancres[rang][1], selection.rayonDe(poids), 0, 2 * Math.PI);
      ctx.globalAlpha = 0.45;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.stroke();
    }

    // Points des personnes en vie, sur leur arc ou leur boucle, à proportion de leur vie écoulée.
    let n = 0;
    for (const trajet of trajets) {
      if (t < trajet.tn || t >= trajet.td) continue;
      const f = fraction(t, trajet.tn, trajet.td);
      if (trajet.c) {
        pointBezier(trajet.a, trajet.c, trajet.z, f, point);
        point[0] = o.x + kx * point[0];
        point[1] = o.y + ky * point[1];
      } else {
        ancreEcran[0] = o.x + kx * trajet.a[0];
        ancreEcran[1] = o.y + ky * trajet.a[1];
        pointDeBoucle(ancreEcran, rayonBoucle, f, point);
      }
      if (point[0] < -10 || point[1] < -10 || point[0] > taille.x + 10 || point[1] > taille.y + 10) continue;
      xs[n] = point[0];
      ys[n] = point[1];
      rs[n] = trajet.r;
      n += 1;
    }
    if (selection.dense) {
      // Un petit carré par point, rapide à remplir : les carrés translucides superposés
      // foncent la couleur, ce qu'un seul remplissage de tous les points ne ferait pas.
      ctx.globalAlpha = DENSE.opacite;
      ctx.fillStyle = couleurs.flux;
      for (let i = 0; i < n; i++) ctx.fillRect(xs[i] - rs[i], ys[i] - rs[i], 2 * rs[i], 2 * rs[i]);
      ctx.globalAlpha = 1;
      return;
    }
    for (const [couleur, marge] of [[couleurs.surface, HALO], [couleurs.flux, 0]]) {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        ctx.moveTo(xs[i] + rs[i] + marge, ys[i]);
        ctx.arc(xs[i], ys[i], rs[i] + marge, 0, 2 * Math.PI);
      }
      ctx.fillStyle = couleur;
      ctx.fill();
    }
  }

  carte.on("moveend zoomend resize", () => enLecture || dessiner());
  el.lecture.addEventListener("click", () => (enLecture ? arreter() : lire()));
  el.temps.addEventListener("input", () => {
    arreter();
    t = Number(el.temps.value);
    rafraichir();
  });
  majBouton();
  majFrise();

  return { preparer };
}
