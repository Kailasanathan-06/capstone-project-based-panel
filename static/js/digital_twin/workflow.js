import { getJSON, postForm, uploadFile, display, formatBytes } from './api_client.js';
import { TwinScene } from './scene.js';
import { buildNetwork } from './network_topology.js';
import { buildDatasetGraph, renderTree, renderStats, renderSelection, renderPartitions } from './dataset_graph.js';
import { buildAllocationGraph } from './allocation.js';
import { buildSchedulingGraph, buildDatasetSchedulingGraph, buildComparisonGraph, renderGaStatus, renderGaHistory } from './ga_visualization.js';
import { buildSecurityGraph, renderSecurityControls, renderCapabilities, scenarioOptions, targetOptions, attackUrl } from './security.js';
import { buildAttackGraph, renderAttackStatus, renderDefenseStatus } from './attacker.js';
import { buildTierGraph, renderTierSummary } from './tier_allocation.js';
import { setStage, showDetails, hideDetails, updateViewportHead, buildTransferGraph, renderTransferStatus, renderUploadState, setUploadProgress, setUploadStatus, openUpload, renderFinalReport, setStatusStrip, renderDatasetSelector, renderDatasetInfo, renderEventLog, updatePlayback } from './ui_panels.js';

export const STAGES = [
  'upload',
  'extraction',
  'dataset-tree',
  'analysis',
  'allocation',
  'ga',
  'transfer',
  'storage',
  'protection',
  'attacker',
  'results'
];

const STAGE_LABELS = {
  upload: 'Upload',
  extraction: 'Extraction',
  'dataset-tree': 'Dataset Tree',
  analysis: 'Analysis',
  allocation: 'Storage Allocation',
  ga: 'GA Scheduling',
  transfer: 'File Transfer',
  storage: 'Storage',
  protection: 'Protection',
  attacker: 'Attacker Simulation',
  results: 'Final Report'
};

const VIEW_STAGE = {
  upload: 'upload',
  extraction: 'upload',
  'dataset-tree': 'analyze',
  analysis: 'analyze',
  allocation: 'allocate',
  ga: 'schedule',
  transfer: 'transfer',
  storage: 'transfer',
  protection: 'security',
  attacker: 'security',
  results: 'results'
};

const DATASET_STAGES = [
  'extraction',
  'dataset-tree',
  'analysis',
  'allocation',
  'ga',
  'transfer',
  'storage',
  'protection',
  'attacker',
  'results'
];

const DEMO_STEPS = [
  { stage: 'upload', action: 'upload', label: 'Upload' },
  { stage: 'extraction', action: 'extraction', label: 'Extraction' },
  { stage: 'dataset-tree', action: 'dataset-tree', label: 'Dataset Tree' },
  { stage: 'analysis', action: 'analysis', label: 'Analysis' },
  { stage: 'allocation', action: 'allocation', label: 'Storage Allocation' },
  { stage: 'ga', action: 'ga', label: 'GA Scheduling' },
  { stage: 'transfer', action: 'transfer', label: 'File Transfer' },
  { stage: 'storage', action: 'storage', label: 'Storage' },
  { stage: 'protection', action: 'protection', label: 'Protection' },
  { stage: 'attacker', action: 'attacker', label: 'Attacker Simulation' },
  { stage: 'results', action: 'results', label: 'Final Report' }
];

function delay(milliseconds) {
  return new Promise(function (resolve) { window.setTimeout(resolve, milliseconds); });
}

export class WorkflowController {
  constructor(root) {
    this.root = root;
    this.state = {
      scene: null,
      inspection: null,
      comparison: null,
      upload: null,
      attack: null,
      defense: null,
      graph: null,
      allocation: null,
      sessionId: null,
      sessionPollTimer: null,
      stage: 'upload',
      file: null,
      demo: false,
      demoIndex: 0,
      demoToken: 0,
      demoElapsed: 0,
      paused: false,
      speed: 1,
      datasets: [],
      selectedDataset: null,
      uploadId: null,
      reportId: null,
      collapsed: new Set(),
      log: [],
      showComparison: false,
      selectedTarget: null
    };
    this.hoverState = {
      data: null,
      loadedAt: 0,
      key: '',
      loading: null,
      hideTimer: null,
      activeKey: '',
      announced: ''
    };
    this.scene = new TwinScene({
      root: root,
      canvas: document.getElementById('dtw-canvas'),
      viewport: document.getElementById('dtw-viewport'),
      labelLayer: document.getElementById('dtw-labels'),
      onSelect: this.handleNodeSelect.bind(this),
      onHover: this.handleHover.bind(this),
      onSelectObject: this.handleObjectSelect.bind(this)
    });
    this.reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.scene.setReducedMotion(this.reducedMotion);
    var reduceButton = document.getElementById('dtw-toggle-motion');
    if (reduceButton && this.reducedMotion) {
      reduceButton.setAttribute('aria-pressed', 'true');
      reduceButton.textContent = 'Motion Reduced';
    }
  }

  async boot() {
    this.populateJump();
    this.bindEvents();
    openUpload(true);
    setUploadStatus('UPLOAD A DATASET TO BEGIN · OR SELECT AN EXISTING DATASET');
    this.setSelectedDatasetLabel(null);
    try {
      await this.loadScene();
      await this.loadDatasets();
      var info = document.getElementById('dtw-dataset-info');
      renderDatasetInfo(info, null);
      var startButton = document.getElementById('dtw-start-demo');
      if (startButton) startButton.disabled = true;
      this.setStage('upload');
      this.syncPlayback('Upload');
    } catch (error) {
      this.showBootError(error);
    }
  }

  showBootError(error) {
    setUploadStatus('Backend snapshot unavailable: ' + display(error && error.message, 'Unknown error'));
    setStatusStrip('security', 'ENCRYPTION NOT VERIFIED · BACKEND SNAPSHOT UNAVAILABLE');
    updateViewportHead(this.scene.mode, this.scene.nodes.size, this.reducedMotion);
  }

  setSelectedDatasetLabel(dataset) {
    var label = document.getElementById('dtw-selected-dataset');
    if (!label) return;
    label.textContent = dataset ? display(dataset.dataset_name || dataset.file_name, 'Selected dataset') : 'None';
  }

  populateJump() {
    var jump = document.getElementById('dtw-jump');
    if (!jump) return;
    STAGES.forEach(function (stage, index) {
      var option = document.createElement('option');
      option.value = stage;
      option.textContent = String(index + 1).padStart(2, '0') + ' · ' + STAGE_LABELS[stage];
      jump.appendChild(option);
    });
  }

  bindEvents() {
    var self = this;
    this.on('dtw-open-upload', 'click', function () { openUpload(true); });
    this.on('dtw-panel-upload', 'click', function () { openUpload(true); });
    this.on('dtw-close-upload', 'click', function (event) {
      event.preventDefault();
      event.stopPropagation();
      openUpload(false);
    });
    this.on('dtw-upload-overlay', 'click', function (event) {
      if (event.target !== this) return;
      var uploadButton = document.getElementById('dtw-upload-btn');
      if ((uploadButton && uploadButton.disabled) || self.state.uploadId || self.state.demo) return;
      openUpload(false);
    });
    document.addEventListener('keydown', function (event) {
      var overlay = document.getElementById('dtw-upload-overlay');
      if (event.key !== 'Escape' || !overlay || overlay.hidden) return;
      event.preventDefault();
      openUpload(false);
    });
    this.on('dtw-dropzone', 'click', function () { self.clickFileInput(); });
    this.on('dtw-dropzone', 'keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); self.clickFileInput(); }
    });
    this.on('dtw-dropzone', 'dragover', function (event) {
      event.preventDefault();
      this.classList.add('dragover');
    });
    this.on('dtw-dropzone', 'dragleave', function () { this.classList.remove('dragover'); });
    this.on('dtw-dropzone', 'drop', function (event) {
      event.preventDefault();
      this.classList.remove('dragover');
      if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0]) {
        self.selectFile(event.dataTransfer.files[0]);
      }
    });
    this.on('dtw-file', 'change', function () { if (this.files && this.files[0]) self.selectFile(this.files[0]); });
    this.on('dtw-upload-btn', 'click', function () { self.uploadSelected(); });
    this.on('dtw-reset-upload', 'click', function () { self.resetUpload(); });
    this.on('dtw-load-demo', 'click', function () {
      var select = document.getElementById('dtw-demo-package');
      self.loadDemoPackage(select ? select.value : 'success_01');
    });
    this.on('dtw-history-select', 'click', function () {
      var select = document.getElementById('dtw-history-dataset');
      if (select && select.value) self.selectDataset(select.value, true);
      else setUploadStatus('Select an existing dataset first.');
    });

    this.on('dtw-context-collapse', 'click', function () {
      var context = document.getElementById('dtw-context');
      var collapsed = context.classList.toggle('collapsed');
      this.textContent = collapsed ? '‹' : '›';
      this.setAttribute('aria-label', collapsed ? 'Expand contextual panel' : 'Collapse contextual panel');
    });
    this.on('dtw-details-close', 'click', function () { hideDetails(); self.scene.select(null); });

    this.on('dtw-search', 'input', function () { self.rerenderTree(); });
    this.on('dtw-tree-expand', 'click', function () {
      self.state.collapsed.clear();
      self.rerenderTree();
      if (self.state.stage === 'dataset-tree' || self.state.stage === 'analysis') self.renderView(self.state.stage);
    });
    this.on('dtw-tree-collapse', 'click', function () {
      self.state.collapsed.clear();
      if (self.state.inspection && self.state.inspection.tree) {
        self.folderIds(self.state.inspection.tree).forEach(function (id) { self.state.collapsed.add(id); });
      }
      self.rerenderTree();
      if (self.state.stage === 'dataset-tree' || self.state.stage === 'analysis') self.renderView(self.state.stage);
    });

    this.on('dtw-confirm-allocation', 'click', function () { self.confirmAllocation(); });
    this.on('dtw-run-schedule', 'click', function () { self.runComparison(true); });
    this.on('dtw-run-transfer', 'click', function () { self.runTransfer(); });
    ['dtw-live-search'].forEach(function (id) {
      self.on(id, 'input', function () { self.renderLivePanel(self.state.allocation); });
    });
    ['dtw-live-tier', 'dtw-live-status', 'dtw-live-type'].forEach(function (id) {
      self.on(id, 'change', function () { self.renderLivePanel(self.state.allocation); });
    });
    this.on('dtw-run-attack', 'click', function () { self.runAttack(); });
    this.on('dtw-attack-target', 'change', function () {
      self.state.selectedTarget = this.value;
      if (self.state.stage === 'attacker' || self.state.stage === 'protection') self.renderView(self.state.stage);
    });
    this.on('dtw-policy', 'change', function () {
      setUploadStatus('Policy ' + this.value + ' selected. Policy enforcement remains a backend control; encryption is NOT VERIFIED.');
    });

    var steps = document.querySelectorAll('#dtw-steps button');
    Array.prototype.forEach.call(steps, function (button) {
      button.addEventListener('click', function () { self.stopDemo(false); self.setStage(button.dataset.stage); });
    });

    this.on('dtw-reset-camera', 'click', function () { self.scene.resetCamera(); });
    this.on('dtw-fit-network', 'click', function () { self.scene.fitNetwork(); });
    this.on('dtw-focus-central', 'click', function () { self.scene.focusKnown('CENTRAL'); });
    this.on('dtw-focus-local', 'click', function () { self.scene.focusKnown('LOCAL'); });
    this.on('dtw-focus-mec', 'click', function () { self.scene.focusKnown('MEC'); });
    this.on('dtw-focus-cloud', 'click', function () { self.scene.focusKnown('CLOUD'); });
    this.on('dtw-focus-attacker', 'click', function () { self.scene.focusKnown('SIMULATED_ATTACKER'); });
    this.on('dtw-zoom-in', 'click', function () { self.scene.zoom(1.2); });
    this.on('dtw-zoom-out', 'click', function () { self.scene.zoom(0.84); });
    this.on('dtw-toggle-labels', 'click', function () {
      var pressed = this.getAttribute('aria-pressed') !== 'true';
      this.setAttribute('aria-pressed', String(pressed));
      this.textContent = pressed ? 'Labels: On' : 'Labels: Off';
      self.scene.setLabelsVisible(pressed);
    });
    this.on('dtw-toggle-links', 'click', function () {
      var pressed = this.getAttribute('aria-pressed') !== 'true';
      this.setAttribute('aria-pressed', String(pressed));
      this.textContent = pressed ? 'Links: On' : 'Links: Off';
      self.scene.setLinksVisible(pressed);
    });
    this.on('dtw-toggle-motion', 'click', function () {
      self.reducedMotion = !self.reducedMotion;
      this.setAttribute('aria-pressed', String(self.reducedMotion));
      this.textContent = self.reducedMotion ? 'Motion Reduced' : 'Reduce Motion';
      self.scene.setReducedMotion(self.reducedMotion);
      updateViewportHead(self.scene.mode, self.scene.nodes.size, self.reducedMotion);
    });
    this.on('dtw-fullscreen', 'click', function () {
      var element = self.root;
      if (document.fullscreenElement) {
        if (document.exitFullscreen) document.exitFullscreen();
        return;
      }
      if (element && element.requestFullscreen) element.requestFullscreen();
    });
    this.on('dtw-toggle-details', 'click', function () {
      var panel = document.getElementById('dtw-details');
      if (!panel) return;
      panel.hidden = !panel.hidden;
    });
    this.on('dtw-prev', 'click', function () { self.manualDemoStep(-1); });
    this.on('dtw-next', 'click', function () { self.manualDemoStep(1); });
    this.on('dtw-timeline', 'change', function () { self.goToDemoStep(Number(this.value)); });
    this.on('dtw-jump', 'change', function () { self.stopDemo(false); self.setStage(this.value); });
    this.on('dtw-speed', 'change', function () { self.state.speed = Math.max(0.25, Number(this.value) || 1); });
    this.on('dtw-pause', 'click', function () { self.togglePause(); });
    this.on('dtw-restart', 'click', function () { self.startDemo(); });
    this.on('dtw-exit', 'click', function () { self.stopDemo(); });
    this.on('dtw-start-demo', 'click', function () { self.startDemo(); });
    window.addEventListener('focus', function () { self.refreshNetworkState(); });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) self.refreshNetworkState();
    });
    window.setInterval(function () { self.refreshNetworkState(); }, 20000);
  }

  on(id, eventName, handler) {
    var element = document.getElementById(id);
    if (element) element.addEventListener(eventName, handler);
  }

  logEvent(label) {
    var entry = { time: new Date().toLocaleTimeString(), label: label };
    this.state.log.push(entry);
    if (this.state.log.length > 80) this.state.log.shift();
    renderEventLog(document.getElementById('dtw-log-entries'), this.state.log);
  }

  syncPlayback(label) {
    updatePlayback(
      this.state.demoIndex,
      DEMO_STEPS.length,
      display(label, DEMO_STEPS[this.state.demoIndex].label),
      this.state.demoElapsed,
      this.state.demo && !this.state.paused
    );
  }

  async loadScene(options) {
    var data = await getJSON(this.root.dataset.sceneUrl);
    this.state.scene = data;
    this.lastSceneSignature = this.sceneSignature(data);
    scenarioOptions(document.getElementById('dtw-attack-scenario'), data);
    targetOptions(document.getElementById('dtw-attack-target'), data);
    setStatusStrip('security', 'ENCRYPTION NOT VERIFIED');
    var mode = document.getElementById('dtw-mode-badge');
    if (mode && data.mode) {
      mode.textContent = String(data.mode).toUpperCase() + ' BACKEND';
      if (String(data.mode).toLowerCase().indexOf('sim') !== -1) mode.classList.add('is-simulated');
    }
    if (!options || !options.silent) {
      this.renderView('upload');
      updateViewportHead(this.scene.mode, this.scene.nodes.size, this.reducedMotion);
      this.logEvent('Backend scene snapshot loaded');
    }
    return data;
  }

  sceneSignature(data) {
    return JSON.stringify({
      server: (data && data.server) || {},
      resources: (data && data.resources) || [],
      mecDevices: (data && data.mec_devices) || [],
      clients: (data && data.client_devices) || [],
      tiers: (data && data.tiers) || [],
      details: (data && data.device_details) || {}
    });
  }

  async refreshNetworkState() {
    if (this.state.demo && !this.state.paused) return;
    try {
      var data = await getJSON(this.root.dataset.sceneUrl);
      if (this.sceneSignature(data) === this.lastSceneSignature) return;
      this.state.scene = data;
      this.lastSceneSignature = this.sceneSignature(data);
      this.hoverState.loadedAt = 0;
      scenarioOptions(document.getElementById('dtw-attack-scenario'), data);
      targetOptions(document.getElementById('dtw-attack-target'), data);
      this.renderView(this.state.stage);
      updateViewportHead(this.scene.mode, this.scene.nodes.size, this.reducedMotion);
      this.logEvent('Backend topology refreshed');
    } catch (error) {
      setStatusStrip('security', 'ENCRYPTION NOT VERIFIED · TOPOLOGY REFRESH UNAVAILABLE');
    }
  }

  moveNode(id, position) {
    this.scene.setNodePosition(id, position);
  }

  async loadDatasets() {
    var select = document.getElementById('dtw-dataset-select');
    var history = document.getElementById('dtw-history-dataset');
    var self = this;
    var onChange = function (uploadId) { self.selectDataset(uploadId, true); };
    try {
      var data = await getJSON(this.root.dataset.datasetsUrl);
      this.state.datasets = (data && data.datasets) || [];
      renderDatasetSelector(select, this.state.datasets, this.state.uploadId, onChange);
      renderDatasetSelector(history, this.state.datasets, '', onChange, 'Select an existing dataset…');
      if (!this.state.datasets.length) setUploadStatus('No uploaded datasets are available to select. Upload a ZIP to begin.');
      this.logEvent(this.state.datasets.length + ' dataset record(s) loaded');
    } catch (error) {
      this.state.datasets = [];
      renderDatasetSelector(select, [], '', function () {});
      renderDatasetSelector(history, [], '', function () {}, 'Dataset list unavailable');
      if (select && select.options.length) select.options[0].textContent = 'Dataset list unavailable';
      setUploadStatus('Dataset list unavailable: ' + display(error && error.message, 'Sign in to load uploaded datasets.'));
    }
  }

  resetDatasetState() {
    this.hoverState.data = null;
    this.hoverState.loadedAt = 0;
    this.hoverState.key = '';
    this.hoverState.activeKey = '';
    this.hideHoverCard();
    this.stopDemo(false);
    this.state.comparison = null;
    this.state.attack = null;
    this.state.defense = null;
    this.state.showComparison = false;
    this.state.demoIndex = 0;
    this.state.demoElapsed = 0;
    this.state.collapsed.clear();
    this.state.graph = null;
    this.state.allocation = null;
    this.state.sessionId = null;
    this.stopSessionPolling();
    renderTierSummary(null);
    this.renderLivePanel(null);
    this.scene.clearPackets();
    this.scene.select(null);
    var attackStatus = document.getElementById('dtw-attack-status');
    if (attackStatus) attackStatus.textContent = 'SIMULATION — NO REAL ATTACK PERFORMED · ENCRYPTION NOT VERIFIED';
    var defenseStatus = document.getElementById('dtw-defense-status');
    if (defenseStatus) defenseStatus.textContent = 'NO DEFENSIVE ACTION RECORDED';
  }

  async selectDataset(uploadId, announce) {
    if (!uploadId) return;
    var dataset = this.state.datasets.find(function (item) { return item.upload_id === uploadId; });
    if (!dataset) { setUploadStatus('Selected dataset was not found.'); return; }
    this.resetDatasetState();
    this.state.selectedDataset = dataset;
    this.state.uploadId = uploadId;
    this.state.reportId = dataset.report_id;
    this.root.dataset.uploadId = uploadId;
    this.root.dataset.reportId = dataset.report_id || '';
    this.setSelectedDatasetLabel(dataset);
    renderDatasetInfo(document.getElementById('dtw-dataset-info'), dataset);
    setStatusStrip('selected', 'DATASET: ' + display(dataset.dataset_name, uploadId));
    var startButton = document.getElementById('dtw-start-demo');
    if (startButton) startButton.disabled = !dataset.report_available;
    if (!dataset.report_available) {
      setUploadStatus(display(dataset.dataset_name, 'Dataset') + ' has no completed analysis report.');
      this.setStage('upload');
      return;
    }
    try {
      await this.loadInspection(dataset.report_id, null, false);
      this.hoverState.data = null;
      this.hoverState.loadedAt = 0;
      this.hideHoverCard();
      void this.ensureHoverData(true);
      if (announce !== false) setUploadStatus(display(dataset.dataset_name, 'Dataset') + ' selected. All workflow views now use this report.');
      this.logEvent('Selected dataset ' + display(dataset.dataset_name, uploadId));
      this.setStage('extraction');
      openUpload(false);
    } catch (error) {
      setUploadStatus('Dataset inspection failed: ' + display(error && error.message, 'Unknown error'));
    }
  }

  async loadInspection(reportId, nextStage, announce) {
    if (!reportId) { setUploadStatus('No report ID is available to inspect.'); return null; }
    var data = await getJSON(this.root.dataset.inspectUrl + '?report_id=' + encodeURIComponent(reportId));
    if (!data.success) throw new Error(display(data.error, 'Inspection failed.'));
    this.state.inspection = data;
    this.state.reportId = data.report_id || this.state.reportId;
    if (data.dataset) {
      this.state.selectedDataset = data.dataset;
      this.state.uploadId = data.upload_id || this.state.uploadId || (this.state.selectedDataset && this.state.selectedDataset.upload_id);
      this.root.dataset.uploadId = this.state.uploadId || '';
      this.setSelectedDatasetLabel(this.state.selectedDataset);
      renderDatasetInfo(document.getElementById('dtw-dataset-info'), this.state.selectedDataset);
    }
    this.root.dataset.reportId = data.report_id || '';
    this.rerenderTree();
    renderStats(document.getElementById('dtw-stats'), data);
    renderPartitions(document.getElementById('dtw-partitions'), data);
    renderSelection(document.getElementById('dtw-selection'), data.tree, data);
    var label = document.getElementById('dtw-allocation-label');
    if (label) label.textContent = display(data.allocation && data.allocation.label, 'No allocation plan loaded.');
    var selectionNode = document.getElementById('dtw-selected');
    if (selectionNode) selectionNode.textContent = 'Dataset: ' + display(data.file_name, reportId);
    if (announce !== false) setUploadStatus(display(data.file_name, 'Dataset') + ' inspected. Report ' + data.report_id + '.');
    this.logEvent('Inspected report ' + display(data.report_id, reportId));
    var startButton = document.getElementById('dtw-start-demo');
    if (startButton) startButton.disabled = false;
    await this.loadAllocation();
    if (nextStage) this.setStage(nextStage);
    else this.renderView(this.state.stage);
    return data;
  }

  async loadAllocation() {
    var url = this.root && this.root.dataset ? this.root.dataset.allocationUrl : '';
    if (!url || (!this.state.uploadId && !this.state.sessionId)) {
      this.state.allocation = null; renderTierSummary(null); this.renderLivePanel(null); return null;
    }
    var query = '';
    if (this.state.sessionId) {
      query = 'session_id=' + encodeURIComponent(this.state.sessionId);
    } else {
      query = 'upload_id=' + encodeURIComponent(this.state.uploadId);
      if (this.state.reportId && this.state.reportId !== this.state.uploadId) {
        query += '&report_id=' + encodeURIComponent(this.state.reportId);
      }
    }
    try {
      var data = await getJSON(url + '?' + query);
      this.state.allocation = data;
      if (data && data.session && data.session.session_id) this.state.sessionId = data.session.session_id;
      renderTierSummary(data);
      this.renderLivePanel(data);
      this.startSessionPolling();
      return data;
    } catch (error) {
      this.state.allocation = null;
      renderTierSummary(null);
      this.renderLivePanel(null);
      return null;
    }
  }

  startSessionPolling() {
    if (!this.state.sessionId || this.state.sessionPollTimer) return;
    var self = this;
    this.state.sessionPollTimer = window.setInterval(async function () {
      if (document.hidden || self.state.demo) return;
      await self.loadAllocation();
      if (self.state.stage === 'storage' || self.state.stage === 'results') self.animateTierTransfers();
    }, 5000);
  }

  stopSessionPolling() {
    if (this.state.sessionPollTimer) {
      window.clearInterval(this.state.sessionPollTimer);
      this.state.sessionPollTimer = null;
    }
  }

  renderLivePanel(payload) {
    var info = document.getElementById('dtw-session-info');
    var tbody = document.getElementById('dtw-live-tbody');
    var treeBox = document.getElementById('dtw-live-tree');
    var gaBox = document.getElementById('dtw-live-ga');
    var summaryBox = document.getElementById('dtw-session-summary');
    var updated = document.getElementById('dtw-live-updated');
    var reportLink = document.getElementById('dtw-session-report-download');
    if (!info || !tbody) return;
    var session = payload && payload.session;
    var dataset = payload && payload.dataset;
    var rows = (payload && payload.live_transfers) || [];
    if (!payload || !session) {
      info.textContent = 'No upload session selected. Upload and process a dataset to start a live session.';
      tbody.textContent = '';
      var emptyRow = document.createElement('tr');
      var emptyCell = document.createElement('td');
      emptyCell.colSpan = 6;
      emptyCell.textContent = 'No live sharing records for the selected session.';
      emptyRow.appendChild(emptyCell);
      tbody.appendChild(emptyRow);
      if (treeBox) treeBox.textContent = 'No extracted files for the selected session.';
      if (gaBox) gaBox.textContent = 'No scheduling decisions recorded for this session.';
      if (summaryBox) summaryBox.textContent = 'Complete an upload session to generate its summary.';
      if (updated) updated.textContent = 'Last updated: Unknown';
      if (reportLink) reportLink.hidden = true;
      ['dtw-live-local', 'dtw-live-mec', 'dtw-live-cloud'].forEach(function (id) {
        var el = document.getElementById(id);
        if (el) el.textContent = '';
      });
      return;
    }
    info.textContent = 'Session ' + display(session.session_id, 'Unknown') + ' · Dataset: ' +
      display(dataset && dataset.dataset_name, session.dataset_name) + ' · ZIP: ' +
      display(session.original_zip_name, 'Unknown') + ' · Mode: ' + display(session.execution_mode, 'Unknown') +
      ' · Status: ' + display(session.status, 'Unknown') + ' · Stage: ' + display(session.current_stage, 'Unknown') +
      ' · Started: ' + display(session.created_at, 'Unknown');

    var typeSelect = document.getElementById('dtw-live-type');
    if (typeSelect) {
      var currentType = typeSelect.value;
      var types = [];
      rows.forEach(function (r) { if (r.format && types.indexOf(r.format) === -1) types.push(r.format); });
      typeSelect.textContent = '';
      var allOpt = document.createElement('option');
      allOpt.value = '';
      allOpt.textContent = 'All file types';
      typeSelect.appendChild(allOpt);
      types.sort().forEach(function (type) {
        var opt = document.createElement('option');
        opt.value = type;
        opt.textContent = type;
        typeSelect.appendChild(opt);
      });
      typeSelect.value = types.indexOf(currentType) !== -1 ? currentType : '';
    }

    var searchEl = document.getElementById('dtw-live-search');
    var tierEl = document.getElementById('dtw-live-tier');
    var statusEl = document.getElementById('dtw-live-status');
    var search = searchEl ? String(searchEl.value || '').toLowerCase() : '';
    var tierFilter = tierEl ? tierEl.value : '';
    var statusFilter = statusEl ? statusEl.value : '';
    var typeFilter = typeSelect ? typeSelect.value : '';
    var filtered = rows.filter(function (r) {
      if (search && (String(r.file_name || '') + ' ' + String(r.relative_path || '')).toLowerCase().indexOf(search) === -1) return false;
      if (tierFilter && r.destination_resource_id !== tierFilter) return false;
      if (statusFilter && r.status !== statusFilter) return false;
      if (typeFilter && r.format !== typeFilter) return false;
      return true;
    });

    tbody.textContent = '';
    if (!filtered.length) {
      var noRow = document.createElement('tr');
      var noCell = document.createElement('td');
      noCell.colSpan = 6;
      noCell.textContent = rows.length ? 'No files match the current filters.' : 'No live sharing records for this session yet.';
      noRow.appendChild(noCell);
      tbody.appendChild(noRow);
    }
    filtered.forEach(function (r) {
      var tr = document.createElement('tr');
      [display(r.file_name, 'Unknown'), display(r.format, 'Unknown'),
       display(r.source_resource_id, 'CENTRAL'), display(r.destination_resource_id, 'Unknown'),
       formatBytes(r.size_bytes), display(r.status, 'Unknown') + (r.failure_reason ? ' — ' + r.failure_reason : '')
      ].forEach(function (text) {
        var td = document.createElement('td');
        td.textContent = text;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });

    if (treeBox) {
      treeBox.textContent = '';
      var groups = {};
      rows.forEach(function (r) {
        var folder = String(r.relative_path || '').split('/').slice(0, -1).join('/') || 'ROOT';
        if (!groups[folder]) groups[folder] = [];
        groups[folder].push(r);
      });
      if (!rows.length) treeBox.textContent = 'No extracted files for this session.';
      Object.keys(groups).sort().forEach(function (folder) {
        var details = document.createElement('details');
        details.open = true;
        var summary = document.createElement('summary');
        summary.textContent = folder + '/';
        details.appendChild(summary);
        groups[folder].forEach(function (r) {
          var line = document.createElement('div');
          line.className = 'dtw-live-tree-file';
          line.textContent = display(r.file_name, 'Unknown') + ' — ' + display(r.format, 'Unknown') + ' · ' +
            formatBytes(r.size_bytes) + ' · ' + display(r.relative_path, 'Unknown') + ' · ' +
            display(r.partition_id, 'Unknown') + ' · ' + display(r.status, 'Unknown');
          details.appendChild(line);
        });
        treeBox.appendChild(details);
      });
    }

    var tiers = payload.tiers || {};
    var tierBoxes = [
      ['dtw-live-local', 'LOCAL_STORAGE', 'Local'],
      ['dtw-live-mec', 'MEC_STORAGE', 'MEC'],
      ['dtw-live-cloud', 'CLOUD_STORAGE', 'Cloud']
    ];
    tierBoxes.forEach(function (pair) {
      var el = document.getElementById(pair[0]);
      if (!el) return;
      var tier = tiers[pair[1]] || {};
      el.textContent = '';
      var head = document.createElement('h4');
      head.textContent = pair[2] + ' STORAGE — ' + display(tier.name, pair[1]) + ' (' + pair[1] + ')';
      el.appendChild(head);
      var meta = document.createElement('div');
      meta.textContent = 'Type: ' + display(tier.storage_type, 'Unknown') +
        (tier.is_emulator ? ' · EMULATOR (' + display(tier.provider, 'Unknown') + ')' : '') +
        ' · Capacity: ' + (tier.capacity_bytes ? formatBytes(tier.capacity_bytes) : 'Unknown') +
        ' · Used (dest): ' + (tier.used_bytes !== null && tier.used_bytes !== undefined ? formatBytes(tier.used_bytes) : 'Unknown') +
        ' · Connection: ' + display(tier.connection_status, 'Unknown');
      el.appendChild(meta);
      var tierFiles = tier.files || [];
      if (!tierFiles.length) {
        var empty = document.createElement('div');
        empty.textContent = 'NO DATA ALLOCATED';
        el.appendChild(empty);
      } else {
        tierFiles.forEach(function (f) {
          var line = document.createElement('div');
          line.className = 'dtw-live-tier-file';
          line.textContent = display(f.file_name, 'Unknown') + ' — ' + display(f.format, 'Unknown') + ' · ' +
            formatBytes(f.size_bytes) + ' · ' + display(f.partition_id, 'Unknown') + ' · ' +
            display(f.storage_key, 'Unknown') + ' · ' + display(f.status, 'Unknown');
          el.appendChild(line);
        });
      }
    });

    if (gaBox) {
      gaBox.textContent = '';
      var decisions = (((payload.scheduling || {}).files) || []);
      if (!decisions.length) {
        gaBox.textContent = 'No scheduling decisions recorded for this session.';
      } else {
        decisions.slice(0, 20).forEach(function (d) {
          var line = document.createElement('div');
          line.className = 'dtw-live-ga-line';
          line.textContent = display(d.file_name, 'Unknown') + ' [' + display(d.privacy_policy, 'Unknown') + '] eligible: ' +
            ((d.candidate_resources || []).join(', ') || 'None') + ' → selected: ' + display(d.selected_destination, 'UNASSIGNED') +
            ' (' + display(d.result, 'Unknown') + ')';
          gaBox.appendChild(line);
        });
      }
    }

    if (summaryBox) {
      var s = payload.summary || {};
      summaryBox.textContent = 'Result: ' + display(s.processing_result, 'Unknown') +
        ' · Extracted: ' + display(s.extracted_files, 0) +
        ' · Assigned: ' + display(s.assigned_files, 0) +
        ' · Stored: ' + display(s.stored_files, 0) +
        ' · Verified: ' + display(s.verified_files, 0) +
        ' · Failed: ' + display(s.failed_files, 0) +
        ' · Blocked: ' + display(s.blocked_files, 0) +
        ' · Pending: ' + display(s.pending_files, 0);
    }
    if (reportLink) {
      var base = (this.root.dataset && this.root.dataset.sessionBase) || '/api/digital-twin/session/';
      reportLink.href = base + encodeURIComponent(session.session_id) + '/report.csv';
      reportLink.hidden = false;
    }
    if (updated) updated.textContent = 'Last updated: ' + display(payload.generated_at, 'Unknown');
  }

  animateTierTransfers() {
    var allocation = this.state.allocation;
    if (!allocation) return;
    this.scene.clearPackets();
    var self = this;
    var live = (allocation.live_transfers || []).filter(function (t) {
      return t.destination_resource_id && t.destination_resource_id !== 'UNASSIGNED' &&
        ['TRANSFERRING', 'STORED', 'VERIFIED', 'SCHEDULED'].indexOf(t.status) !== -1;
    });
    if (live.length) {
      live.slice(0, 8).forEach(function (transfer) {
        var color = transfer.status === 'VERIFIED' || transfer.status === 'STORED' ? 0x34d399 : 0xf59e0b;
        self.scene.addPacket('CENTRAL', transfer.destination_resource_id, {
          state: transfer.status,
          color: color,
          label: display(transfer.file_name, transfer.transfer_id),
          detail: {
            transfer_id: transfer.transfer_id,
            label: transfer.file_name,
            file_name: transfer.file_name,
            source: transfer.source_resource_id,
            destination: transfer.destination_resource_id,
            state: transfer.status,
            privacy_policy: transfer.privacy_policy,
            partition_id: transfer.partition_id,
            dataset_id: transfer.dataset_id,
            started_at: transfer.started_at,
            completed_at: transfer.completed_at
          }
        });
      });
      return;
    }
    (allocation.transfers || []).slice(0, 8).forEach(function (transfer) {
      if (!transfer.is_recorded && transfer.state !== 'COMPLETED') return;
      var dest = transfer.destination;
      if (!dest || dest === 'UNASSIGNED') return;
      var color = transfer.state === 'COMPLETED' || transfer.state === 'STORED' ? 0x34d399
        : transfer.state === 'BLOCKED' || transfer.state === 'FAILED' ? 0xfb7185 : 0xf59e0b;
      self.scene.addPacket('CENTRAL', dest, {
        state: display(transfer.state, 'WAITING'),
        color: color,
        label: display(transfer.label, transfer.transfer_id),
        detail: {
          transfer_id: transfer.transfer_id,
          label: transfer.label,
          file_name: transfer.file_name,
          source: transfer.source,
          destination: dest,
          state: transfer.state,
          privacy_policy: transfer.privacy_policy,
          partition_id: transfer.partition_id,
          dataset_id: transfer.dataset_id,
          started_at: transfer.started_at,
          completed_at: transfer.completed_at
        }
      });
    });
  }

  rerenderTree() {
    if (!this.state.inspection) return;
    var search = document.getElementById('dtw-search');
    var self = this;
    renderTree(
      document.getElementById('dtw-tree'),
      this.state.inspection.tree,
      this.handleTreeSelect.bind(this),
      search ? search.value : '',
      this.state.collapsed,
      function (id) { self.handleTreeToggle(id); }
    );
  }

  handleTreeToggle(id) {
    if (this.state.collapsed.has(id)) this.state.collapsed.delete(id);
    else this.state.collapsed.add(id);
    this.rerenderTree();
    if (this.state.stage === 'dataset-tree' || this.state.stage === 'analysis') this.renderView(this.state.stage);
  }

  folderIds(node) {
    var ids = [];
    function walk(current) {
      if (!current) return;
      if (current.type === 'folder' || current.type === 'root' || current.type === 'group') ids.push(current.id);
      (current.children || []).forEach(walk);
    }
    walk(node);
    return ids;
  }

  handleTreeSelect(node) {
    renderSelection(document.getElementById('dtw-selection'), node, this.state.inspection);
    var graphNode = this.state.graph && this.state.graph.nodes.find(function (item) { return item.id === node.id; });
    if (graphNode) {
      this.scene.select(graphNode.id);
      this.scene.focus(graphNode.id);
    }
  }

  handleNodeSelect(node, context) {
    var descriptor = this.buildHoverDescriptor({ kind: 'node', node: node });
    showDetails({
      id: node.id,
      label: descriptor.title || node.label,
      meta: {
        kicker: descriptor.kicker || (node.meta && node.meta.kicker) || 'NODE DETAILS',
        badge: descriptor.badge,
        sections: descriptor.sections && descriptor.sections.length ? descriptor.sections : (node.meta && node.meta.sections) || []
      }
    });
    this.addDetailsActions(descriptor.actions);
    setStatusStrip('selected', display(node.label, node.id));
    if (node.id && node.id.indexOf('data:') === 0 && this.state.inspection) {
      var treeNode = this.findTreeNode(this.state.inspection.tree, node.id);
      if (treeNode) renderSelection(document.getElementById('dtw-selection'), treeNode, this.state.inspection);
    }
    this.logEvent('Selected ' + display(node.label, node.id) + (context && context.interaction ? ' (click)' : ''));
    var self = this;
    this.ensureHoverData(false).then(function (data) {
      if (!data || self.scene.selectedId !== node.id) return;
      var refreshed = self.buildHoverDescriptor({ kind: 'node', node: node });
      if (!refreshed) return;
      showDetails({
        id: node.id,
        label: refreshed.title || node.label,
        meta: {
          kicker: refreshed.kicker || (node.meta && node.meta.kicker) || 'NODE DETAILS',
          badge: refreshed.badge,
          sections: refreshed.sections && refreshed.sections.length ? refreshed.sections : (node.meta && node.meta.sections) || []
        }
      });
      self.addDetailsActions(refreshed.actions);
    });
  }

  handleObjectSelect(hit, context) {
    var descriptor = this.buildHoverDescriptor(hit);
    if (!descriptor) return;
    this.hideHoverCard();
    showDetails({
      id: descriptor.id,
      label: descriptor.title,
      meta: { kicker: descriptor.kicker, badge: descriptor.badge, sections: descriptor.sections }
    });
    this.addDetailsActions(descriptor.actions);
    setStatusStrip('selected', display(descriptor.title, descriptor.id));
    this.logEvent('Selected ' + display(descriptor.title, descriptor.id));
  }

  addDetailsActions(actions) {
    var body = document.getElementById('dtw-details-body');
    if (!body || !actions || !actions.length) return;
    var wrap = document.createElement('div');
    wrap.className = 'dtw-details-actions';
    var self = this;
    actions.forEach(function (action) {
      var button = document.createElement('button');
      button.type = 'button';
      button.textContent = action.label;
      button.addEventListener('click', function () { self.runHoverAction(action); });
      wrap.appendChild(button);
    });
    body.insertBefore(wrap, body.firstChild);
  }

  runHoverAction(action) {
    if (!action) return;
    if (action.type === 'storage' && action.node) this.openStorageBrowserForNode(action.node);
    else if (action.type === 'stage' && action.stage) { this.stopDemo(false); this.setStage(action.stage); }
    else if (action.kind === 'node' && action.nodeId) this.scene.select(action.nodeId);
  }

  hoverKey() {
    return String(this.state.uploadId || '') + '|' + String(this.state.reportId || '');
  }

  async ensureHoverData(force) {
    var url = this.root.dataset.hoverUrl;
    if (!url) return null;
    var key = this.hoverKey();
    var fresh = this.hoverState.data && this.hoverState.key === key && (Date.now() - this.hoverState.loadedAt) < 45000;
    if (fresh && !force) return this.hoverState.data;
    if (this.hoverState.loading && this.hoverState.key === key && !force) return this.hoverState.loading;
    var query = [];
    if (this.state.uploadId) query.push('upload_id=' + encodeURIComponent(this.state.uploadId));
    if (this.state.reportId && this.state.reportId !== this.state.uploadId) query.push('report_id=' + encodeURIComponent(this.state.reportId));
    var fetchUrl = url + (query.length ? '?' + query.join('&') : '');
    var self = this;
    this.hoverState.key = key;
    this.hoverState.loading = getJSON(fetchUrl).then(function (data) {
      self.hoverState.data = data;
      self.hoverState.loadedAt = Date.now();
      self.hoverState.loading = null;
      return data;
    }).catch(function () {
      self.hoverState.loading = null;
      return self.hoverState.data;
    });
    return this.hoverState.loading;
  }

  badgeKindFor(text) {
    var value = String(text || '').toUpperCase();
    if (value.indexOf('OFFLINE') !== -1 || value.indexOf('REVOKED') !== -1) return 'offline';
    if (value.indexOf('ERROR') !== -1 || value.indexOf('FAILED') !== -1 || value.indexOf('BLOCKED') !== -1) return 'error';
    if (value.indexOf('SIMULAT') !== -1 && value.indexOf('ATTACK') !== -1) return 'simulated';
    if (value.indexOf('TRANSFERRING') !== -1 || value.indexOf('ACTIVE') !== -1) return 'active';
    if (value.indexOf('PENDING') !== -1 || value.indexOf('CONFIGURED') !== -1 || value.indexOf('PROPOSED') !== -1 || value.indexOf('WAITING') !== -1) return 'pending';
    if (value.indexOf('ONLINE') !== -1 || value.indexOf('COMPLETED') !== -1 || value.indexOf('VERIFIED') !== -1 || value.indexOf('CONNECTED') !== -1) return 'online';
    return 'offline';
  }

  storageActionFor(node) {
    var tierByNode = {
      LOCAL: 'LOCAL_STORAGE', LOCAL_STORAGE: 'LOCAL_STORAGE',
      MEC_STORAGE: 'MEC_STORAGE',
      CLOUD: 'CLOUD_STORAGE', CLOUD_STORAGE: 'CLOUD_STORAGE'
    };
    var tier = tierByNode[node.id] || tierByNode[String(node.id || '').replace('DEST:', '').replace('DESTINATION:', '')];
    if (!tier) return null;
    return { label: 'View Stored Files', type: 'storage', node: Object.assign({}, node, { id: tier }) };
  }

  buildHoverDescriptor(hit) {
    var hover = this.hoverState.data || {};
    var resources = hover.resources || {};
    var dataset = (this.state.inspection && this.state.inspection.dataset) || {};
    var datasetLabel = display(dataset.dataset_name || this.state.selectedDataset && this.state.selectedDataset.dataset_name, 'None selected');
    var datasetId = display(this.state.uploadId || dataset.upload_id, 'Unknown');
    if (!hit) return null;
    if (hit.kind === 'boundary') {
      var boundary = resources.SECURITY_BOUNDARY;
      return {
        id: 'SECURITY_BOUNDARY',
        title: boundary ? boundary.title : 'Trusted Security Boundary',
        kicker: 'SECURITY BOUNDARY',
        badge: boundary ? boundary.badge : 'POLICY VISUALIZATION',
        badgeKind: boundary ? boundary.badge_kind : 'pending',
        sections: boundary ? boundary.sections : [{ title: 'Security Boundary', rows: [['Encryption', 'NOT VERIFIED']] }],
        notes: ['Visual policy boundary only. Encryption is NOT VERIFIED.'],
        actions: []
      };
    }
    if (hit.kind === 'link') {
      var linkData = hit.linkData || (hit.link && hit.link.data) || {};
      var from = linkData.from || (hit.link && hit.link.from);
      var to = linkData.to || (hit.link && hit.link.to);
      var conn = (hover.connections || {})[from + '->' + to] || (hover.connections || {})[to + '->' + from] || null;
      if (conn) {
        return {
          id: conn.connection_id,
          title: conn.source_label + ' → ' + conn.destination_label,
          kicker: 'NETWORK CONNECTION',
          badge: conn.status,
          badgeKind: conn.kind,
          sections: conn.sections,
          actions: []
        };
      }
      var fromNode = this.scene.nodes.get(from);
      var toNode = this.scene.nodes.get(to);
      return {
        id: 'CONN-' + from + '-' + to,
        title: display(fromNode && fromNode.data.label, from) + ' → ' + display(toNode && toNode.data.label, to),
        kicker: 'NETWORK CONNECTION',
        badge: display(linkData.status, 'TOPOLOGY LINK').toUpperCase(),
        badgeKind: this.badgeKindFor(linkData.status),
        sections: [{
          title: 'Network Connection',
          rows: [
            ['Connection ID', 'CONN-' + from + '-' + to],
            ['Source', display(fromNode && fromNode.data.label, from)],
            ['Destination', display(toNode && toNode.data.label, to)],
            ['Source Resource ID', from],
            ['Destination Resource ID', to],
            ['Connection Type', 'TOPOLOGY LINK — NO ACTIVE TRANSFER'],
            ['Recorded Label', display(linkData.label, 'None recorded')],
            ['Associated Dataset', datasetLabel],
            ['Dataset ID', datasetId]
          ]
        }],
        actions: []
      };
    }
    if (hit.kind === 'packet') {
      var packet = hit.packet || {};
      var detail = packet.detail || {};
      var transfers = hover.transfers || [];
      var matched = transfers.find(function (t) {
        return (detail.transfer_id && t.transfer_id === detail.transfer_id) || (detail.label && t.label === detail.label);
      }) || null;
      var merged = Object.assign({}, detail, matched || {});
      var actions = [];
      if (matched && matched.transfer_id) {
        var transferNode = Array.from(this.scene.nodes.values()).find(function (rec) {
          return rec.data.id === 'TRANSFER:' + matched.transfer_id;
        });
        if (transferNode) actions.push({ label: 'View Transfer Details', kind: 'node', nodeId: transferNode.data.id });
      }
      var progress = (merged.progress_percent !== undefined && merged.progress_percent !== null)
        ? merged.progress_percent + '%'
        : 'NOT AVAILABLE — recorded state only (packet motion is a replay)';
      return {
        id: display(merged.transfer_id, 'TRANSFER'),
        title: 'Data Transfer — ' + display(merged.label || packet.label, 'packet'),
        kicker: 'FILE TRANSFER',
        badge: display(merged.state || packet.state, 'WAITING'),
        badgeKind: this.badgeKindFor(merged.state || packet.state),
        sections: [{
          title: 'Data Transfer',
          rows: [
            ['Transfer ID', display(merged.transfer_id, 'Unknown')],
            ['Dataset', datasetLabel],
            ['Dataset ID', display(merged.dataset_id, datasetId)],
            ['File', display(merged.label || merged.file_name || packet.label, 'Unknown')],
            ['File Type', display(merged.format, 'Unknown')],
            ['File Size', merged.size_bytes !== undefined && merged.size_bytes !== null ? formatBytes(merged.size_bytes) : 'Unknown'],
            ['Source', display(merged.source || packet.fromId, 'Unknown')],
            ['Destination', display(merged.destination || packet.toId, 'Unknown')],
            ['Direction', display(merged.source || packet.fromId, 'Unknown') + ' → ' + display(merged.destination || packet.toId, 'Unknown')],
            ['Status', display(merged.state || packet.state, 'Unknown')],
            ['Privacy Policy', display(merged.privacy_policy, 'Unknown')],
            ['Partition', display(merged.partition_id, 'Unknown')],
            ['Start Time', display(merged.started_at || merged.recorded_at, 'Unknown')],
            ['Completion Time', display(merged.completed_at, 'Unknown')],
            ['Transfer Progress', progress]
          ]
        }],
        actions: actions
      };
    }
    var node = hit.node;
    if (!node) return null;
    var tierKey = { LOCAL_STORAGE: 'LOCAL', CLOUD_STORAGE: 'CLOUD' }[node.id];
    if (!tierKey && String(node.id).indexOf('DESTINATION:') === 0) tierKey = { LOCAL_STORAGE: 'LOCAL', CLOUD_STORAGE: 'CLOUD' }[String(node.id).slice(12)];
    if (!tierKey && String(node.id).indexOf('DEST:') === 0) tierKey = { LOCAL_STORAGE: 'LOCAL', CLOUD_STORAGE: 'CLOUD' }[String(node.id).slice(5)];
    var resource = resources[tierKey || node.id] || null;
    var sections = resource ? resource.sections.map(function (s) { return { title: s.title, rows: s.rows }; }) : ((node.meta && node.meta.sections) || []);
    var badge = resource ? resource.badge : null;
    if (!badge && sections.length) {
      var statusRow = sections[0].rows.find(function (r) { return /^status$/i.test(String(r[0])); });
      if (statusRow) badge = String(statusRow[1]);
    }
    if ((node.id === 'ATTACKER' || node.id === 'SIMULATED_ATTACKER') && this.state.attack) {
      var attack = this.state.attack;
      var scenario = this.attackScenario();
      sections = sections.concat([{
        title: 'Recorded Simulation',
        rows: [
          ['Selected Target', display(attack.after && attack.after.resource_id || attack.before && attack.before.resource_id, 'Unknown')],
          ['Attack Scenario', display(scenario && scenario.label, 'Unknown')],
          ['Status Before', display(attack.before && attack.before.status, 'Unknown')],
          ['Status After', display(attack.after && attack.after.status, 'Unknown')],
          ['Risk Before', display(attack.before && attack.before.security_risk, 'Unknown')],
          ['Risk After', display(attack.after && attack.after.security_risk, 'Unknown')],
          ['Defensive Response', this.state.defense ? display(this.state.defense.status, 'Recorded') : 'NO DEFENSIVE ACTION RECORDED'],
          ['Isolation Status', this.state.defense && this.state.defense.quarantine ? 'ISOLATED (simulated quarantine)' : 'Unknown']
        ]
      }]);
      badge = 'SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY';
    }
    if (String(node.id).indexOf('data:') === 0 || String(node.type || '').indexOf('dataset-') === 0) {
      sections = this.enrichDatasetSections(node, sections);
    }
    if (node.id === 'SECURITY_CORE' || node.id === 'TRUSTED_BOUNDARY' || node.id === 'PROTECTION_POLICY') {
      var boundaryEntry = resources.SECURITY_BOUNDARY;
      if (boundaryEntry) sections = boundaryEntry.sections.concat(sections);
    }
    var storageAction = this.storageActionFor(node);
    var actions = [];
    if (storageAction) actions.push(storageAction);
    if (String(node.type || '').indexOf('dataset') !== -1 || String(node.id).indexOf('data:') === 0) {
      actions.push({ label: 'View Dataset', type: 'stage', stage: 'dataset-tree' });
    }
    return {
      id: node.id,
      title: resource ? resource.title : display(node.label, node.id),
      kicker: (node.meta && node.meta.kicker) || 'NODE DETAILS',
      badge: badge,
      badgeKind: resource ? resource.badge_kind : this.badgeKindFor(badge || node.status),
      sections: sections,
      stale: resource ? resource.is_stale : false,
      actions: actions
    };
  }

  enrichDatasetSections(node, sections) {
    var inspection = this.state.inspection;
    if (!inspection) return sections;
    var treeNode = this.findTreeNode(inspection.tree, node.id) || null;
    var rows = [];
    rows.push(['Dataset ID', display(this.state.uploadId || inspection.upload_id, 'Unknown')]);
    if (treeNode) {
      if (treeNode.path) rows.push(['Relative Path', treeNode.path]);
      if (treeNode.format) rows.push(['File Type', treeNode.format]);
      if (treeNode.category) rows.push(['Category', treeNode.category]);
      if (treeNode.privacy_policy) rows.push(['Privacy Policy', treeNode.privacy_policy]);
      if (treeNode.selected_destination) rows.push(['Assigned Storage Tier', treeNode.selected_destination]);
      if (treeNode.size !== undefined) rows.push(['Size', formatBytes(treeNode.size)]);
      if (treeNode.file_count !== undefined && treeNode.type !== 'file') rows.push(['File Count', treeNode.file_count]);
      var first = String(treeNode.path || '').split('/')[0];
      var partition = (inspection.partitions || []).find(function (p) { return p.source === first; });
      if (partition) {
        rows.push(['Partition ID', partition.partition_id]);
        rows.push(['Storage Tier (partition)', display(partition.proposed_destination, 'UNASSIGNED')]);
        rows.push(['Placement Status', display(partition.status, 'Unknown')]);
      }
    }
    if (inspection.security) {
      rows.push(['Integrity Verification', inspection.security.integrity_verified ? 'VERIFIED' : 'NOT VERIFIED']);
    }
    if (!rows.length) return sections;
    return sections.concat([{ title: 'Selected Dataset Record', rows: rows }]);
  }

  async handleHover(pick, clientX, clientY) {
    if (this.hoverState.hideTimer) { clearTimeout(this.hoverState.hideTimer); this.hoverState.hideTimer = null; }
    if (!pick) {
      var self = this;
      this.hoverState.hideTimer = window.setTimeout(function () { self.hideHoverCard(); }, 250);
      return;
    }
    var key = this.pickKey(pick);
    this.hoverState.activeKey = key;
    var descriptor = this.buildHoverDescriptor(pick);
    if (!descriptor) return;
    if (!this.hoverState.data || this.hoverState.key !== this.hoverKey()) {
      descriptor = this.buildHoverDescriptor(pick);
    }
    this.renderHoverCard(descriptor, pick, clientX, clientY);
    var freshData = await this.ensureHoverData(false);
    if (this.hoverState.activeKey !== key) return;
    var updated = this.buildHoverDescriptor(pick);
    if (updated && freshData) this.renderHoverCard(updated, pick, clientX, clientY);
  }

  pickKey(pick) {
    if (!pick) return '';
    if (pick.kind === 'node') return 'node:' + pick.node.id;
    if (pick.kind === 'link') return 'link:' + (pick.linkData && pick.linkData.from) + '->' + (pick.linkData && pick.linkData.to);
    if (pick.kind === 'packet') return 'packet:' + (pick.packet && pick.packet.label);
    return pick.kind;
  }

  hideHoverCard() {
    var card = document.getElementById('dtw-hover-card');
    if (card) card.hidden = true;
    this.hoverState.activeKey = '';
    this.hoverState.announced = '';
  }

  renderHoverCard(descriptor, pick, clientX, clientY) {
    var card = document.getElementById('dtw-hover-card');
    var viewport = document.getElementById('dtw-viewport');
    if (!card || !viewport || !descriptor) return;
    card.textContent = '';
    var head = document.createElement('div');
    head.className = 'dtw-hover-head';
    var title = document.createElement('h3');
    title.className = 'dtw-hover-title';
    title.textContent = descriptor.title;
    head.appendChild(title);
    if (descriptor.badge) {
      var badge = document.createElement('span');
      badge.className = 'dtw-hover-badge is-' + (descriptor.badgeKind || 'offline');
      badge.textContent = descriptor.badge;
      head.appendChild(badge);
    }
    card.appendChild(head);
    (descriptor.sections || []).forEach(function (section) {
      var group = document.createElement('div');
      group.className = 'dtw-hover-section';
      var heading = document.createElement('h3');
      heading.textContent = section.title;
      group.appendChild(heading);
      (section.rows || []).forEach(function (row) {
        var line = document.createElement('div');
        line.className = 'dtw-hover-row';
        var label = document.createElement('span');
        label.textContent = row[0];
        var value = document.createElement('strong');
        value.textContent = display(row[1], 'Unknown');
        line.appendChild(label);
        line.appendChild(value);
        group.appendChild(line);
      });
      card.appendChild(group);
    });
    if (descriptor.stale) {
      var note = document.createElement('div');
      note.className = 'dtw-hover-note';
      note.textContent = 'OFFLINE — LAST KNOWN TELEMETRY (stale values are not live)';
      card.appendChild(note);
    }
    if (descriptor.actions && descriptor.actions.length) {
      var actions = document.createElement('div');
      actions.className = 'dtw-hover-actions';
      var self = this;
      descriptor.actions.forEach(function (action) {
        var button = document.createElement('button');
        button.type = 'button';
        button.textContent = action.label;
        button.addEventListener('click', function (event) {
          event.stopPropagation();
          self.hideHoverCard();
          self.runHoverAction(action);
        });
        actions.appendChild(button);
      });
      card.appendChild(actions);
    }
    var foot = document.createElement('div');
    foot.className = 'dtw-hover-foot';
    var ageSeconds = this.hoverState.loadedAt ? Math.round((Date.now() - this.hoverState.loadedAt) / 1000) : null;
    var modeLabel = !this.hoverState.data ? 'LOADING BACKEND DATA' : (ageSeconds !== null && ageSeconds > 60 ? 'STALE DATA' : 'LIVE DATA');
    var updatedAt = this.hoverState.data && this.hoverState.data.generated_at ? String(this.hoverState.data.generated_at).slice(11, 19) : 'Unknown';
    foot.textContent = modeLabel + ' · UPDATED ' + updatedAt + (ageSeconds !== null ? ' · ' + ageSeconds + 's ago' : '');
    card.appendChild(foot);
    card.hidden = false;
    this.positionHoverCard(card, pick, clientX, clientY);
    var live = document.getElementById('dtw-hover-live');
    var announcement = descriptor.title + (descriptor.badge ? ', ' + descriptor.badge : '');
    if (live && announcement !== this.hoverState.announced) {
      this.hoverState.announced = announcement;
      live.textContent = announcement;
    }
  }

  positionHoverCard(card, pick, clientX, clientY) {
    var viewport = document.getElementById('dtw-viewport');
    if (!viewport) return;
    var rect = viewport.getBoundingClientRect();
    var x;
    var y;
    if (clientX !== null && clientX !== undefined) {
      x = clientX - rect.left + 16;
      y = clientY - rect.top + 16;
    } else if (pick && pick.screen) {
      x = pick.screen.x + 16;
      y = pick.screen.y + 16;
    } else {
      x = 16;
      y = 16;
    }
    var width = card.offsetWidth || 340;
    var height = card.offsetHeight || 200;
    if (x + width > rect.width - 8) x = rect.width - width - 8;
    if (y + height > rect.height - 8) y = Math.max(8, rect.height - height - 8);
    if (x < 8) x = 8;
    if (y < 8) y = 8;
    card.style.left = x + 'px';
    card.style.top = y + 'px';
  }

  openStorageBrowserForNode(node) {
    var tierId = {
      LOCAL: 'LOCAL_STORAGE',
      LOCAL_STORAGE: 'LOCAL_STORAGE',
      MEC_STORAGE: 'MEC_STORAGE',
      CLOUD: 'CLOUD_STORAGE',
      CLOUD_STORAGE: 'CLOUD_STORAGE'
    }[node.id];
    if (!tierId) tierId = node.id;
    var allocation = this.state.allocation;
    var tier = allocation && allocation.tiers ? allocation.tiers[tierId] : null;
    var dataset = allocation && allocation.dataset;
    var files = tier && tier.files ? tier.files : [];
    var tierNode = this.scene.nodes.get(tierId);
    var tierLabel = (tierNode && tierNode.data && tierNode.data.label) || display(tier && tier.name, tierId);
    var rows = [
      ['System name', display(tier && tier.name, tierLabel)],
      ['Storage type', display(tier && tier.storage_type, tierId)],
      ['Resource ID', tierId],
      ['Provider / backend', display(tier && tier.provider, 'Unknown')],
      ['Connection', display(tier && tier.connection_status, 'Unknown')],
      ['Hostname', display(tier && tier.hostname, 'Unknown')],
      ['Capacity', tier && tier.capacity_bytes ? formatBytes(tier.capacity_bytes) : 'Unknown'],
      ['Used', tier && tier.used_bytes !== null && tier && tier.used_bytes !== undefined ? formatBytes(tier.used_bytes) : 'Unknown'],
      ['Available', tier && tier.free_bytes !== null && tier && tier.free_bytes !== undefined ? formatBytes(tier.free_bytes) : 'Unknown'],
      ['Max privacy tier', display(tier && tier.privacy_tier_allowed, 'Unknown')],
      ['Selected dataset', display(dataset && dataset.dataset_name, 'None selected')],
      ['Dataset ID', display(dataset && dataset.dataset_id, 'Unknown')],
      ['Partitions', tier && tier.partitions && tier.partitions.length ? tier.partitions.join(', ') : 'Unknown'],
      ['File types', tier && tier.formats && tier.formats.length ? tier.formats.join(', ') : 'Unknown']
    ];
    if (!tier) {
      rows.push(['Allocation data', 'Load a processed dataset to list its stored files here.']);
    }
    showDetails({
      id: tierId,
      label: tierLabel,
      meta: {
        kicker: 'STORAGE DETAILS',
        sections: [{ title: 'Resource Information', rows: rows }]
      }
    });
    this.appendTierFileBrowser(tierId, tier, files, dataset);
    setStatusStrip('selected', tierLabel);
    this.logEvent('Opened in-page storage panel for ' + tierId);
  }

  appendTierFileBrowser(tierId, tier, files, dataset) {
    var body = document.getElementById('dtw-details-body');
    if (!body) return;
    var wrap = document.createElement('div');
    wrap.className = 'dtw-tier-browser';
    var heading = document.createElement('h3');
    heading.textContent = 'Stored Files (selected dataset)';
    wrap.appendChild(heading);
    var self = this;
    var fileBase = (this.root.dataset && this.root.dataset.fileBase) || '/api/storage/files/';
    var managedBase = (this.root.dataset && this.root.dataset.managedBase) || '/api/datasets/managed/';

    if (dataset && dataset.is_managed && dataset.dataset_id) {
      var zipLink = document.createElement('a');
      zipLink.className = 'dtw-tier-download';
      zipLink.href = managedBase + encodeURIComponent(dataset.dataset_id) + '/original/';
      zipLink.textContent = 'Download original dataset ZIP';
      wrap.appendChild(zipLink);
    }

    if (!files.length) {
      var empty = document.createElement('p');
      empty.className = 'dtw-tier-empty';
      empty.textContent = 'NO DATA ALLOCATED — no files from the selected dataset are recorded in this tier.';
      wrap.appendChild(empty);
      body.appendChild(wrap);
      return;
    }

    var groups = {};
    files.forEach(function (file) {
      var key = (file.folder_path || 'ROOT') + ' · ' + display(file.partition_id, 'Unknown');
      if (!groups[key]) groups[key] = [];
      groups[key].push(file);
    });
    Object.keys(groups).forEach(function (key) {
      var details = document.createElement('details');
      details.className = 'dtw-tier-folder';
      details.open = true;
      var summary = document.createElement('summary');
      summary.textContent = key;
      details.appendChild(summary);
      groups[key].forEach(function (file) {
        var row = document.createElement('div');
        row.className = 'dtw-tier-file';
        var meta = document.createElement('span');
        meta.textContent = display(file.file_name, 'Unknown') + ' — ' + formatBytes(file.size_bytes) + ' · ' +
          display(file.format, 'Unknown') + ' · ' + display(file.partition_id, 'Unknown') + ' · ' +
          display(file.status, 'Unknown') + ' · integrity ' + display(file.integrity_status, 'Unknown') +
          ' · key ' + display(file.storage_key, 'Unknown');
        row.appendChild(meta);
        if (file.file_id) {
          var previewBtn = document.createElement('button');
          previewBtn.type = 'button';
          previewBtn.textContent = 'Preview';
          previewBtn.addEventListener('click', function () { self.previewTierFile(fileBase, file, row); });
          row.appendChild(previewBtn);
          var download = document.createElement('a');
          download.className = 'dtw-tier-download';
          download.href = fileBase + encodeURIComponent(file.file_id) + '/download/';
          download.textContent = 'Download';
          row.appendChild(download);
        }
        details.appendChild(row);
      });
      wrap.appendChild(details);
    });
    body.appendChild(wrap);
  }

  async previewTierFile(fileBase, file, row) {
    var existing = row.querySelector('.dtw-tier-preview');
    if (existing) { existing.remove(); return; }
    var box = document.createElement('pre');
    box.className = 'dtw-tier-preview';
    box.textContent = 'Loading preview…';
    row.appendChild(box);
    try {
      var data = await getJSON(fileBase + encodeURIComponent(file.file_id) + '/preview/');
      var content = data.content || '';
      if (data.rows && data.rows.length) {
        content = data.rows.map(function (r) { return (r || []).join(' | '); }).join('\n');
      }
      box.textContent = content ? content.slice(0, 4000) : 'No previewable text content for this file.';
    } catch (error) {
      box.textContent = 'Preview unavailable: ' + display(error && error.message, 'Unknown error');
    }
  }

  findTreeNode(node, id) {
    if (!node) return null;
    if (node.id === id) return node;
    var children = node.children || [];
    for (var index = 0; index < children.length; index += 1) {
      var found = this.findTreeNode(children[index], id);
      if (found) return found;
    }
    return null;
  }

  setStage(stage) {
    if (STAGES.indexOf(stage) === -1) return;
    this.state.stage = stage;
    setStage(this.root, stage, STAGES);
    this.renderView(stage);
    this.syncPlayback(STAGE_LABELS[stage]);
  }

  renderView(stage) {
    var viewStage = VIEW_STAGE[stage] || stage;
    var view = null;
    var missing = DATASET_STAGES.indexOf(stage) !== -1 && !this.state.inspection;
    if (missing) {
      view = { nodes: [], links: [] };
      setStatusStrip(stage, 'SELECT AN ANALYZED DATASET TO VIEW ' + String(STAGE_LABELS[stage] || stage).toUpperCase());
    } else if (stage === 'upload' && this.state.inspection) {
      view = buildDatasetGraph(this.state.inspection, this.state.collapsed);
    } else if ((stage === 'storage' || stage === 'results') && this.state.allocation) view = buildTierGraph(this.state.allocation);
    else if (stage === 'attacker' && this.state.attack) {
      view = buildAttackGraph(this.state.scene, this.state.attack, this.attackScenario(), this.state.inspection, this.state.defense, this.state.selectedTarget);
    } else if (viewStage === 'analyze' && this.state.inspection) view = buildDatasetGraph(this.state.inspection, this.state.collapsed);
    else if (viewStage === 'allocate' && this.state.inspection) view = buildAllocationGraph(this.state.inspection);
    else if (viewStage === 'schedule' && this.state.inspection && !this.state.showComparison) view = buildDatasetSchedulingGraph(this.state.inspection);
    else if (viewStage === 'schedule' && this.state.comparison) view = buildComparisonGraph(this.state.comparison);
    else if (viewStage === 'schedule') view = buildSchedulingGraph(this.state.scene);
    else if (viewStage === 'transfer' && this.state.inspection) view = buildTransferGraph({ transfers: this.state.inspection.dataset_transfers || [] });
    else if ((viewStage === 'security' || viewStage === 'results') && this.state.inspection) view = buildSecurityGraph(this.state.scene, this.state.inspection);
    else view = buildNetwork(this.state.scene || {});

    if (!view) return;
    this.state.graph = view;
    this.scene.setView(view.nodes, view.links, {
      theme: viewStage === 'analyze' ? 'light' : 'dark',
      boundary: stage === 'protection' || stage === 'attacker' || stage === 'results' || stage === 'upload'
    });
    this.scene.setLinksVisible(true);
    this.scene.setLabelsVisible(true);
    if ((stage === 'storage' || stage === 'results') && this.state.allocation) this.animateTierTransfers();
    updateViewportHead(this.scene.mode, view.nodes.length, this.reducedMotion);
    if (view.nodes.length && !missing) this.scene.select(view.nodes[0].id);
    this.refreshPanels(stage);
  }

  refreshPanels(stage) {
    var viewStage = VIEW_STAGE[stage] || stage;
    if (viewStage === 'schedule') {
      renderGaStatus(document.getElementById('dtw-ga-status'), this.state.scene, this.state.comparison, this.state.inspection);
      renderGaHistory(document.getElementById('dtw-ga-history'), this.state.scene, this.state.comparison, this.state.inspection);
    }
    if (viewStage === 'transfer') {
      renderTransferStatus(document.getElementById('dtw-transfer-status'), { transfers: (this.state.inspection && this.state.inspection.dataset_transfers) || [] });
    }
    if (viewStage === 'security') {
      renderSecurityControls(document.getElementById('dtw-security-list'), this.state.scene, this.state.inspection);
      renderDefenseStatus(document.getElementById('dtw-defense-status'), this.state.defense, this.state.inspection);
    }
    if (viewStage === 'transfer' || viewStage === 'results') renderTierSummary(this.state.allocation);
    if (viewStage === 'results') {
      renderFinalReport(document.getElementById('dtw-final-report'), this.state.scene, this.state.inspection, this.state.comparison);
      renderCapabilities(document.getElementById('dtw-capabilities'), this.state.scene, this.state.inspection, this.state.comparison);
    }
  }

  clickFileInput() {
    var input = document.getElementById('dtw-file');
    if (input) input.click();
  }

  selectFile(file) {
    if (!file) { this.resetUpload(); return; }
    this.state.file = file;
    renderUploadState(file.name, file.size);
    setUploadStatus('Ready: ' + file.name + ' (' + formatBytes(file.size) + '). Files are validated and never executed.');
  }

  resetUpload() {
    this.state.file = null;
    var input = document.getElementById('dtw-file');
    if (input) input.value = '';
    renderUploadState('', 0);
    setUploadProgress(0);
    setUploadStatus('Waiting for a ZIP archive.');
  }

  async uploadSelected() {
    if (!this.state.file) { setUploadStatus('Select a ZIP archive first.'); return; }
    var modeNode = document.getElementById('dtw-mode');
    var mode = modeNode ? modeNode.value : 'SIMULATION';
    var button = document.getElementById('dtw-upload-btn');
    if (button) button.disabled = true;
    setUploadProgress(0);
    setUploadStatus('Uploading ' + this.state.file.name + ' in ' + mode + ' mode…');
    try {
      var result = await uploadFile(this.root.dataset.uploadUrl, this.state.file, mode, setUploadProgress);
      this.state.upload = result;
      setUploadProgress(100);
      setUploadStatus('Upload complete. Report ' + display(result.report_id, 'unknown') + ' saved.');
      await this.loadDatasets();
      await this.selectDataset(result.upload_id, false);
      this.setStage('extraction');
      openUpload(false);
    } catch (error) {
      setUploadStatus(display(error && error.message, 'Upload failed.'));
    } finally {
      if (button) button.disabled = false;
    }
  }

  async loadDemoPackage(packageKey) {
    var button = document.getElementById('dtw-load-demo');
    if (button) button.disabled = true;
    setUploadStatus('Loading bundled archive ' + packageKey + ' in SIMULATION mode…');
    try {
      var result = await postForm(this.root.dataset.demoUrl, { package: packageKey, execution_mode: 'SIMULATION' });
      if (!result.success) throw new Error(display(result.error, 'Demo archive failed validation.'));
      this.state.upload = result;
      setUploadProgress(100);
      setUploadStatus('Bundled archive loaded. Report ' + display(result.report_id, 'unknown') + '.');
      await this.loadDatasets();
      await this.selectDataset(result.upload_id, false);
      this.setStage('extraction');
      openUpload(false);
    } catch (error) {
      setUploadStatus(display(error && error.message, 'Demo archive failed validation.'));
    } finally {
      if (button) button.disabled = false;
    }
  }

  async confirmAllocation() {
    var status = document.getElementById('dtw-allocation-status');
    if (!this.state.inspection || !this.state.inspection.report_id) {
      if (status) status.textContent = 'Select an analyzed dataset before confirming allocation.';
      return;
    }
    var button = document.getElementById('dtw-confirm-allocation');
    if (button) button.disabled = true;
    try {
      var result = await postForm(this.root.dataset.confirmUrl, { report_id: this.state.inspection.report_id });
      if (status) status.textContent = result.label + ' — ' + result.message;
      setStatusStrip('ga', display(result.label, 'Allocation confirmation recorded'));
      this.logEvent('Allocation confirmation recorded for ' + display(this.state.inspection.report_id, 'report'));
    } catch (error) {
      if (status) status.textContent = display(error && error.message, 'Allocation confirmation failed.');
    } finally {
      if (button) button.disabled = false;
    }
  }

  async runComparison(useQueued) {
    var button = document.getElementById('dtw-run-schedule');
    if (button) button.disabled = true;
    var status = document.getElementById('dtw-ga-status');
    if (status) status.textContent = 'Running a simulated benchmark comparison; this is not live dispatch.';
    try {
      var url = this.root.dataset.compareUrl + '?tasks_count=6&population=12&generations=6&seed=42&use_queued=' + (useQueued ? 'true' : 'false');
      var data = await getJSON(url);
      this.state.comparison = data;
      this.state.showComparison = true;
      renderGaStatus(status, this.state.scene, data, this.state.inspection);
      renderGaHistory(document.getElementById('dtw-ga-history'), this.state.scene, data, this.state.inspection);
      setStatusStrip('ga', 'SIMULATED COMPARISON AVAILABLE — NOT LIVE DISPATCH');
      this.setStage('ga');
      this.logEvent('Simulated GA comparison rendered');
    } catch (error) {
      if (status) status.textContent = display(error && error.message, 'Scheduler comparison failed.');
    } finally {
      if (button) button.disabled = false;
    }
  }

  animateGaDecisions() {
    if (!this.state.inspection) return;
    this.scene.clearPackets();
    (this.state.inspection.dataset_scheduling || []).slice(0, 6).forEach(function (decision, index) {
      var destination = display(decision.selected_destination, 'UNASSIGNED');
      var blocked = destination === 'UNASSIGNED' || decision.result === 'BLOCKED';
      this.scene.addPacket(
        'DATASET_DECISION:' + decision.task_id,
        'DESTINATION:' + destination,
        {
          state: blocked ? 'BLOCKED' : 'PROPOSED',
          color: blocked ? 0xfb7185 : 0xf59e0b,
          label: display(decision.file_name, 'dataset file') + ' → ' + destination,
          detail: {
            transfer_id: decision.task_id,
            label: display(decision.file_name, 'dataset file'),
            source: 'CENTRAL',
            destination: destination,
            state: display(decision.result, blocked ? 'BLOCKED' : 'PROPOSED'),
            privacy_policy: decision.privacy_policy,
            dataset_id: this.state.uploadId
          },
          onComplete: index === 0 ? function () {
            setStatusStrip('ga', 'DATASET DECISIONS ANIMATED — RECORDED STATE ONLY');
          } : null
        }
      );
    }, this);
  }

  runTransfer() {
    var transfers = (this.state.inspection && this.state.inspection.dataset_transfers) || [];
    if (!transfers.length) {
      renderTransferStatus(document.getElementById('dtw-transfer-status'), { transfers: [] });
      setStatusStrip('transfer', 'SELECT AN ANALYZED DATASET TO REPLAY ITS TRANSFERS');
      this.setStage('transfer');
      return;
    }
    renderTransferStatus(document.getElementById('dtw-transfer-status'), { transfers: transfers });
    this.setStage('transfer');
    this.scene.clearPackets();
    transfers.slice(0, 8).forEach(function (transfer, index) {
      var color = transfer.state === 'COMPLETED' ? 0x34d399 : transfer.state === 'BLOCKED' || transfer.state === 'FAILED' ? 0xfb7185 : 0xf59e0b;
      this.scene.addPacket('SOURCE:' + display(transfer.source, 'SOURCE NOT RECORDED'), 'DEST:' + display(transfer.destination, 'UNKNOWN'), {
        state: display(transfer.state, 'WAITING'),
        color: color,
        label: display(transfer.label, transfer.transfer_id),
        detail: {
          transfer_id: transfer.transfer_id,
          label: display(transfer.label, transfer.transfer_id),
          source: transfer.source,
          destination: transfer.destination,
          state: transfer.state,
          privacy_policy: transfer.privacy_policy,
          recorded_at: transfer.recorded_at,
          dataset_id: this.state.uploadId
        },
        onComplete: index === 0 ? function () {
          setStatusStrip('transfer', 'DATASET TRANSFER STATES REPLAYED — NO LIVE PROGRESS');
        } : null
      });
    }, this);
    setStatusStrip('transfer', transfers.length + ' DATASET TRANSFER RECORD(S)');
    this.logEvent('Replayed ' + transfers.length + ' dataset transfer record(s)');
  }

  attackScenario() {
    var select = document.getElementById('dtw-attack-scenario');
    var id = select ? select.value : 'UNAUTHORIZED_TASK_SUBMISSION';
    return ((this.state.scene && this.state.scene.simulation_catalog) || []).find(function (item) { return item.id === id; });
  }

  async runAttack(forcedScenario, forcedTarget) {
    if (!this.state.inspection) {
      var status = document.getElementById('dtw-attack-status');
      if (status) status.textContent = 'SELECT AN ANALYZED DATASET BEFORE RUNNING A SECURITY DEMONSTRATION';
      return;
    }
    var scenarioSelect = document.getElementById('dtw-attack-scenario');
    var targetSelect = document.getElementById('dtw-attack-target');
    var scenarioId = forcedScenario || (scenarioSelect ? scenarioSelect.value : 'UNAUTHORIZED_TASK_SUBMISSION');
    var targetId = forcedTarget || (targetSelect ? targetSelect.value : 'CENTRAL');
    var scenario = ((this.state.scene && this.state.scene.simulation_catalog) || []).find(function (item) { return item.id === scenarioId; });
    var button = document.getElementById('dtw-run-attack');
    if (button) button.disabled = true;
    var attackStatus = document.getElementById('dtw-attack-status');
    if (attackStatus) attackStatus.textContent = 'SIMULATED ATTACKER — running local simulation only';
    try {
      var result = await postForm(attackUrl(this.root), {
        resource_id: targetId,
        attack_type: scenarioId,
        severity: '0.5'
      });
      this.state.attack = result;
      renderAttackStatus(attackStatus, result, scenario, this.state.inspection);
      setStatusStrip('attacker', 'SIMULATED ATTACK — ENCRYPTION NOT VERIFIED');
      this.setStage('attacker');
      var attackGraph = buildAttackGraph(this.state.scene, result, scenario, this.state.inspection);
      this.scene.setView(attackGraph.nodes, attackGraph.links, { theme: 'dark', boundary: true });
      this.scene.addPacket('SIMULATED_ATTACKER', 'ATTACK_TARGET', {
        state: 'SIMULATED',
        color: 0xfb7185,
        label: 'SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY',
        detail: { transfer_id: 'SIMULATED', label: 'SIMULATED ATTACK', source: 'SIMULATED_ATTACKER', destination: targetId, state: 'SIMULATED', dataset_id: this.state.uploadId }
      });
      this.logEvent('Simulated threat executed for ' + display(this.state.inspection.report_id, 'selected dataset'));
      await delay(this.reducedMotion ? 100 : 700);
      await this.runDefense(result, scenario, attackGraph.targetId || targetId);
    } catch (error) {
      if (attackStatus) attackStatus.textContent = 'SIMULATED ATTACKER — ' + display(error && error.message, 'Simulation failed.') + ' · ENCRYPTION NOT VERIFIED';
    } finally {
      if (button) button.disabled = false;
    }
  }

  async runDefense(result, scenario, targetId) {
    var defense = {
      targetId: targetId,
      scenario: scenario,
      quarantine: null,
      security: null,
      schedule: null,
      proposals: [],
      status: 'DEFENSIVE RESPONSE PENDING'
    };
    try {
      if (this.root.dataset.mitigateUrl) {
        defense.quarantine = await postForm(this.root.dataset.mitigateUrl, { resource_id: targetId });
      }
      if (this.root.dataset.securityUrl) {
        defense.security = await getJSON(this.root.dataset.securityUrl);
      }
      if (this.root.dataset.scheduleUrl) {
        defense.schedule = await postForm(this.root.dataset.scheduleUrl, { population: 12, generations: 6 });
      }
      defense.status = 'QUARANTINE RECORDED · POLICY-COMPLIANT REASSESSMENT PROPOSED';
    } catch (error) {
      defense.status = 'DEFENSIVE RESPONSE PARTIAL — ' + display(error && error.message, 'Unknown error');
    }
    var decisions = (this.state.inspection && this.state.inspection.dataset_scheduling) || [];
    var source = decisions.find(function (decision) {
      return (decision.candidate_resources || []).length > 0;
    });
    defense.proposals = source ? (source.candidate_resources || []).filter(function (resource) {
      return resource !== targetId;
    }).slice(0, 3) : [];
    this.state.defense = defense;
    renderDefenseStatus(document.getElementById('dtw-defense-status'), defense, this.state.inspection);
    setStatusStrip('protection', defense.status + ' · ENCRYPTION NOT VERIFIED');
    var graph = buildAttackGraph(this.state.scene, result, scenario, this.state.inspection, defense);
    this.scene.setView(graph.nodes, graph.links, { theme: 'dark', boundary: true });
    var attackLink = this.scene.links.find(function (link) {
      return link.from === 'SIMULATED_ATTACKER' && link.to === 'ATTACK_TARGET';
    });
    var quarantineLink = this.scene.links.find(function (link) {
      return link.to === 'QUARANTINED:' + targetId;
    });
    var targetNode = this.scene.nodes.get('ATTACK_TARGET');
    var route = null;
    if (attackLink && quarantineLink && targetNode) {
      route = attackLink.path.concat([
        { x: targetNode.position.x, y: targetNode.position.y, z: targetNode.position.z }
      ], quarantineLink.path);
    }
    this.scene.addPacket('SIMULATED_ATTACKER', 'QUARANTINED:' + targetId, {
      state: 'ISOLATED',
      color: 0xa78bfa,
      route: route,
      label: 'Simulated isolation — ' + targetId,
      detail: { transfer_id: 'SIMULATED-ISOLATION', label: 'Simulated isolation', source: 'SIMULATED_ATTACKER', destination: targetId, state: 'ISOLATED', dataset_id: this.state.uploadId }
    });
    defense.proposals.forEach(function (resource, index) {
      this.scene.addPacket('DATASET_FILES', 'REASSESSMENT_PROPOSAL:' + resource, {
        state: 'PROPOSED',
        color: 0x34d399,
        label: 'Policy-compliant reassessment proposal',
        onComplete: index === 0 ? function () {
          setStatusStrip('protection', 'REASSESSMENT PROPOSED — NO LIVE DISPATCH');
        } : null
      });
    }, this);
    this.logEvent('Quarantine and reassessment visualization recorded');
  }

  async startDemo() {
    if (!this.state.selectedDataset || !this.state.inspection) {
      setUploadStatus('Upload or select an analyzed dataset before starting the workflow.');
      openUpload(true);
      return;
    }
    this.state.demo = true;
    this.state.paused = false;
    this.state.speed = Math.max(0.25, Number((document.getElementById('dtw-speed') || {}).value) || 1);
    this.state.demoIndex = 0;
    this.state.demoElapsed = 0;
    this.state.showComparison = false;
    this.state.demoToken += 1;
    this.scene.clearPackets();
    this.scene.setPaused(false);
    var token = this.state.demoToken;
    setUploadStatus(String(this.state.selectedDataset.execution_mode || '').toUpperCase() === 'SIMULATION'
      ? 'DEMONSTRATION MODE — SIMULATED DATA'
      : 'WORKFLOW PLAYBACK — RECORDED DATASET STATE');
    this.logEvent('PLAY DATASET WORKFLOW started');
    while (this.state.demo && token === this.state.demoToken && this.state.demoIndex < DEMO_STEPS.length) {
      var step = DEMO_STEPS[this.state.demoIndex];
      await this.executeDemoStep(step, this.state.demoIndex, token);
      if (!this.state.demo || token !== this.state.demoToken) return;
      if (await this.pauseAwareWait(950, token, step.label)) this.state.demoIndex += 1;
    }
    if (this.state.demo && token === this.state.demoToken) {
      this.state.demoIndex = DEMO_STEPS.length - 1;
      this.syncPlayback('Workflow complete');
    }
  }

  async executeDemoStep(step, index, token) {
    setStatusStrip('selected', 'STEP ' + String(index + 1).padStart(2, '0') + ' · ' + step.label);
    this.logEvent(step.label);
    this.syncPlayback(step.label);
    switch (step.action) {
      case 'upload':
        this.setStage('upload');
        openUpload(false);
        break;
      case 'extraction':
        this.setStage('extraction');
        this.focusFirst('DATASET_FILES', 'root');
        break;
      case 'dataset-tree':
        this.setStage('dataset-tree');
        this.rerenderTree();
        break;
      case 'analysis':
        this.setStage('analysis');
        this.focusFirst('root', 'folder:', 'file:');
        break;
      case 'allocation':
        this.setStage('allocation');
        await this.confirmAllocation();
        this.focusFirst('DATASET_ROOT', 'DESTINATION:');
        break;
      case 'ga':
        this.state.showComparison = false;
        this.setStage('ga');
        this.animateGaDecisions();
        this.focusFirst('CANDIDATE_ELIGIBLE:', 'DATASET_DECISION:', 'DESTINATION:');
        break;
      case 'transfer':
        this.runTransfer();
        this.focusFirst('TRANSFER:', 'DEST:');
        break;
      case 'storage':
        this.setStage('storage');
        this.focusFirst('DEST:', 'STORAGE:', 'MEC_STORAGE', 'CLOUD_STORAGE');
        break;
      case 'protection':
        this.setStage('protection');
        this.focusFirst('PROTECTION_POLICY', 'SECURITY_CORE', 'TRUSTED_BOUNDARY');
        break;
      case 'attacker':
        var scenarioNode = document.getElementById('dtw-attack-scenario');
        var targetNode = document.getElementById('dtw-attack-target');
        await this.runAttack(scenarioNode ? scenarioNode.value : 'UNAUTHORIZED_TASK_SUBMISSION', targetNode ? targetNode.value : 'CENTRAL');
        break;
      case 'results':
        this.setStage('results');
        renderFinalReport(document.getElementById('dtw-final-report'), this.state.scene, this.state.inspection, this.state.comparison);
        renderCapabilities(document.getElementById('dtw-capabilities'), this.state.scene, this.state.inspection, this.state.comparison);
        setStatusStrip('selected', 'WORKFLOW COMPLETE — SELECTED DATASET');
        setUploadStatus('WORKFLOW COMPLETE — ' + display(this.state.selectedDataset && this.state.selectedDataset.dataset_name, 'DATASET'));
        break;
      default:
        break;
    }
    if (token !== this.state.demoToken || !this.state.demo) return;
    updateViewportHead(this.scene.mode, this.scene.nodes.size, this.reducedMotion);
  }

  async pauseAwareWait(milliseconds, token, label) {
    var remaining = milliseconds / this.state.speed;
    while (remaining > 0) {
      if (!this.state.demo || token !== this.state.demoToken) return false;
      if (this.state.paused) { await delay(100); continue; }
      var slice = Math.min(remaining, 100);
      await delay(slice);
      this.state.demoElapsed += slice;
      this.syncPlayback(label);
      remaining -= slice;
    }
    return this.state.demo && token === this.state.demoToken;
  }

  focusFirst() {
    var candidates = Array.prototype.slice.call(arguments);
    var nodes = this.state.graph ? this.state.graph.nodes : [];
    for (var index = 0; index < candidates.length; index += 1) {
      var match = nodes.find(function (node) { return node.id.indexOf(candidates[index]) === 0 || node.id === candidates[index]; });
      if (match) { this.scene.focus(match.id); this.scene.select(match.id); return; }
    }
  }

  async manualDemoStep(direction) {
    await this.goToDemoStep(this.state.demoIndex + direction);
  }

  async goToDemoStep(index) {
    if (!this.state.selectedDataset || !this.state.inspection) {
      setUploadStatus('Select an analyzed dataset before scrubbing the workflow.');
      openUpload(true);
      return;
    }
    this.stopDemo(false);
    var next = Math.max(0, Math.min(DEMO_STEPS.length - 1, Number(index) || 0));
    this.state.demoIndex = next;
    this.state.demo = true;
    this.state.demoToken += 1;
    var token = this.state.demoToken;
    await this.executeDemoStep(DEMO_STEPS[next], next, token);
    this.syncPlayback(DEMO_STEPS[next].label);
  }

  togglePause() {
    this.state.paused = !this.state.paused;
    this.scene.setPaused(this.state.paused);
    var button = document.getElementById('dtw-pause');
    if (button) {
      button.setAttribute('aria-pressed', String(this.state.paused));
      button.textContent = this.state.paused ? 'Resume' : 'Pause';
    }
    setUploadStatus(this.state.paused ? 'DEMONSTRATION PAUSED' : 'DEMONSTRATION RESUMED');
    this.syncPlayback();
  }

  stopDemo(announce) {
    if (!this.state.demo && announce === false) return;
    this.state.demo = false;
    this.state.paused = false;
    this.state.demoToken += 1;
    this.scene.setPaused(false);
    var button = document.getElementById('dtw-pause');
    if (button) { button.setAttribute('aria-pressed', 'false'); button.textContent = 'Pause'; }
    if (announce !== false) {
      setUploadStatus('DEMONSTRATION MODE EXITED');
      setStatusStrip('selected', 'No node selected');
      this.logEvent('Workflow playback stopped');
    }
    this.syncPlayback('Workflow stopped');
  }
}
