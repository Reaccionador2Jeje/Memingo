(() => {
  const indexUrl = new URL("./index.json", window.location.href);
  const grid = document.querySelector("#package-grid");
  const status = document.querySelector("#status");
  const search = document.querySelector("#search");
  const count = document.querySelector("#package-count");
  const dialog = document.querySelector("#package-dialog");
  const detail = document.querySelector("#package-detail");
  let packages = [];
  let filter = "all";

  const safeText = (value) => String(value ?? "");
  const escapeHtml = (value) => safeText(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);

  function normalizeRegistry(data) {
    const output = [];
    const official = data?.approved?.packages ?? {};
    const community = data?.packages ?? {};
    for (const [name, item] of Object.entries(official)) {
      output.push({ name, ...item, channel: "official" });
    }
    for (const [name, item] of Object.entries(community)) {
      output.push({ name, ...item, channel: "community" });
    }
    return output.sort((a, b) => a.name.localeCompare(b.name));
  }

  function render() {
    const query = search.value.trim().toLowerCase();
    const visible = packages.filter((item) => {
      const matchesFilter = filter === "all" || item.channel === filter;
      const haystack = [item.name, item.description, item.license].join(" ").toLowerCase();
      return matchesFilter && haystack.includes(query);
    });
    grid.innerHTML = "";
    if (!visible.length) {
      grid.innerHTML = '<div class="empty">No packages match your search.</div>';
      return;
    }
    for (const item of visible) {
      const card = document.createElement("article");
      card.className = "package-card";
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", "View " + item.name);
      card.innerHTML = `
        <div class="card-top"><span class="package-icon">${escapeHtml(item.name.slice(0, 1).toUpperCase())}</span>
        <span class="tag ${item.channel === "community" ? "community" : ""}">${item.channel === "official" ? "OFFICIAL" : "COMMUNITY"}</span></div>
        <h3>${escapeHtml(item.name)}</h3>
        <p>${escapeHtml(item.description || "A package for Memingo projects.")}</p>
        <div class="card-foot"><span>v${escapeHtml(item.latest || "—")}</span><span>${escapeHtml(item.license || "License not specified")}</span></div>`;
      card.addEventListener("click", () => showDetails(item));
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); showDetails(item); }
      });
      grid.append(card);
    }
  }

  function showDetails(item) {
    const release = item.versions?.[item.latest] || Object.values(item.versions || {})[0] || {};
    detail.innerHTML = `
      <div class="eyebrow">${item.channel === "official" ? "OFFICIAL PACKAGE" : "COMMUNITY PACKAGE"}</div>
      <h2>${escapeHtml(item.name)}</h2>
      <p class="detail-description">${escapeHtml(item.description || "A package for Memingo projects.")}</p>
      <p class="detail-meta">Latest: ${escapeHtml(item.latest || "Unknown")}<br>License: ${escapeHtml(item.license || "Not specified")}<br>SHA-256: ${escapeHtml(release.sha256 || "Not available")}</p>
      <div class="detail-actions"><a href="${escapeHtml(release.archive || "#")}" target="_blank" rel="noreferrer">Download package</a><a class="secondary" href="${escapeHtml(item.homepage || "https://github.com/Reaccionador2Jeje/Memingo")}" target="_blank" rel="noreferrer">Homepage ↗</a></div>
      <p class="detail-meta">Install with: <code>mgoa add ${escapeHtml(item.name)}</code></p>`;
    if (typeof dialog.showModal === "function") dialog.showModal();
  }

  document.querySelectorAll(".filter").forEach((button) => {
    button.addEventListener("click", () => {
      filter = button.dataset.filter;
      document.querySelectorAll(".filter").forEach((node) => node.classList.toggle("active", node === button));
      render();
    });
  });
  search.addEventListener("input", render);
  document.querySelector("#search-form").addEventListener("submit", (event) => event.preventDefault());
  document.querySelector("#dialog-close").addEventListener("click", () => dialog.close());
  document.querySelector("#copy-command").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    try {
      await navigator.clipboard.writeText("mgoa add " + document.querySelector("#install-example").textContent);
      button.textContent = "Copied";
      button.classList.add("copied");
      setTimeout(() => { button.textContent = "Copy"; button.classList.remove("copied"); }, 1400);
    } catch {
      button.textContent = "Select command";
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) {
      event.preventDefault(); search.focus();
    }
    if (event.key === "Escape" && dialog.open) dialog.close();
  });

  fetch(indexUrl, { cache: "no-store" })
    .then((response) => { if (!response.ok) throw new Error("HTTP " + response.status); return response.json(); })
    .then((data) => {
      packages = normalizeRegistry(data);
      count.textContent = packages.length + " packages available";
      status.hidden = true;
      render();
    })
    .catch((error) => {
      count.textContent = "Registry unavailable";
      status.textContent = "Could not load the package index. Please try again later.";
      console.error("MGOA registry:", error);
    });
})();
