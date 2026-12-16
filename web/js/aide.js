// Infobulles « ? » : au survol ou au focus d'un bouton `.aide`, son texte (`data-aide`, une ou
// deux phrases) s'affiche dans une bulle sous le bouton, ou au-dessus s'il n'y a pas la place,
// sans sortir de la fenêtre. La bulle est posée sur la page (position fixe) : les panneaux qui
// défilent ne la coupent pas. Les événements sont délégués : les boutons créés après coup
// (résumé, légende) en profitent aussi.

const MARGE = 8; // px, entre la bulle, son bouton et le bord de la fenêtre

/** Un bouton « ? » qui explique `texte`. */
export function boutonAide(texte) {
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.className = "aide";
  bouton.setAttribute("aria-label", "Explication");
  bouton.dataset.aide = texte;
  bouton.textContent = "?";
  return bouton;
}

/** Crée la bulle et relie tous les boutons « ? » de la page, présents et à venir. */
export function brancherAides() {
  const bulle = document.createElement("div");
  bulle.id = "bulle";
  bulle.className = "bulle";
  bulle.setAttribute("role", "tooltip");
  bulle.hidden = true;
  document.body.append(bulle);
  let courant = null;

  function montrer(bouton) {
    courant = bouton;
    bulle.textContent = bouton.dataset.aide;
    bulle.hidden = false;
    bouton.setAttribute("aria-describedby", "bulle");
    const b = bouton.getBoundingClientRect();
    const [largeur, hauteur] = [bulle.offsetWidth, bulle.offsetHeight];
    const gauche = Math.max(MARGE, Math.min(window.innerWidth - largeur - MARGE, b.left + b.width / 2 - largeur / 2));
    const dessous = b.bottom + MARGE + hauteur <= window.innerHeight;
    bulle.style.left = `${gauche}px`;
    bulle.style.top = `${dessous ? b.bottom + MARGE : Math.max(MARGE, b.top - MARGE - hauteur)}px`;
  }

  function cacher() {
    if (!courant) return;
    courant.removeAttribute("aria-describedby");
    courant = null;
    bulle.hidden = true;
  }

  const aide = (evenement) => (evenement.target instanceof Element ? evenement.target.closest(".aide") : null);
  document.addEventListener("mouseover", (e) => {
    const bouton = aide(e);
    if (bouton && bouton !== courant) montrer(bouton);
  });
  document.addEventListener("mouseout", (e) => {
    if (aide(e) && !aide(e).contains(e.relatedTarget)) cacher();
  });
  document.addEventListener("focusin", (e) => aide(e) && montrer(aide(e)));
  document.addEventListener("focusout", (e) => aide(e) && cacher());
  document.addEventListener("keydown", (e) => e.key === "Escape" && cacher());
  document.addEventListener("scroll", cacher, true);
}
