// A reusable "drop a pin" map, used by the report form and shelter signup.
//
// Usage: MapPicker.init({ map, lat, lng, accuracy, status, locateBtn })
// where each value is an element id. Leaflet (the map library) only downloads
// when the map is close to the screen, to save mobile data.

window.MapPicker = (function () {
  "use strict";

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

  function init(ids) {
    const mapEl = document.getElementById(ids.map);
    const latInput = document.getElementById(ids.lat);
    const lngInput = document.getElementById(ids.lng);
    const accInput = ids.accuracy ? document.getElementById(ids.accuracy) : null;
    const statusEl = document.getElementById(ids.status);
    let map = null;
    let marker = null;

    function say(message, isError) {
      statusEl.textContent = message;
      statusEl.classList.toggle("error-text", !!isError);
    }

    function setPin(lat, lng, accuracy) {
      latInput.value = lat.toFixed(6);
      lngInput.value = lng.toFixed(6);
      if (accInput) accInput.value = accuracy == null ? "" : Math.round(accuracy);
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
          setPin(lat, lng, accInput && accInput.value ? parseFloat(accInput.value) : null);
          map.setView([lat, lng], 16);
        }

        map.on("click", function (e) {
          setPin(e.latlng.lat, e.latlng.lng, null);
          say("Pin placed. Drag it to adjust.");
        });
        return map;
      }).catch(function () {
        mapEl.innerHTML = '<span class="map-loading">The map could not load. Please use "Use my current location".</span>';
      });
    }

    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          observer.disconnect();
          initMap();
        }
      }, { rootMargin: "600px 0px" });   // start loading a little before it's visible
      observer.observe(mapEl);
    } else {
      initMap();
    }

    document.getElementById(ids.locateBtn).addEventListener("click", function () {
      if (!navigator.geolocation) {
        say("Your browser can't share location. Please tap the map instead.");
        return;
      }
      say("Finding your location…");
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          const { latitude, longitude, accuracy } = pos.coords;
          setPin(latitude, longitude, accuracy);   // fills the form even if the map failed
          initMap().then(function () {
            setPin(latitude, longitude, accuracy);
            if (map) map.setView([latitude, longitude], 17);
          });
          say("Location found (within about " + Math.round(accuracy) + " m). Drag the pin if needed.");
        },
        function () {
          say("Couldn't get your location. Please tap the map instead.");
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
      );
    });

    return {
      hasPin: () => !!(latInput.value && lngInput.value),
      demandPin: (message) => {
        say(message, true);
        mapEl.scrollIntoView({ behavior: "smooth", block: "center" });
      },
    };
  }

  return { init };
})();
