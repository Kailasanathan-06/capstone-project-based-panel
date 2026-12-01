(function () {
  "use strict";

  const urls = window.SECUREDT_STORAGE_URLS || {};
  const datasetSelect = document.getElementById("ds-dataset-select");
  const uploadInput = document.getElementById("ds-upload-file");
  const uploadBtn = document.getElementById("ds-upload-btn");
  const refreshBtn = document.getElementById("ds-refresh-btn");
  const uploadStatus = document.getElementById("ds-upload-status");
  const meta = document.getElementById("ds-explorer-meta");
  const tierGrid = document.getElementById("ds-tier-grid");
  const summaryPanel = document.getElementById("ds-dataset-summary");
  const summaryTitle = document.getElementById("ds-summary-title");
  const summaryKv = document.getElementById("ds-summary-kv");
  const detailGrid = document.getElementById("ds-detail-grid");
  const exportResult = document.getElementById("ds-export-result");
  const fileModal = document.getElementById("ds-file-modal");
  const fileModalBody = document.getElementById("ds-file-body");
  const fileTitle = document.getElementById("ds-file-title");
  const fileOpenBtn = document.getElementById("ds-file-open");
  const fileDownloadBtn = document.getElementById("ds-file-download");
  const toast = document.getElementById("ds-toast");
  const query = new URLSearchParams(window.location.search);
  let activeFileId = "";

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

  function formatTime(value) {
    if (!value) return "-";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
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
    const contentType = response.headers.get("Content-Type") || "";
    const data = contentType.includes("json") ? await response.json() : {};
    if (!response.ok) throw new Error(data.error || "Request failed with status " + response.status);
    return data;
  }

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add("show");
    window.setTimeout(function () { toast.classList.remove("show"); }, 4200);
  }

  function replaceUrl(template, value) {
    const encoded = encodeURIComponent(value || "");
    return template
      .replace("__DATASET__", encoded)
      .replace("__FILE__", encoded)
      .replace("__PART__", encoded)
      .replace("__TIER__", encoded);
  }

  async function loadDatasets() {
    const data = await fetchJson(urls.datasets);
    datasetSelect.innerHTML = '<option value="">All managed datasets</option>';
    (data.results || []).forEach(function (item) {
      const option = document.createElement("option");
      option.value = item.dataset_id;
      option.textContent = item.name + " - " + item.stored_files + "/" + item.total_files + " files";
      datasetSelect.appendChild(option);
    });
    const requested = query.get("dataset") || "";
    if (requested) datasetSelect.value = requested;
  }

  function tableHtml(rows, columns) {
    if (!rows || !rows.length) return '<div class="ds-empty">No records found.</div>';
    return "<thead><tr>" + columns.map(function (col) {
      return "<th>" + escapeHtml(col.label) + "</th>";
    }).join("") + "</tr></thead><tbody>" + rows.map(function (row) {
      return "<tr>" + columns.map(function (col) {
        const value = col.render ? col.render(row) : escapeHtml(row[col.key]);
        return "<td>" + value + "</td>";
      }).join("") + "</tr>";
    }).join("") + "</tbody>";
  }

  function renderSummary(dataset) {
    if (!dataset) {
      summaryPanel.style.display = "none";
      detailGrid.style.display = "none";
      exportResult.innerHTML = "";
      return;
    }
    summaryPanel.style.display = "block";
    detailGrid.style.display = "grid";
    summaryTitle.textContent = dataset.name;
    summaryKv.innerHTML =
      "<span>Dataset ID</span><span>" + escapeHtml(dataset.dataset_id) + "</span>" +
      "<span>Status</span><span>" + escapeHtml(dataset.status) + " - " + dataset.stored_files + "/" + dataset.total_files + " files stored</span>" +
      "<span>Source</span><span>" + (dataset.source_url ? '<a href="' + escapeHtml(dataset.source_url) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(dataset.source_url) + '</a>' : '-') + "</span>" +
      "<span>License</span><span>" + escapeHtml(dataset.license_name || '-') + "</span>" +
      "<span>Privacy policy</span><span>" + escapeHtml(dataset.privacy_policy) + "</span>" +
      "<span>Original archive</span><span>" + escapeHtml(dataset.original_zip_name) + " (" + formatBytes(dataset.total_bytes) + ")</span>" +
      "<span>SHA-256</span><span>" + escapeHtml(dataset.original_zip_sha256 || '-') + "</span>" +
      "<span>Created</span><span>" + escapeHtml(formatTime(dataset.created_at)) + "</span>";

    document.getElementById("ds-inventory-table").innerHTML = tableHtml(dataset.files, [
      { label: "File", render: function (row) { return '<button class="ds-file-link" data-file-id="' + escapeHtml(row.file_id) + '">' + escapeHtml(row.relative_path) + "</button>"; } },
      { label: "Tier", key: "partition_id" },
      { label: "Format", key: "file_format" },
      { label: "Size", render: function (row) { return formatBytes(row.size_bytes); } },
      { label: "Policy", key: "privacy_policy" },
      { label: "SHA-256", render: function (row) { return '<span title="' + escapeHtml(row.sha256_checksum) + '">' + escapeHtml(String(row.sha256_checksum).slice(0, 14)) + '</span>'; } }
    ]);

    document.getElementById("ds-partition-table").innerHTML = tableHtml(dataset.partitions, [
      { label: "Partition", key: "partition_id" },
      { label: "Suggested tier", key: "suggested_destination" },
      { label: "Policy", key: "privacy_policy" },
      { label: "Files", key: "file_count" },
      { label: "Bytes", render: function (row) { return formatBytes(row.total_bytes); } },
      { label: "Download", render: function (row) { return '<a class="ds-btn" href="' + replaceUrl(urls.partition, row.partition_id) + '">Partition ZIP</a>'; } }
    ]);

    document.getElementById("ds-transfer-table").innerHTML = tableHtml(dataset.transfers, [
      { label: "Transfer", key: "transfer_id" },
      { label: "Path", render: function (row) { return escapeHtml(row.source_tier) + " -> " + escapeHtml(row.destination_tier); } },
      { label: "Bytes", render: function (row) { return formatBytes(row.bytes_transferred); } },
      { label: "Status", key: "status" },
      { label: "Started", render: function (row) { return escapeHtml(formatTime(row.started_at)); } }
    ]) + (dataset.tasks && dataset.tasks.length
      ? '<h4 style="margin:18px 0 8px;font-size:0.86rem">Associated tasks</h4>' + tableHtml(dataset.tasks, [
          { label: "Task", key: "task_id" },
          { label: "Name", key: "name" },
          { label: "Status", key: "status" },
          { label: "Tier", key: "assigned_tier" }
        ])
      : "");

    document.getElementById("ds-export-table").innerHTML = tableHtml(dataset.exports, [
      { label: "Export", key: "export_id" },
      { label: "Status", key: "status" },
      { label: "Size", render: function (row) { return formatBytes(row.size_bytes); } },
      { label: "Created", render: function (row) { return escapeHtml(formatTime(row.created_at)); } }
    ]) +
      '<div class="ds-notice" style="margin-top:12px">' +
        "Analysis linkage: every stored byte is checksum-verified and every access is logged through the same service used by the scheduler and Digital Twin. Export is refused when any required physical file is missing." +
      "</div>";
  }

  function treeHtml(node) {
    const entries = Object.entries(node || {});
    if (!entries.length) return '<div class="ds-empty">No stored files in this tier for the selected dataset.</div>';
    const items = entries.map(function (entry) {
      const key = entry[0];
      const value = entry[1];
      const isFile = value && typeof value === "object" && "relative_key" in value;
      if (isFile) {
        if (!value.file_id) {
          return '<li><span class="ds-tree-label" title="File present on disk but not registered in the database">' + escapeHtml(key) + " (unregistered)</span></li>";
        }
        return '<li><button class="ds-file-link" type="button" data-file-id="' + escapeHtml(value.file_id) + '">' + escapeHtml(key) + "</button></li>";
      }
      return "<li><span class=\"ds-tree-label\">" + escapeHtml(key) + "/</span>" + treeHtml(value) + "</li>";
    });
    return "<ul>" + items.join("") + "</ul>";
  }

  function renderTierColumn(tier, treeData) {
    const focused = String(query.get("tier") || "").toUpperCase() === tier.tier;
    const statusClass = tier.connection && tier.connection.indexOf("OFFLINE") >= 0 ? "red" : (tier.is_emulator ? "amber" : "green");
    const column = document.createElement("section");
    column.className = "ds-tier-column" + (focused ? " focused" : "");
    column.innerHTML =
      '<div class="ds-tier-header">' +
        '<h2>' + escapeHtml(tier.tier) + ' TIER ' + (tier.is_emulator ? '<span class="ds-badge amber">EMULATOR</span>' : '<span class="ds-badge green">REAL/LIVE</span>') + '</h2>' +
        '<div class="ds-tier-sub">' + escapeHtml(tier.name || tier.destination_id) + '<br>' + escapeHtml(tier.note || '') + '</div>' +
        '<div class="ds-capacity-row"><span>' + escapeHtml(tier.connection) + '</span><span>' + escapeHtml(tier.inventory_status) + '</span></div>' +
        '<div class="ds-progress static"><span style="width:' + Number(tier.utilization || 0).toFixed(2) + '%"></span></div>' +
        '<div class="ds-capacity-row"><span>' + formatBytes(tier.used_bytes) + ' / ' + formatBytes(tier.capacity_bytes) + '</span><span>' + Number(tier.utilization || 0).toFixed(2) + '%</span></div>' +
        '<div class="ds-capacity-row"><span>' + tier.file_count + ' files</span><span>' + escapeHtml(tier.device_id || '-') + '</span></div>' +
        '<div class="ds-badge-row"><span class="ds-badge ' + statusClass + '">' + escapeHtml(tier.connection) + '</span></div>' +
      '</div>' +
      '<div class="ds-tree">' + (treeData ? treeHtml(treeData.tree) : '<div class="ds-empty">Tree unavailable.</div>') + '</div>';
    tierGrid.appendChild(column);
  }

  async function loadWorkspace() {
    const datasetId = datasetSelect.value;
    const endpoint = urls.twinStorage + (datasetId ? "?dataset_id=" + encodeURIComponent(datasetId) : "");
    const payload = await fetchJson(endpoint);
    renderSummary(payload.dataset || null);
    const tiers = payload.tiers || [];
    meta.textContent = tiers.reduce(function (sum, item) { return sum + Number(item.file_count || 0); }, 0) + " physical files visible";
    tierGrid.innerHTML = "";
    const treePromises = tiers.map(function (tier) {
      const treeUrl = replaceUrl(urls.tree, tier.tier) + (datasetId ? "?dataset_id=" + encodeURIComponent(datasetId) : "");
      return fetchJson(treeUrl).catch(function () { return null; });
    });
    const trees = await Promise.all(treePromises);
    tiers.forEach(function (tier, index) { renderTierColumn(tier, trees[index]); });
  }

  async function openFile(fileId) {
    activeFileId = fileId;
    const data = await fetchJson(replaceUrl(urls.preview, fileId));
    fileTitle.textContent = data.filename;
    const preview = data.preview || {};
    let body = '<div class="ds-file-meta">' +
      "<strong>Dataset</strong><span>" + escapeHtml(data.dataset_name) + "</span>" +
      "<strong>Storage tier</strong><span>" + escapeHtml(data.storage_tier) + " / " + escapeHtml(data.storage_resource) + (data.is_emulator ? " (emulator)" : "") + "</span>" +
      "<strong>Partition</strong><span>" + escapeHtml(data.partition_id || '-') + "</span>" +
      "<strong>Size</strong><span>" + formatBytes(data.actual_size_bytes) + "</span>" +
      "<strong>MIME type</strong><span>" + escapeHtml(data.mime_type) + "</span>" +
      "<strong>Validation</strong><span>" + escapeHtml(data.validation_status) + "</span>" +
      "<strong>Privacy</strong><span>" + escapeHtml(data.privacy_policy) + "</span>" +
      "<strong>Placed</strong><span>" + escapeHtml(formatTime(data.placed_at)) + "</span>" +
      "<strong>SHA-256</strong><span>" + escapeHtml(data.sha256_checksum) + "</span>" +
      "</div>";
    if (preview.kind === "image") {
      body += '<img class="ds-preview-image" src="' + escapeHtml(data.open_url) + '" alt="' + escapeHtml(data.filename) + '">';
    } else if (preview.kind === "csv" && (preview.rows || []).length) {
      body += '<table class="ds-table"><thead><tr>' + preview.rows[0].map(function (cell) { return "<th>" + escapeHtml(cell) + "</th>"; }).join("") + '</tr></thead><tbody>' +
        preview.rows.slice(1).map(function (row) { return "<tr>" + row.map(function (cell) { return "<td>" + escapeHtml(cell) + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table>";
    } else {
      body += '<div class="ds-code">' + escapeHtml(preview.content || "Binary file; use Download or Open to inspect it.") + "</div>";
    }
    if (preview.truncated) body += '<div class="ds-notice">Preview truncated to protect the browser and the storage backend.</div>';
    fileModalBody.innerHTML = body;
    fileModal.classList.add("open");
  }

  async function runExport() {
    const datasetId = datasetSelect.value;
    if (!datasetId) return;
    exportResult.innerHTML = "Creating verified export archive...";
    try {
      const data = await fetchJson(replaceUrl(urls.export, datasetId), { method: "POST" });
      if (data.status === "COMPLETED") {
        exportResult.innerHTML = '<div class="ds-notice">Export <strong>' + escapeHtml(data.export_id) + '</strong> completed with SHA-256 ' + escapeHtml(data.sha256_checksum) + '. <a href="' + escapeHtml(data.download_url) + '">Download complete dataset ZIP</a></div>';
        showToast("Verified export completed.");
      } else {
        exportResult.innerHTML = '<div class="ds-alert">Export refused: ' + escapeHtml(data.error_message || "missing files") + "</div>";
      }
    } catch (error) {
      exportResult.innerHTML = '<div class="ds-alert">' + escapeHtml(error.message) + "</div>";
    }
  }

  async function uploadDataset() {
    const file = uploadInput.files && uploadInput.files[0];
    if (!file) {
      showToast("Choose a ZIP file first.");
      return;
    }
    uploadStatus.textContent = "UPLOADING - validating ZIP and distributing bytes...";
    uploadBtn.disabled = true;
    try {
      const form = new FormData();
      form.append("file", file);
      const data = await fetchJson(urls.upload, { method: "POST", body: form });
      uploadStatus.textContent = "UPLOADED - " + data.dataset.dataset_id + " (" + data.dataset.stored_files + "/" + data.dataset.total_files + " files stored)";
      showToast("Dataset uploaded and physically placed.");
      await loadDatasets();
      datasetSelect.value = data.dataset.dataset_id;
      await loadWorkspace();
    } catch (error) {
      uploadStatus.textContent = "UPLOAD FAILED - " + error.message;
      showToast("Upload failed: " + error.message);
    } finally {
      uploadBtn.disabled = false;
    }
  }

  document.addEventListener("click", function (event) {
    const target = event.target.closest("[data-file-id]");
    if (!target) return;
    openFile(target.getAttribute("data-file-id")).catch(function (error) { showToast(error.message); });
  });

  datasetSelect.addEventListener("change", function () {
    exportResult.innerHTML = "";
    loadWorkspace().catch(function (error) { showToast(error.message); });
  });
  refreshBtn.addEventListener("click", function () {
    loadWorkspace().catch(function (error) { showToast(error.message); });
  });
  uploadBtn.addEventListener("click", uploadDataset);
  document.getElementById("ds-export-btn").addEventListener("click", runExport);
  document.getElementById("ds-manifest-btn").addEventListener("click", function () {
    if (datasetSelect.value) window.location.href = replaceUrl(urls.manifest, datasetSelect.value);
  });
  document.getElementById("ds-original-btn").addEventListener("click", function () {
    if (datasetSelect.value) window.location.href = replaceUrl(urls.original, datasetSelect.value);
  });
  document.getElementById("ds-file-close").addEventListener("click", function () { fileModal.classList.remove("open"); });
  fileModal.addEventListener("click", function (event) { if (event.target === fileModal) fileModal.classList.remove("open"); });
  fileOpenBtn.addEventListener("click", function () {
    if (activeFileId) window.open(replaceUrl(urls.open, activeFileId), "_blank", "noopener");
  });
  fileDownloadBtn.addEventListener("click", function () {
    if (activeFileId) window.location.href = replaceUrl(urls.download, activeFileId);
  });

  (async function init() {
    try {
      await loadDatasets();
      await loadWorkspace();
    } catch (error) {
      meta.textContent = "Storage inventory unavailable";
      showToast(error.message);
    }
  })();
})();
