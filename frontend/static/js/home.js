/* Page d'accueil : produits suggérés (aléatoires, plusieurs catégories). */
(function () {
  "use strict";
  const { api, productCard } = window.SmartShop;
  const grid = document.getElementById("suggested-grid");
  const errorBox = document.getElementById("suggested-error");
  const button = document.getElementById("shuffle-btn");

  async function load() {
    errorBox.classList.add("d-none");
    try {
      const data = await api("/api/products/random?count=8", { cache: "no-store" });
      grid.innerHTML = data.items.map(productCard).join("");
    } catch (err) {
      grid.innerHTML = "";
      errorBox.textContent = err.message;
      errorBox.classList.remove("d-none");
    }
  }
  button.addEventListener("click", load);
  load();
})();
