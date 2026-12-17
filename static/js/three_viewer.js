import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { ShelfMapper } from "./shelf_mapper.js";

const ROYAL_BLUE = 0x135bec;

function hasWebGLSupport() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
    );
  } catch {
    return false;
  }
}

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value ?? "";
  return div.innerHTML;
}

export class SpatialViewer {
  constructor(rootEl) {
    this.rootEl = rootEl;
    this.containerEl = document.getElementById("spatialCanvasContainer");
    this.schematicWrapEl = document.getElementById("schematicFallback");
    this.schematicSvgEl = document.getElementById("schematicSvg");
    this.drawerEl = document.getElementById("shelfDrawer");

    this.layoutUrlTemplate = rootEl.dataset.layoutUrlTemplate;
    this.shelfBooksUrlTemplate = rootEl.dataset.shelfBooksUrlTemplate;
    this.shelfPositionUrlTemplate = rootEl.dataset.shelfPositionUrlTemplate;

    this.currentRoom = null;
    this.shelves = [];
    this.shelfMeshes = new Map(); // shelfId -> THREE.Object3D
    this.floorMesh = null;
    this.targetShelfId = null;
    this.targetBook = this._readTargetBook();

    this.is2DMode = false;
    this.webglReady = false;

    this.scene = null;
    this.camera = null;
    this.renderer = null;
    this.controls = null;
    this.roomGroup = null;
    this.highlightGroup = null;
    this.beaconMesh = null;
    this.highlightedMaterial = null;
    this.cameraAnim = null;

    this.raycaster = new THREE.Raycaster();
    this.pointerDownPos = { x: 0, y: 0 };

    this.shelfMapper = new ShelfMapper(this, this.shelfPositionUrlTemplate);

    this._initUI();
    this._init3DOrFallback();

    const initialRoomId =
      (this.targetBook && this.targetBook.room_id) || rootEl.dataset.selectedRoomId;
    if (initialRoomId) {
      this.loadRoom(initialRoomId, {
        focusShelfId: this.targetBook ? this.targetBook.shelf_id : null,
      });
    }
  }

  _readTargetBook() {
    const scriptEl = document.getElementById("targetBookData");
    if (!scriptEl) return null;
    try {
      return JSON.parse(scriptEl.textContent || "null");
    } catch {
      return null;
    }
  }

  _initUI() {
    document.querySelectorAll("#roomSwitcher .room-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#roomSwitcher .room-pill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        this.loadRoom(btn.dataset.roomId);
      });
    });

    document.querySelectorAll("[data-camera-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.focusCamera(btn.dataset.cameraPreset);
      });
    });

    const toggle2DBtn = document.getElementById("toggle2DModeBtn");
    if (toggle2DBtn) {
      toggle2DBtn.addEventListener("click", () => {
        if (!this.webglReady) return;
        this.is2DMode = !this.is2DMode;
        this.schematicWrapEl.classList.toggle("d-none", !this.is2DMode);
        toggle2DBtn.textContent = this.is2DMode ? "Vedere 3D" : "Hartă 2D";
      });
    }

    const closeDrawerBtn = document.getElementById("closeDrawerBtn");
    if (closeDrawerBtn) {
      closeDrawerBtn.addEventListener("click", () => {
        this.drawerEl.classList.remove("open");
        this.drawerEl.setAttribute("aria-hidden", "true");
      });
    }

    const hudHighlightBtn = document.getElementById("hudHighlightBtn");
    if (hudHighlightBtn) {
      hudHighlightBtn.addEventListener("click", () => {
        if (this.targetBook && this.targetBook.shelf_id) {
          this.highlightTargetShelf(this.targetBook.shelf_id);
          this.focusCamera("focus");
        }
      });
    }
  }

  _init3DOrFallback() {
    if (!hasWebGLSupport()) {
      this._activate2DFallback();
      return;
    }

    try {
      const width = this.containerEl.clientWidth || 800;
      const height = this.containerEl.clientHeight || 520;

      this.scene = new THREE.Scene();
      this.scene.background = new THREE.Color(0xf8fafc);
      this.scene.fog = new THREE.Fog(0xf8fafc, 18, 45);

      this.camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
      this.camera.position.set(7.5, 6.2, 8.5);

      this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
      this.renderer.setSize(width, height);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

      this.containerEl.innerHTML = "";
      this.containerEl.appendChild(this.renderer.domElement);

      this.controls = new OrbitControls(this.camera, this.renderer.domElement);
      this.controls.enableDamping = true;
      this.controls.dampingFactor = 0.08;
      this.controls.maxPolarAngle = Math.PI / 2 - 0.04;
      this.controls.minDistance = 2.5;
      this.controls.maxDistance = 30;

      const hemiLight = new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 1.1);
      this.scene.add(hemiLight);

      const dirLight = new THREE.DirectionalLight(0xffffff, 1.15);
      dirLight.position.set(8, 14, 10);
      dirLight.castShadow = true;
      dirLight.shadow.mapSize.set(1024, 1024);
      this.scene.add(dirLight);

      const grid = new THREE.GridHelper(28, 28, 0xcbd5e1, 0xe2e8f0);
      grid.position.y = -0.005;
      this.scene.add(grid);

      this.roomGroup = new THREE.Group();
      this.highlightGroup = new THREE.Group();
      this.scene.add(this.roomGroup);
      this.scene.add(this.highlightGroup);

      this._bindCanvasPointerEvents();
      window.addEventListener("resize", () => this._onResize());

      this.webglReady = true;
      this._animate();
    } catch {
      this._activate2DFallback();
    }
  }

  _activate2DFallback() {
    this.webglReady = false;
    this.is2DMode = true;
    if (this.schematicWrapEl) {
      this.schematicWrapEl.classList.remove("d-none");
    }
    const toggle2DBtn = document.getElementById("toggle2DModeBtn");
    if (toggle2DBtn) toggle2DBtn.classList.add("d-none");
  }

  _bindCanvasPointerEvents() {
    const dom = this.renderer.domElement;
    dom.addEventListener("pointerdown", (e) => {
      this.pointerDownPos = { x: e.clientX, y: e.clientY };
    });

    dom.addEventListener("pointerup", (e) => {
      const dx = e.clientX - this.pointerDownPos.x;
      const dy = e.clientY - this.pointerDownPos.y;
      if (Math.hypot(dx, dy) > 6) return;

      const rect = dom.getBoundingClientRect();
      const pointer = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1
      );
      this.raycaster.setFromCamera(pointer, this.camera);

      // Check shelf hits first
      const shelfTargets = Array.from(this.shelfMeshes.values());
      const shelfHits = this.raycaster.intersectObjects(shelfTargets, true);
      if (shelfHits.length > 0) {
        let obj = shelfHits[0].object;
        while (obj && !obj.userData.shelf && obj.parent) {
          obj = obj.parent;
        }
        if (obj && obj.userData.shelf) {
          this._onShelfSelected(obj.userData.shelf);
          return;
        }
      }

      // If Admin mapping mode is active and floor is clicked, reposition selected shelf
      if (this.shelfMapper.isActive() && this.floorMesh) {
        const floorHits = this.raycaster.intersectObject(this.floorMesh, true);
        if (floorHits.length > 0) {
          this.shelfMapper.handleFloorClick(floorHits[0].point);
        }
      }
    });
  }

  async loadRoom(roomId, { focusShelfId = null } = {}) {
    const url = this.layoutUrlTemplate.replace("00000000-0000-0000-0000-000000000000", roomId);
    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error("Nu s-a putut încărca camera.");
      const data = await resp.json();

      this.currentRoom = data.room;
      this.shelves = data.shelves || [];
      this.targetShelfId = focusShelfId || (this.targetBook && this.targetBook.room_id === roomId ? this.targetBook.shelf_id : null);

      if (this.webglReady) {
        await this._render3DRoom(data.room, this.shelves);
        if (this.targetShelfId) {
          this.highlightTargetShelf(this.targetShelfId);
          this.focusCamera("focus");
        } else {
          this.focusCamera("overview");
        }
      }
      this.render2DSchematic();
    } catch (err) {
      console.error(err);
    }
  }

  async _render3DRoom(room, shelves) {
    this._clearGroup(this.roomGroup);
    this._clearHighlight();
    this.shelfMeshes.clear();
    this.floorMesh = null;

    let gltfRoot = null;
    if (room.model_3d_url) {
      try {
        gltfRoot = await this._loadGLTF(room.model_3d_url);
      } catch {
        gltfRoot = null;
      }
    }

    if (gltfRoot) {
      gltfRoot.traverse((child) => {
        if (child.isMesh) {
          child.castShadow = true;
          child.receiveShadow = true;
          if (child.name === "ROOM_FLOOR") {
            this.floorMesh = child;
          }
        }
      });
      this.roomGroup.add(gltfRoot);

      for (const shelf of shelves) {
        const matched = gltfRoot.getObjectByName(shelf.mesh_name);
        if (matched) {
          matched.userData.shelf = shelf;
          matched.position.set(shelf.position_x, shelf.position_y, shelf.position_z);
          this.shelfMeshes.set(shelf.id, matched);
        } else {
          const fallbackMesh = this._createProceduralShelfMesh(shelf);
          this.roomGroup.add(fallbackMesh);
          this.shelfMeshes.set(shelf.id, fallbackMesh);
        }
      }
    }

    if (!gltfRoot) {
      this._buildProceduralRoom(shelves);
    }

    if (!this.floorMesh) {
      const planeGeo = new THREE.PlaneGeometry(30, 30);
      const planeMat = new THREE.MeshStandardMaterial({ color: 0xeef2f7, roughness: 0.9 });
      const plane = new THREE.Mesh(planeGeo, planeMat);
      plane.rotation.x = -Math.PI / 2;
      plane.position.y = -0.01;
      plane.receiveShadow = true;
      this.roomGroup.add(plane);
      this.floorMesh = plane;
    }
  }

  _loadGLTF(url) {
    const loader = new GLTFLoader();
    return new Promise((resolve, reject) => {
      loader.load(url, (gltf) => resolve(gltf.scene), undefined, reject);
    });
  }

  _buildProceduralRoom(shelves) {
    const xs = shelves.length ? shelves.map((s) => s.position_x) : [-2, 2];
    const zs = shelves.length ? shelves.map((s) => s.position_z) : [-2, 2];
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    const cx = (minX + maxX) / 2;
    const cz = (minZ + maxZ) / 2;
    const roomW = Math.max(10, maxX - minX + 4);
    const roomD = Math.max(8, maxZ - minZ + 4);

    const floor = new THREE.Mesh(
      new THREE.BoxGeometry(roomW, 0.1, roomD),
      new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.9 })
    );
    floor.position.set(cx, -0.05, cz);
    floor.receiveShadow = true;
    this.roomGroup.add(floor);
    this.floorMesh = floor;

    const wallMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.85 });
    const backWall = new THREE.Mesh(new THREE.BoxGeometry(roomW, 3.0, 0.15), wallMat);
    backWall.position.set(cx, 1.5, cz - roomD / 2);
    this.roomGroup.add(backWall);

    for (const shelf of shelves) {
      const mesh = this._createProceduralShelfMesh(shelf);
      this.roomGroup.add(mesh);
      this.shelfMeshes.set(shelf.id, mesh);
    }
  }

  _createProceduralShelfMesh(shelf) {
    const geo = new THREE.BoxGeometry(1.1, 2.1, 0.45);
    geo.translate(0, 1.05, 0);
    const mat = new THREE.MeshStandardMaterial({
      color: 0x94704f,
      roughness: 0.65,
      metalness: 0.08,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.name = shelf.mesh_name || `SHELF_${shelf.shelf_code}`;
    mesh.position.set(shelf.position_x, shelf.position_y, shelf.position_z);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.shelf = shelf;
    return mesh;
  }

  highlightTargetShelf(shelfId) {
    this.targetShelfId = shelfId;
    this.render2DSchematic();
    if (!this.webglReady) return;

    this._clearHighlight();
    const targetObj = this.shelfMeshes.get(shelfId);
    if (!targetObj) return;

    targetObj.traverse((child) => {
      if (child.isMesh && child.material) {
        const cloned = child.material.clone();
        cloned.emissive = new THREE.Color(ROYAL_BLUE);
        cloned.emissiveIntensity = 0.55;
        child.material = cloned;
        this.highlightedMaterial = cloned;
      }
    });

    const boxHelper = new THREE.BoxHelper(targetObj, ROYAL_BLUE);
    this.highlightGroup.add(boxHelper);

    const box = new THREE.Box3().setFromObject(targetObj);
    const center = box.getCenter(new THREE.Vector3());
    const beaconGeo = new THREE.OctahedronGeometry(0.22, 0);
    const beaconMat = new THREE.MeshStandardMaterial({
      color: ROYAL_BLUE,
      emissive: ROYAL_BLUE,
      emissiveIntensity: 0.85,
    });
    this.beaconMesh = new THREE.Mesh(beaconGeo, beaconMat);
    this.beaconMesh.position.set(center.x, box.max.y + 0.55, center.z);
    this.beaconMesh.userData.baseY = box.max.y + 0.55;
    this.highlightGroup.add(this.beaconMesh);
  }

  moveShelfMesh(shelfId, x, y, z) {
    const shelf = this.shelves.find((s) => s.id === shelfId);
    if (shelf) {
      shelf.position_x = x;
      shelf.position_y = y;
      shelf.position_z = z;
    }
    const obj = this.shelfMeshes.get(shelfId);
    if (obj) {
      obj.position.set(x, y, z);
      if (this.targetShelfId === shelfId) {
        this.highlightTargetShelf(shelfId);
      }
    }
  }

  focusCamera(preset) {
    if (!this.webglReady) return;

    let targetPos = new THREE.Vector3(0, 1.0, 0);
    let camPos = new THREE.Vector3(7.5, 6.2, 8.5);

    if (preset === "top") {
      camPos.set(0, 14.5, 0.01);
      targetPos.set(0, 0, 0);
    } else if (preset === "focus") {
      const shelf =
        this.shelves.find((s) => s.id === this.targetShelfId) || this.shelves[0];
      if (shelf) {
        targetPos.set(shelf.position_x, shelf.position_y + 1.0, shelf.position_z);
        camPos.set(shelf.position_x + 2.8, shelf.position_y + 2.4, shelf.position_z + 3.4);
      }
    }

    this.cameraAnim = {
      startTime: performance.now(),
      duration: 650,
      fromCam: this.camera.position.clone(),
      toCam: camPos,
      fromTarget: this.controls.target.clone(),
      toTarget: targetPos,
    };
  }

  async _onShelfSelected(shelf) {
    this.highlightTargetShelf(shelf.id);
    if (this.shelfMapper.isEnabled()) {
      this.shelfMapper.selectShelf(shelf);
    }
    await this.openShelfDrawer(shelf.id);
  }

  async openShelfDrawer(shelfId) {
    const url = this.shelfBooksUrlTemplate.replace("00000000-0000-0000-0000-000000000000", shelfId);
    const listEl = document.getElementById("drawerBooksList");
    const roomLabelEl = document.getElementById("drawerRoomLabel");
    const titleEl = document.getElementById("drawerShelfTitle");
    const metaEl = document.getElementById("drawerShelfMeta");

    this.drawerEl.classList.add("open");
    this.drawerEl.setAttribute("aria-hidden", "false");
    listEl.innerHTML = '<div class="text-muted small">Se încarcă cărțile...</div>';

    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error("Nu s-au putut încărca cărțile.");
      const data = await resp.json();

      roomLabelEl.textContent = data.room.name;
      titleEl.textContent = `Raft ${data.shelf.shelf_code}`;
      metaEl.textContent = `Coord: (${data.shelf.position_x.toFixed(2)}, ${data.shelf.position_y.toFixed(2)}, ${data.shelf.position_z.toFixed(2)}) · ${data.books.length} cărți`;

      if (!data.books.length) {
        listEl.innerHTML = '<p class="text-muted small mb-0">Nicio carte înregistrată pe acest raft.</p>';
        return;
      }

      const statusBadge = {
        AVAILABLE: "bg-success-subtle text-success",
        BORROWED: "bg-warning-subtle text-warning-emphasis",
        UNAVAILABLE: "bg-secondary-subtle text-secondary",
      };

      listEl.innerHTML = data.books
        .map((book) => {
          const badgeClass = statusBadge[book.status] || "bg-light text-dark";
          const extra = [book.volume_details, book.physical_note].filter(Boolean).join(" · ");
          return `
            <div class="drawer-book-item">
              <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                <a href="/catalog/books/${escapeHtml(book.id)}/" class="fw-semibold text-decoration-none text-dark">
                  ${escapeHtml(book.title)}
                </a>
                <span class="badge ${badgeClass}">${escapeHtml(book.status_display)}</span>
              </div>
              <div class="small text-secondary">${escapeHtml(book.author)}</div>
              ${extra ? `<div class="small text-muted mt-1">${escapeHtml(extra)}</div>` : ""}
            </div>
          `;
        })
        .join("");
    } catch (err) {
      listEl.innerHTML = `<div class="text-danger small">${escapeHtml(err.message)}</div>`;
    }
  }

  render2DSchematic() {
    if (!this.schematicSvgEl) return;
    const svg = this.schematicSvgEl;
    svg.innerHTML = "";

    const titleEl = document.getElementById("schematicTitle");
    if (titleEl && this.currentRoom) {
      titleEl.textContent = `Plan 2D · ${this.currentRoom.name} (${this.shelves.length} rafturi)`;
    }

    if (!this.shelves.length) return;

    const xs = this.shelves.map((s) => s.position_x);
    const zs = this.shelves.map((s) => s.position_z);
    const minX = Math.min(...xs) - 2.5;
    const maxX = Math.max(...xs) + 2.5;
    const minZ = Math.min(...zs) - 2.5;
    const maxZ = Math.max(...zs) + 2.5;
    svg.setAttribute("viewBox", `${minX} ${minZ} ${Math.max(6, maxX - minX)} ${Math.max(6, maxZ - minZ)}`);

    for (const shelf of this.shelves) {
      const isTarget = shelf.id === this.targetShelfId;
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      g.setAttribute("class", "schematic-shelf-node");

      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("x", String(shelf.position_x - 0.55));
      rect.setAttribute("y", String(shelf.position_z - 0.25));
      rect.setAttribute("width", "1.1");
      rect.setAttribute("height", "0.5");
      rect.setAttribute("rx", "0.08");
      rect.setAttribute("fill", isTarget ? "#135BEC" : "#94704F");
      rect.setAttribute("stroke", isTarget ? "#0F172A" : "#475569");
      rect.setAttribute("stroke-width", isTarget ? "0.08" : "0.04");

      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", String(shelf.position_x));
      label.setAttribute("y", String(shelf.position_z + 0.08));
      label.setAttribute("text-anchor", "middle");
      label.setAttribute("font-size", "0.24");
      label.setAttribute("font-weight", "700");
      label.setAttribute("fill", "#FFFFFF");
      label.textContent = shelf.shelf_code;

      g.appendChild(rect);
      g.appendChild(label);
      g.addEventListener("click", () => this._onShelfSelected(shelf));
      svg.appendChild(g);
    }
  }

  _clearHighlight() {
    this._clearGroup(this.highlightGroup);
    this.beaconMesh = null;
    this.highlightedMaterial = null;
  }

  _clearGroup(group) {
    if (!group) return;
    while (group.children.length > 0) {
      group.remove(group.children[0]);
    }
  }

  _onResize() {
    if (!this.webglReady || !this.containerEl) return;
    const width = this.containerEl.clientWidth || 800;
    const height = this.containerEl.clientHeight || 520;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
  }

  _animate() {
    requestAnimationFrame(() => this._animate());

    const now = performance.now();
    if (this.highlightedMaterial) {
      this.highlightedMaterial.emissiveIntensity = 0.45 + 0.35 * Math.sin(now * 0.005);
    }
    if (this.beaconMesh) {
      this.beaconMesh.position.y = this.beaconMesh.userData.baseY + Math.sin(now * 0.004) * 0.14;
      this.beaconMesh.rotation.y += 0.03;
    }

    if (this.cameraAnim) {
      const elapsed = now - this.cameraAnim.startTime;
      const t = Math.min(1, elapsed / this.cameraAnim.duration);
      const ease = 1 - Math.pow(1 - t, 3);
      this.camera.position.lerpVectors(this.cameraAnim.fromCam, this.cameraAnim.toCam, ease);
      this.controls.target.lerpVectors(this.cameraAnim.fromTarget, this.cameraAnim.toTarget, ease);
      if (t >= 1) {
        this.cameraAnim = null;
      }
    }

    if (this.controls) this.controls.update();
    if (this.renderer && this.scene && this.camera) {
      this.renderer.render(this.scene, this.camera);
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const appEl = document.getElementById("spatialApp");
  if (appEl) {
    window.__spatialViewer = new SpatialViewer(appEl);
  }
});
