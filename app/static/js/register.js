// "List Your Business" multi-step registration flow.
// The Next button always validates the CURRENT step before moving forward;
// it never validates the other eight steps and never clears entered data.
(function () {
  const STEP_LABELS = ["Owner", "Shop", "Category", "Offerings", "Documents", "Images", "Location", "Password", "Review"];
  const totalSteps = STEP_LABELS.length;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let currentStep = 1;
  const form = document.getElementById("register-form");
  if (!form) return;

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  function clearErrors(root) {
    $all(".field-error", root).forEach((el) => { el.textContent = el.dataset.staticText || ""; el.classList.remove("is-visible"); });
    $all("[aria-invalid]", root).forEach((el) => el.removeAttribute("aria-invalid"));
    $all(".field-input.is-invalid", root).forEach((el) => el.classList.remove("is-invalid"));
  }

  function setError(fieldEl, errorEl, message) {
    if (fieldEl) {
      fieldEl.setAttribute("aria-invalid", "true");
      fieldEl.classList.add("is-invalid");
    }
    if (errorEl) {
      errorEl.textContent = message;
      errorEl.classList.add("is-visible");
    }
  }

  // Preserve the static helper copy already in a couple of `.field-error`
  // elements (e.g. "Provide at least one of phone or email.") so clearErrors
  // can restore it instead of blanking it permanently.
  $all(".field-error").forEach((el) => { el.dataset.staticText = el.textContent; });

  function focusFirstInvalid(stepEl) {
    const invalid = stepEl.querySelector("[aria-invalid='true']");
    if (invalid) invalid.focus();
  }

  function validateStep(step) {
    const stepEl = $(`.step[data-step="${step}"]`);
    clearErrors(stepEl);
    let ok = true;

    function fail(fieldEl, errorEl, message) {
      ok = false;
      setError(fieldEl, errorEl, message);
    }

    if (step === 1) {
      const name = $("#owner_name");
      if (!name.value.trim()) fail(name, $("#err-owner_name"), "Please enter the owner's name.");
      const phone = $("#owner_phone");
      const email = $("#owner_email");
      if (!phone.value.trim() && !email.value.trim()) {
        fail(phone, $("#err-contact"), "Please provide either an email address or phone number.");
        email.setAttribute("aria-invalid", "true");
        email.classList.add("is-invalid");
      }
    }

    if (step === 2) {
      const shopName = $("#shop_name");
      if (!shopName.value.trim()) fail(shopName, $("#err-shop_name"), "Shop name is required.");
    }

    if (step === 3) {
      const category = $("#category_id");
      const otherCategoryId = category.dataset.otherCategoryId;
      if (!category.value) {
        fail(category, $("#err-category_id"), "Choose a category.");
      } else if (otherCategoryId && category.value === otherCategoryId) {
        const customCategory = $("#custom_category_name");
        if (!customCategory.value.trim()) {
          fail(customCategory, $("#err-custom_category_name"), "Enter your business category.");
        }
      }
      const subcategory = $("#subcategory_id");
      if (subcategory.value === "other") {
        const customSub = $("#custom_subcategory_name");
        if (!customSub.value.trim()) {
          fail(customSub, $("#err-custom_subcategory_name"), "Enter your business subcategory.");
        }
      }
    }

    if (step === 7) {
      const lat = $("#reg-lat");
      const lon = $("#reg-lon");
      if (!lat.value || !lon.value) {
        ok = false;
        $("#err-location").textContent = "Please set your business location on the map.";
        $("#err-location").classList.add("is-visible");
      }
    }

    if (step === 8) {
      const password = $("#password");
      const confirm = $("#confirm_password");
      if (password.value.length < 6) {
        fail(password, $("#err-password"), "Password must be at least 6 characters.");
      } else if (password.value !== confirm.value) {
        fail(confirm, $("#err-confirm_password"), "Passwords do not match.");
      }
    }

    if (!ok) focusFirstInvalid(stepEl);
    return ok;
  }

  function updateProgress() {
    $all(".progress-dot").forEach((dot) => {
      const step = parseInt(dot.dataset.step, 10);
      dot.classList.toggle("is-done", step < currentStep);
      dot.classList.toggle("is-current", step === currentStep);
    });
    $("#progress-dots").setAttribute("aria-valuenow", currentStep);
    $("#step-caption-num").textContent = currentStep;
    $("#step-caption-label").textContent = STEP_LABELS[currentStep - 1];

    $("#btn-prev").classList.toggle("invisible", currentStep === 1);
    $("#btn-next").classList.toggle("hidden", currentStep === totalSteps);
    $("#btn-submit").classList.toggle("hidden", currentStep !== totalSteps);
  }

  function showStep(newStep) {
    const steps = $all(".step");
    const outgoing = $(`.step[data-step="${currentStep}"]`);
    const incoming = $(`.step[data-step="${newStep}"]`);

    function swap() {
      steps.forEach((s) => s.classList.add("hidden"));
      incoming.classList.remove("hidden");
      currentStep = newStep;
      updateProgress();
      if (currentStep === 7 && !window._regMapInit) initRegisterMap();
      if (currentStep === 9) populateReview();
      incoming.setAttribute("tabindex", "-1");
      if (!reduceMotion) incoming.classList.add("step-enter");
      window.scrollTo({ top: form.offsetTop - 24, behavior: reduceMotion ? "auto" : "smooth" });
      setTimeout(() => incoming.classList.remove("step-enter"), 260);
    }

    if (reduceMotion || !outgoing) {
      swap();
      return;
    }
    outgoing.classList.add("step-exit");
    setTimeout(swap, 140);
  }

  window.regStep = function (delta) {
    const newStep = currentStep + delta;
    if (newStep < 1 || newStep > totalSteps) return;
    if (delta > 0 && !validateStep(currentStep)) return; // only the CURRENT step is validated
    showStep(newStep);
  };

  window.regGoToStep = function (step) {
    if (step < 1 || step > totalSteps) return;
    showStep(step);
  };

  // ---------------------------------------------------------------- Category / subcategory
  const categorySelect = $("#category_id");
  const subcategorySelect = $("#subcategory_id");
  const subcategoryHint = $("#subcategory-hint");
  const customCategoryWrap = $("#custom-category-wrap");
  const customSubcategoryWrap = $("#custom-subcategory-wrap");
  let subcategoryData = {};
  try {
    subcategoryData = JSON.parse($("#subcategory-data").textContent);
  } catch (e) {
    subcategoryData = {};
  }

  function refreshSubcategories(preserveValue) {
    const catId = categorySelect.value;
    const otherCategoryId = categorySelect.dataset.otherCategoryId;
    const isOther = otherCategoryId && catId === otherCategoryId;

    customCategoryWrap.classList.toggle("hidden", !isOther);
    if (!isOther) $("#custom_category_name").value = "";

    const subWrap = subcategorySelect.closest("div");
    subWrap.classList.toggle("hidden", isOther);

    const children = catId ? (subcategoryData[catId] || []) : [];
    const previousValue = preserveValue ? subcategorySelect.value : "";
    subcategorySelect.innerHTML = "";
    const noneOpt = document.createElement("option");
    noneOpt.value = "";
    noneOpt.textContent = "None";
    subcategorySelect.appendChild(noneOpt);
    children.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.name;
      subcategorySelect.appendChild(opt);
    });
    const otherOpt = document.createElement("option");
    otherOpt.value = "other";
    otherOpt.textContent = "Other";
    subcategorySelect.appendChild(otherOpt);

    const stillValid = previousValue && Array.from(subcategorySelect.options).some((o) => o.value === previousValue);
    subcategorySelect.value = stillValid ? previousValue : "";
    if (!stillValid) $("#custom_subcategory_name").value = "";
    customSubcategoryWrap.classList.toggle("hidden", subcategorySelect.value !== "other");

    subcategoryHint.textContent = !catId
      ? "Choose a category first."
      : (children.length ? "" : "No subcategories available.");
  }

  if (categorySelect) {
    categorySelect.addEventListener("change", () => refreshSubcategories(false));
    subcategorySelect.addEventListener("change", () => {
      customSubcategoryWrap.classList.toggle("hidden", subcategorySelect.value !== "other");
    });
    refreshSubcategories(true);
  }

  // ---------------------------------------------------------------- Review step
  function populateReview() {
    const rows = [
      ["Owner", [$("#owner_name").value, $("#owner_phone").value, $("#owner_email").value].filter(Boolean).join(" \u00b7 "), 1],
      ["Business", $("#shop_name").value, 2],
      ["Category", categorySelect ? (categorySelect.selectedOptions[0] ? categorySelect.selectedOptions[0].textContent : "") + ($("#custom_category_name").value ? ": " + $("#custom_category_name").value : "") : "", 3],
      ["Subcategory", subcategorySelect && subcategorySelect.value ? (subcategorySelect.value === "other" ? $("#custom_subcategory_name").value : subcategorySelect.selectedOptions[0].textContent) : "Not set", 3],
      ["Offerings", (document.querySelector('[name="offerings"]').value.split("\n").filter((l) => l.trim()).length) + " item(s) listed", 4],
      ["Documents", $("#document_file").files.length ? "1 file attached" : "None attached", 5],
      ["Images", $all('input[type="file"][name^="image_"]').filter((i) => i.files.length).length + " photo(s) attached", 6],
      ["Location", ($("#reg-lat").value && $("#reg-lon").value) ? `${parseFloat($("#reg-lat").value).toFixed(4)}, ${parseFloat($("#reg-lon").value).toFixed(4)}` : "Not set", 7],
    ];
    const container = $("#review-rows");
    container.innerHTML = "";
    rows.forEach(([label, value, step]) => {
      const row = document.createElement("div");
      row.className = "review-row";
      row.innerHTML = `
        <div>
          <div class="text-xs font-semibold text-stone-500 uppercase">${label}</div>
          <div class="text-sm text-ink">${value || "\u2014"}</div>
        </div>
        <button type="button" class="review-edit" data-step="${step}">Edit &rarr;</button>
      `;
      container.appendChild(row);
    });
    $all(".review-edit", container).forEach((btn) => {
      btn.addEventListener("click", () => window.regGoToStep(parseInt(btn.dataset.step, 10)));
    });
  }

  // ---------------------------------------------------------------- Location map
  window._regMapInit = false;
  window.initRegisterMap = function initRegisterMap() {
    window._regMapInit = true;
    const defaultLatLng = [25.1417, 85.5350]; // Sheikhpura area default
    const tileUrl = document.body.dataset.tileUrl || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
    window._regMap = L.map("register-map").setView(defaultLatLng, 14);
    L.tileLayer(tileUrl, { attribution: "OpenStreetMap contributors", maxZoom: 19 }).addTo(window._regMap);
    window._regMarker = L.marker(defaultLatLng, { draggable: true }).addTo(window._regMap);
    window._regMarker.on("dragend", updateRegLatLon);
    window._regMap.on("click", (e) => { window._regMarker.setLatLng(e.latlng); updateRegLatLon(); });
    updateRegLatLon();
  };

  function updateRegLatLon() {
    const ll = window._regMarker.getLatLng();
    $("#reg-lat").value = ll.lat.toFixed(6);
    $("#reg-lon").value = ll.lng.toFixed(6);
  }

  window.useCurrentLocationForRegister = function useCurrentLocationForRegister() {
    if (!window._regMapInit) window.initRegisterMap();
    requestLocation(
      (lat, lon) => {
        window._regMap.setView([lat, lon], 16);
        window._regMarker.setLatLng([lat, lon]);
        updateRegLatLon();
      },
      (msg) => alert(msg)
    );
  };

  // ---------------------------------------------------------------- Submit guard
  form.addEventListener("submit", (e) => {
    // Defense in depth: re-validate every required step before the final
    // network request, even though each was already validated on Next.
    const requiredSteps = [1, 2, 3, 7, 8];
    const firstInvalid = requiredSteps.find((s) => !validateStep(s));
    if (firstInvalid) {
      e.preventDefault();
      window.regGoToStep(firstInvalid);
      return;
    }
    const submitBtn = $("#btn-submit");
    if (submitBtn.disabled) {
      e.preventDefault();
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Submitting\u2026";
  });

  updateProgress();
})();
