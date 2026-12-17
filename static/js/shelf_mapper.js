/**
 * Admin 3D Shelf Mapper Module
 * Handles "Mod Mapare 3D" toggle, click-to-reposition on floor, manual (X,Y,Z) & mesh_name editing,
 * and PATCH persistence to /api/shelves/<id>/position/.
 */

function getCookie(name) {
  const cookies = document.cookie ? document.cookie.split(";") : [];
  for (const raw of cookies) {
    const cookie = raw.trim();
    if (cookie.startsWith(`${name}=`)) {
      return decodeURIComponent(cookie.slice(name.length + 1));
    }
  }
  return "";
}

export class ShelfMapper {
  constructor(viewer, positionUrlTemplate) {
    this.viewer = viewer;
    this.positionUrlTemplate = positionUrlTemplate;
    this.active = false;
    this.selectedShelf = null;

    this.toggleEl = document.getElementById("mappingModeToggle");
    this.panelEl = document.getElementById("shelfMapperPanel");
    this.formEl = document.getElementById("shelfMapperForm");
    this.labelEl = document.getElementById("mapperSelectedLabel");
    this.shelfIdEl = document.getElementById("mapperShelfId");
    this.xEl = document.getElementById("mapperX");
    this.yEl = document.getElementById("mapperY");
    this.zEl = document.getElementById("mapperZ");
    this.meshNameEl = document.getElementById("mapperMeshName");
    this.saveBtn = document.getElementById("mapperSaveBtn");
    this.statusEl = document.getElementById("mapperStatus");

    this._bindEvents();
  }

  isEnabled() {
    return Boolean(this.toggleEl && this.panelEl && this.formEl);
  }

  isActive() {
    return this.active;
  }

  _bindEvents() {
    if (!this.isEnabled()) return;

    this.toggleEl.addEventListener("change", () => {
      this.active = this.toggleEl.checked;
      this.panelEl.classList.toggle("d-none", !this.active);
      if (!this.active) {
        this._setStatus("", "");
      }
    });

    const previewPosition = () => {
      if (!this.selectedShelf) return;
      const x = parseFloat(this.xEl.value);
      const y = parseFloat(this.yEl.value);
      const z = parseFloat(this.zEl.value);
      if ([x, y, z].every(Number.isFinite)) {
        this.viewer.moveShelfMesh(this.selectedShelf.id, x, y, z);
      }
    };

    this.xEl.addEventListener("input", previewPosition);
    this.yEl.addEventListener("input", previewPosition);
    this.zEl.addEventListener("input", previewPosition);

    this.formEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      await this.saveCurrentPosition();
    });
  }

  selectShelf(shelf) {
    if (!this.isEnabled() || !shelf) return;
    this.selectedShelf = shelf;
    this.shelfIdEl.value = shelf.id;
    this.labelEl.textContent = `Raft ${shelf.shelf_code}`;
    this.xEl.value = Number(shelf.position_x).toFixed(3);
    this.yEl.value = Number(shelf.position_y).toFixed(3);
    this.zEl.value = Number(shelf.position_z).toFixed(3);
    this.meshNameEl.value = shelf.mesh_name || "";
    this.saveBtn.disabled = false;
    this._setStatus("", "");
  }

  handleFloorClick(point) {
    if (!this.active || !this.selectedShelf) return;
    const x = Number(point.x.toFixed(3));
    const y = Number((Number(this.yEl.value) || 0).toFixed(3));
    const z = Number(point.z.toFixed(3));

    this.xEl.value = x.toFixed(3);
    this.yEl.value = y.toFixed(3);
    this.zEl.value = z.toFixed(3);
    this.viewer.moveShelfMesh(this.selectedShelf.id, x, y, z);
    this._setStatus("Poziție previzualizată. Apasă «Salvează» pentru confirmare.", "text-primary");
  }

  async saveCurrentPosition() {
    if (!this.selectedShelf) return;

    const shelfId = this.selectedShelf.id;
    const url = this.positionUrlTemplate.replace("00000000-0000-0000-0000-000000000000", shelfId);
    const csrfInput = this.formEl.querySelector("input[name='csrfmiddlewaretoken']");
    const csrfToken = getCookie("csrftoken") || (csrfInput ? csrfInput.value : "");

    const payload = {
      position_x: parseFloat(this.xEl.value),
      position_y: parseFloat(this.yEl.value),
      position_z: parseFloat(this.zEl.value),
      mesh_name: this.meshNameEl.value.trim(),
    };

    this.saveBtn.disabled = true;
    this._setStatus("Se salvează...", "text-muted");

    try {
      const response = await fetch(url, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Eroare la salvarea poziției.");
      }

      const updated = data.shelf;
      Object.assign(this.selectedShelf, updated);
      this.viewer.moveShelfMesh(
        updated.id,
        updated.position_x,
        updated.position_y,
        updated.position_z
      );
      this.viewer.render2DSchematic();
      this._setStatus("Poziție salvată în baza de date.", "text-success");
    } catch (err) {
      this._setStatus(err.message || "Eroare la salvare.", "text-danger");
    } finally {
      this.saveBtn.disabled = false;
    }
  }

  _setStatus(message, className) {
    if (!this.statusEl) return;
    this.statusEl.className = `small mt-2 ${className}`;
    this.statusEl.textContent = message;
  }
}
