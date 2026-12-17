// Bibliotheca Odyssea — Catalog UI Interactions (ES Module)

function getCsrfToken() {
  const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
  if (input) return input.value;
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

document.addEventListener("DOMContentLoaded", () => {
  // Auto-submit sort selector in dashboard
  const sortSelect = document.getElementById("catalog-sort-select");
  if (sortSelect && sortSelect.form) {
    sortSelect.addEventListener("change", () => {
      sortSelect.form.submit();
    });
  }

  // Navbar live search autocomplete
  const autocompleteWrap = document.querySelector(".stitch-autocomplete-wrap[data-search-url]");
  const navDropdown = document.getElementById("navSearchDropdown");
  if (autocompleteWrap && navDropdown) {
    const searchUrl = autocompleteWrap.dataset.searchUrl;
    const searchInput = autocompleteWrap.querySelector('input[name="q"]');
    let debounceTimer = null;
    let activeController = null;

    const closeDropdown = () => {
      navDropdown.classList.add("d-none");
      navDropdown.replaceChildren();
    };

    const renderAutocompleteResults = (results) => {
      navDropdown.replaceChildren();
      if (!results || results.length === 0) {
        const emptyEl = document.createElement("div");
        emptyEl.className = "stitch-autocomplete-empty";
        emptyEl.textContent = "Niciun rezultat găsit.";
        navDropdown.appendChild(emptyEl);
        navDropdown.classList.remove("d-none");
        return;
      }

      results.slice(0, 6).forEach((book) => {
        const row = document.createElement("div");
        row.className = "stitch-autocomplete-item";

        const mainLink = document.createElement("a");
        mainLink.className = "stitch-autocomplete-main";
        mainLink.href = `/books/${encodeURIComponent(book.id)}/`;

        const titleEl = document.createElement("div");
        titleEl.className = "stitch-autocomplete-title";
        titleEl.textContent = book.title || "";

        const metaParts = [book.author, book.shelf_code].filter(Boolean);
        const metaEl = document.createElement("div");
        metaEl.className = "stitch-autocomplete-meta";
        metaEl.textContent = metaParts.join(" · ");

        mainLink.appendChild(titleEl);
        mainLink.appendChild(metaEl);

        const link3d = document.createElement("a");
        link3d.className = "stitch-autocomplete-3d";
        link3d.href = `/explore-3d/?book=${encodeURIComponent(book.id)}`;
        link3d.title = "Localizează în 3D";
        link3d.setAttribute("aria-label", "Localizează în 3D");

        const icon3d = document.createElement("span");
        icon3d.className = "material-symbols-outlined fs-6";
        icon3d.textContent = "deployed_code";
        link3d.appendChild(icon3d);

        row.appendChild(mainLink);
        row.appendChild(link3d);
        navDropdown.appendChild(row);
      });

      navDropdown.classList.remove("d-none");
    };

    if (searchInput && searchUrl) {
      searchInput.addEventListener("input", () => {
        clearTimeout(debounceTimer);
        const query = searchInput.value.trim();
        if (query.length < 2) {
          if (activeController) {
            activeController.abort();
          }
          closeDropdown();
          return;
        }

        debounceTimer = setTimeout(async () => {
          if (activeController) {
            activeController.abort();
          }
          activeController = new AbortController();
          try {
            const resp = await fetch(
              `${searchUrl}?q=${encodeURIComponent(query)}`,
              {
                signal: activeController.signal,
                headers: { "X-Requested-With": "XMLHttpRequest" },
              }
            );
            if (!resp.ok) {
              closeDropdown();
              return;
            }
            const data = await resp.json();
            renderAutocompleteResults(data.results || []);
          } catch (err) {
            if (err && err.name !== "AbortError") {
              closeDropdown();
            }
          }
        }, 220);
      });

      searchInput.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          closeDropdown();
        }
      });

      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          closeDropdown();
        }
      });

      document.addEventListener("click", (event) => {
        if (!autocompleteWrap.contains(event.target)) {
          closeDropdown();
        }
      });
    }
  }

  // Metadata Enrichment button on book_detail.html
  const enrichBtn = document.getElementById("btn-enrich-metadata");
  if (enrichBtn) {
    enrichBtn.addEventListener("click", async () => {
      const endpoint = enrichBtn.dataset.enrichUrl;
      if (!endpoint) return;

      const statusEl = document.getElementById("enrich-status-msg");
      const originalHtml = enrichBtn.innerHTML;
      enrichBtn.disabled = true;
      enrichBtn.innerHTML =
        '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Se încarcă...';

      try {
        const resp = await fetch(endpoint, {
          method: "POST",
          headers: {
            "X-CSRFToken": getCsrfToken(),
            "X-Requested-With": "XMLHttpRequest",
          },
        });
        const data = await resp.json();
        if (statusEl) {
          statusEl.classList.remove("d-none", "alert-success", "alert-warning", "alert-danger");
          if (data.success && data.updated_fields && data.updated_fields.length > 0) {
            statusEl.classList.add("alert-success");
            statusEl.textContent = data.message || "Metadate actualizate!";
            setTimeout(() => window.location.reload(), 800);
          } else if (data.success) {
            statusEl.classList.add("alert-warning");
            statusEl.textContent = data.message || "Nu au fost găsite câmpuri noi.";
          } else {
            statusEl.classList.add("alert-danger");
            statusEl.textContent = data.error || "Eroare la interogarea API.";
          }
        }
      } catch (err) {
        if (statusEl) {
          statusEl.classList.remove("d-none", "alert-success", "alert-warning");
          statusEl.classList.add("alert-danger");
          statusEl.textContent = "Conexiunea cu serviciul de metadate a eșuat.";
        }
      } finally {
        enrichBtn.disabled = false;
        enrichBtn.innerHTML = originalHtml;
      }
    });
  }

  // Gentle architectural light sheen (--mx / --my), prefers-reduced-motion safe
  const prefersReducedMotion =
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!prefersReducedMotion) {
    const glassCards = document.querySelectorAll(
      ".stitch-book-card, .stitch-room-card"
    );
    glassCards.forEach((card) => {
      let rafId = null;
      let lastEvent = null;

      card.addEventListener(
        "pointermove",
        (e) => {
          lastEvent = e;
          if (rafId !== null) return;
          rafId = window.requestAnimationFrame(() => {
            rafId = null;
            if (!lastEvent) return;
            const rect = card.getBoundingClientRect();
            card.style.setProperty("--mx", `${lastEvent.clientX - rect.left}px`);
            card.style.setProperty("--my", `${lastEvent.clientY - rect.top}px`);
            card.style.setProperty("--sheen-opacity", "0.35");
          });
        },
        { passive: true }
      );

      card.addEventListener(
        "pointerleave",
        () => {
          if (rafId !== null) {
            window.cancelAnimationFrame(rafId);
            rafId = null;
          }
          lastEvent = null;
          card.style.removeProperty("--mx");
          card.style.removeProperty("--my");
          card.style.removeProperty("--sheen-opacity");
        },
        { passive: true }
      );
    });
  }
});
