(function () {
  "use strict";

  const urls = window.SECUREDT_LIBRARY_URLS || {};
  const grid = document.getElementById("ds-library-grid");
  const searchInput = document.getElementById("ds-search");
  const categorySelect = document.getElementById("ds-category");
  const sortSelect = document.getElementById("ds-sort");
  const meta = document.getElementById("ds-results-meta");
  const modal = document.getElementById("ds-modal");
  const modalBody = document.getElementById("ds-modal-body");
  const modalTitle = document.getElementById("ds-modal-title");
  const modalFooter = document.getElementById("ds-modal-footer");
  const toast = document.getElementById("ds-toast");
  let entries = [];

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
    });
  }

  function formatBytes(bytes) {
    const value = Number(bytes || 0);
    if (value < 1024) return value + " B";
    if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
    if (value < 1024 * 1024 * 1024) return (value / (1024 * 1024)).toFixed(2) + " MB";
    return (value / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  }

  function csrfToken() {
    const match = document.cookie.match(/csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  async function fetchJson(url, options) {
    const config = Object.assign({ credentials: "same-origin", headers: {} }, options || {});
    config.headers = Object.assign({}, config.headers);
    if (config.method && config.method !== "GET") config.headers["X-CSRFToken"] = csrfToken();
    const response = await fetch(url, config);
    const data = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(data.error || "Request failed with status " + response.status);
    return data;
  }

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add("show");
    window.setTimeout(function () { toast.classList.remove("show"); }, 4200);
  }

  function urlFor(key, slug) {
    return (urls[key] || "").replace("__SLUG__", encodeURIComponent(slug));
  }

  function renderCards(results) {
    grid.innerHTML = "";
    results.forEach(function (entry) {
      const card = document.createElement("article");
      card.className = "ds-card";
      card.innerHTML =
        '<div class="ds-card-top">' +
          '<h3>' + escapeHtml(entry.name) + '</h3>' +
          '<span class="ds-badge">' + escapeHtml(entry.category) + '</span>' +
        '</div>' +
        '<p class="ds-description">' + escapeHtml(entry.description) + '</p>' +
        '<div class="ds-meta-grid">' +
          '<div><strong>Source</strong>' + escapeHtml(entry.source_name) + '</div>' +
          '<div><strong>License</strong>' + escapeHtml(entry.license_name) + '</div>' +
          '<div><strong>Formats</strong>' + escapeHtml(entry.file_formats) + '</div>' +
          '<div><strong>Size / files</strong>' + formatBytes(entry.approximate_size_bytes) + ' / ' + entry.file_count + '</div>' +
          '<div><strong>Verified</strong>' + escapeHtml(entry.verified_on) + '</div>' +
          '<div><strong>Privacy</strong>' + escapeHtml(entry.privacy_policy) + '</div>' +
        '</div>' +
        '<div class="ds-progress" id="progress-' + entry.slug + '"><span></span></div>' +
        '<div class="ds-download-status" id="status-' + entry.slug + '">' +
          (entry.package_available ? 'Package ready on server' : 'Package not present - source link only') +
        '</div>' +
        '<div class="ds-card-actions">' +
          '<button class="ds-btn primary" type="button" data-action="download" data-slug="' + entry.slug + '"' + (entry.package_available ? '' : ' disabled') + '>Download ZIP</button>' +
          '<button class="ds-btn" type="button" data-action="preview" data-slug="' + entry.slug + '">Preview</button>' +
          '<button class="ds-btn" type="button" data-action="details" data-slug="' + entry.slug + '">Details</button>' +
          '<button class="ds-btn" type="button" data-action="manifest" data-slug="' + entry.slug + '"' + (entry.package_available ? '' : ' disabled') + '>View Manifest</button>' +
          '<button class="ds-btn" type="button" data-action="import" data-slug="' + entry.slug + '"' + (entry.package_available ? '' : ' disabled') + '>Upload to SecureDT</button>' +
          '<a class="ds-btn" href="' + escapeHtml(entry.source_url) + '" target="_blank" rel="noopener noreferrer">Official source</a>' +
        '</div>';
      grid.appendChild(card);
    });
  }

  async function loadCatalog() {
    const params = new URLSearchParams();
    params.set("search", searchInput.value.trim());
    params.set("category", categorySelect.value);
    params.set("sort", sortSelect.value);
    const data = await fetchJson(urls.list + "?" + params.toString());
    entries = data.results || [];
    renderCards(entries);
    meta.textContent = data.count + " dataset" + (data.count === 1 ? "" : "s") + " shown";
  }

  function previewHtml(preview) {
    if (!preview || !preview.available || !(preview.files || []).length) {
      return '<div class="ds-empty">No safe preview data is available for this package.</div>';
    }
    return preview.files.map(function (file) {
      let body = "";
      if (file.kind === "csv" && (file.rows || []).length) {
        body = '<table class="ds-table"><thead><tr>' +
          file.rows[0].map(function (cell) { return "<th>" + escapeHtml(cell) + "</th>"; }).join("") +
          '</tr></thead><tbody>' +
          file.rows.slice(1).map(function (row) {
            return "<tr>" + row.map(function (cell) { return "<td>" + escapeHtml(cell) + "</td>"; }).join("") + "</tr>";
          }).join("") + '</tbody></table>';
      } else {
        body = '<div class="ds-code">' + escapeHtml(file.content || (file.kind === "image" ? "PNG image preview (metadata only)" : "")) + '</div>';
      }
      return '<div class="ds-preview-block"><div class="ds-preview-title">' + escapeHtml(file.name) + ' (' + formatBytes(file.size_bytes) + ')</div>' + body + '</div>';
    }).join("");
  }

  async function openDetails(slug) {
    const data = await fetchJson(urlFor("detail", slug));
    modalTitle.textContent = data.name;
    modalBody.innerHTML =
      '<div class="ds-notice">' + escapeHtml(data.description) + '</div>' +
      '<div class="ds-kv">' +
        '<span>Source</span><span>' + escapeHtml(data.source_name) + '</span>' +
        '<span>Official page</span><span><a href="' + escapeHtml(data.source_url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(data.source_url) + '</a></span>' +
        '<span>License</span><span>' + escapeHtml(data.license_name) + ' - <a href="' + escapeHtml(data.license_url) + '" target="_blank" rel="noopener noreferrer">terms</a></span>' +
        '<span>Usage conditions</span><span>' + escapeHtml(data.usage_conditions) + '</span>' +
        '<span>Formats</span><span>' + escapeHtml(data.file_formats) + '</span>' +
        '<span>Package</span><span>' + escapeHtml(data.package_filename || 'source link only') + ' (' + formatBytes(data.approximate_size_bytes) + ', ' + data.file_count + ' entries)</span>' +
        '<span>Availability</span><span>' + escapeHtml(data.availability_status || 'UNKNOWN') + '</span>' +
        '<span>Package SHA-256</span><span>' + escapeHtml(data.package_sha256 || 'Not available') + '</span>' +
        '<span>Privacy policy</span><span>' + escapeHtml(data.privacy_policy) + '</span>' +
        '<span>Direct source file</span><span>' + (data.download_url ? '<a href="' + escapeHtml(data.download_url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(data.download_url) + '</a>' : 'Not published') + '</span>' +
      '</div>' +
      '<h3 style="font-size:0.95rem;margin:18px 0 10px">Safe package preview</h3>' + previewHtml(data.preview);
    modalFooter.innerHTML =
      '<button class="ds-btn" type="button" id="ds-detail-manifest"' + (data.package_available ? '' : ' disabled') + '>View Manifest</button>' +
      '<button class="ds-btn" type="button" id="ds-detail-import"' + (data.package_available ? '' : ' disabled') + '>Import and allocate</button>' +
      '<button class="ds-btn primary" type="button" id="ds-detail-download"' + (data.package_available ? '' : ' disabled') + '>Download ZIP</button>';
    modal.classList.add("open");
    document.getElementById("ds-detail-manifest").addEventListener("click", function () { viewManifest(slug); });
    document.getElementById("ds-detail-import").addEventListener("click", function () { importDataset(slug); });
    document.getElementById("ds-detail-download").addEventListener("click", function () { downloadDataset(slug, data.package_filename); });
  }

  async function downloadDataset(slug, filename) {
    const status = document.getElementById("status-" + slug);
    const progress = document.getElementById("progress-" + slug);
    const bar = progress ? progress.querySelector("span") : null;
    if (status) status.textContent = "DOWNLOADING - verifying transfer...";
    if (progress) progress.classList.add("active");
    try {
      const response = await fetch(urlFor("download", slug), { credentials: "same-origin" });
      if (!response.ok) {
        const payload = await response.json().catch(function () { return {}; });
        throw new Error(payload.error || "Download failed");
      }
      const total = Number(response.headers.get("Content-Length") || 0);
      let blob;
      if (response.body && response.body.getReader) {
        const reader = response.body.getReader();
        const chunks = [];
        let received = 0;
        while (true) {
          const item = await reader.read();
          if (item.done) break;
          chunks.push(item.value);
          received += item.value.length;
          const percent = total ? Math.min(100, Math.round((received / total) * 100)) : Math.min(99, Math.round(received / 1024));
          if (bar) bar.style.width = percent + "%";
          if (status) status.textContent = "DOWNLOADING - " + formatBytes(received) + " received";
        }
        blob = new Blob(chunks, { type: "application/zip" });
      } else {
        blob = await response.blob();
      }
      const link = document.createElement("a");
      const objectUrl = URL.createObjectURL(blob);
      link.href = objectUrl;
      link.download = filename || (slug + ".zip");
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);
      if (bar) bar.style.width = "100%";
      if (status) status.textContent = "COMPLETED - " + formatBytes(blob.size) + " verified";
      showToast("Download completed: " + filename);
    } catch (error) {
      if (status) status.textContent = "FAILED - " + error.message;
      showToast("Download failed: " + error.message);
    } finally {
      if (progress) window.setTimeout(function () { progress.classList.remove("active"); }, 1400);
    }
  }

  function viewManifest(slug) {
    window.open(urlFor("manifest", slug), "_blank", "noopener");
  }

  async function importDataset(slug) {
    const status = document.getElementById("status-" + slug);
    if (status) status.textContent = "IMPORTING - extracting and placing files...";
    try {
      const data = await fetchJson(urlFor("import", slug), { method: "POST" });
      const id = data.dataset && data.dataset.dataset_id;
      if (status) status.textContent = "IMPORTED - " + id + " (" + data.dataset.stored_files + "/" + data.dataset.total_files + " stored)";
      showToast("Dataset imported and physically distributed.");
      window.setTimeout(function () {
        window.location.href = "/storage-explorer/?dataset=" + encodeURIComponent(id || "");
      }, 900);
    } catch (error) {
      if (status) status.textContent = "IMPORT FAILED - " + error.message;
      showToast("Import failed: " + error.message);
    }
  }

  grid.addEventListener("click", function (event) {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const slug = button.getAttribute("data-slug");
    const action = button.getAttribute("data-action");
    if (action === "download") downloadDataset(slug);
    if (action === "preview") openDetails(slug);
    if (action === "details") openDetails(slug);
    if (action === "manifest") viewManifest(slug);
    if (action === "import") importDataset(slug);
  });

  document.getElementById("ds-modal-close").addEventListener("click", function () { modal.classList.remove("open"); });
  modal.addEventListener("click", function (event) { if (event.target === modal) modal.classList.remove("open"); });
  searchInput.addEventListener("input", function () { loadCatalog().catch(function (e) { showToast(e.message); }); });
  categorySelect.addEventListener("change", function () { loadCatalog().catch(function (e) { showToast(e.message); }); });
  sortSelect.addEventListener("change", function () { loadCatalog().catch(function (e) { showToast(e.message); }); });

  (async function init() {
    try {
      const first = await fetchJson(urls.list + "?sort=name");
      const categories = first.categories || [];
      categories.forEach(function (category) {
        const option = document.createElement("option");
        option.value = category;
        option.textContent = category;
        categorySelect.appendChild(option);
      });
      await loadCatalog();
    } catch (error) {
      meta.textContent = "Catalog unavailable";
      showToast(error.message);
    }
  })();
})();
