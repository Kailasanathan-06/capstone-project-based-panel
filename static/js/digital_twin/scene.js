import { TOPOLOGY, canonicalPosition, buildEdges, validateTopology } from './topology.js';

const SHAPE_GEOMETRY = {
  server: 'box',
  storage: 'cylinder',
  device: 'sphere',
  attacker: 'cone',
  folder: 'octahedron',
  file: 'box',
  checkpoint: 'torus',
  cloud: 'sphere',
  partition: 'octahedron',
  task: 'box',
  packet: 'sphere'
};

export class TwinScene {
  constructor(options) {
    this.root = options.root;
    this.canvas = options.canvas;
    this.viewport = options.viewport;
    this.labelLayer = options.labelLayer;
    this.onSelect = options.onSelect || function () {};
    this.onHover = options.onHover || function () {};
    this.onSelectObject = options.onSelectObject || null;
    this.nodes = new Map();
    this.links = [];
    this.currentNodes = [];
    this.packets = [];
    this.selectedId = null;
    this.labelsVisible = true;
    this.linksVisible = true;
    this.reducedMotion = false;
    this.paused = false;
    this.theme = 'dark';
    this.cameraState = { theta: 0.68, phi: 1.1, radius: 26, target: { x: 0, y: 0, z: 0 } };
    this.pointer = null;
    this.geometryCache = new Map();
    this.materialCache = new Map();
    this.frame = 0;
    this.needsRender = true;
    this.mode = '2d';
    this.boundary = null;
    this.boundary2d = false;
    this.cameraTween = null;

    this.initializeBackend();
    this.bindEvents();
    this.resize();
    this.loop();
  }

  initializeBackend() {
    var THREE = window.THREE;
    var supportsWebGL = false;
    try {
      var probe = document.createElement('canvas');
      supportsWebGL = !!(probe.getContext('webgl') || probe.getContext('experimental-webgl'));
    } catch (error) {
      supportsWebGL = false;
    }
    if (THREE && supportsWebGL) {
      try {
        this.THREE = THREE;
        this.scene = new THREE.Scene();
        this.camera = new THREE.PerspectiveCamera(48, 1, 0.1, 500);
        this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true });
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
        this.world = new THREE.Group();
        this.scene.add(this.world);
        this.scene.add(new THREE.AmbientLight(0x9fb6d4, 0.85));
        var key = new THREE.DirectionalLight(0xffffff, 1.05);
        key.position.set(8, 14, 10);
        this.scene.add(key);
        var rim = new THREE.DirectionalLight(0x38bdf8, 0.55);
        rim.position.set(-12, 6, -10);
        this.scene.add(rim);
        this.grid = new THREE.GridHelper(30, 15, 0x1d3c60, 0x10213a);
        this.grid.material.transparent = true;
        this.grid.material.opacity = 0.45;
        this.scene.add(this.grid);
        this.raycaster = new THREE.Raycaster();
        this.raycaster.params.Line.threshold = 0.45;
        this.hoverRing = new THREE.Mesh(
          this.geometry('torus', 1.5),
          new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.95 })
        );
        this.hoverRing.rotation.x = Math.PI / 2;
        this.hoverRing.visible = false;
        this.scene.add(this.hoverRing);
        this.selectionRing = new THREE.Mesh(
          this.geometry('torus', 1.35),
          new THREE.MeshBasicMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.9 })
        );
        this.selectionRing.rotation.x = Math.PI / 2;
        this.selectionRing.visible = false;
        this.scene.add(this.selectionRing);
        this.mode = 'webgl';
        this.updateCamera();
        return;
      } catch (error) {
        this.mode = '2d';
      }
    }
    this.context = this.canvas.getContext('2d');
    this.mode = '2d';
  }

  geometry(shape, size) {
    var THREE = this.THREE;
    var multiplier = size || 1;
    var key = String(shape) + ':' + multiplier.toFixed(2);
    if (this.geometryCache.has(key)) return this.geometryCache.get(key);
    var geometry;
    switch (shape) {
      case 'cylinder': geometry = new THREE.CylinderGeometry(0.9 * multiplier, 0.9 * multiplier, 1.3 * multiplier, 6); break;
      case 'sphere': geometry = new THREE.SphereGeometry(0.75 * multiplier, 14, 10); break;
      case 'cone': geometry = new THREE.ConeGeometry(0.95 * multiplier, 1.8 * multiplier, 4); break;
      case 'octahedron': geometry = new THREE.OctahedronGeometry(0.9 * multiplier); break;
      case 'torus': geometry = new THREE.TorusGeometry(0.85 * multiplier, 0.09 * multiplier, 8, 24); break;
      default: geometry = new THREE.BoxGeometry(1.5 * multiplier, 1.5 * multiplier, 1.2 * multiplier);
    }
    this.geometryCache.set(key, geometry);
    return geometry;
  }

  material(color, opacity) {
    var value = Number(color) || 0x38bdf8;
    var alpha = opacity === undefined ? 1 : opacity;
    var key = value + ':' + alpha.toFixed(2);
    if (this.materialCache.has(key)) return this.materialCache.get(key);
    var material = new this.THREE.MeshStandardMaterial({
      color: value,
      emissive: value,
      emissiveIntensity: 0.16,
      roughness: 0.55,
      metalness: 0.18,
      transparent: alpha < 1,
      opacity: alpha
    });
    this.materialCache.set(key, material);
    return material;
  }

  tagObject(object, id, node) {
    if (!object) return object;
    var data = Object.assign({}, object.userData || {}, {
      nodeId: id,
      objectType: (node && (node.hoverType || node.type)) || 'node',
      resourceId: (node && node.resourceId) || id,
      interactive: true
    });
    object.userData = data;
    if (object.traverse) {
      var shared = data;
      object.traverse(function (child) { child.userData = Object.assign({}, shared, child.userData || {}); child.userData.nodeId = id; });
    } else {
      (object.children || []).forEach(function (child) { child.userData = Object.assign({}, data, child.userData || {}); });
    }
    return object;
  }

  createObject(shape, color, size, id) {
    var THREE = this.THREE;
    var material = this.material(color);
    var dark = this.material(0x0b1728);
    var group;
    var mesh;
    if (shape === 'rack' || shape === 'server') {
      group = new THREE.Group();
      group.add(new THREE.Mesh(this.geometry('box', size), material));
      for (var row = 0; row < 3; row += 1) {
        mesh = new THREE.Mesh(this.geometry('box', 0.34 * size), dark);
        mesh.position.set(0, (row - 1) * 0.38 * size, 0.62 * size);
        group.add(mesh);
      }
      return this.tagObject(group, id);
    }
    if (shape === 'cabinet' || shape === 'storage') {
      group = new THREE.Group();
      group.add(new THREE.Mesh(this.geometry('cylinder', size), material));
      for (var disk = 0; disk < 3; disk += 1) {
        mesh = new THREE.Mesh(this.geometry('box', 0.16 * size), dark);
        mesh.position.set(0, (disk - 1) * 0.28 * size, 0.78 * size);
        group.add(mesh);
      }
      return this.tagObject(group, id);
    }
    if (shape === 'cloud') {
      group = new THREE.Group();
      [[-0.6, 0, 0], [0, 0.25, 0], [0.6, 0, 0], [0, -0.2, 0.3]].forEach(function (offset) {
        var puff = new THREE.Mesh(this.geometry('sphere', 0.62 * size), material);
        puff.position.set(offset[0] * size, offset[1] * size, offset[2] * size);
        group.add(puff);
      }, this);
      return this.tagObject(group, id);
    }
    if (shape === 'folder') {
      group = new THREE.Group();
      group.add(new THREE.Mesh(this.geometry('box', 0.9 * size), material));
      mesh = new THREE.Mesh(this.geometry('box', 0.45 * size), dark);
      mesh.position.set(0, 0.42 * size, 0);
      group.add(mesh);
      return this.tagObject(group, id);
    }
    if (shape === 'file') {
      group = new THREE.Group();
      mesh = new THREE.Mesh(this.geometry('box', 0.62 * size), material);
      mesh.scale.set(1.25, 1, 0.22);
      group.add(mesh);
      return this.tagObject(group, id);
    }
    if (shape === 'attacker') {
      group = new THREE.Group();
      group.add(new THREE.Mesh(this.geometry('cone', size), material));
      mesh = new THREE.Mesh(this.geometry('torus', 1.1 * size), dark);
      mesh.rotation.x = Math.PI / 2;
      mesh.position.y = -0.6 * size;
      group.add(mesh);
      return this.tagObject(group, id);
    }
    return this.tagObject(new THREE.Mesh(this.geometry(shape, size), material), id);
  }

  nodeRadius(record) {
    return Math.max(0.65, (Number(record.data.size) || 1) * 1.05);
  }

  connectionPoints(from, to, curve) {
    if (!from || !to) return null;
    var start;
    var end;
    if (this.mode === 'webgl' && from.object && to.object && this.world) {
      var THREE = this.THREE;
      this.world.updateMatrixWorld(true);
      start = new THREE.Vector3();
      end = new THREE.Vector3();
      from.object.getWorldPosition(start);
      to.object.getWorldPosition(end);
      start = { x: start.x, y: start.y, z: start.z };
      end = { x: end.x, y: end.y, z: end.z };
    } else {
      start = { x: from.position.x, y: from.position.y, z: from.position.z };
      end = { x: to.position.x, y: to.position.y, z: to.position.z };
    }
    var dx = end.x - start.x;
    var dy = end.y - start.y;
    var dz = end.z - start.z;
    var distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
    if (distance < 0.001) return { path: [start, end] };
    var ux = dx / distance;
    var uy = dy / distance;
    var uz = dz / distance;
    var startTrim = Math.min(distance * 0.35, this.nodeRadius(from));
    var endTrim = Math.min(distance * 0.35, this.nodeRadius(to));
    var trimmedStart = { x: start.x + ux * startTrim, y: start.y + uy * startTrim, z: start.z + uz * startTrim };
    var trimmedEnd = { x: end.x - ux * endTrim, y: end.y - uy * endTrim, z: end.z - uz * endTrim };
    if (!curve) return { path: [trimmedStart, trimmedEnd] };
    var bend = Math.min(distance * 0.18, Number(curve) || 0.9);
    var mid = {
      x: (trimmedStart.x + trimmedEnd.x) / 2 - uz * bend,
      y: (trimmedStart.y + trimmedEnd.y) / 2 + bend * 0.55,
      z: (trimmedStart.z + trimmedEnd.z) / 2 + ux * bend
    };
    var path = [];
    for (var step = 0; step <= 12; step += 1) {
      var t = step / 12;
      var inverse = 1 - t;
      path.push({
        x: inverse * inverse * trimmedStart.x + 2 * inverse * t * mid.x + t * t * trimmedEnd.x,
        y: inverse * inverse * trimmedStart.y + 2 * inverse * t * mid.y + t * t * trimmedEnd.y,
        z: inverse * inverse * trimmedStart.z + 2 * inverse * t * mid.z + t * t * trimmedEnd.z
      });
    }
    return { path: path };
  }

  linkGeometry(path) {
    var THREE = this.THREE;
    return new THREE.BufferGeometry().setFromPoints(path.map(function (point) {
      return new THREE.Vector3(point.x, point.y, point.z);
    }));
  }

  refreshLinks() {
    var self = this;
    this.links.forEach(function (record) {
      var from = self.nodes.get(record.from);
      var to = self.nodes.get(record.to);
      var connection = self.connectionPoints(from, to, record.data.curve);
      if (!connection) return;
      record.path = connection.path;
      if (self.mode === 'webgl' && record.object) {
        if (record.object.geometry) record.object.geometry.dispose();
        record.object.geometry = self.linkGeometry(record.path);
      }
    });
    this.needsRender = true;
  }

  setNodePosition(id, position) {
    var record = this.nodes.get(id);
    if (!record) return;
    record.position = { x: position.x, y: position.y, z: position.z };
    var current = this.currentNodes.find(function (node) { return node.id === id; });
    if (current) current.position = { x: position.x, y: position.y, z: position.z };
    if (this.mode === 'webgl' && record.object) record.object.position.set(record.position.x, record.position.y, record.position.z);
    if (this.selectedId === id && this.selectionRing) this.selectionRing.position.set(record.position.x, record.position.y, record.position.z);
    this.refreshLinks();
  }

  bindEvents() {
    var self = this;
    this.handleResize = function () { self.resize(); };
    window.addEventListener('resize', this.handleResize);
    if (window.ResizeObserver) {
      this.resizeObserver = new ResizeObserver(function () { self.resize(); });
      this.resizeObserver.observe(this.viewport);
    }

    this.canvas.addEventListener('pointerdown', function (event) {
      self.setHovered(null, null, null);
      self.canvas.setPointerCapture(event.pointerId);
      self.pointer = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        startX: event.clientX,
        startY: event.clientY,
        pan: event.shiftKey || event.button === 1 || event.button === 2,
        moved: false
      };
    });
    this.canvas.addEventListener('pointermove', function (event) {
      if (!self.pointer || self.pointer.id !== event.pointerId) {
        if (event.pointerType === 'touch') return;
        var now = performance.now();
        if (now - self.lastHoverAt < 45) return;
        self.lastHoverAt = now;
        var hoverPick = self.pickDetailed(event.clientX, event.clientY);
        self.setHovered(hoverPick, event.clientX, event.clientY);
        return;
      }
      var dx = event.clientX - self.pointer.x;
      var dy = event.clientY - self.pointer.y;
      if (Math.abs(event.clientX - self.pointer.startX) + Math.abs(event.clientY - self.pointer.startY) > 4) self.pointer.moved = true;
      self.pointer.x = event.clientX;
      self.pointer.y = event.clientY;
      if (self.mode === 'webgl') {
        if (self.pointer.pan) {
          var scale = self.cameraState.radius * 0.0016;
          self.cameraState.target.x -= dx * scale;
          self.cameraState.target.y += dy * scale;
        } else {
          self.cameraState.theta -= dx * 0.006;
          self.cameraState.phi = Math.max(0.22, Math.min(2.85, self.cameraState.phi - dy * 0.006));
        }
        self.updateCamera();
      } else {
        self.pan2d(dx, dy);
      }
      self.needsRender = true;
    });
    this.canvas.addEventListener('pointerup', function (event) {
      if (!self.pointer || self.pointer.id !== event.pointerId) return;
      if (!self.pointer.moved) {
        var hit = self.pickDetailed(event.clientX, event.clientY);
        if (hit && hit.kind === 'node') self.select(hit.node.id, { interaction: true });
        else if (hit && self.onSelectObject) self.onSelectObject(hit, { interaction: true });
      }
      self.pointer = null;
    });
    this.canvas.addEventListener('pointerleave', function () {
      self.setHovered(null, null, null);
    });
    this.canvas.addEventListener('contextmenu', function (event) { event.preventDefault(); });
    this.canvas.addEventListener('wheel', function (event) {
      event.preventDefault();
      self.zoom(event.deltaY > 0 ? 0.9 : 1.1);
    }, { passive: false });

    this.viewport.addEventListener('keydown', function (event) {
      if (event.key === 'Tab') {
        event.preventDefault();
        self.cycleKeyboardNode(event.shiftKey ? -1 : 1);
        return;
      }
      if ((event.key === 'Enter' || event.key === ' ') && self.hoverPick && self.hoverPick.kind === 'node') {
        event.preventDefault();
        self.select(self.hoverPick.node.id, { interaction: true });
        return;
      }
      if (event.key === 'Escape') {
        self.setHovered(null, null, null);
        return;
      }
      var handled = true;
      if (event.key === 'ArrowLeft') { if (event.shiftKey) self.panTarget(-1, 0); else self.cameraState.theta += 0.1; }
      else if (event.key === 'ArrowRight') { if (event.shiftKey) self.panTarget(1, 0); else self.cameraState.theta -= 0.1; }
      else if (event.key === 'ArrowUp') { if (event.shiftKey) self.panTarget(0, 1); else self.cameraState.phi -= 0.1; }
      else if (event.key === 'ArrowDown') { if (event.shiftKey) self.panTarget(0, -1); else self.cameraState.phi += 0.1; }
      else if (event.key === '+' || event.key === '=') self.zoom(1.12);
      else if (event.key === '-' || event.key === '_') self.zoom(0.9);
      else if (event.key === 'Home') self.resetCamera();
      else handled = false;
      if (handled) {
        event.preventDefault();
        self.updateCamera();
        self.needsRender = true;
      }
    });
  }

  panTarget(directionX, directionY) {
    var amount = this.cameraState.radius * 0.05;
    this.cameraState.target.x += directionX * amount;
    this.cameraState.target.y += directionY * amount;
  }

  pan2d(dx, dy) {
    this.cameraState.target.x -= dx * 0.03;
    this.cameraState.target.y -= dy * 0.03;
    this.needsRender = true;
  }

  updateCamera() {
    if (this.mode !== 'webgl' || !this.camera) return;
    var state = this.cameraState;
    state.phi = Math.max(0.22, Math.min(2.85, state.phi));
    state.radius = Math.max(6, Math.min(140, state.radius));
    this.camera.position.set(
      state.target.x + state.radius * Math.sin(state.phi) * Math.sin(state.theta),
      state.target.y + state.radius * Math.cos(state.phi),
      state.target.z + state.radius * Math.sin(state.phi) * Math.cos(state.theta)
    );
    this.camera.lookAt(state.target.x, state.target.y, state.target.z);
    this.needsRender = true;
  }

  resize() {
    var rect = this.viewport.getBoundingClientRect();
    var width = Math.max(1, Math.floor(rect.width));
    var height = Math.max(1, Math.floor(rect.height));
    if (this.mode === 'webgl') {
      this.renderer.setSize(width, height, false);
      this.camera.aspect = width / height;
      this.camera.updateProjectionMatrix();
    } else if (this.context) {
      var ratio = Math.min(window.devicePixelRatio || 1, 1.75);
      this.canvas.width = Math.floor(width * ratio);
      this.canvas.height = Math.floor(height * ratio);
      this.canvas.style.width = width + 'px';
      this.canvas.style.height = height + 'px';
      this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
    }
    this.width = width;
    this.height = height;
    this.needsRender = true;
  }

  setTheme(theme) {
    this.theme = theme;
    if (this.grid) this.grid.visible = theme !== 'light';
    this.needsRender = true;
  }

  setBoundary(enabled) {
    this.boundary2d = !!enabled;
    if (this.mode !== 'webgl') return;
    if (this.boundary) {
      this.world.remove(this.boundary);
      this.boundary = null;
    }
    if (!enabled || !this.THREE) return;
    var THREE = this.THREE;
    var min = TOPOLOGY.boundary.min;
    var max = TOPOLOGY.boundary.max;
    var geometry = new THREE.BoxGeometry(max.x - min.x, max.y - min.y, max.z - min.z);
    var group = new THREE.Group();
    var fill = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
      color: 0x38bdf8, transparent: true, opacity: 0.025, side: THREE.BackSide, depthWrite: false
    }));
    fill.userData.boundaryFill = true;
    group.add(fill);
    var edges = new THREE.LineSegments(
      new THREE.EdgesGeometry(geometry),
      new THREE.LineBasicMaterial({ color: 0x2e6f9e, transparent: true, opacity: 0.35 })
    );
    edges.userData = { objectType: 'security-boundary', boundary: true, interactive: true };
    group.add(edges);
    group.position.set((min.x + max.x) / 2, (min.y + max.y) / 2, (min.z + max.z) / 2);
    this.boundary = group;
    this.world.add(group);
    this.needsRender = true;
  }

  clear() {
    this.clearHoverVisuals();
    this.hoverPick = null;
    this.keyboardIndex = -1;
    this.setBoundary(false);
    if (this.mode === 'webgl') {
      while (this.world.children.length) this.world.remove(this.world.children[0]);
      this.links.forEach(function (link) { if (link.object && link.object.geometry) link.object.geometry.dispose(); });
    }
    this.labelLayer.textContent = '';
    this.nodes.clear();
    this.links = [];
    this.currentNodes = [];
    this.packets = [];
    this.selectedId = null;
    if (this.selectionRing) this.selectionRing.visible = false;
    this.needsRender = true;
  }

  setView(nodes, links, options) {
    this.clear();
    var self = this;
    this.currentNodes = (nodes || []).map(function (node) {
      var copy = Object.assign({}, node);
      copy.position = canonicalPosition(node) || (node.position ? { x: node.position.x, y: node.position.y, z: node.position.z } : { x: 0, y: 0, z: 0 });
      return copy;
    });
    var layoutLinks = buildEdges(this.currentNodes, links || []);
    validateTopology(this.currentNodes, layoutLinks);
    this.currentNodes.forEach(function (node) { self.addNode(node); });
    layoutLinks.forEach(function (link) { self.addLink(link); });
    this.setTheme((options && options.theme) || 'dark');
    this.setBoundary(!!(options && options.boundary));
    if (options && options.fit !== false) this.fit(this.currentNodes);
    this.needsRender = true;
  }

  addNode(node) {
    var position = node.position || { x: 0, y: 0, z: 0 };
    var color = typeof node.color === 'number' ? node.color : 0x38bdf8;
    var size = node.size || 1;
    var record = { data: node, position: position, label: null, object: null, screen: null };

    if (this.mode === 'webgl') {
      var shape = SHAPE_GEOMETRY[node.shape] || 'box';
      var object = this.createObject(shape, color, size, node.id, node);
      this.tagObject(object, node.id, node);
      object.position.set(position.x, position.y, position.z);
      if (node.shape === 'checkpoint') object.rotation.x = Math.PI / 2;
      this.world.add(object);
      record.object = object;
    }

    var label = document.createElement('div');
    label.className = 'dtw-label';
    label.textContent = node.label || node.id;
    if (node.status === 'offline' || node.status === 'ISOLATED') label.classList.add('is-offline');
    if (node.type === 'attacker') label.classList.add('is-attacker');
    label.style.display = 'none';
    this.labelLayer.appendChild(label);
    record.label = label;
    this.nodes.set(node.id, record);
    return record;
  }

  addLink(link) {
    var from = this.nodes.get(link.from);
    var to = this.nodes.get(link.to);
    var connection = this.connectionPoints(from, to, link.curve);
    if (!connection) return;
    var record = { data: link, from: link.from, to: link.to, path: connection.path, object: null };
    if (this.mode === 'webgl') {
      var color = typeof link.color === 'number' ? link.color : 0x426996;
      var material = new this.THREE.LineBasicMaterial({ color: color, transparent: true, opacity: link.opacity || 0.65 });
      var line = new this.THREE.Line(this.linkGeometry(connection.path), material);
      line.userData = {
        objectType: 'connection',
        interactive: true,
        linkFrom: link.from,
        linkTo: link.to,
        linkLabel: link.label || '',
        linkStatus: link.status || 'normal'
      };
      record.object = line;
      record.linkKey = link.from + '->' + link.to;
      this.world.add(line);
    }
    this.links.push(record);
  }

  setLinksVisible(visible) {
    this.linksVisible = visible;
    this.links.forEach(function (link) { if (link.object) link.object.visible = visible; });
    this.needsRender = true;
  }

  setLabelsVisible(visible) {
    this.labelsVisible = visible;
    this.labelLayer.style.display = visible ? '' : 'none';
    this.needsRender = true;
  }

  setReducedMotion(reduced) {
    this.reducedMotion = reduced;
    this.needsRender = true;
  }

  setPaused(paused) {
    this.paused = paused;
    this.needsRender = true;
  }

  select(id, context) {
    var record = this.nodes.get(id);
    this.selectedId = record ? id : null;
    this.nodes.forEach(function (item) {
      if (item.label) item.label.classList.toggle('is-selected', item.data.id === id);
    });
    if (this.selectionRing) {
      this.selectionRing.visible = !!record;
      if (record) this.selectionRing.position.set(record.position.x, record.position.y, record.position.z);
    }
    this.needsRender = true;
    if (record) this.onSelect(record.data, context);
  }

  focus(id) {
    var record = this.nodes.get(id);
    if (!record) return;
    this.tweenCamera(
      { x: record.position.x, y: record.position.y, z: record.position.z },
      Math.min(this.cameraState.radius, 24)
    );
  }

  tweenCamera(target, radius) {
    if (this.reducedMotion) {
      this.cameraState.target = { x: target.x, y: target.y, z: target.z };
      this.cameraState.radius = radius;
    this.cameraTween = null;
    this.hoverPick = null;
    this.hoverRing = null;
    this.hoverLink = null;
    this.hoverLinkStyle = null;
    this.hoverPacket = null;
    this.keyboardIndex = -1;
    this.lastHoverAt = 0;
      this.updateCamera();
      return;
    }
    this.cameraTween = {
      from: {
        x: this.cameraState.target.x,
        y: this.cameraState.target.y,
        z: this.cameraState.target.z,
        radius: this.cameraState.radius
      },
      to: { x: target.x, y: target.y, z: target.z, radius: radius },
      start: performance.now(),
      duration: 420
    };
  }

  updateCameraTween() {
    if (!this.cameraTween) return;
    var tween = this.cameraTween;
    var progress = Math.min(1, (performance.now() - tween.start) / tween.duration);
    var eased = progress < 0.5 ? 4 * progress * progress * progress : 1 - Math.pow(-2 * progress + 2, 3) / 2;
    this.cameraState.target = {
      x: tween.from.x + (tween.to.x - tween.from.x) * eased,
      y: tween.from.y + (tween.to.y - tween.from.y) * eased,
      z: tween.from.z + (tween.to.z - tween.from.z) * eased
    };
    this.cameraState.radius = tween.from.radius + (tween.to.radius - tween.from.radius) * eased;
    this.updateCamera();
    if (progress >= 1) this.cameraTween = null;
  }

  fit(nodes) {
    if (!nodes || !nodes.length) return;
    var min = { x: Infinity, y: Infinity, z: Infinity };
    var max = { x: -Infinity, y: -Infinity, z: -Infinity };
    nodes.forEach(function (node) {
      var position = node.position || { x: 0, y: 0, z: 0 };
      min.x = Math.min(min.x, position.x); min.y = Math.min(min.y, position.y); min.z = Math.min(min.z, position.z);
      max.x = Math.max(max.x, position.x); max.y = Math.max(max.y, position.y); max.z = Math.max(max.z, position.z);
    });
    this.cameraState.target = {
      x: (min.x + max.x) / 2,
      y: (min.y + max.y) / 2,
      z: (min.z + max.z) / 2
    };
    var span = Math.max(max.x - min.x, max.y - min.y, max.z - min.z, 8);
    this.cameraState.radius = Math.max(16, Math.min(42, span * 1.7));
    this.updateCamera();
  }

  fitNetwork() {
    this.fit(this.currentNodes);
  }

  focusKnown(id) {
    var position = canonicalPosition({ id: id });
    if (!position) return false;
    this.tweenCamera(position, Math.min(this.cameraState.radius, 20));
    return true;
  }

  resetCamera() {
    var central = canonicalPosition({ id: 'CENTRAL' }) || { x: 0, y: 0, z: 0 };
    this.cameraState = { theta: 0.68, phi: 1.1, radius: 26, target: central };
    this.updateCamera();
  }

  zoom(factor) {
    this.cameraState.radius = Math.max(6, Math.min(140, this.cameraState.radius / factor));
    this.updateCamera();
  }

  addPacket(fromId, toId, options) {
    var from = this.nodes.get(fromId);
    var to = this.nodes.get(toId);
    if (!from || !to) return;
    var route = options && options.route;
    if (!route) {
      var match = this.links.find(function (link) {
        return (link.from === fromId && link.to === toId) || (link.from === toId && link.to === fromId);
      });
      if (match) route = match.from === fromId ? match.path : match.path.slice().reverse();
    }
    var connection = this.connectionPoints(from, to, 0);
    var path = route || (connection && connection.path) || [from.position, to.position];
    var self = this;
    var packet = {
      from: from.position,
      to: to.position,
      fromId: fromId,
      toId: toId,
      path: path.slice(),
      progress: 0,
      state: (options && options.state) || 'QUEUED',
      color: (options && options.color) || 0xf59e0b,
      label: options && options.label,
      detail: (options && options.detail) || null,
      object: null,
      onComplete: options && options.onComplete
    };
    if (this.mode === 'webgl') {
      packet.object = new this.THREE.Mesh(
        this.geometry('sphere', 0.36),
        this.material(packet.color, 1)
      );
      packet.object.userData = { objectType: 'packet', interactive: true, packetRef: packet };
      this.world.add(packet.object);
    }
    if (this.reducedMotion) {
      packet.progress = 0.5;
      this.positionPacket(packet);
      if (packet.onComplete) window.setTimeout(function () { packet.onComplete(); }, 0);
    }
    this.packets.push(packet);
    self.needsRender = true;
  }

  setPackets(packets) {
    this.clearPackets();
    var self = this;
    (packets || []).forEach(function (packet) {
      self.addPacket(packet.from, packet.to, packet);
    });
  }

  clearPackets() {
    this.packets.forEach(function (packet) {
      if (packet.object && packet.object.parent) packet.object.parent.remove(packet.object);
    });
    this.packets = [];
    this.needsRender = true;
  }

  positionPacket(packet) {
    var path = packet.path && packet.path.length > 1 ? packet.path : [packet.from, packet.to];
    var scaled = Math.min(0.999999, Math.max(0, packet.progress)) * (path.length - 1);
    var index = Math.floor(scaled);
    var fraction = scaled - index;
    var start = path[index];
    var end = path[Math.min(path.length - 1, index + 1)];
    var x = start.x + (end.x - start.x) * fraction;
    var y = start.y + (end.y - start.y) * fraction;
    var z = start.z + (end.z - start.z) * fraction;
    if (this.mode === 'webgl' && packet.object) packet.object.position.set(x, y, z);
    packet.screen = { x: x, y: y, z: z };
  }

  updatePackets() {
    if (this.paused || this.reducedMotion) return;
    var remaining = [];
    var self = this;
    this.packets.forEach(function (packet) {
      packet.progress += packet.state === 'TRANSFERRING' ? 0.014 : 0.009;
      self.positionPacket(packet);
      if (packet.progress < 1) {
        remaining.push(packet);
        return;
      }
      if (packet.object && packet.object.parent) packet.object.parent.remove(packet.object);
      if (packet.onComplete) packet.onComplete();
    });
    this.packets = remaining;
    if (this.packets.length) this.needsRender = true;
  }

  clearHoverVisuals() {
    if (this.hoverRing) this.hoverRing.visible = false;
    if (this.hoverLinkStyle && this.hoverLink && this.hoverLink.object && this.hoverLink.object.material) {
      this.hoverLink.object.material.color.setHex(this.hoverLinkStyle.color);
      this.hoverLink.object.material.opacity = this.hoverLinkStyle.opacity;
    }
    this.hoverLink = null;
    this.hoverLinkStyle = null;
    if (this.hoverPacket && this.hoverPacket.object) this.hoverPacket.object.scale.setScalar(1);
    this.hoverPacket = null;
    if (this.canvas) this.canvas.style.cursor = '';
  }

  setHovered(pick, clientX, clientY) {
    this.clearHoverVisuals();
    this.hoverPick = pick || null;
    if (pick && pick.kind === 'node' && pick.node) {
      var record = this.nodes.get(pick.node.id);
      if (record && this.hoverRing) {
        this.hoverRing.visible = true;
        var ringScale = Math.max(0.7, (Number(pick.node.size) || 1) * 1.15);
        this.hoverRing.scale.setScalar(ringScale);
        this.hoverRing.position.set(record.position.x, record.position.y, record.position.z);
      }
    } else if (pick && pick.kind === 'link' && pick.link && pick.link.object && pick.link.object.material) {
      this.hoverLink = pick.link;
      this.hoverLinkStyle = {
        color: pick.link.object.material.color.getHex(),
        opacity: pick.link.object.material.opacity
      };
      pick.link.object.material.color.setHex(0x22d3ee);
      pick.link.object.material.opacity = 1;
    } else if (pick && pick.kind === 'packet' && pick.packet && pick.packet.object) {
      this.hoverPacket = pick.packet;
      pick.packet.object.scale.setScalar(1.45);
    }
    if (pick) this.canvas.style.cursor = 'pointer';
    this.onHover(pick || null, clientX, clientY);
    if (pick) this.needsRender = true;
  }

  cycleKeyboardNode(direction) {
    if (!this.currentNodes.length) return;
    this.keyboardIndex = ((this.keyboardIndex + direction) % this.currentNodes.length + this.currentNodes.length) % this.currentNodes.length;
    var node = this.currentNodes[this.keyboardIndex];
    var record = this.nodes.get(node.id);
    var screen = null;
    if (record) {
      screen = this.mode === 'webgl' ? this.project(record.position) : this.project2d(record.position);
    }
    var pick = { kind: 'node', node: node, screen: screen, distance: 0 };
    this.setHovered(pick, null, null);
  }

  pickDetailed(clientX, clientY) {
    var rect = this.canvas.getBoundingClientRect();
    var relX = clientX - rect.left;
    var relY = clientY - rect.top;
    if (this.mode === 'webgl') {
      var pointer = new this.THREE.Vector2(
        (relX / Math.max(1, rect.width)) * 2 - 1,
        -(relY / Math.max(1, rect.height)) * 2 + 1
      );
      this.raycaster.setFromCamera(pointer, this.camera);
      var candidates = [];
      var meshes = [];
      this.nodes.forEach(function (node) { if (node.object) meshes.push(node.object); });
      var nodeHits = this.raycaster.intersectObjects(meshes, true);
      for (var i = 0; i < nodeHits.length; i += 1) {
        var nodeId = nodeHits[i].object.userData && nodeHits[i].object.userData.nodeId;
        if (nodeId && this.nodes.get(nodeId)) {
          candidates.push({ kind: 'node', node: this.nodes.get(nodeId).data, distance: nodeHits[i].distance, screen: this.project(this.nodes.get(nodeId).position) });
          break;
        }
      }
      var packetMeshes = this.packets.filter(function (p) { return p.object; }).map(function (p) { return p.object; });
      if (packetMeshes.length) {
        var packetHits = this.raycaster.intersectObjects(packetMeshes, false);
        if (packetHits.length && packetHits[0].object.userData.packetRef) {
          candidates.push({ kind: 'packet', packet: packetHits[0].object.userData.packetRef, distance: packetHits[0].distance });
        }
      }
      if (this.linksVisible) {
        var lineObjects = [];
        this.links.forEach(function (link) { if (link.object) lineObjects.push(link.object); });
        if (this.boundary) {
          this.boundary.traverse(function (child) { if (child.userData && child.userData.boundary && child.raycast) lineObjects.push(child); });
        }
        if (lineObjects.length) {
          var lineHits = this.raycaster.intersectObjects(lineObjects, false);
          if (lineHits.length) {
            var hitObject = lineHits[0].object;
            if (hitObject.userData && hitObject.userData.boundary) {
              candidates.push({ kind: 'boundary', distance: lineHits[0].distance });
            } else if (hitObject.userData && hitObject.userData.objectType === 'connection') {
              var linkRecord = this.links.find(function (link) { return link.object === hitObject; }) || null;
              candidates.push({ kind: 'link', link: linkRecord, linkData: linkRecord && linkRecord.data, distance: lineHits[0].distance });
            }
          }
        }
      }
      if (!candidates.length) return null;
      candidates.sort(function (a, b) { return a.distance - b.distance; });
      var solid = candidates.filter(function (c) { return c.kind === 'node' || c.kind === 'packet'; })[0] || null;
      var linkHit = candidates.filter(function (c) { return c.kind === 'link'; })[0] || null;
      if (solid && linkHit && linkHit.distance < solid.distance - 2.0) return linkHit;
      if (solid) return solid;
      return candidates[0];
    }
    var self = this;
    var best = null;
    var bestDistance = 26;
    this.nodes.forEach(function (node) {
      if (!node.screen) return;
      var delta = Math.hypot(relX - node.screen.x, relY - node.screen.y);
      if (delta < bestDistance) { bestDistance = delta; best = { kind: 'node', node: node.data, screen: node.screen, distance: delta }; }
    });
    if (best) return best;
    var packetBest = null;
    var packetDistance = 16;
    this.packets.forEach(function (packet) {
      if (!packet.screen) return;
      var point = self.project2d(packet.screen);
      var delta = Math.hypot(relX - point.x, relY - point.y);
      if (delta < packetDistance) { packetDistance = delta; packetBest = { kind: 'packet', packet: packet, distance: delta }; }
    });
    if (packetBest) return packetBest;
    if (this.linksVisible) {
      var linkBest = null;
      var linkDistance = 10;
      this.links.forEach(function (link) {
        if (!link.path || link.path.length < 2) return;
        for (var s = 0; s < link.path.length - 1; s += 1) {
          var a = self.project2d(link.path[s]);
          var b = self.project2d(link.path[s + 1]);
          var dx = b.x - a.x;
          var dy = b.y - a.y;
          var lengthSq = dx * dx + dy * dy || 1;
          var t = Math.max(0, Math.min(1, ((relX - a.x) * dx + (relY - a.y) * dy) / lengthSq));
          var dist = Math.hypot(relX - (a.x + t * dx), relY - (a.y + t * dy));
          if (dist < linkDistance) { linkDistance = dist; linkBest = { kind: 'link', link: link, linkData: link.data, distance: dist }; }
        }
      });
      if (linkBest) return linkBest;
      if (this.boundary2d) return { kind: 'boundary', distance: 999 };
    }
    return null;
  }

  pick(clientX, clientY) {
    var hit = this.pickDetailed(clientX, clientY);
    return hit && hit.kind === 'node' ? hit.node : null;
  }

  project(position) {
    var point = this.THREE.Vector3 ? new this.THREE.Vector3(position.x, position.y, position.z) : null;
    point.project(this.camera);
    if (point.z > 1) return null;
    return {
      x: (point.x * 0.5 + 0.5) * this.width,
      y: (-point.y * 0.5 + 0.5) * this.height
    };
  }

  project2d(position) {
    var scale = Math.min(this.width, this.height) / 28;
    return {
      x: this.width / 2 + (position.x - this.cameraState.target.x) * scale,
      y: this.height / 2 + (position.y - this.cameraState.target.y + position.z * 0.35) * scale
    };
  }

  renderLabels() {
    if (!this.labelsVisible) return;
    var self = this;
    var placed = [];
    var radius = this.cameraState.radius;
    var keyTypes = ['server', 'storage', 'core', 'decision', 'policy', 'attacker', 'destination', 'source', 'dataset-root'];
    this.nodes.forEach(function (node) {
      var point = self.mode === 'webgl' ? self.project(node.position) : self.project2d(node.position);
      if (!point) { node.label.style.display = 'none'; return; }
      node.screen = { x: point.x, y: point.y };
      var type = String(node.data.type || '');
      var detailed = radius <= 32 || node.data.id === self.selectedId;
      var keyNode = keyTypes.indexOf(type) !== -1;
      if (radius > 55 && !keyNode && !detailed) { node.label.style.display = 'none'; return; }
      if (radius > 32 && !keyNode && !detailed && (type.indexOf('dataset-file') === 0 || type === 'transfer' || type === 'file')) {
        node.label.style.display = 'none';
        return;
      }
      var width = Math.min(190, Math.max(70, String(node.label || node.id).length * 7));
      var y = point.y - (Number(node.data.size) || 1) * 9 - 8;
      placed.sort(function (a, b) { return a.y - b.y; });
      for (var pass = 0; pass < 12; pass += 1) {
        var collision = placed.some(function (item) {
          return Math.abs(item.x - point.x) < (item.width + width) / 2 && Math.abs(item.y - y) < 22;
        });
        if (!collision) break;
        y -= 23;
      }
      var left = Math.max(width / 2 + 6, Math.min(self.width - width / 2 - 6, point.x));
      var top = Math.max(24, Math.min(self.height - 6, y));
      placed.push({ x: left, y: top, width: width });
      node.label.style.display = 'block';
      node.label.style.left = left + 'px';
      node.label.style.top = top + 'px';
    });
  }

  render2d() {
    var context = this.context;
    if (!context) return;
    context.clearRect(0, 0, this.width, this.height);
    var self = this;
    this.nodes.forEach(function (node) { node.screen = self.project2d(node.position); });
    if (this.boundary2d) {
      var topLeft = this.project2d(TOPOLOGY.boundary.min);
      var bottomRight = this.project2d(TOPOLOGY.boundary.max);
      context.strokeStyle = '#2e6f9e';
      context.globalAlpha = 0.45;
      context.strokeRect(topLeft.x, topLeft.y, bottomRight.x - topLeft.x, bottomRight.y - topLeft.y);
      context.globalAlpha = 1;
    }
    if (this.linksVisible) {
      this.links.forEach(function (link) {
        if (!link.path || link.path.length < 2) return;
        context.beginPath();
        context.strokeStyle = '#' + Number(link.data.color || 0x426996).toString(16).padStart(6, '0');
        context.globalAlpha = link.data.opacity || 0.65;
        context.lineWidth = link.data.status === 'attack' ? 2.5 : 1.4;
        link.path.forEach(function (point, index) {
          var screen = self.project2d(point);
          if (index === 0) context.moveTo(screen.x, screen.y);
          else context.lineTo(screen.x, screen.y);
        });
        context.stroke();
        context.lineWidth = 1;
      });
    }
    context.globalAlpha = 1;
    this.nodes.forEach(function (node) {
      if (!node.screen) return;
      context.beginPath();
      context.fillStyle = '#' + Number(node.data.color || 0x38bdf8).toString(16).padStart(6, '0');
      context.arc(node.screen.x, node.screen.y, 10 * (node.data.size || 1), 0, Math.PI * 2);
      context.fill();
      if (node.data.id === self.selectedId) {
        context.beginPath();
        context.strokeStyle = '#f59e0b';
        context.lineWidth = 3;
        context.arc(node.screen.x, node.screen.y, 15 * (node.data.size || 1), 0, Math.PI * 2);
        context.stroke();
        context.lineWidth = 1;
      }
    });
    this.packets.forEach(function (packet) {
      if (!packet.screen) return;
      var point = self.project2d(packet.screen);
      context.beginPath();
      context.fillStyle = '#f59e0b';
      context.arc(point.x, point.y, 5, 0, Math.PI * 2);
      context.fill();
    });
  }

  loop() {
    var self = this;
    this.frame = window.requestAnimationFrame(function () {
      self.updateCameraTween();
      self.updatePackets();
      if (self.needsRender || self.packets.length || self.cameraTween) {
        if (self.mode === 'webgl') self.renderer.render(self.scene, self.camera);
        else self.render2d();
        self.renderLabels();
        self.needsRender = false;
      }
      self.loop();
    });
  }

  destroy() {
    window.cancelAnimationFrame(this.frame);
    window.removeEventListener('resize', this.handleResize);
    if (this.resizeObserver) this.resizeObserver.disconnect();
    this.geometryCache.forEach(function (geometry) { geometry.dispose(); });
    this.materialCache.forEach(function (material) { material.dispose(); });
    if (this.renderer) this.renderer.dispose();
  }
}
