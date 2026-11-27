// Page-wide effects: scroll reveals, active nav link, scroll progress,
// parallax, pointer tilt, glass highlights, and the lite-mode toggle.
// Every effect is optional: without this script the page still works.

(function () {
  "use strict";

  const root = document.documentElement;
  const lite = root.classList.contains("lite");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(pointer: fine)").matches;

  // Tells the CSS that JavaScript is running, so it is safe to hide
  // [data-reveal] elements until they scroll into view.
  root.classList.add("js");

  // ---------- Lite mode toggle (footer) ----------
  const toggle = document.getElementById("lite-toggle");
  if (toggle) {
    toggle.querySelector("span").textContent = lite ? "on" : "off";
    toggle.addEventListener("click", function () {
      try { localStorage.setItem("lite", lite ? "0" : "1"); } catch (e) {}
      location.reload();
    });
  }

  // ---------- Reveal elements as they scroll into view ----------
  const revealables = document.querySelectorAll("[data-reveal]");
  if (lite || !("IntersectionObserver" in window)) {
    revealables.forEach((el) => el.classList.add("in"));
  } else {
    const revealObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            revealObserver.unobserve(entry.target);   // animate only once
          }
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 }
    );
    revealables.forEach((el) => revealObserver.observe(el));

    // Anything already on screen at load animates in straight away, rather than
    // waiting for the observer (which some browsers run late).
    requestAnimationFrame(() => {
      revealables.forEach((el) => {
        if (el.getBoundingClientRect().top < window.innerHeight) {
          el.classList.add("in");
          revealObserver.unobserve(el);
        }
      });
    });
  }

  // ---------- Highlight the nav link for the section on screen ----------
  const navLinks = document.querySelectorAll(".nav-links a");
  if (navLinks.length && "IntersectionObserver" in window) {
    const linkFor = {};
    navLinks.forEach((a) => (linkFor[a.getAttribute("href").slice(1)] = a));
    const sectionObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          navLinks.forEach((a) => a.classList.remove("active"));
          const link = linkFor[entry.target.id];
          if (link) {
            link.classList.add("active");
            link.scrollIntoView({ block: "nearest", inline: "nearest" }); // keeps it visible on phones
          }
        });
      },
      { rootMargin: "-45% 0px -50% 0px" }   // "on screen" = crossing the middle of the viewport
    );
    document.querySelectorAll("section[id]").forEach((s) => sectionObserver.observe(s));
  }

  // ---------- Scroll progress bar and parallax ----------
  const blobs = document.querySelectorAll(".blob[data-depth]");
  const stack = document.querySelector(".card-stack");
  let ticking = false;

  function onScroll() {
    const y = window.scrollY;
    const max = root.scrollHeight - window.innerHeight;
    root.style.setProperty("--progress", max > 0 ? (y / max).toFixed(4) : 0);

    if (!lite && !reducedMotion) {
      // Background layers move at different speeds, which reads as depth.
      blobs.forEach((b) => {
        b.style.transform = `translate3d(0, ${y * parseFloat(b.dataset.depth)}px, 0)`;
      });
      // The hero card stack drifts up and tips back as you scroll past it.
      if (stack && y < window.innerHeight * 1.2) {
        stack.style.setProperty("--sy", `${y * -0.15}px`);
        stack.style.setProperty("--sx", `${Math.min(y * 0.02, 18)}deg`);
      }
    }
    ticking = false;
  }

  window.addEventListener("scroll", () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(onScroll);
    }
  }, { passive: true });
  onScroll();

  if (lite || reducedMotion) return;

  // ---------- Pointer effects (mouse / trackpad only) ----------
  if (!finePointer) return;

  // 3D tilt: the element leans toward the pointer.
  document.querySelectorAll("[data-tilt]").forEach((el) => {
    const target = el.classList.contains("scene") ? el.querySelector(".card-stack") : el;
    const strength = el.classList.contains("scene") ? 16 : 7;

    el.addEventListener("pointermove", (e) => {
      const r = el.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;    // -0.5 … 0.5
      const py = (e.clientY - r.top) / r.height - 0.5;
      target.style.setProperty("--ry", `${px * strength}deg`);
      target.style.setProperty("--rx", `${-py * strength}deg`);
    });
    el.addEventListener("pointerleave", () => {
      target.style.setProperty("--ry", "0deg");
      target.style.setProperty("--rx", "0deg");
    });
  });

  // Liquid-glass highlight follows the pointer across each panel.
  document.addEventListener("pointermove", (e) => {
    const glass = e.target.closest && e.target.closest(".glass");
    if (!glass) return;
    const r = glass.getBoundingClientRect();
    glass.style.setProperty("--mx", `${e.clientX - r.left}px`);
    glass.style.setProperty("--my", `${e.clientY - r.top}px`);
    glass.style.setProperty("--glow", "1");
  }, { passive: true });
  document.addEventListener("pointerout", (e) => {
    const glass = e.target.closest && e.target.closest(".glass");
    if (glass && !glass.contains(e.relatedTarget)) glass.style.setProperty("--glow", "0.6");
  });
})();
