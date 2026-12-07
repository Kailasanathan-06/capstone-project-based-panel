export const TOPOLOGY = {
  central: { position: { x: 0, y: 0, z: 0 } },
  local: { position: { x: -9, y: 0, z: 0 } },
  mec: { position: { x: 0, y: 0, z: -9 } },
  cloud: { position: { x: 9, y: 0, z: 0 } },
  attacker: { position: { x: 0, y: 3, z: 18 } },
  dataset: { position: { x: -5, y: -4, z: 5 } },
  security: { position: { x: 0, y: 2, z: 0 } },
  boundary: {
    min: { x: -13, y: -7, z: -12 },
    max: { x: 13, y: 9, z: 13 }
  },
  preferredLinkLength: 16
};

const ID_POSITIONS = {
  CENTRAL: TOPOLOGY.central.position,
  LOCAL: TOPOLOGY.local.position,
  LOCAL_STORAGE: TOPOLOGY.local.position,
  MEC_STORAGE: TOPOLOGY.mec.position,
  MEC: TOPOLOGY.mec.position,
  CLOUD: TOPOLOGY.cloud.position,
  CLOUD_STORAGE: TOPOLOGY.cloud.position,
  ATTACKER: TOPOLOGY.attacker.position,
  SIMULATED_ATTACKER: TOPOLOGY.attacker.position,
  DATASET_FILES: TOPOLOGY.dataset.position,
  SECURITY_CORE: TOPOLOGY.security.position,
  PROTECTED_DATA: TOPOLOGY.security.position
};

export function copyPosition(position) {
  return {
    x: Number(position && position.x) || 0,
    y: Number(position && position.y) || 0,
    z: Number(position && position.z) || 0
  };
}

export function positionForId(id) {
  var position = ID_POSITIONS[id];
  return position ? copyPosition(position) : null;
}

export function canonicalPosition(node) {
  if (!node) return null;
  return positionForId(node.id);
}

export function mecDevicePosition(index, count) {
  var total = Math.max(1, count || 1);
  var angle = (index / total) * Math.PI * 1.5 - Math.PI * 0.75;
  var row = Math.floor(index / 6);
  return {
    x: TOPOLOGY.mec.position.x + Math.cos(angle) * (3.3 + row * 0.6),
    y: TOPOLOGY.mec.position.y + 0.7 + row * 1.4,
    z: TOPOLOGY.mec.position.z + Math.sin(angle) * 2.4 + row * 0.8
  };
}

export function clientPosition(index, count, anchor) {
  if (anchor) {
    return {
      x: anchor.x + 1.6,
      y: anchor.y - 1.4,
      z: anchor.z + 2.2
    };
  }
  var total = Math.max(1, count || 1);
  return {
    x: (index - (total - 1) / 2) * 1.7,
    y: -2.2,
    z: 3.6
  };
}

export function positionForKnownTarget(id) {
  return positionForId(id) || TOPOLOGY.central.position;
}

export function positionForTarget(id, data) {
  var known = positionForId(id);
  if (known) return known;
  var resources = (data && data.resources) || [];
  var index = resources.findIndex(function (resource) { return resource.resource_id === id; });
  if (index !== -1) return mecDevicePosition(index, resources.length);
  var mecDevices = (((data && data.mec_devices) || []).filter(function (device) {
    return device.connection_state === 'CONNECTED';
  }));
  index = mecDevices.findIndex(function (device) { return device.device_id === id; });
  if (index !== -1) return mecDevicePosition(index, mecDevices.length);
  var clients = (data && data.client_devices) || [];
  index = clients.findIndex(function (client) { return client.client_id === id; });
  if (index !== -1) return clientPosition(index, clients.length, null);
  return copyPosition(TOPOLOGY.central.position);
}

function edgeKey(from, to) {
  return [from, to].sort().join('::');
}

function edgeDistance(from, to) {
  var dx = from.x - to.x;
  var dy = from.y - to.y;
  var dz = from.z - to.z;
  return Math.sqrt(dx * dx + dy * dy + dz * dz);
}

function isDevelopment() {
  return !!(window.location && /^(localhost|127\.0\.0\.1)$/.test(window.location.hostname));
}

export function buildEdges(nodes, edges) {
  var positions = new Map();
  var types = new Map();
  var seen = new Set();
  var links = [];
  (nodes || []).forEach(function (node) {
    positions.set(node.id, node.position || { x: 0, y: 0, z: 0 });
    types.set(node.id, node.type);
  });
  (edges || []).forEach(function (edge) {
    if (!edge || !positions.has(edge.from) || !positions.has(edge.to) || edge.from === edge.to) return;
    var key = edge.key || edgeKey(edge.from, edge.to);
    if (seen.has(key)) return;
    seen.add(key);
    links.push({
      from: edge.from,
      to: edge.to,
      color: edge.color,
      opacity: edge.opacity,
      label: edge.label,
      status: edge.status || 'normal',
      curve: edge.curve || 0
    });
    var external = types.get(edge.from) === 'attacker' || types.get(edge.to) === 'attacker';
    if (isDevelopment() && !external) {
      var distance = edgeDistance(positions.get(edge.from), positions.get(edge.to));
      if (!isFinite(distance) || distance < 0.01) console.warn('Digital Twin link has invalid length', edge);
      else if (distance > TOPOLOGY.preferredLinkLength) console.warn('Digital Twin link exceeds preferred length', edge, distance);
    }
  });
  return links;
}

export function validateTopology(nodes, links) {
  if (!isDevelopment() || !console.warn) return { valid: true, issues: [] };
  var ids = new Set();
  var issues = [];
  var degree = new Map();
  (nodes || []).forEach(function (node) {
    if (ids.has(node.id)) issues.push('Duplicate node id: ' + node.id);
    ids.add(node.id);
    degree.set(node.id, 0);
  });
  (links || []).forEach(function (link) {
    if (!ids.has(link.from) || !ids.has(link.to)) issues.push('Link references missing node: ' + link.from + ' -> ' + link.to);
    if (ids.has(link.from)) degree.set(link.from, (degree.get(link.from) || 0) + 1);
    if (ids.has(link.to)) degree.set(link.to, (degree.get(link.to) || 0) + 1);
  });
  (nodes || []).forEach(function (node) {
    var connected = degree.get(node.id) || 0;
    if ((node.type === 'server' || node.type === 'storage' || node.type === 'mec' || node.type === 'device') && connected === 0) {
      issues.push('Orphaned resource node: ' + node.id);
    }
  });
  issues.forEach(function (issue) { console.warn('Digital Twin topology validation:', issue); });
  return { valid: issues.length === 0, issues: issues };
}
