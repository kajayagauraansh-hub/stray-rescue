// Makes the − / + capacity buttons instant: they send the change in the
// background instead of reloading the page. Without JavaScript they still
// work as normal form buttons.

(function () {
  "use strict";

  const panel = document.getElementById("capacity");
  if (!panel) return;

  const availableEl = document.getElementById("cap-available");
  const totalEl = document.getElementById("cap-total");
  const bar = document.getElementById("cap-bar");
  const statusEl = document.getElementById("cap-status");

  function show(available, total) {
    availableEl.textContent = available;
    totalEl.textContent = total;
    bar.style.setProperty("--fill", (total ? (available / total) * 100 : 0) + "%");
    // Restart the little "pop" animation on the number.
    availableEl.classList.remove("pop");
    void availableEl.offsetWidth;
    availableEl.classList.add("pop");
  }

  panel.querySelectorAll(".cap-form").forEach(function (form) {
    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const button = e.submitter || form.querySelector("button");
      const body = new FormData(form);
      body.set("change", button.value);

      button.disabled = true;
      try {
        const res = await fetch(form.action, {
          method: "POST",
          body: body,
          headers: { Accept: "application/json" },
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Couldn't save");
        show(data.available, data.total);
        statusEl.textContent = "Saved.";
      } catch (err) {
        statusEl.textContent = "Couldn't save that change. Please check your connection and try again.";
      } finally {
        button.disabled = false;
      }
    });
  });
})();
