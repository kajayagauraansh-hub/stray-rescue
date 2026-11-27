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

  // ---------- Photo: from the gallery or the camera, shrunk to save mobile data ----------
  // Two ways in: the big box (gallery / files / camera chooser) is the real "photo"
  // field; the "Take a photo now" button uses a second input that opens the camera,
  // and its picture is copied into the real field.
  const MAX_SIDE = 1600;
  const photoInput = document.getElementById("photo");
  const cameraInput = document.getElementById("photo-camera");
  const preview = document.getElementById("photo-preview");
  const dropzone = document.getElementById("dropzone");
  const photoStatus = document.getElementById("photo-status");
  const submitBtn = document.getElementById("submit-btn");

  async function shrink(file) {
    // "from-image" applies the phone's rotation so the photo isn't sideways.
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
    return { blob, previewUrl: canvas.toDataURL("image/jpeg", 0.6) };
  }

  function putInPhotoField(file) {
    const dt = new DataTransfer();
    dt.items.add(file);
    photoInput.files = dt.files;   // setting this doesn't fire "change", so no loop
  }

  async function usePhoto(file, fromCamera) {
    if (!file) return;
    submitBtn.disabled = true;
    try {
      if (!window.createImageBitmap || !window.DataTransfer) throw new Error("unsupported");
      const { blob, previewUrl } = await shrink(file);
      const smaller = blob && blob.size < file.size;
      putInPhotoField(smaller ? new File([blob], "photo.jpg", { type: "image/jpeg" }) : file);
      preview.src = previewUrl;
    } catch (err) {
      // Can't shrink here: send the original (the server resizes it).
      if (fromCamera) {
        try {
          putInPhotoField(file);
        } catch (e) {
          photoStatus.textContent = "This browser can't use the camera button. Please tap the box above instead.";
          return;
        }
      }
      preview.src = URL.createObjectURL(file);
    } finally {
      submitBtn.disabled = false;
    }
    preview.hidden = false;
    dropzone.classList.add("has-photo");
    photoStatus.textContent = "Photo added. Tap the photo to choose a different one.";
  }

  photoInput.addEventListener("change", () => usePhoto(photoInput.files[0], false));
  cameraInput.addEventListener("change", () => {
    usePhoto(cameraInput.files[0], true);
    cameraInput.value = "";        // the camera input itself is never sent
  });

  // ---------- Phone code: ask the server to text one ----------
  const sendCodeBtn = document.getElementById("send-code-btn");
  const codeStatus = document.getElementById("code-status");
  const codeInput = document.getElementById("phone_code");
  let phoneVerified = false;
  if (sendCodeBtn) {
    sendCodeBtn.addEventListener("click", async function () {
      sendCodeBtn.disabled = true;
      codeStatus.textContent = "Sending…";
      try {
        const body = new FormData();
        body.append("phone", document.getElementById("phone").value);
        const resp = await fetch("/phone/code", { method: "POST", body: body });
        const result = await resp.json();
        codeStatus.textContent = result.message;
        phoneVerified = Boolean(result.ok && result.verified);
        if (result.ok && !result.verified) codeInput.focus();
      } catch (e) {
        codeStatus.textContent = "Couldn't send the code. Please check your connection and try again.";
      }
      // Wait a bit before allowing another code, so people don't tap it many times.
      setTimeout(function () { sendCodeBtn.disabled = false; sendCodeBtn.textContent = "Send again"; }, 30000);
    });
  }

  // ---------- Don't submit without a pin ----------
  document.getElementById("report-form").addEventListener("submit", function (e) {
    if (!picker.hasPin()) {
      e.preventDefault();
      picker.demandPin("Please set the animal's location: tap the map or use your location.");
      return;
    }
    // Catch a missing code here, so the photo doesn't have to be chosen again.
    if (codeInput && !phoneVerified && !/^\d{6}$/.test(codeInput.value.trim())) {
      e.preventDefault();
      codeStatus.textContent = 'Please tap "Send code" and type the 6-digit code from the text message.';
      codeInput.scrollIntoView({ block: "center" });
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Sending…";
  });
})();
