const STORAGE_KEY = "bo_ai_chat_history_v2";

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

function createStatusBadge(book) {
  const span = document.createElement("span");
  span.className = "stitch-badge";
  if (book.status === "AVAILABLE") {
    span.classList.add("stitch-badge-available");
    span.textContent = "● La raft";
  } else if (book.status === "BORROWED") {
    span.classList.add("stitch-badge-borrowed");
    span.textContent = "Împrumutată";
  } else {
    span.classList.add("stitch-badge-unavailable");
    span.textContent = "Indisponibilă";
  }
  return span;
}

function buildMiniBookCard(book, index = 0, baseDelayMs = 50) {
  const card = document.createElement("div");
  card.className = "stitch-ai-book-card stitch-ai-card-enter";
  card.style.animationDelay = `${baseDelayMs + Math.min(index, 6) * 70}ms`;

  const top = document.createElement("div");
  top.className = "d-flex align-items-center justify-content-between gap-2 mb-1";

  const shelfPill = document.createElement("span");
  shelfPill.className = "stitch-shelf-pill";
  shelfPill.textContent = `${book.room} · ${book.shelf_code}`;
  top.appendChild(shelfPill);
  top.appendChild(createStatusBadge(book));

  const title = document.createElement("div");
  title.className = "fw-bold bo-text-primary";
  title.style.fontSize = "0.84rem";
  title.textContent = book.title;

  const author = document.createElement("div");
  author.className = "fw-semibold mb-2";
  author.style.fontSize = "0.76rem";
  author.style.color = "var(--stitch-primary)";
  author.textContent = book.author;

  const actions = document.createElement("div");
  actions.className = "d-flex align-items-center gap-2";

  const detailLink = document.createElement("a");
  detailLink.href = book.detail_url || "#";
  detailLink.className = "btn btn-sm btn-stitch-outline py-1 px-2";
  detailLink.style.fontSize = "0.74rem";
  detailLink.textContent = book.requires_login ? "Autentificare" : "Detalii";

  const locateLink = document.createElement("a");
  locateLink.href = book.explore_3d_url || "#";
  locateLink.className = "btn btn-sm btn-stitch-primary py-1 px-2 d-inline-flex align-items-center gap-1";
  locateLink.style.fontSize = "0.74rem";
  const icon = document.createElement("span");
  icon.className = "material-symbols-outlined";
  icon.style.fontSize = "14px";
  icon.textContent = "view_in_ar";
  locateLink.appendChild(icon);
  locateLink.appendChild(document.createTextNode("3D"));

  actions.appendChild(detailLink);
  actions.appendChild(locateLink);

  card.appendChild(top);
  card.appendChild(title);
  card.appendChild(author);
  card.appendChild(actions);
  return card;
}

function buildWebSourceCard(webSource, delayMs = 60) {
  const card = document.createElement("div");
  card.className = "stitch-ai-source-card stitch-ai-card-enter mt-2";
  card.style.animationDelay = `${delayMs}ms`;

  const header = document.createElement("div");
  header.className = "d-flex align-items-center justify-content-between gap-2 mb-1";

  const badge = document.createElement("span");
  badge.className = "stitch-ai-source-badge";
  badge.textContent = webSource.source_name || "Web";

  const title = document.createElement("span");
  title.className = "fw-semibold bo-text-primary text-truncate";
  title.style.fontSize = "0.78rem";
  title.textContent = webSource.title || "";

  header.appendChild(badge);
  header.appendChild(title);

  const links = document.createElement("div");
  links.className = "d-flex align-items-center flex-wrap gap-2 mt-1";

  if (webSource.source_url) {
    const srcLink = document.createElement("a");
    srcLink.href = webSource.source_url;
    srcLink.target = "_blank";
    srcLink.rel = "noopener noreferrer";
    srcLink.className = "stitch-ai-source-link";
    srcLink.textContent = "Citește sursa ↗";
    links.appendChild(srcLink);
  }

  if (webSource.google_search_url) {
    const gLink = document.createElement("a");
    gLink.href = webSource.google_search_url;
    gLink.target = "_blank";
    gLink.rel = "noopener noreferrer";
    gLink.className = "stitch-ai-source-link";
    gLink.textContent = "Caută pe Google ↗";
    links.appendChild(gLink);
  }

  card.appendChild(header);
  card.appendChild(links);
  return card;
}

document.addEventListener("DOMContentLoaded", () => {
  const dock = document.querySelector(".stitch-floating-dock");
  const toggleBtn = document.getElementById("aiAssistantToggle");
  const drawer = document.getElementById("aiAssistantDrawer");
  const closeBtn = document.getElementById("aiAssistantClose");
  const clearBtn = document.getElementById("aiAssistantClear");
  const messagesEl = document.getElementById("aiAssistantMessages");
  const suggestionsEl = document.getElementById("aiAssistantSuggestions");
  const form = document.getElementById("aiAssistantForm");
  const input = document.getElementById("aiAssistantInput");
  const sendBtn = document.getElementById("aiAssistantSend");
  const modeLabel = document.getElementById("aiAssistantModeLabel");

  if (!dock || !toggleBtn || !drawer || !messagesEl || !form || !input) return;

  const endpoint = dock.dataset.assistantEndpoint || "/api/assistant/chat/";
  let history = [];

  function saveHistory() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-16)));
    } catch (_) {
      // Ignore storage quota errors
    }
  }

  function renderWelcome() {
    messagesEl.textContent = "";
    appendMessage({
      role: "assistant",
      text: "Salut! Sunt Asistentul Cărți AI. Caut în cele 1.927 de cărți din bibliotecă și extrag automat informații live de pe Wikipedia & Open Library — fără cheie API.",
      books: [],
      web_source: null,
    }, false);
  }

  function appendMessage(entry, persist = true, autoScroll = true) {
    const wrapper = document.createElement("div");
    wrapper.className = `stitch-ai-msg ${entry.role === "user" ? "user" : "assistant"}`;

    const bubble = document.createElement("div");
    bubble.className = "stitch-ai-bubble";
    bubble.textContent = entry.text;
    wrapper.appendChild(bubble);

    if (entry.web_source) {
      wrapper.appendChild(buildWebSourceCard(entry.web_source, 60));
    }

    if (Array.isArray(entry.books) && entry.books.length > 0) {
      const list = document.createElement("div");
      list.className = "d-flex flex-column gap-2 mt-2";
      const baseDelay = entry.web_source ? 110 : 50;
      entry.books.forEach((b, idx) => {
        list.appendChild(buildMiniBookCard(b, idx, baseDelay));
      });
      wrapper.appendChild(list);
    }

    messagesEl.appendChild(wrapper);
    if (autoScroll) {
      if (entry.role === "user") {
        messagesEl.scrollTo({ top: messagesEl.scrollHeight, behavior: "smooth" });
      } else {
        requestAnimationFrame(() => {
          const targetTop = Math.max(0, wrapper.offsetTop - 12);
          messagesEl.scrollTo({ top: targetTop, behavior: "smooth" });
        });
      }
    }

    if (persist) {
      history.push({
        role: entry.role,
        text: entry.text,
        books: entry.books || [],
        web_source: entry.web_source || null,
      });
      saveHistory();
    }
  }

  function showTyping() {
    hideTyping();
    const el = document.createElement("div");
    el.id = "aiTypingIndicator";
    el.className = "stitch-ai-msg assistant";

    const bubble = document.createElement("div");
    bubble.className = "stitch-ai-bubble stitch-ai-typing";

    const wave = document.createElement("div");
    wave.className = "stitch-ai-typing-wave";
    for (let i = 0; i < 3; i += 1) {
      wave.appendChild(document.createElement("span"));
    }

    const label = document.createElement("span");
    label.className = "stitch-ai-typing-text";
    label.textContent = "Scanez catalogul & web-ul...";

    bubble.appendChild(wave);
    bubble.appendChild(label);
    el.appendChild(bubble);
    messagesEl.appendChild(el);
    messagesEl.scrollTo({ top: messagesEl.scrollHeight, behavior: "smooth" });
  }

  function hideTyping() {
    const el = document.getElementById("aiTypingIndicator");
    if (el) el.remove();
  }

  function updateSuggestions(items) {
    if (!suggestionsEl || !Array.isArray(items) || items.length === 0) return;
    suggestionsEl.textContent = "";
    for (const text of items) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "stitch-ai-chip";
      btn.dataset.prompt = text;
      btn.textContent = text;
      suggestionsEl.appendChild(btn);
    }
  }

  function openDrawer() {
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    toggleBtn.setAttribute("aria-expanded", "true");

    const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (window.gsap && !prefersReduced) {
      window.gsap.killTweensOf(drawer);
      window.gsap.fromTo(
        drawer,
        { opacity: 0, y: 22, scale: 0.94 },
        { opacity: 1, y: 0, scale: 1, duration: 0.36, ease: "back.out(1.4)", clearProps: "transform,opacity" }
      );
    }

    setTimeout(() => input.focus(), 80);
  }

  function closeDrawer() {
    const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (window.gsap && !prefersReduced && drawer.classList.contains("is-open")) {
      window.gsap.killTweensOf(drawer);
      window.gsap.to(drawer, {
        opacity: 0,
        y: 16,
        scale: 0.95,
        duration: 0.2,
        ease: "power2.in",
        onComplete: () => {
          drawer.classList.remove("is-open");
          drawer.setAttribute("aria-hidden", "true");
          toggleBtn.setAttribute("aria-expanded", "false");
          window.gsap.set(drawer, { clearProps: "transform,opacity" });
        },
      });
      return;
    }

    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    toggleBtn.setAttribute("aria-expanded", "false");
  }

  async function sendMessage(text) {
    const clean = text.trim();
    if (!clean) return;
    appendMessage({ role: "user", text: clean });
    input.value = "";
    sendBtn.disabled = true;
    showTyping();

    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({
          message: clean,
          history: history.slice(-6).map((h) => ({ role: h.role, text: h.text })),
        }),
      });
      const data = await resp.json();
      hideTyping();
      if (!resp.ok) {
        appendMessage({ role: "assistant", text: data.error || "A apărut o eroare la procesarea întrebării." });
      } else {
        if (modeLabel) {
          if (data.mode === "gemini_rag") modeLabel.textContent = "Gemini AI + Web";
          else if (data.mode === "ollama_rag") modeLabel.textContent = "Ollama AI + Catalog";
          else modeLabel.textContent = "Catalog + Web Live";
        }
        appendMessage({
          role: "assistant",
          text: data.reply || "Nu am un răspuns disponibil.",
          books: data.books || [],
          web_source: data.web_source || null,
        });
        updateSuggestions(data.suggestions);
      }
    } catch (_) {
      hideTyping();
      appendMessage({ role: "assistant", text: "Conexiunea cu asistentul a eșuat. Verifică serverul și încearcă din nou." });
    } finally {
      sendBtn.disabled = false;
      input.focus();
    }
  }

  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "[]");
    if (Array.isArray(saved) && saved.length > 0) {
      history = saved;
      for (const item of history) {
        appendMessage(item, false, false);
      }
      messagesEl.scrollTop = messagesEl.scrollHeight;
    } else {
      renderWelcome();
    }
  } catch (_) {
    renderWelcome();
  }

  toggleBtn.addEventListener("click", () => {
    if (!drawer.classList.contains("is-open")) openDrawer();
    else closeDrawer();
  });
  closeBtn?.addEventListener("click", closeDrawer);
  clearBtn?.addEventListener("click", () => {
    history = [];
    sessionStorage.removeItem(STORAGE_KEY);
    renderWelcome();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("is-open")) {
      closeDrawer();
    }
  });

  document.addEventListener("click", (e) => {
    if (!drawer.classList.contains("is-open")) return;
    const target = e.target;
    if (target instanceof Node && !drawer.contains(target) && !toggleBtn.contains(target)) {
      closeDrawer();
    }
  });

  suggestionsEl?.addEventListener("click", (e) => {
    const btn = e.target.closest(".stitch-ai-chip");
    if (btn && btn.dataset.prompt) {
      sendMessage(btn.dataset.prompt);
    }
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });
});
