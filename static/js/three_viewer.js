import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { ShelfMapper } from "./shelf_mapper.js";

const BOOK_PALETTE = [
  0x1e3a8a, // Royal Cobalt
  0xb45309, // Warm Terracotta
  0xe5dec9, // Cream Parchment
  0x166534, // Forest Sage
  0x881337, // Deep Burgundy
  0x334155, // Slate
  0xca8a04, // Brass Gold
];

const THEME_CONFIG = {
  light: {
    bg: 0xeef3f9,
    fog: 0xeef3f9,
    wall: 0xf5f2eb,
    trim: 0xe4dfd3,
    floor: 0xd8be9b,
    wood: 0x9c6b3f,
    woodBack: 0x7c532e,
    gridMajor: 0xcbd5e1,
    gridMinor: 0xe2e8f0,
    hemiSky: 0xdcebff,
    hemiGround: 0xd8be9b,
    hemiIntensity: 1.15,
    keyColor: 0xfff7e8,
    keyIntensity: 1.45,
    rimColor: 0xdbeafe,
    rimIntensity: 0.5,
    highlightBlue: 0x1446e6,
    highlightBrass: 0xc97a2b,
    badgeBg: "rgba(255, 255, 255, 0.94)",
    badgeBorder: "#1446E6",
    badgeText: "#0F172A",
    svgFill: "#E2E8F0",
    svgStroke: "#94A3B8",
    svgText: "#0F172A",
    svgTargetFill: "#1446E6",
    svgTargetStroke: "#C97A2B",
    svgTargetText: "#FFFFFF",
  },
  dark: {
    bg: 0x0c1322,
    fog: 0x0c1322,
    wall: 0x182238,
    trim: 0x24324f,
    floor: 0x2c221a,
    wood: 0x5a3b24,
    woodBack: 0x3e2817,
    gridMajor: 0x334155,
    gridMinor: 0x1e293b,
    hemiSky: 0x3b5998,
    hemiGround: 0x1e1b18,
    hemiIntensity: 0.85,
    keyColor: 0xffe4b8,
    keyIntensity: 1.35,
    rimColor: 0x4c82ff,
    rimIntensity: 0.72,
    highlightBlue: 0x4c82ff,
    highlightBrass: 0xe5a44e,
    badgeBg: "rgba(15, 23, 42, 0.92)",
    badgeBorder: "#4C82FF",
    badgeText: "#F8FAFC",
    svgFill: "#1E293B",
    svgStroke: "#475569",
    svgText: "#F1F5FF",
    svgTargetFill: "#4C82FF",
    svgTargetStroke: "#E5A44E",
    svgTargetText: "#FFFFFF",
  },
};

function isDarkTheme() {
  return document.documentElement.dataset.theme === "dark";
}

function getThemePalette() {
  return isDarkTheme() ? THEME_CONFIG.dark : THEME_CONFIG.light;
}

function hasWebGLSupport() {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") ||
          canvas.getContext("webgl") ||
          canvas.getContext("experimental-webgl"))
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

function hashSeed(str) {
  let h = 2166136261;
  const s = String(str || "shelf");
  for (let i = 0; i < s.length; i += 1) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function makePrng(seed) {
  let state = seed || 1;
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296;
  };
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
    this.ringMesh = null;
    this.cameraAnim = null;

    // Theme-reactive scene references
    this.hemiLight = null;
    this.keyLight = null;
    this.rimLight = null;
    this.gridHelper = null;
    this.themeMaterials = {
      floor: null,
      wall: null,
      trim: null,
      wood: null,
      woodBack: null,
    };
    this.sharedBookGeo = new THREE.BoxGeometry(1, 1, 1);
    this.sharedBookMats = BOOK_PALETTE.map(
      (color) =>
        new THREE.MeshStandardMaterial({
          color,
          roughness: 0.65,
          metalness: 0.06,
        })
    );
    this.labelSprites = [];

    this.raycaster = new THREE.Raycaster();
    this.pointerDownPos = { x: 0, y: 0 };

    this.shelfMapper = new ShelfMapper(this, this.shelfPositionUrlTemplate);

    this._initUI();
    this._init3DOrFallback();
    this._bindThemeListener();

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

  _bindThemeListener() {
    window.addEventListener("bo:themechange", () => {
      this._applyThemeToScene();
      this.render2DSchematic();
    });
  }

  _init3DOrFallback() {
    if (!hasWebGLSupport()) {
      this._activate2DFallback();
      return;
    }

    try {
      const width = this.containerEl.clientWidth || 800;
      const height = this.containerEl.clientHeight || 520;
      const palette = getThemePalette();

      this.scene = new THREE.Scene();
      this.scene.background = new THREE.Color(palette.bg);
      this.scene.fog = new THREE.Fog(palette.fog, 22, 54);

      this.camera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
      this.camera.position.set(7.5, 6.2, 8.5);

      this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
      this.renderer.setSize(width, height);
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.06;

      this.containerEl.innerHTML = "";
      this.containerEl.appendChild(this.renderer.domElement);

      this.controls = new OrbitControls(this.camera, this.renderer.domElement);
      this.controls.enableDamping = true;
      this.controls.dampingFactor = 0.08;
      this.controls.maxPolarAngle = Math.PI / 2 - 0.04;
      this.controls.minDistance = 2.2;
      this.controls.maxDistance = 32;

      this.hemiLight = new THREE.HemisphereLight(
        palette.hemiSky,
        palette.hemiGround,
        palette.hemiIntensity
      );
      this.scene.add(this.hemiLight);

      this.keyLight = new THREE.DirectionalLight(palette.keyColor, palette.keyIntensity);
      this.keyLight.position.set(9, 15, 10);
      this.keyLight.castShadow = true;
      this.keyLight.shadow.mapSize.set(2048, 2048);
      this.keyLight.shadow.camera.near = 1;
      this.keyLight.shadow.camera.far = 45;
      const d = 14;
      this.keyLight.shadow.camera.left = -d;
      this.keyLight.shadow.camera.right = d;
      this.keyLight.shadow.camera.top = d;
      this.keyLight.shadow.camera.bottom = -d;
      this.keyLight.shadow.bias = -0.0005;
      this.scene.add(this.keyLight);

      this.rimLight = new THREE.DirectionalLight(palette.rimColor, palette.rimIntensity);
      this.rimLight.position.set(-10, 9, -8);
      this.scene.add(this.rimLight);

      this._createGrid(palette);

      this.themeMaterials.floor = new THREE.MeshStandardMaterial({
        color: palette.floor,
        roughness: 0.72,
        metalness: 0.05,
      });
      this.themeMaterials.wall = new THREE.MeshStandardMaterial({
        color: palette.wall,
        roughness: 0.88,
        metalness: 0.02,
      });
      this.themeMaterials.trim = new THREE.MeshStandardMaterial({
        color: palette.trim,
        roughness: 0.65,
        metalness: 0.05,
      });
      this.themeMaterials.wood = new THREE.MeshStandardMaterial({
        color: palette.wood,
        roughness: 0.58,
        metalness: 0.06,
      });
      this.themeMaterials.woodBack = new THREE.MeshStandardMaterial({
        color: palette.woodBack,
        roughness: 0.72,
        metalness: 0.04,
      });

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

  _createGrid(palette) {
    if (this.gridHelper && this.scene) {
      this.scene.remove(this.gridHelper);
    }
    this.gridHelper = new THREE.GridHelper(36, 36, palette.gridMajor, palette.gridMinor);
    this.gridHelper.position.y = -0.004;
    if (this.gridHelper.material) {
      this.gridHelper.material.transparent = true;
      this.gridHelper.material.opacity = 0.35;
    }
    this.scene.add(this.gridHelper);
  }

  _applyThemeToScene() {
    if (!this.webglReady || !this.scene) return;
    const palette = getThemePalette();

    this.scene.background.setHex(palette.bg);
    if (this.scene.fog) {
      this.scene.fog.color.setHex(palette.fog);
    }

    if (this.hemiLight) {
      this.hemiLight.color.setHex(palette.hemiSky);
      this.hemiLight.groundColor.setHex(palette.hemiGround);
      this.hemiLight.intensity = palette.hemiIntensity;
    }
    if (this.keyLight) {
      this.keyLight.color.setHex(palette.keyColor);
      this.keyLight.intensity = palette.keyIntensity;
    }
    if (this.rimLight) {
      this.rimLight.color.setHex(palette.rimColor);
      this.rimLight.intensity = palette.rimIntensity;
    }

    this._createGrid(palette);

    if (this.themeMaterials.floor) this.themeMaterials.floor.color.setHex(palette.floor);
    if (this.themeMaterials.wall) this.themeMaterials.wall.color.setHex(palette.wall);
    if (this.themeMaterials.trim) this.themeMaterials.trim.color.setHex(palette.trim);
    if (this.themeMaterials.wood) this.themeMaterials.wood.color.setHex(palette.wood);
    if (this.themeMaterials.woodBack) this.themeMaterials.woodBack.color.setHex(palette.woodBack);

    // Refresh floating shelf label badges for new contrast
    for (const item of this.labelSprites) {
      const tex = this._createLabelTexture(item.code);
      if (item.sprite.material.map) item.sprite.material.map.dispose();
      item.sprite.material.map = tex;
      item.sprite.material.needsUpdate = true;
    }

    if (this.targetShelfId) {
      this.highlightTargetShelf(this.targetShelfId);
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
      this.targetShelfId =
        focusShelfId ||
        (this.targetBook && this.targetBook.room_id === roomId ? this.targetBook.shelf_id : null);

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
    this.labelSprites = [];
    this.floorMesh = null;

    let gltfRoot = null;
    let meshCount = 0;
    if (room.model_3d_url) {
      try {
        gltfRoot = await this._loadGLTF(room.model_3d_url);
        if (gltfRoot) {
          gltfRoot.traverse((child) => {
            if (child.isMesh) meshCount += 1;
          });
        }
      } catch {
        gltfRoot = null;
      }
    }

    // Use custom uploaded .glb only if it contains rich geometry beyond starter boxes
    const useCustomGltf = Boolean(gltfRoot && meshCount > shelves.length + 6);

    if (useCustomGltf) {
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
          const bookcase = this._createArchitecturalBookcase(shelf);
          this.roomGroup.add(bookcase);
          this.shelfMeshes.set(shelf.id, bookcase);
        }
      }
    } else {
      this._buildArchitecturalRoom(shelves);
    }

    if (!this.floorMesh) {
      const planeGeo = new THREE.PlaneGeometry(36, 36);
      const plane = new THREE.Mesh(planeGeo, this.themeMaterials.floor);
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

  _buildArchitecturalRoom(shelves) {
    const xs = shelves.length ? shelves.map((s) => s.position_x) : [-2, 2];
    const zs = shelves.length ? shelves.map((s) => s.position_z) : [-2, 2];
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    const cx = (minX + maxX) / 2;
    const cz = (minZ + maxZ) / 2;
    const roomW = Math.max(12, maxX - minX + 5.5);
    const roomD = Math.max(10, maxZ - minZ + 5.5);

    // Architectural wooden floor slab
    const floor = new THREE.Mesh(
      new THREE.BoxGeometry(roomW, 0.12, roomD),
      this.themeMaterials.floor
    );
    floor.position.set(cx, -0.06, cz);
    floor.receiveShadow = true;
    this.roomGroup.add(floor);
    this.floorMesh = floor;

    // Back plaster wall + subtle baseboard trim
    const wallH = 3.4;
    const backWall = new THREE.Mesh(
      new THREE.BoxGeometry(roomW, wallH, 0.16),
      this.themeMaterials.wall
    );
    backWall.position.set(cx, wallH / 2, cz - roomD / 2);
    backWall.receiveShadow = true;
    this.roomGroup.add(backWall);

    const backBaseboard = new THREE.Mesh(
      new THREE.BoxGeometry(roomW, 0.18, 0.2),
      this.themeMaterials.trim
    );
    backBaseboard.position.set(cx, 0.09, cz - roomD / 2 + 0.02);
    backBaseboard.receiveShadow = true;
    this.roomGroup.add(backBaseboard);

    // Left architectural side wall for studio enclosure
    const sideWall = new THREE.Mesh(
      new THREE.BoxGeometry(0.16, wallH, roomD),
      this.themeMaterials.wall
    );
    sideWall.position.set(cx - roomW / 2, wallH / 2, cz);
    sideWall.receiveShadow = true;
    this.roomGroup.add(sideWall);

    const sideBaseboard = new THREE.Mesh(
      new THREE.BoxGeometry(0.2, 0.18, roomD),
      this.themeMaterials.trim
    );
    sideBaseboard.position.set(cx - roomW / 2 + 0.02, 0.09, cz);
    sideBaseboard.receiveShadow = true;
    this.roomGroup.add(sideBaseboard);

    // Detailed bookcases aligned 1:1 with layout.shelves
    for (const shelf of shelves) {
      const bookcase = this._createArchitecturalBookcase(shelf);
      this.roomGroup.add(bookcase);
      this.shelfMeshes.set(shelf.id, bookcase);
    }
  }

  _createArchitecturalBookcase(shelf) {
    const group = new THREE.Group();
    group.name = shelf.mesh_name || `SHELF_${shelf.shelf_code}`;
    group.position.set(shelf.position_x, shelf.position_y, shelf.position_z);
    group.userData.shelf = shelf;

    const width = 1.18;
    const height = 2.15;
    const depth = 0.42;
    const sideT = 0.04;
    const boardT = 0.032;
    const plinthH = 0.1;

    const woodMat = this.themeMaterials.wood;
    const backMat = this.themeMaterials.woodBack;

    // Left & right uprights
    const uprightGeo = new THREE.BoxGeometry(sideT, height, depth);
    const leftUpright = new THREE.Mesh(uprightGeo, woodMat);
    leftUpright.position.set(-width / 2 + sideT / 2, height / 2, 0);
    leftUpright.castShadow = true;
    leftUpright.receiveShadow = true;
    group.add(leftUpright);

    const rightUpright = new THREE.Mesh(uprightGeo, woodMat);
    rightUpright.position.set(width / 2 - sideT / 2, height / 2, 0);
    rightUpright.castShadow = true;
    rightUpright.receiveShadow = true;
    group.add(rightUpright);

    // Recessed back panel
    const backPanel = new THREE.Mesh(
      new THREE.BoxGeometry(width - sideT * 2, height - plinthH, 0.02),
      backMat
    );
    backPanel.position.set(0, (height + plinthH) / 2, -depth / 2 + 0.02);
    backPanel.castShadow = true;
    backPanel.receiveShadow = true;
    group.add(backPanel);

    // Bottom plinth
    const plinth = new THREE.Mesh(
      new THREE.BoxGeometry(width - sideT * 2, plinthH, depth - 0.03),
      woodMat
    );
    plinth.position.set(0, plinthH / 2, 0.01);
    plinth.castShadow = true;
    plinth.receiveShadow = true;
    group.add(plinth);

    // Top cornice
    const cornice = new THREE.Mesh(
      new THREE.BoxGeometry(width + 0.06, 0.055, depth + 0.05),
      woodMat
    );
    cornice.position.set(0, height + 0.027, 0.015);
    cornice.castShadow = true;
    cornice.receiveShadow = true;
    group.add(cornice);

    // 4 interior shelf boards (plus bottom deck)
    const innerWidth = width - sideT * 2;
    const boardGeo = new THREE.BoxGeometry(innerWidth, boardT, depth - 0.03);
    const shelfLevels = [plinthH + 0.02, 0.58, 1.04, 1.5, 1.96];

    for (const yLevel of shelfLevels) {
      const board = new THREE.Mesh(boardGeo, woodMat);
      board.position.set(0, yLevel, 0.005);
      board.castShadow = true;
      board.receiveShadow = true;
      group.add(board);
    }

    // Deterministic rows of hardcover book spines on the 4 compartments
    const rng = makePrng(hashSeed(shelf.id || shelf.shelf_code));
    const usableW = innerWidth - 0.06;

    for (let row = 0; row < 4; row += 1) {
      const baseY = shelfLevels[row] + boardT / 2;
      const maxBookH = shelfLevels[row + 1] - shelfLevels[row] - boardT - 0.05;
      let cursorX = -usableW / 2 + 0.01;
      const fillRatio = 0.72 + rng() * 0.24;
      const endX = -usableW / 2 + usableW * fillRatio;

      while (cursorX < endX) {
        const thickness = 0.028 + rng() * 0.026;
        if (cursorX + thickness > usableW / 2) break;

        const bookH = Math.min(maxBookH, 0.2 + rng() * 0.12);
        const bookD = 0.2 + rng() * 0.06;
        const mat = this.sharedBookMats[Math.floor(rng() * this.sharedBookMats.length)];

        const book = new THREE.Mesh(this.sharedBookGeo, mat);
        book.scale.set(thickness - 0.003, bookH, bookD);
        book.position.set(
          cursorX + thickness / 2,
          baseY + bookH / 2,
          depth / 2 - bookD / 2 - 0.035 - rng() * 0.015
        );
        book.castShadow = true;
        book.receiveShadow = true;
        group.add(book);

        cursorX += thickness + (rng() > 0.88 ? 0.018 : 0.002);
      }
    }

    // Crisp floating 3D canvas-texture label badge
    const labelSprite = this._createLabelSprite(shelf.shelf_code);
    labelSprite.position.set(0, height + 0.34, 0);
    group.add(labelSprite);
    this.labelSprites.push({ sprite: labelSprite, code: shelf.shelf_code });

    return group;
  }

  _createLabelTexture(text) {
    const palette = getThemePalette();
    const canvas = document.createElement("canvas");
    canvas.width = 256;
    canvas.height = 96;
    const ctx = canvas.getContext("2d");

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Rounded pill badge
    const r = 24;
    const pad = 8;
    const w = canvas.width - pad * 2;
    const h = canvas.height - pad * 2;

    ctx.beginPath();
    ctx.roundRect(pad, pad, w, h, r);
    ctx.fillStyle = palette.badgeBg;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = palette.badgeBorder;
    ctx.stroke();

    ctx.fillStyle = palette.badgeText;
    ctx.font = "700 34px Inter, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(text || ""), canvas.width / 2, canvas.height / 2 + 1);

    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  _createLabelSprite(code) {
    const tex = this._createLabelTexture(code);
    const mat = new THREE.SpriteMaterial({
      map: tex,
      transparent: true,
      depthTest: true,
      depthWrite: false,
    });
    const sprite = new THREE.Sprite(mat);
    sprite.scale.set(0.76, 0.285, 1);
    return sprite;
  }

  highlightTargetShelf(shelfId) {
    this.targetShelfId = shelfId;
    this.render2DSchematic();
    if (!this.webglReady) return;

    this._clearHighlight();
    const targetObj = this.shelfMeshes.get(shelfId);
    if (!targetObj) return;

    const palette = getThemePalette();
    const box = new THREE.Box3().setFromObject(targetObj);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());

    // Luminous Royal Blue frame
    const frameGeo = new THREE.BoxGeometry(size.x + 0.08, size.y - 0.16, size.z + 0.08);
    const edges = new THREE.EdgesGeometry(frameGeo);
    const lineMat = new THREE.LineBasicMaterial({
      color: palette.highlightBlue,
      transparent: true,
      opacity: 0.95,
    });
    const frameLines = new THREE.LineSegments(edges, lineMat);
    frameLines.position.set(center.x, box.min.y + (size.y - 0.16) / 2, center.z);
    this.highlightGroup.add(frameLines);

    // Soft floor spotlight ring
    const ringGeo = new THREE.RingGeometry(0.68, 0.86, 48);
    const ringMat = new THREE.MeshBasicMaterial({
      color: palette.highlightBlue,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.72,
    });
    this.ringMesh = new THREE.Mesh(ringGeo, ringMat);
    this.ringMesh.rotation.x = -Math.PI / 2;
    this.ringMesh.position.set(center.x, box.min.y + 0.015, center.z);
    this.highlightGroup.add(this.ringMesh);

    // Gently bobbing Warm Brass diamond marker
    const beaconGeo = new THREE.OctahedronGeometry(0.18, 0);
    const beaconMat = new THREE.MeshStandardMaterial({
      color: palette.highlightBrass,
      emissive: palette.highlightBrass,
      emissiveIntensity: 0.55,
      roughness: 0.25,
      metalness: 0.45,
    });
    this.beaconMesh = new THREE.Mesh(beaconGeo, beaconMat);
    const baseY = box.max.y + 0.28;
    this.beaconMesh.position.set(center.x, baseY, center.z);
    this.beaconMesh.userData.baseY = baseY;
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
      camPos.set(0, 15.0, 0.01);
      targetPos.set(0, 0, 0);
    } else if (preset === "focus") {
      const shelf =
        this.shelves.find((s) => s.id === this.targetShelfId) || this.shelves[0];
      if (shelf) {
        targetPos.set(shelf.position_x, shelf.position_y + 1.05, shelf.position_z);
        camPos.set(shelf.position_x + 2.6, shelf.position_y + 2.35, shelf.position_z + 3.4);
      }
    } else if (this.shelves.length) {
      const xs = this.shelves.map((s) => s.position_x);
      const zs = this.shelves.map((s) => s.position_z);
      const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
      const cz = (Math.min(...zs) + Math.max(...zs)) / 2;
      targetPos.set(cx, 1.0, cz);
      camPos.set(cx + 7.2, 6.0, cz + 8.4);
    }

    if (window.gsap) {
      window.gsap.killTweensOf(this.camera.position);
      window.gsap.killTweensOf(this.controls.target);
      this.cameraAnim = null;

      window.gsap.to(this.camera.position, {
        x: camPos.x,
        y: camPos.y,
        z: camPos.z,
        duration: 0.85,
        ease: "power3.out",
      });
      window.gsap.to(this.controls.target, {
        x: targetPos.x,
        y: targetPos.y,
        z: targetPos.z,
        duration: 0.85,
        ease: "power3.out",
      });
      return;
    }

    this.cameraAnim = {
      startTime: performance.now(),
      duration: 680,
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
    listEl.innerHTML =
      '<div class="small" style="color: var(--bo-text-secondary, #475569);">Se încarcă cărțile...</div>';

    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error("Nu s-au putut încărca cărțile.");
      const data = await resp.json();

      roomLabelEl.textContent = data.room.name;
      titleEl.textContent = `Raft ${data.shelf.shelf_code}`;
      metaEl.textContent = `Coord: (${data.shelf.position_x.toFixed(2)}, ${data.shelf.position_y.toFixed(2)}, ${data.shelf.position_z.toFixed(2)}) · ${data.books.length} cărți`;

      if (!data.books.length) {
        listEl.innerHTML =
          '<p class="small mb-0" style="color: var(--bo-text-secondary, #475569);">Nicio carte înregistrată pe acest raft.</p>';
        return;
      }

      const statusBadge = {
        AVAILABLE: "bg-success-subtle text-success border border-success-subtle",
        BORROWED: "bg-warning-subtle text-warning border border-warning-subtle",
        UNAVAILABLE: "bg-secondary-subtle text-secondary border border-secondary-subtle",
      };

      listEl.innerHTML = data.books
        .map((book) => {
          const badgeClass = statusBadge[book.status] || "bg-primary-subtle text-primary";
          const extra = [book.volume_details, book.physical_note].filter(Boolean).join(" · ");
          return `
            <div class="drawer-book-item">
              <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                <a href="/catalog/books/${escapeHtml(book.id)}/" class="fw-semibold text-decoration-none" style="color: var(--bo-text, #0F172A);">
                  ${escapeHtml(book.title)}
                </a>
                <span class="badge ${badgeClass}">${escapeHtml(book.status_display)}</span>
              </div>
              <div class="small" style="color: var(--bo-text-secondary, #475569);">${escapeHtml(book.author)}</div>
              ${extra ? `<div class="small mt-1" style="color: var(--bo-primary, #1446E6);">${escapeHtml(extra)}</div>` : ""}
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

    const palette = getThemePalette();
    const xs = this.shelves.map((s) => s.position_x);
    const zs = this.shelves.map((s) => s.position_z);
    const minX = Math.min(...xs) - 2.5;
    const maxX = Math.max(...xs) + 2.5;
    const minZ = Math.min(...zs) - 2.5;
    const maxZ = Math.max(...zs) + 2.5;
    svg.setAttribute(
      "viewBox",
      `${minX} ${minZ} ${Math.max(6, maxX - minX)} ${Math.max(6, maxZ - minZ)}`
    );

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
      rect.setAttribute("fill", isTarget ? palette.svgTargetFill : palette.svgFill);
      rect.setAttribute("stroke", isTarget ? palette.svgTargetStroke : palette.svgStroke);
      rect.setAttribute("stroke-width", isTarget ? "0.08" : "0.04");

      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", String(shelf.position_x));
      label.setAttribute("y", String(shelf.position_z + 0.08));
      label.setAttribute("text-anchor", "middle");
      label.setAttribute("font-size", "0.24");
      label.setAttribute("font-weight", "700");
      label.setAttribute("fill", isTarget ? palette.svgTargetText : palette.svgText);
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
    this.ringMesh = null;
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
    if (this.beaconMesh) {
      this.beaconMesh.position.y =
        this.beaconMesh.userData.baseY + Math.sin(now * 0.004) * 0.1;
      this.beaconMesh.rotation.y += 0.025;
    }
    if (this.ringMesh) {
      const pulse = 1 + 0.05 * Math.sin(now * 0.0045);
      this.ringMesh.scale.set(pulse, pulse, 1);
    }

    if (this.cameraAnim) {
      const elapsed = now - this.cameraAnim.startTime;
      const t = Math.min(1, elapsed / this.cameraAnim.duration);
      const ease = 1 - Math.pow(1 - t, 3);
      this.camera.position.lerpVectors(this.cameraAnim.fromCam, this.cameraAnim.toCam, ease);
      this.controls.target.lerpVectors(
        this.cameraAnim.fromTarget,
        this.cameraAnim.toTarget,
        ease
      );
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
