/* Fiche produit : prix formaté et suggestions de la même catégorie. */
(function () {
  "use strict";
  const { api, productCard, formatPrice } = window.SmartShop;
  const price = document.getElementById("price");
  price.textContent = formatPrice(Number(price.dataset.price), price.dataset.currency);

  const grid = document.getElementById("related-grid");
  api(`/api/products/${encodeURIComponent(grid.dataset.product)}?related=8`)
    .then((data) => { grid.innerHTML = data.related.map(productCard).join(""); })
    .catch(() => { grid.innerHTML = '<p class="text-muted">Suggestions indisponibles pour le moment.</p>'; });
})();
