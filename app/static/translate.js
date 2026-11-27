// On-demand page translation with Google's website translator.
//
// Privacy and data: nothing is loaded from Google until someone picks a language.
//
// The app keeps its own note of the chosen language (in localStorage) and that
// note decides whether Google is loaded at all. Google also keeps a "googtrans"
// cookie, but some browsers (e.g. Safari) end up with several copies of it that
// are hard to remove, so it is never trusted to mean "English". If the note says
// English, Google isn't loaded, so the page can't stay translated.
// Anything marked class="notranslate" (phone numbers, emails, names) is left as is.
// Key lines use our own hand-written translations from phrases.js where we have them.

(function () {
  "use strict";

  const LANGUAGES = "hi,bn,mr,te,ta,gu,ur,kn,or,ml,pa,as";
  const STORAGE_KEY = "lang";
  const selects = document.querySelectorAll(".lang-select");
  if (!selects.length) return;

  // ---------- Remembering the choice ----------

  function savedChoice() {
    try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }

  function remember(lang) {
    try { localStorage.setItem(STORAGE_KEY, lang); } catch (e) { /* private mode: cookie only */ }
  }

  function googleCookieLanguage() {
    const match = document.cookie.match(/(?:^|;\s*)googtrans=\/[^/]*\/([^;]+)/);
    return match ? decodeURIComponent(match[1]) : null;
  }

  function chosenLanguage() {
    // Our own note wins; the cookie only matters if there's no note (e.g. private browsing).
    return savedChoice() || googleCookieLanguage() || "en";
  }

  // ---------- Google's cookie ----------

  // Every domain spelling a "googtrans" cookie might have been saved under:
  // none (this host only), this host, and each parent domain, with and without a dot.
  function cookieDomains() {
    const host = location.hostname;
    const parts = host.split(".");
    const domains = ["", `; domain=${host}`, `; domain=.${host}`];
    for (let i = 1; i < parts.length - 1; i++) {
      const parent = parts.slice(i).join(".");
      domains.push(`; domain=${parent}`, `; domain=.${parent}`);
    }
    return domains;
  }

  function clearGoogleCookies() {
    const paths = new Set(["/", location.pathname]);
    cookieDomains().forEach((domain) => {
      paths.forEach((path) => {
        document.cookie = `googtrans=; path=${path}; expires=Thu, 01 Jan 1970 00:00:00 GMT${domain}`;
      });
    });
  }

  function setGoogleCookie(lang) {
    clearGoogleCookies();               // start clean, so there's exactly one copy
    document.cookie = `googtrans=/en/${lang}; path=/; max-age=${60 * 60 * 24 * 365}; SameSite=Lax`;
  }

  // ---------- Loading Google's translator ----------

  function loadTranslator(lang) {
    const holder = document.createElement("div");
    holder.id = "google_translate_element";
    holder.hidden = true;
    document.body.appendChild(holder);

    window.googleTranslateElementInit = function () {
      new google.translate.TranslateElement(
        { pageLanguage: "en", includedLanguages: LANGUAGES, autoDisplay: false },
        "google_translate_element"
      );
      // Google usually applies the cookie's language by itself. As a fallback,
      // pick it in Google's own (hidden) menu once that menu appears.
      let tries = 0;
      const timer = setInterval(function () {
        const combo = document.querySelector(".goog-te-combo");
        if (combo && combo.options.length > 1) {
          clearInterval(timer);
          if (combo.value !== lang) {
            combo.value = lang;
            combo.dispatchEvent(new Event("change"));
          }
        } else if (++tries > 50) {
          clearInterval(timer);                     // give up after ~10 seconds
        }
      }, 200);
    };
    const script = document.createElement("script");
    script.src = "https://translate.google.com/translate_a/element.js?cb=googleTranslateElementInit";
    script.onerror = function () {
      const note = document.getElementById("translate-note");
      if (note) {
        note.hidden = false;
        note.textContent = "Translation couldn't load. Please check your connection and try again.";
      }
    };
    document.head.appendChild(script);
    document.documentElement.classList.add("translated");
    const note = document.getElementById("translate-note");
    if (note) note.hidden = false;
  }

  // ---------- Switching language ----------

  function reloadFresh() {
    // Open a fresh copy of the page rather than reloading it: pages shown after a
    // form was sent (a failed login, a report with errors) would otherwise ask to
    // send the form again. The report form only accepts posts, so go to the home page.
    const target = location.pathname === "/report" ? "/" : location.pathname + location.search;
    location.replace(target);
  }

  const current = chosenLanguage();
  selects.forEach((select) => {
    select.value = select.querySelector(`option[value="${current}"]`) ? current : "en";
    select.addEventListener("change", function () {
      remember(select.value);
      if (select.value === "en") {
        clearGoogleCookies();
      } else {
        setGoogleCookie(select.value);
      }
      reloadFresh();
    });
  });

  // Put in our own hand-written text for key lines (phrases.js), and keep Google off them.
  function useOwnPhrases(lang) {
    const phrases = (window.SR_PHRASES || {})[lang];
    if (!phrases) return;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const phrase = phrases[el.dataset.i18n];
      if (!phrase) return;
      el.innerHTML = phrase;
      el.lang = lang;
      el.classList.add("notranslate");
    });
  }

  if (current === "en") {
    clearGoogleCookies();               // tidy up any copies Google left behind
  } else {
    useOwnPhrases(current);
    setGoogleCookie(current);
    loadTranslator(current);
  }
})();
