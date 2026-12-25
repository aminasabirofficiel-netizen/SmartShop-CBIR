/* SmartShop – utilitaires communs (échappement HTML, prix, appels API, carte produit). */
(function () {
  "use strict";
  const PLACEHOLDER = "/static/images/placeholder.svg";

  /** Échappe le texte avant insertion dans du HTML (protection XSS). */
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  const nf = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
  function formatPrice(price, currency) { return `${nf.format(price)} ${currency || "MAD"}`; }

  /** Appel JSON : lève une Error au message lisible (réseau, erreur API, réponse invalide). */
  async function api(url, options) {
    let response;
    try { response = await fetch(url, options); }
    catch (_) { throw new Error("Connexion au serveur impossible. Vérifiez votre réseau puis réessayez."); }
    let data = null;
    try { data = await response.json(); } catch (_) { /* réponse non JSON */ }
    if (!response.ok || !data || data.ok === false) {
      const message = data && data.error && data.error.message;
      const err = new Error(message || "Une erreur est survenue. Veuillez réessayer.");
      err.status = response.status; err.code = data && data.error && data.error.code;
      throw err;
    }
    return data;
  }

  /** Carte produit standard (catalogue, suggestions). */
  function productCard(p) {
    const brand = p.brand ? `<div class="p-brand">${esc(p.brand)}</div>` : "";
    return `<div class="col"><article class="p-card">
      <a class="p-img" href="${esc(p.url)}" tabindex="-1" aria-hidden="true"><img src="${esc(p.image_url)}" alt="" loading="lazy"></a>
      <div class="p-body">
        <div class="p-cat">${esc(p.category)}</div>
        <h3 class="p-name"><a href="${esc(p.url)}">${esc(p.name)}</a></h3>${brand}
        <div class="p-price">${esc(formatPrice(p.price, p.currency))}</div>
        <a class="btn btn-outline-primary btn-sm p-btn" href="${esc(p.url)}">Voir la fiche</a>
      </div></article></div>`;
  }

  // Image produit introuvable : image de remplacement (l'événement « error » ne remonte pas : phase de capture).
  document.addEventListener("error", (event) => {
    const img = event.target;
    if (img && img.tagName === "IMG" && !img.dataset.fallback) { img.dataset.fallback = "1"; img.src = PLACEHOLDER; }
  }, true);

  window.SmartShop = { esc, formatPrice, api, productCard, PLACEHOLDER };
})();
