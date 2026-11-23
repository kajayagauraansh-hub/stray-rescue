// Report form helpers: the location map and shrinking photos before upload.
// The form still submits without this script, but the location must come from the map.

(function () {
  "use strict";

  // ---------- Location map ----------
  const latInput = document.getElementById("latitude");
  const lngInput = document.getElementById("longitude");
  const accInput = document.getElementById("accuracy");
  const statusEl = document.getElementById("locate-status");

  const INDIA_CENTRE = [22.5, 79.0];
  const map = L.map("map").setView(INDIA_CENTRE, 4);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  let marker = null;

  function setPin(lat, lng, accuracy) {
    latInput.value = lat.toFixed(6);
    lngInput.value = lng.toFixed(6);
    accInput.value = accuracy == null ? "" : Math.round(accuracy);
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

  // If the form came back with an error, show the pin where it was.
  if (latInput.value && lngInput.value) {
    const lat = parseFloat(latInput.value), lng = parseFloat(lngInput.value);
    setPin(lat, lng, accInput.value ? parseFloat(accInput.value) : null);
    map.setView([lat, lng], 16);
  }

  map.on("click", function (e) {
    setPin(e.latlng.lat, e.latlng.lng, null);
    statusEl.textContent = "Pin placed. Drag it to adjust.";
  });

  document.getElementById("locate-btn").addEventListener("click", function () {
    if (!navigator.geolocation) {
      statusEl.textContent = "Your browser can't share location. Please tap the map instead.";
      return;
    }
    statusEl.textContent = "Finding your location…";
    navigator.geolocation.getCurrentPosition(
      function (pos) {
        const { latitude, longitude, accuracy } = pos.coords;
        setPin(latitude, longitude, accuracy);
        map.setView([latitude, longitude], 17);
        statusEl.textContent =
          "Location found (within about " + Math.round(accuracy) + " m). Drag the pin if needed.";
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
  const submitBtn = document.getElementById("submit-btn");

  photoInput.addEventListener("change", async function () {
    const file = photoInput.files[0];
    if (!file || !window.createImageBitmap || !window.DataTransfer) return;

    submitBtn.disabled = true;
    try {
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
      preview.hidden = false;
    } catch (err) {
      // If shrinking fails, the original file is sent and the server resizes it.
    } finally {
      submitBtn.disabled = false;
    }
  });

  // ---------- Don't submit without a pin ----------
  document.getElementById("report-form").addEventListener("submit", function (e) {
    if (!latInput.value || !lngInput.value) {
      e.preventDefault();
      statusEl.textContent = "Please set the animal's location: tap the map or use your location.";
      statusEl.classList.add("error-text");
      document.getElementById("map").scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Sending…";
  });
})();
