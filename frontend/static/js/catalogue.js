/* Catalogue : filtres, tri et pagination pilotés par l'API (/api/products), état conservé dans l'URL. */
(function () {
  "use strict";
  const { api, productCard, esc } = window.SmartShop;
  const $ = (id) => document.getElementById(id);
  const meta = JSON.parse($("categories-data").textContent);
  const el = { q: $("f-q"), cat: $("f-category"), sub: $("f-subcategory"), brand: $("f-brand"), min: $("f-min"), max: $("f-max"), sort: $("f-sort") };
  let page = 1, timer = null, requestId = 0;

  meta.categories.forEach((c) => el.cat.add(new Option(`${c.name} (${c.count})`, c.slug)));

  function fillSubcategories(selected) {
    el.sub.length = 1;
    const cats = el.cat.value ? meta.categories.filter((c) => c.slug === el.cat.value) : meta.categories;
    cats.forEach((c) => c.subcategories.forEach((s) => el.sub.add(new Option(`${s.name} (${s.count})`, s.slug))));
    el.sub.value = [...el.sub.options].some((o) => o.value === selected) ? selected : "";
  }

  async function loadBrands() {
    try {
      const data = await api("/api/brands?limit=60" + (el.cat.value ? `&category=${encodeURIComponent(el.cat.value)}` : ""));
      $("brand-list").innerHTML = data.brands.map((b) => `<option value="${esc(b.name)}"></option>`).join("");
    } catch (_) { /* la liste de suggestions est facultative */ }
  }

  function readUrl() {
    const p = new URLSearchParams(location.search);
    el.q.value = p.get("q") || ""; el.cat.value = p.get("category") || ""; if (el.cat.value !== (p.get("category") || "")) el.cat.value = "";
    fillSubcategories(p.get("subcategory") || "");
    el.brand.value = p.get("brand") || ""; el.min.value = p.get("min_price") || ""; el.max.value = p.get("max_price") || "";
    el.sort.value = p.get("sort") || "relevance"; page = parseInt(p.get("page") || "1", 10) || 1;
  }
  function params() {
    const p = new URLSearchParams();
    const add = (k, v) => { if (v !== "" && v != null) p.set(k, v); };
    add("q", el.q.value.trim()); add("category", el.cat.value); add("subcategory", el.sub.value); add("brand", el.brand.value.trim());
    add("min_price", el.min.value); add("max_price", el.max.value);
    if (el.sort.value !== "relevance") p.set("sort", el.sort.value);
    if (page > 1) p.set("page", page);
    return p;
  }

  function renderPager(pg) {
    const nav = $("pager");
    if (pg.pages <= 1) { nav.innerHTML = ""; return; }
    const set = new Set([1, pg.pages, pg.page - 1, pg.page, pg.page + 1]);
    const nums = [...set].filter((n) => n >= 1 && n <= pg.pages).sort((a, b) => a - b);
    let html = `<ul class="pagination justify-content-center flex-wrap"><li class="page-item ${pg.has_prev ? "" : "disabled"}"><button class="page-link" data-page="${pg.page - 1}" aria-label="Page précédente">‹</button></li>`;
    nums.forEach((n, i) => {
      if (i && n - nums[i - 1] > 1) html += '<li class="page-item disabled"><span class="page-link">…</span></li>';
      html += `<li class="page-item ${n === pg.page ? "active" : ""}"><button class="page-link" data-page="${n}" ${n === pg.page ? 'aria-current="page"' : ""}>${n}</button></li>`;
    });
    html += `<li class="page-item ${pg.has_next ? "" : "disabled"}"><button class="page-link" data-page="${pg.page + 1}" aria-label="Page suivante">›</button></li></ul>`;
    nav.innerHTML = html;
  }

  async function load(scroll) {
    const id = ++requestId, p = params();
    history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
    $("grid-error").classList.add("d-none");
    p.set("per_page", "12");
    try {
      const data = await api(`/api/products?${p}`);
      if (id !== requestId) return;                         // une requête plus récente a été lancée
      const pg = data.pagination; page = pg.page;
      $("result-count").textContent = pg.total === 0 ? "Aucun résultat" : `${pg.total} produit${pg.total > 1 ? "s" : ""} trouvé${pg.total > 1 ? "s" : ""}`;
      $("grid").innerHTML = data.items.map(productCard).join("");
      $("empty").classList.toggle("d-none", pg.total !== 0);
      renderPager(pg);
      if (scroll) window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (id !== requestId) return;
      $("grid").innerHTML = ""; $("result-count").textContent = "";
      $("grid-error").textContent = err.message; $("grid-error").classList.remove("d-none");
    }
  }

  function changed(delay) { page = 1; clearTimeout(timer); timer = setTimeout(() => load(false), delay || 0); }
  [el.q, el.brand, el.min, el.max].forEach((i) => i.addEventListener("input", () => changed(350)));
  el.cat.addEventListener("change", () => { fillSubcategories(""); loadBrands(); changed(); });
  el.sub.addEventListener("change", () => changed());
  el.sort.addEventListener("change", () => changed());
  $("pager").addEventListener("click", (e) => { const b = e.target.closest("[data-page]"); if (b) { page = +b.dataset.page; load(true); } });
  function reset() { ["q", "brand", "min", "max"].forEach((k) => (el[k].value = "")); el.cat.value = ""; fillSubcategories(""); el.sort.value = "relevance"; loadBrands(); changed(); }
  $("f-reset").addEventListener("click", reset); $("empty-reset").addEventListener("click", reset);
  $("filters").addEventListener("submit", (e) => e.preventDefault());

  readUrl(); loadBrands(); load(false);
})();
