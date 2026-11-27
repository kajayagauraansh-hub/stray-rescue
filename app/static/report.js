// Report form helpers: the location map and shrinking photos before upload.
// The map library (Leaflet) only downloads when the form is near the screen,
// so people who never scroll to the form don't spend data on it.

(function () {
  "use strict";

  const latInput = document.getElementById("latitude");
  const lngInput = document.getElementById("longitude");
  const accInput = document.getElementById("accuracy");
  const statusEl = document.getElementById("locate-status");
  const mapEl = document.getElementById("map");

  // ---------- If the form came back with errors, jump to it ----------
  if (document.getElementById("form-errors")) {
    document.getElementById("report").scrollIntoView();
  }

  // ---------- Lazy-load Leaflet ----------
  const LEAFLET = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/";
  let leafletPromise = null;

  function loadLeaflet() {
    if (!leafletPromise) {
      leafletPromise = new Promise((resolve, reject) => {
        const css = document.createElement("link");
        css.rel = "stylesheet";
        css.href = LEAFLET + "leaflet.min.css";
        document.head.appendChild(css);

        const js = document.createElement("script");
        js.src = LEAFLET + "leaflet.min.js";
        js.onload = resolve;
        js.onerror = reject;
        document.head.appendChild(js);
      });
    }
    return leafletPromise;
  }

  let map = null;
  let marker = null;

  function setPin(lat, lng, accuracy) {
    latInput.value = lat.toFixed(6);
    lngInput.value = lng.toFixed(6);
    accInput.value = accuracy == null ? "" : Math.round(accuracy);
    if (!map) return;
    if (marker) {
      marker.setLatLng([lat, lng]);
    } else {
      marker = L.marker([lat, lng], { draggable: true }).addTo(map);
      // Dragging the pin by hand means the GPS accuracy no longer applies.
      marker.on("dragend", function () {
        const p = marker.getLatLng();
        setPin(p.lat, p.lng, null);
      });
    }
  }

  function initMap() {
    return loadLeaflet().then(function () {
      if (map) return map;
      mapEl.innerHTML = "";
      map = L.map(mapEl).setView([22.5, 79.0], 4);   // centre of India
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(map);

      // If the form came back with an error, show the pin where it was.
      if (latInput.value && lngInput.value) {
        const lat = parseFloat(latInput.value), lng = parseFloat(lngInput.value);
        setPin(lat, lng, accInput.value ? parseFloat(accInput.value) : null);
        map.setView([lat, lng], 16);
      }

      map.on("click", function (e) {
        setPin(e.latlng.lat, e.latlng.lng, null);
        statusEl.textContent = "Pin placed. Drag it to adjust.";
        statusEl.classList.remove("error-text");
      });
      return map;
    }).catch(function () {
      mapEl.innerHTML = '<span class="map-loading">The map could not load. Please use "Use my current location".</span>';
    });
  }

  if ("IntersectionObserver" in window) {
    const mapObserver = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        mapObserver.disconnect();
        initMap();
      }
    }, { rootMargin: "600px 0px" });   // start loading a little before it's visible
    mapObserver.observe(mapEl);
  } else {
    initMap();
  }

  // ---------- "Use my current location" ----------
  document.getElementById("locate-btn").addEventListener("click", function () {
    if (!navigator.geolocation) {
      statusEl.textContent = "Your browser can't share location. Please tap the map instead.";
      return;
    }
    statusEl.textContent = "Finding your location…";
    navigator.geolocation.getCurrentPosition(
      function (pos) {
        const { latitude, longitude, accuracy } = pos.coords;
        initMap().then(function () {
          setPin(latitude, longitude, accuracy);
          if (map) map.setView([latitude, longitude], 17);
        });
        setPin(latitude, longitude, accuracy);   // fills the form even if the map failed
        statusEl.textContent =
          "Location found (within about " + Math.round(accuracy) + " m). Drag the pin if needed.";
        statusEl.classList.remove("error-text");
      },
      function () {
        statusEl.textContent = "Couldn't get your location. Please tap the map instead.";
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
    );
  });

  // ---------- Photo: shrink before upload to save mobile data ----------
  const MAX_SIDE = 1600;
  const photoInput = document.getElementById("photo");
  const preview = document.getElementById("photo-preview");
  const dropzone = document.getElementById("dropzone");
  const submitBtn = document.getElementById("submit-btn");

  photoInput.addEventListener("change", async function () {
    const file = photoInput.files[0];
    if (!file) return;

    submitBtn.disabled = true;
    try {
      if (!window.createImageBitmap || !window.DataTransfer) throw new Error("unsupported");
      // "from-image" applies the phone's rotation so the photo isn't sideways.
      const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
      const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);

      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
      if (blob && blob.size < file.size) {
        // Swap the big original for the smaller JPEG in the form's file box.
        const dt = new DataTransfer();
        dt.items.add(new File([blob], "photo.jpg", { type: "image/jpeg" }));
        photoInput.files = dt.files;
      }
      preview.src = canvas.toDataURL("image/jpeg", 0.6);
    } catch (err) {
      // If shrinking fails, the original file is sent and the server resizes it.
      preview.src = URL.createObjectURL(file);
    } finally {
      preview.hidden = false;
      dropzone.classList.add("has-photo");
      submitBtn.disabled = false;
    }
  });

  // ---------- Don't submit without a pin ----------
  document.getElementById("report-form").addEventListener("submit", function (e) {
    if (!latInput.value || !lngInput.value) {
      e.preventDefault();
      statusEl.textContent = "Please set the animal's location: tap the map or use your location.";
      statusEl.classList.add("error-text");
      mapEl.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Sending…";
  });
})();
