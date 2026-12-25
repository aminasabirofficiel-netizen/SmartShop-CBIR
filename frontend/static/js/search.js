/* Recherche par image : import (parcourir / glisser-déposer / caméra), prévisualisation, appel à
   POST /api/search/image (fetch) et affichage des résultats sans rechargement de la page. */
(function () {
  "use strict";
  const { api, esc, formatPrice } = window.SmartShop;
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 10 * 1024 * 1024;               // même limite que cbir/config.py (le serveur revérifie tout)
  const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];
  const ALLOWED_EXT = /\.(jpe?g|png|webp)$/i;

  const form = $("search-form"); if (!form) return;
  const dz = $("dropzone"), fileInput = $("file-input"), cameraInput = $("camera-input"), qInput = $("q-input");
  const btn = $("search-btn"), errBox = $("search-error"), help = $("search-help");
  const sec = { root: $("results-section"), loading: $("results-loading"), content: $("results-content"),
    grid: $("results-grid"), empty: $("results-empty"), summary: $("results-summary"), meta: $("results-meta"), queryImg: $("query-img") };
  let file = null, previewUrl = null, busy = false, controller = null;

  /* ---------- erreurs et état du bouton ---------- */
  function showError(msg) { errBox.textContent = msg; errBox.classList.remove("d-none"); }
  function clearError() { errBox.classList.add("d-none"); errBox.textContent = ""; }
  function refresh() {
    const hasText = qInput.value.trim().length > 0;
    btn.disabled = busy || !(file || hasText);
    help.textContent = file ? (hasText ? "Recherche combinée : le texte filtre le catalogue, l'image classe les produits restants."
                                        : "Prêt : lancez l'analyse de l'image.")
                            : (hasText ? "Sans image, la recherche textuelle ouvre le catalogue." : "Ajoutez une image ou un texte pour lancer la recherche.");
  }

  /* ---------- sélection du fichier ---------- */
  function validateClient(f) {
    if (!ALLOWED_TYPES.includes(f.type) && !ALLOWED_EXT.test(f.name)) return "Format non pris en charge. Utilisez une image JPEG, PNG ou WEBP.";
    if (f.size === 0) return "Le fichier est vide.";
    if (f.size > MAX_BYTES) return "Fichier trop volumineux (" + (f.size / 1048576).toFixed(1) + " Mo ; maximum 10 Mo).";
    return null;
  }
  function setFile(f) {
    clearError();
    if (!f) { clearFile(); return; }
    const problem = validateClient(f);
    if (problem) { showError(problem); return; }        // le serveur effectue de toute façon ses propres contrôles
    file = f;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(f);
    $("preview-img").src = previewUrl; $("preview-name").textContent = f.name;
    $("dz-empty").classList.add("d-none"); $("dz-preview").classList.remove("d-none");
    refresh();
  }
  function clearFile() {
    file = null; fileInput.value = ""; cameraInput.value = "";
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
    $("dz-preview").classList.add("d-none"); $("dz-empty").classList.remove("d-none");
    refresh();
  }

  dz.addEventListener("click", (e) => { if (!e.target.closest("#dz-preview")) fileInput.click(); });
  dz.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && !e.target.closest("button")) { e.preventDefault(); fileInput.click(); } });
  $("replace-btn").addEventListener("click", (e) => { e.stopPropagation(); fileInput.click(); });
  $("remove-btn").addEventListener("click", (e) => { e.stopPropagation(); clearFile(); });
  fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
  cameraInput.addEventListener("change", () => setFile(cameraInput.files[0]));
  // Caméra : sur écran tactile, ouvre l'appareil photo ; sinon, la fenêtre de sélection de fichiers.
  $("camera-btn").addEventListener("click", () => ((navigator.maxTouchPoints || 0) > 0 ? cameraInput : fileInput).click());
  qInput.addEventListener("input", refresh);

  ["dragenter", "dragover"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.remove("is-over"); }));
  dz.addEventListener("drop", (e) => { const f = e.dataTransfer.files && e.dataTransfer.files[0]; if (f) setFile(f); });
  // Empêche le navigateur d'ouvrir l'image si elle est lâchée à côté de la zone.
  ["dragover", "drop"].forEach((t) => window.addEventListener(t, (e) => { if (!dz.contains(e.target)) e.preventDefault(); }));

  /* ---------- résultats ---------- */
  function showSection(state) {
    sec.root.classList.remove("d-none");
    sec.loading.classList.toggle("d-none", state !== "loading");
    sec.content.classList.toggle("d-none", state !== "content");
    sec.root.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function resultCard(r) {
    const width = Math.max(0, Math.min(1, r.similarity)) * 100;
    const brand = r.brand ? `<div class="p-brand">${esc(r.brand)}</div>` : "";
    return `<div class="col"><article class="p-card">
      <span class="rank-badge ${r.rank <= 3 ? "top" : ""}" title="Rang ${r.rank}">${r.rank}</span>
      <a class="p-img" href="${esc(r.url)}" tabindex="-1" aria-hidden="true"><img src="${esc(r.image_url)}" alt="" loading="lazy"></a>
      <div class="p-body">
        <div class="p-cat">${esc(r.category)}${r.subcategory ? " · " + esc(r.subcategory) : ""}</div>
        <h3 class="p-name"><a href="${esc(r.url)}">${esc(r.name)}</a></h3>${brand}
        <div class="p-price">${esc(formatPrice(r.price, r.currency))}</div>
        <div class="score" title="Similarité cosinus (non une probabilité)">
          <div class="score-row"><span>Similarité cosinus</span><strong>${r.similarity.toFixed(3)}</strong></div>
          <div class="score-bar" role="img" aria-label="Score de similarité ${r.similarity.toFixed(3)} sur 1"><span style="width:${width.toFixed(1)}%"></span></div>
        </div>
        <a class="btn btn-outline-primary btn-sm p-btn" href="${esc(r.url)}">Voir la fiche</a>
      </div></article></div>`;
  }
  function render(data, queryImageUrl, heading) {
    sec.queryImg.src = queryImageUrl;
    $("results-title").textContent = heading || "Produits similaires";
    sec.grid.innerHTML = data.results.map(resultCard).join("");
    const n = data.count;
    if (n === 0) {
      sec.summary.textContent = "Aucun résultat pertinent.";
      sec.empty.innerHTML = `<i class="bi bi-emoji-neutral"></i><h3 class="h5 mt-2">Aucun produit suffisamment similaire</h3>
        <p class="mb-3">${esc(data.message || "Essayez une autre image.")}</p>`;
      sec.empty.classList.remove("d-none");
    } else {
      sec.empty.classList.add("d-none");
      sec.summary.textContent = `${n} produit${n > 1 ? "s" : ""} similaire${n > 1 ? "s" : ""}, classé${n > 1 ? "s" : ""} du plus au moins proche`
        + (data.mode === "combined" ? ` (parmi ${data.n_candidates} produit${data.n_candidates > 1 ? "s" : ""} correspondant au texte)` : "") + ".";
    }
    const t = data.timings_ms || {};
    const parts = [];
    if (t.total != null) parts.push(`Analyse et classement en ${Math.round(t.total)} ms`);
    if (data.n_catalog) parts.push(`${data.n_catalog} vecteurs du catalogue comparés`);
    sec.meta.textContent = parts.join(" · ");
    showSection("content");
  }

  /* ---------- lancement d'une recherche ---------- */
  function setBusy(on) {
    busy = on; btn.querySelector(".btn-label").classList.toggle("d-none", on); btn.querySelector(".btn-busy").classList.toggle("d-none", !on); refresh();
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault(); if (busy) return; clearError();
    const text = qInput.value.trim();
    if (!file) { if (text) location.href = "/catalogue?q=" + encodeURIComponent(text); return; }
    const body = new FormData(); body.append("image", file, file.name); body.append("top_k", "10"); if (text) body.append("q", text);
    setBusy(true); showSection("loading");
    try {
      const data = await api("/api/search/image", { method: "POST", body });
      render(data, previewUrl);
    } catch (err) {
      sec.root.classList.add("d-none"); showError(err.message); form.scrollIntoView({ behavior: "smooth", block: "center" });
    } finally { setBusy(false); }
  });

  $("new-search-btn").addEventListener("click", () => {
    sec.root.classList.add("d-none"); clearFile(); qInput.value = ""; refresh(); clearError();
    form.scrollIntoView({ behavior: "smooth", block: "center" }); qInput.focus({ preventScroll: true });
  });

  /* ---------- recherche à partir d'un produit du catalogue (?product=P0001) ---------- */
  const source = $("source-product");
  if (source) {
    showSection("loading"); $("loading-sub").textContent = "Recherche de produits proches de « " + source.dataset.name.slice(0, 60) + " ».";
    api("/api/products/" + encodeURIComponent(source.dataset.id) + "/similar?top_k=10")
      .then((data) => render(data, source.dataset.image, "Produits similaires à ce produit"))
      .catch((err) => { sec.root.classList.add("d-none"); showError(err.message); });
  }
  refresh();
})();
