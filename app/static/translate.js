// On-demand page translation with Google's website translator.
//
// Privacy and data: nothing is loaded from Google until someone picks a language.
// The choice is kept in Google's own "googtrans" cookie, so later pages load the
// translator automatically. Choosing English removes the cookie again.
// Anything marked class="notranslate" (phone numbers, emails, names) is left as is.

(function () {
  "use strict";

  const LANGUAGES = "hi,bn,mr,te,ta,gu,ur,kn,or,ml,pa,as";
  const selects = document.querySelectorAll(".lang-select");
  if (!selects.length) return;

  function chosenLanguage() {
    const match = document.cookie.match(/(?:^|;\s*)googtrans=\/[^/]*\/([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "en";
  }

  function setCookie(value, maxAge) {
    // Set it for this host, and for the parent domain too (Google reads either).
    const parts = location.hostname.split(".");
    const domains = [""];
    if (parts.length > 1) domains.push("; domain=." + parts.slice(-2).join("."));
    domains.forEach((d) => {
      document.cookie = `googtrans=${value}; path=/; max-age=${maxAge}; SameSite=Lax${d}`;
    });
  }

  function loadTranslator() {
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
      const wanted = chosenLanguage();
      let tries = 0;
      const timer = setInterval(function () {
        const combo = document.querySelector(".goog-te-combo");
        if (combo && combo.options.length > 1) {
          clearInterval(timer);
          if (combo.value !== wanted) {
            combo.value = wanted;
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

  const current = chosenLanguage();
  selects.forEach((select) => {
    select.value = select.querySelector(`option[value="${current}"]`) ? current : "en";
    select.addEventListener("change", function () {
      if (select.value === "en") {
        setCookie("", 0);                         // forget the choice
      } else {
        setCookie(`/en/${select.value}`, 60 * 60 * 24 * 365);
      }
      location.reload();                          // the translator picks up the cookie on load
    });
  });

  if (current !== "en") loadTranslator();
})();
