import { display, formatBytes } from './api_client.js';
import { TOPOLOGY } from './topology.js';

const TIER_NODES = [
  { destinationId: 'LOCAL_STORAGE', label: 'Local Storage', tierKey: 'LOCAL', color: 0x22d3ee, position: { x: -12, y: 0, z: 0 }, shape: 'storage' },
  { destinationId: 'MEC_STORAGE', label: 'MEC Storage', tierKey: 'MEC', color: 0x34d399, position: { x: 0, y: 0, z: -12 }, shape: 'storage' },
  { destinationId: 'CLOUD_STORAGE', label: 'Cloud Storage', tierKey: 'CLOUD', color: 0x60a5fa, position: { x: 12, y: 0, z: 0 }, shape: 'cloud' }
];

const MAX_FILE_NODES_PER_TIER = 18;

function section(title, rows) {
  return { title: title, rows: rows };
}

function fileRows(files, limit) {
  return files.slice(0, limit).map(function (file) {
    return [
      display(file.file_name, 'Unknown'),
      formatBytes(file.size_bytes) + ' · ' + display(file.format, 'Unknown') + ' · ' +
        display(file.partition_id, 'Unknown') + ' · ' + display(file.status, 'Unknown')
    ];
  });
}

export function buildTierGraph(allocation) {
  var nodes = [];
  var links = [];
  var dataset = (allocation && allocation.dataset) || null;
  var tiers = (allocation && allocation.tiers) || {};
  var mecDevices = (allocation && allocation.mec_devices) || [];

  nodes.push({
    id: 'DATASET_ROOT',
    label: display(dataset && dataset.dataset_name, 'No dataset selected'),
    type: 'dataset-root',
    hoverType: 'dataset-root',
    resourceId: dataset ? dataset.dataset_id : 'DATASET_ROOT',
    shape: 'folder',
    status: 'online',
    color: 0x34d399,
    size: 1.05,
    position: { x: 0, y: 5, z: 7 },
    meta: {
      kicker: 'SELECTED DATASET',
      sections: [section('Dataset Information', [
        ['Dataset', display(dataset && dataset.dataset_name, 'None selected')],
        ['Dataset ID', display(dataset && dataset.dataset_id, 'Unknown')],
        ['Original ZIP', display(dataset && dataset.file_name, 'Unknown')],
        ['Original ZIP size', dataset && dataset.original_zip_bytes ? formatBytes(dataset.original_zip_bytes) : 'Unknown'],
        ['Extracted size', dataset ? formatBytes(dataset.extracted_bytes) : 'Unknown'],
        ['Processing status', display(dataset && dataset.status, 'Unknown')],
        ['Placement', dataset ? (filesStored(allocation) ? 'STORED FILES LISTED PER TIER' : 'NO DATA ALLOCATED') : 'NO DATA ALLOCATED']
      ])]
    }
  });

  nodes.push({
    id: 'CENTRAL',
    label: 'SecureDT Central Server',
    type: 'server',
    hoverType: 'central-server',
    resourceId: 'CENTRAL',
    shape: 'server',
    status: 'online',
    color: 0x38bdf8,
    size: 1.15,
    position: { x: 0, y: 1.5, z: 0 },
    meta: {
      kicker: 'CONTROL PLANE',
      sections: [section('Central Server', [
        ['System name', 'SecureDT Central Server'],
        ['Resource ID', 'CENTRAL'],
        ['Selected dataset', display(dataset && dataset.dataset_name, 'None selected')],
        ['Dataset ID', display(dataset && dataset.dataset_id, 'Unknown')],
        ['Note', 'Hover a storage node or file node for its recorded allocation.']
      ])]
    }
  });
  links.push({ from: 'DATASET_ROOT', to: 'CENTRAL', color: 0x34d399, opacity: 0.8, label: 'Selected dataset' });

  TIER_NODES.forEach(function (tierNode) {
    var tier = tiers[tierNode.destinationId] || {};
    var tierFiles = tier.files || [];
    var isEmulator = !!tier.is_emulator;
    var label = tierNode.label + (isEmulator ? ' (EMULATOR)' : '');
    if (tierNode.destinationId === 'MEC_STORAGE' && isEmulator && label.indexOf('EMULATOR') === -1) label += ' — MEC EMULATOR';
    var rows = [
      ['System name', display(tier.name, tierNode.label)],
      ['Storage type', display(tier.storage_type, tierNode.tierKey)],
      ['Resource ID', tierNode.destinationId],
      ['Provider / backend', display(tier.provider, 'Unknown')],
      ['Connection', display(tier.connection_status, 'Unknown')],
      ['Hostname', display(tier.hostname, 'Unknown')],
      ['Capacity', tier.capacity_bytes ? formatBytes(tier.capacity_bytes) : 'Unknown'],
      ['Used', tier.used_bytes !== null && tier.used_bytes !== undefined ? formatBytes(tier.used_bytes) : 'Unknown'],
      ['Available', tier.free_bytes !== null && tier.free_bytes !== undefined ? formatBytes(tier.free_bytes) : 'Unknown'],
      ['Max privacy tier', display(tier.privacy_tier_allowed, 'Unknown')],
      ['Selected dataset', display(dataset && dataset.dataset_name, 'None selected')],
      ['Partitions', (tier.partitions || []).join(', ') || 'Unknown'],
      ['File types', (tier.formats || []).join(', ') || 'Unknown']
    ];
    var sections = [section(tierNode.label + ' Information', rows)];
    if (tierFiles.length) {
      sections.push(section('Stored Files (selected dataset)', fileRows(tierFiles, MAX_FILE_NODES_PER_TIER)));
    } else {
      sections.push(section('Stored Files (selected dataset)', [['Allocation', 'NO DATA ALLOCATED']]));
    }
    nodes.push({
      id: tierNode.destinationId,
      label: label,
      type: 'storage',
      hoverType: 'storage',
      resourceId: tierNode.destinationId,
      shape: tierNode.shape,
      status: tier.is_active || tierFiles.length ? 'online' : 'offline',
      color: tierFiles.length ? tierNode.color : 0x64748b,
      size: 1.15,
      position: Object.assign({}, tierNode.position),
      meta: { kicker: 'STORAGE TIER · ' + tierNode.tierKey, badge: isEmulator ? 'EMULATOR' : null, sections: sections }
    });
    links.push({
      from: 'CENTRAL', to: tierNode.destinationId,
      color: tierFiles.length ? tierNode.color : 0x426996,
      opacity: tierFiles.length ? 0.85 : 0.4,
      label: tierFiles.length ? 'Recorded placement' : 'Topology — no data allocated'
    });

    if (!tierFiles.length) {
      var emptyId = 'EMPTY:' + tierNode.destinationId;
      nodes.push({
        id: emptyId,
        label: 'NO DATA ALLOCATED',
        type: 'tier-empty',
        hoverType: 'tier-empty',
        resourceId: tierNode.destinationId,
        shape: 'box',
        status: 'offline',
        color: 0x64748b,
        size: 0.55,
        position: { x: tierNode.position.x, y: 1.9, z: tierNode.position.z + 2.6 },
        meta: {
          kicker: 'NO DATA ALLOCATED',
          sections: [section('Allocation', [
            ['Storage', display(tier.name, tierNode.label)],
            ['Resource ID', tierNode.destinationId],
            ['Selected dataset', display(dataset && dataset.dataset_name, 'None selected')],
            ['Result', 'NO DATA ALLOCATED — the scheduler placed no files from this dataset here.']
          ])]
        }
      });
      links.push({ from: tierNode.destinationId, to: emptyId, color: 0x64748b, opacity: 0.5 });
      return;
    }

    tierFiles.slice(0, MAX_FILE_NODES_PER_TIER).forEach(function (file, index) {
      var fileId = 'TIERFILE:' + tierNode.destinationId + ':' + index;
      var col = index % 6;
      var row = Math.floor(index / 6);
      var forward = tierNode.destinationId === 'MEC_STORAGE' ? { x: 2.4, z: 0 } : { x: 0, z: 2.4 };
      nodes.push({
        id: fileId,
        label: display(file.file_name, 'Unknown'),
        type: 'tier-file',
        hoverType: 'file',
        resourceId: tierNode.destinationId,
        shape: 'file',
        status: file.status === 'STORED' ? 'online' : file.status === 'FAILED' || file.status === 'BLOCKED' ? 'blocked' : 'pending',
        color: file.status === 'STORED' ? tierNode.color : file.status === 'FAILED' || file.status === 'BLOCKED' ? 0xfb7185 : 0xf59e0b,
        size: 0.5,
        position: {
          x: tierNode.position.x + forward.x + (col - 2.5) * 0.95,
          y: 1.5 + row * 0.4,
          z: tierNode.position.z + forward.z + (row - 1) * 0.95 + (tierNode.destinationId === 'MEC_STORAGE' ? (col - 2.5) * 0.0 : 0)
        },
        fileData: file,
        meta: {
          kicker: 'STORED FILE',
          sections: [section('File Information', [
            ['File name', display(file.file_name, 'Unknown')],
            ['Relative path', display(file.relative_path, 'Unknown')],
            ['Dataset ID', display(dataset && dataset.dataset_id, 'Unknown')],
            ['File type', display(file.format, 'Unknown')],
            ['Size', formatBytes(file.size_bytes)],
            ['Assigned tier', tierNode.destinationId],
            ['Resource ID', tierNode.destinationId],
            ['Partition ID', display(file.partition_id, 'Unknown')],
            ['Storage key', display(file.storage_key, 'Unknown')],
            ['Placement status', display(file.status, 'Unknown')],
            ['Integrity', display(file.integrity_status, 'Unknown')],
            ['Privacy policy', display(file.privacy_policy, 'Unknown')]
          ])]
        }
      });
      links.push({ from: tierNode.destinationId, to: fileId, color: tierNode.color, opacity: 0.65 });
    });
  });

  mecDevices.forEach(function (device, index) {
    var angle = (index / Math.max(1, mecDevices.length)) * Math.PI * 2;
    var anchor = TIER_NODES[1].position;
    var nodeId = device.device_id;
    nodes.push({
      id: nodeId,
      label: display(device.device_id, 'MEC') + (device.is_emulator ? ' — MEC EMULATOR' : ''),
      type: 'mec-device',
      hoverType: 'mec',
      resourceId: device.device_id,
      shape: 'sphere',
      status: device.is_connected || device.connection_state === 'ONLINE' ? 'online' : 'offline',
      color: device.is_connected ? 0x34d399 : 0x64748b,
      size: 0.8,
      position: {
        x: anchor.x + Math.cos(angle) * 3.4,
        y: 2.2,
        z: anchor.z + Math.sin(angle) * 3.4
      },
      meta: {
        kicker: device.is_emulator ? 'MEC EMULATOR' : 'MEC DEVICE',
        sections: [section('MEC Device Information', [
          ['MEC name', display(device.name, device.device_id)],
          ['System name', display(device.system_name, 'Unknown')],
          ['Resource ID', device.device_id],
          ['Storage type', 'EDGE / MEC'],
          ['Hostname', display(device.hostname, 'Unknown')],
          ['Agent version', display(device.agent_version, 'Unknown')],
          ['Connection', display(device.connection_state, 'Unknown')],
          ['CPU utilization', device.cpu_utilization !== null && device.cpu_utilization !== undefined ? device.cpu_utilization + '%' : 'Unknown'],
          ['Memory utilization', device.memory_utilization !== null && device.memory_utilization !== undefined ? device.memory_utilization + '%' : 'Unknown'],
          ['Latency', device.network_latency_ms !== null && device.network_latency_ms !== undefined ? device.network_latency_ms + ' ms' : 'Unknown'],
          ['Last heartbeat', display(device.last_heartbeat, 'Unknown')],
          ['Note', 'MEC files are recorded at the shared MEC_STORAGE tier node.']
        ])]
      }
    });
    links.push({ from: 'CENTRAL', to: nodeId, color: 0x34d399, opacity: 0.55, label: 'MEC connection' });
    links.push({ from: nodeId, to: 'MEC_STORAGE', color: 0x34d399, opacity: 0.45 });
  });

  nodes.push({
    id: 'ATTACKER',
    label: 'Simulated Attacker',
    type: 'attacker',
    hoverType: 'attacker',
    resourceId: 'ATTACKER',
    shape: 'attacker',
    status: 'offline',
    color: 0xfb7185,
    size: 0.95,
    position: Object.assign({}, TOPOLOGY.attacker.position),
    meta: {
      kicker: 'SIMULATED ATTACKER',
      badge: 'SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY',
      sections: [section('Simulated Attacker', [
        ['Module', 'Simulated Attacker'],
        ['Status', 'SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY'],
        ['Note', 'Use the Protection stage to run a labeled simulation against a recorded target.']
      ])]
    }
  });

  return { nodes: nodes, links: links };
}

function filesStored(allocation) {
  return !!((allocation && allocation.files) || []).length;
}

function tierLine(tierData, label) {
  var files = (tierData && tierData.files) || [];
  if (!files.length) return label + ': NO DATA ALLOCATED';
  var names = files.map(function (file) {
    return display(file.file_name, 'Unknown') + ' (' + display(file.format, 'Unknown') + ', ' +
      formatBytes(file.size_bytes) + ', ' + display(file.partition_id, 'Unknown') + ', ' +
      display(file.status, 'Unknown') + ')';
  });
  return label + ' — ' + display(tierData.name, label) + ': ' + names.join('; ');
}

export function renderTierSummary(allocation) {
  var targets = document.querySelectorAll('.dtw-tier-summary');
  if (!targets.length) return;
  var dataset = allocation && allocation.dataset;
  var tiers = (allocation && allocation.tiers) || {};
  var lines = [];
  if (!dataset) {
    lines.push('No dataset selected. Upload and process a dataset to see its actual three-tier allocation.');
  } else {
    lines.push('Dataset: ' + display(dataset.dataset_name, 'Unknown') + ' (' + display(dataset.dataset_id, 'Unknown') + ')');
    lines.push(tierLine(tiers.LOCAL_STORAGE, 'LOCAL STORAGE'));
    lines.push(tierLine(tiers.MEC_STORAGE, 'MEC STORAGE'));
    lines.push(tierLine(tiers.CLOUD_STORAGE, 'CLOUD STORAGE'));
    var unassigned = (allocation && allocation.unassigned_files) || [];
    if (unassigned.length) {
      lines.push('UNASSIGNED: ' + unassigned.map(function (f) { return f.file_name; }).join('; '));
    }
    var scheduling = ((allocation && allocation.scheduling) || {}).files || [];
    if (scheduling.length) {
      lines.push('Scheduling decisions (recorded):');
      scheduling.slice(0, 12).forEach(function (entry) {
        lines.push('  ' + display(entry.file_name, 'Unknown') + ' [' + display(entry.privacy_policy, 'Unknown') + '] → ' +
          display(entry.selected_destination, 'UNASSIGNED') + ' (' + display(entry.result, 'Unknown') + ')');
      });
      if (scheduling.length > 12) lines.push('  …and ' + (scheduling.length - 12) + ' more recorded decisions (see GA Scheduling stage).');
    }
  }
  Array.prototype.forEach.call(targets, function (target) {
    target.textContent = '';
    lines.forEach(function (line) {
      var div = document.createElement('div');
      div.className = 'dtw-tier-summary-line';
      div.textContent = line;
      target.appendChild(div);
    });
  });
}
