/* Bibliotheca Odyssea — Editorial Motion (Lenis + GSAP) & Theme Switcher */

function applyThemeIcons(theme) {
  const iconName = theme === "dark" ? "light_mode" : "dark_mode";
  const label = theme === "dark"
    ? "Comută la modul luminos"
    : "Comută la modul întunecat";

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
    const icon = btn.querySelector("[data-theme-icon]");
    if (icon) {
      icon.textContent = iconName;
    }
  });
}

function initThemeSwitcher() {
  const current = document.documentElement.dataset.theme || localStorage.getItem("bo-theme") || "light";
  document.documentElement.dataset.theme = current;
  applyThemeIcons(current);

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const active = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
      const next = active === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try {
        localStorage.setItem("bo-theme", next);
      } catch (_) {
        // Ignore storage errors
      }
      applyThemeIcons(next);
      window.dispatchEvent(new CustomEvent("bo:themechange", { detail: { theme: next } }));
    });
  });
}

function initScrollCondensedNavbar(lenis) {
  const navbar = document.querySelector(".stitch-navbar");
  if (!navbar) return;

  const update = (scrollY) => {
    const y = typeof scrollY === "number" ? scrollY : (window.scrollY || window.pageYOffset || 0);
    navbar.classList.toggle("is-scrolled", y > 24);
  };

  update();
  window.addEventListener("scroll", () => update(), { passive: true });

  if (lenis) {
    lenis.on("scroll", ({ scroll }) => update(scroll));
  }
}

function initMagneticPills(gsap) {
  if (!gsap) return;
  const elements = document.querySelectorAll(".bo-magnetic");
  if (elements.length === 0) return;

  const maxPull = 4;

  elements.forEach((el) => {
    const xTo = gsap.quickTo(el, "x", { duration: 0.28, ease: "power3.out" });
    const yTo = gsap.quickTo(el, "y", { duration: 0.28, ease: "power3.out" });

    el.addEventListener("pointermove", (e) => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const relX = (e.clientX - rect.left) / rect.width - 0.5;
      const relY = (e.clientY - rect.top) / rect.height - 0.5;
      const dx = Math.max(-maxPull, Math.min(maxPull, relX * 2 * maxPull));
      const dy = Math.max(-maxPull, Math.min(maxPull, relY * 2 * maxPull));
      xTo(dx);
      yTo(dy);
    });

    el.addEventListener("pointerleave", () => {
      gsap.to(el, {
        x: 0,
        y: 0,
        duration: 0.45,
        ease: "elastic.out(1, 0.5)",
        overwrite: "auto",
      });
    });
  });
}

function initKpiCountUp(gsap) {
  if (!gsap) return;
  const elements = document.querySelectorAll("[data-count-up]");
  if (elements.length === 0) return;

  elements.forEach((el) => {
    const raw = (el.getAttribute("data-count-up") || el.textContent || "").trim();
    const target = parseInt(raw.replace(/[^\d-]/g, ""), 10);
    if (!Number.isFinite(target) || target <= 0) return;

    const state = { val: 0 };
    el.textContent = "0";
    gsap.to(state, {
      val: target,
      duration: 0.65,
      ease: "power2.out",
      onUpdate: () => {
        el.textContent = String(Math.round(state.val));
      },
      onComplete: () => {
        el.textContent = String(target);
      },
    });
  });
}

function initEditorialMotion() {
  const prefersReduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (prefersReduced) {
    initScrollCondensedNavbar(null);
    return;
  }

  const gsap = window.gsap;
  const ScrollTrigger = window.ScrollTrigger;
  const Lenis = window.Lenis;

  if (gsap && ScrollTrigger) {
    gsap.registerPlugin(ScrollTrigger);
  }

  let lenis = null;
  if (Lenis && gsap) {
    lenis = new Lenis({
      duration: 1.05,
      easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      smoothWheel: true,
      prevent: (node) => Boolean(node.closest("[data-lenis-prevent]")),
    });

    window.boLenis = lenis;

    if (ScrollTrigger) {
      lenis.on("scroll", ScrollTrigger.update);
    }

    gsap.ticker.add((time) => {
      lenis.raf(time * 1000);
    });
    gsap.ticker.lagSmoothing(0);
  }

  initScrollCondensedNavbar(lenis);
  initMagneticPills(gsap);
  initKpiCountUp(gsap);

  if (gsap) {
    const targets = document.querySelectorAll(".editorial-reveal, .stitch-room-card, .stitch-book-card");
    if (targets.length > 0) {
      const capped = Array.from(targets).slice(0, 24);
      gsap.from(capped, {
        opacity: 0,
        y: 14,
        duration: 0.45,
        stagger: 0.03,
        ease: "power2.out",
        clearProps: "all",
      });
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initThemeSwitcher();
  initEditorialMotion();
});
