// Frise du temps et animation des paquets. Chaque paquet est un point qui part de sa zone de
// naissance au milieu de sa période de naissance et arrive à sa zone de décès au milieu de sa
// période de décès, le long de l'arc de la carte (ou de sa goutte s'il reste dans sa zone).
// Si carte.js ne trace pas les flux (réglage « Tracer les flux »), les points bougent seuls.
//
// Le canvas porte aussi les demi-cercles des deux bouts : à gauche de l'ancre les naissances
// (bleu), à droite les décès (orange), si bien qu'une zone qui a les deux les montre toujours
// tous les deux. Le demi-anneau donne le total ; à la date de la frise, le demi-disque bleu
// compte les personnes pas encore nées, à leur zone de naissance, et le demi-disque orange les
// personnes déjà mortes, à leur zone de décès : en avançant, les bleus se vident et les orange
// se remplissent ; en remontant, l'inverse. Paquets et anneaux sont ceux qu'affiche la carte ;
// sans « Tracer les cercles », il n'y a ni demi-anneaux ni demi-disques.
//
// La frise s'ouvre au dernier mois, toutes les personnes mortes : en remontant, c'est le début
// de la lecture, et le cercle de départ est plein avant qu'on la lance.
//
// Anneaux, disques et points passent par le même calcul de pixels (versConteneur, sans
// l'arrondi des repères intermédiaires de Leaflet) : ils restent calés entre eux à tout zoom.
// Le canvas est au-dessus des flux, sans interaction : les infobulles et les clics restent
// ceux des couches de carte.js. Les calculs sont dans flux.js.

import {
  bornesTemps,
  comptesA,
  controle,
  cumulsA,
  formater,
  formaterMois,
  fraction,
  GOUTTE,
  milieu,
  pointBezier,
  pointDeGoutte,
  versConteneur,
} from "./flux.js";

const L = window.L;
const HALO = 1; // px, liseré couleur du fond autour de chaque point
// Au-delà de ce nombre de trajets (vue d'ensemble), les points sont plus petits, translucides
// et sans liseré : leur densité se lit à l'intensité de la couleur.
const TRAJETS_DENSES = 5000;
const DENSE = { facteur: 0.6, opacite: 0.3 }; // rayon : 0,6 × le réglage « Taille des personnes »
const OPACITE_DISQUE = 0.55;
const TRAIT_ANNEAU = 1.5; // px
const DEMI = { naissance: [Math.PI / 2, (3 * Math.PI) / 2], deces: [-Math.PI / 2, Math.PI / 2] }; // gauche, droite

/** Trace le demi-cercle d'un bout (à gauche pour les naissances, à droite pour les décès), fermé par son diamètre. */
function demiCercle(ctx, centre, r, bout) {
  const [de, a] = DEMI[bout];
  ctx.beginPath();
  ctx.arc(centre[0], centre[1], r, de, a);
  ctx.closePath();
}

/**
 * Relie la frise (#lecture, #temps, #date, #vitesse, #compteurs) à un calque de la carte.
 * `surAvancement(enCours)` est appelé quand la frise quitte le repos (lecture lancée, ou date
 * entre les deux bouts) ou y revient : carte.js estompe alors les arcs, qui servent de rails aux points.
 */
export function creerAnimation(carte, { surAvancement }) {
  const calque = carte.createPane("animation");
  calque.style.zIndex = 450; // au-dessus des flux (400), sous les étiquettes (460) et les infobulles (650)
  calque.style.pointerEvents = "none";
  const canvas = L.DomUtil.create("canvas", "leaflet-zoom-hide", calque);
  const ctx = canvas.getContext("2d");
  const el = Object.fromEntries(
    ["lecture", "temps", "date", "vitesse", "compteurs"].map((id) => [id, document.getElementById(id)]),
  );

  let selection = null; // { paquets, dessinables, maille, ancres, anneaux, cercles, trajets, xs, ys, rs, rayonDe, couleurs, dense }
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
  const centre = [0, 0];

  const finDeLecture = () => (sens === "avancer" ? fin : debut);
  const debutDeLecture = () => (sens === "avancer" ? debut : fin);
  const estAuBout = () => (sens === "avancer" ? t >= fin : t <= debut);
  // Arcs et gouttes ne s'estompent qu'en lecture ou à une date intermédiaire : ni à l'ouverture, ni au bout.
  const auRepos = () => !enLecture && (t <= debut || t >= fin);

  /**
   * Nouvelle sélection. `anneaux` : [{ rang, bout, poids }], le total de chaque zone à chaque
   * bout, du plus gros au plus petit ; `cercles` : faux si les cercles ne sont pas tracés (ni
   * demi-anneaux, ni demi-disques). `rayonPersonne` : rayon du point d'une personne seule (px),
   * `courbure` : celle des flux (le point suit le flux tracé). La date est gardée si la clé
   * (mode, zone, sens) ne change pas, par exemple quand on masque les boucles ou qu'on touche un
   * réglage ; sinon la lecture s'arrête et la date revient au dernier mois.
   */
  function preparer({ cle: nouvelleCle, paquets, maille, ancres, anneaux, cercles = true, sens: nouveauSens, rayonDe, rayonPersonne, courbure, couleurs }) {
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
      c: n === d ? null : controle(ancres[n], ancres[d], courbure),
      r: (dense ? DENSE.facteur * rayonPersonne : rayonPersonne) * Math.sqrt(poids),
    }));
    const taille = trajets.length;
    selection = {
      paquets, dessinables, maille, ancres, anneaux, cercles, trajets, rayonDe, couleurs, dense,
      xs: new Float32Array(taille), ys: new Float32Array(taille), rs: new Float32Array(taille),
    };
    [debut, fin] = bornes;
    el.temps.min = String(debut);
    el.temps.max = String(fin);
    if (nouvelle) {
      arreter();
      t = fin;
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
    const bout = !selection || auRepos();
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
    // La pastille de couleur (losange, rond pour les vivants) vient du CSS (::before) : le texte reste « 12 en vie, 30 mortes… ».
    const chiffre = (n, classe) => Object.assign(document.createElement("span"), { className: `chiffre ${classe}`, textContent: formater(n) });
    el.compteurs.replaceChildren(
      "À cette date : ",
      chiffre(enVie, "cle-vivant"), " en vie, ",
      chiffre(mortes, "cle-deces"), " mortes, ",
      chiffre(aNaitre, "cle-naissance"), " pas encore nées.",
    );
  }

  /** Échelle et décalage du passage des mètres aux pixels du conteneur, pour la vue courante. */
  function vue() {
    const origine = carte.getPixelOrigin();
    const coin = carte.containerPointToLayerPoint([0, 0]);
    return { echelle: carte.options.crs.scale(carte.getZoom()), decalage: [origine.x + coin.x, origine.y + coin.y] };
  }

  /** Demi-disques et demi-anneaux des deux bouts, quand les cercles sont tracés. */
  function dessinerCercles(v) {
    const { ancres, anneaux, couleurs, rayonDe } = selection;
    // Demi-disques : pas encore nées (bleu, à gauche) et déjà mortes (orange, à droite), les
    // plus gros dessous. Les centres sont arrondis au pixel, comme ceux des cercles de Leaflet
    // qui servent au survol.
    const { naissance, deces } = cumulsA(selection.dessinables, selection.maille, t);
    const disques = [
      ...[...naissance].map(([rang, poids]) => [rang, poids, "naissance"]),
      ...[...deces].map(([rang, poids]) => [rang, poids, "deces"]),
    ].sort((p, q) => q[1] - p[1]);
    ctx.globalAlpha = OPACITE_DISQUE;
    for (const [rang, poids, bout] of disques) {
      versConteneur(ancres[rang], v, true, centre);
      demiCercle(ctx, centre, rayonDe(poids), bout);
      ctx.fillStyle = couleurs[bout];
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    // Demi-anneaux : le total de chaque zone, à chaque bout ; pleins au bout de la lecture.
    ctx.lineWidth = TRAIT_ANNEAU;
    for (const { rang, bout, poids } of anneaux) {
      versConteneur(ancres[rang], v, true, centre);
      demiCercle(ctx, centre, rayonDe(poids), bout);
      ctx.strokeStyle = couleurs[bout];
      ctx.stroke();
    }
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

    const v = vue();
    const { cercles, couleurs, trajets, xs, ys, rs } = selection;
    if (cercles) dessinerCercles(v);

    // Points des personnes en vie, sur leur arc ou leur goutte, à proportion de leur vie écoulée.
    let n = 0;
    for (const trajet of trajets) {
      if (t < trajet.tn || t >= trajet.td) continue;
      const f = fraction(t, trajet.tn, trajet.td);
      if (trajet.c) {
        pointBezier(trajet.a, trajet.c, trajet.z, f, point); // en mètres : l'arc est tracé en Web Mercator
        versConteneur(point, v, false, point);
      } else {
        versConteneur(trajet.a, v, true, centre); // la goutte est posée sur l'ancre, en pixels
        pointDeGoutte(centre, f, GOUTTE, point);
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
      ctx.fillStyle = couleurs.vivant;
      for (let i = 0; i < n; i++) ctx.fillRect(xs[i] - rs[i], ys[i] - rs[i], 2 * rs[i], 2 * rs[i]);
      ctx.globalAlpha = 1;
      return;
    }
    for (const [couleur, marge] of [[couleurs.surface, HALO], [couleurs.vivant, 0]]) {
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
  // Au chargement, la vitesse revient à sa valeur par défaut, même si le navigateur a gardé la dernière.
  el.vitesse.value = el.vitesse.querySelector("option[selected]").value;
  majBouton();
  majFrise();

  return { preparer };
}
