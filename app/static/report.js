// Report form helpers: the location pin (see map-picker.js) and shrinking
// photos before upload.

(function () {
  "use strict";

  // ---------- If the form came back with errors, jump to it ----------
  if (document.getElementById("form-errors")) {
    document.getElementById("report").scrollIntoView();
  }

  const picker = MapPicker.init({
    map: "map", lat: "latitude", lng: "longitude", accuracy: "accuracy",
    status: "locate-status", locateBtn: "locate-btn",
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
    if (!picker.hasPin()) {
      e.preventDefault();
      picker.demandPin("Please set the animal's location: tap the map or use your location.");
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Sending…";
  });
})();
