// Shared small helpers used across pages.

function requestLocation(onSuccess, onError) {
  if (!navigator.geolocation) {
    onError && onError("Geolocation is not supported by this browser.");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => onSuccess(pos.coords.latitude, pos.coords.longitude),
    (err) => onError && onError(err.message || "Location permission denied."),
    { enableHighAccuracy: true, timeout: 8000 }
  );
}

function nearcartUseMyLocation(redirectBase) {
  requestLocation(
    (lat, lon) => {
      const url = new URL(redirectBase, window.location.origin);
      url.searchParams.set("lat", lat);
      url.searchParams.set("lon", lon);
      window.location.href = url.toString();
    },
    () => showToast("We could not read your location. Please allow location access in your browser and try again.", "error")
  );
}

// Star-rating input widget: turns a hidden <input name="rating"> + `.star-input` buttons into a picker.
document.addEventListener("click", function (e) {
  const star = e.target.closest("[data-star]");
  if (!star) return;
  const group = star.closest("[data-star-group]");
  if (!group) return;
  const value = parseInt(star.getAttribute("data-star"), 10);
  group.querySelector('input[name="rating"]').value = value;
  group.querySelectorAll("[data-star]").forEach((el) => {
    const v = parseInt(el.getAttribute("data-star"), 10);
    el.textContent = v <= value ? "★" : "☆";
  });
});

// Animates any [data-count] element from 0 to its target number, and staggers
// the fade-up entrance of [data-stagger] siblings. Used on dashboard pages.
function initDashboardMotion() {
  document.querySelectorAll("[data-count]").forEach((el) => {
    const target = parseFloat(el.getAttribute("data-count"));
    if (Number.isNaN(target)) return;
    const decimals = el.getAttribute("data-decimals") ? parseInt(el.getAttribute("data-decimals"), 10) : 0;
    const suffix = el.getAttribute("data-suffix") || "";
    const duration = 700;
    const start = performance.now();
    function tick(now) {
      const progress = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const value = target * eased;
      el.textContent = value.toFixed(decimals) + suffix;
      if (progress < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  });

  document.querySelectorAll("[data-stagger]").forEach((group) => {
    Array.from(group.children).forEach((child, i) => {
      child.classList.add("fade-up");
      child.style.animationDelay = (i * 0.06) + "s";
    });
  });

  document.querySelectorAll(".meter-fill[data-width]").forEach((el) => {
    const width = el.getAttribute("data-width");
    requestAnimationFrame(() => { el.style.width = width; });
  });
}

document.addEventListener("DOMContentLoaded", initDashboardMotion);

// ---------------------------------------------------------------- Home page motion
// Reveal-on-scroll for [data-reveal] sections/tiles, staggered fade-up for
// [data-stagger] groups, and a very subtle hero mouse-parallax. All of this
// is purely decorative and respects prefers-reduced-motion.
function initHomeMotion() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const revealTargets = document.querySelectorAll("[data-reveal]");
  if (revealTargets.length) {
    if (reduceMotion || !("IntersectionObserver" in window)) {
      revealTargets.forEach((el) => el.classList.add("is-visible"));
    } else {
      const observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              observer.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.15, rootMargin: "0px 0px -40px 0px" }
      );
      revealTargets.forEach((el) => observer.observe(el));
    }
  }

  document.querySelectorAll(".hero-pin").forEach((pin, i) => {
    setTimeout(() => pin.classList.add("is-visible"), reduceMotion ? 0 : 300 + i * 150);
  });

  const heroIllustration = document.getElementById("hero-illustration");
  if (heroIllustration && !reduceMotion) {
    heroIllustration.addEventListener("mousemove", (e) => {
      const rect = heroIllustration.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width - 0.5;
      const y = (e.clientY - rect.top) / rect.height - 0.5;
      heroIllustration.style.transform = `translate(${x * -6}px, ${y * -6}px) scale(1.01)`;
    });
    heroIllustration.addEventListener("mouseleave", () => {
      heroIllustration.style.transform = "";
    });
  }
}

document.addEventListener("DOMContentLoaded", initHomeMotion);

// ---------------------------------------------------------------- Reservation countdown
// Any element with [data-countdown-seconds="<int>"] gets a live mm:ss (or
// hh:mm:ss) countdown driven from the backend's remaining-seconds value at
// page load — the server (Reservation.seconds_remaining, computed from the
// real expires_at column) stays the source of truth; this is purely a
// display tick so the customer doesn't have to refresh. When it hits zero
// we reload once so the page picks up the server-side EXPIRED status.
function initReservationCountdowns() {
  document.querySelectorAll("[data-countdown-seconds]").forEach((el) => {
    let remaining = parseInt(el.getAttribute("data-countdown-seconds"), 10);
    if (Number.isNaN(remaining)) return;

    function render() {
      const h = Math.floor(remaining / 3600);
      const m = Math.floor((remaining % 3600) / 60);
      const s = remaining % 60;
      const pad = (n) => String(n).padStart(2, "0");
      el.textContent = h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
      el.classList.toggle("is-urgent", remaining <= 120);
    }

    render();
    if (remaining <= 0) return;

    const interval = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        remaining = 0;
        render();
        clearInterval(interval);
        window.location.reload();
        return;
      }
      render();
    }, 1000);
  });
}

document.addEventListener("DOMContentLoaded", initReservationCountdowns);

// ---------------------------------------------------------------- Mobile nav
// Slide-out panel driven by #mobile-nav-toggle / #mobile-nav-close /
// backdrop click / Escape. Markup lives once in partials/header.html.
function initMobileNav() {
  const toggle = document.getElementById("mobile-nav-toggle");
  const panel = document.getElementById("mobile-nav-panel");
  const backdrop = document.getElementById("mobile-nav-backdrop");
  const closeBtn = document.getElementById("mobile-nav-close");
  if (!toggle || !panel || !backdrop) return;

  function open() {
    panel.classList.add("is-open");
    backdrop.classList.remove("hidden");
    toggle.setAttribute("aria-expanded", "true");
    document.body.style.overflow = "hidden";
  }
  function close() {
    panel.classList.remove("is-open");
    backdrop.classList.add("hidden");
    toggle.setAttribute("aria-expanded", "false");
    document.body.style.overflow = "";
  }

  toggle.addEventListener("click", open);
  closeBtn && closeBtn.addEventListener("click", close);
  backdrop.addEventListener("click", close);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
}

document.addEventListener("DOMContentLoaded", initMobileNav);

// ---------------------------------------------------------------- Toasts
// showToast(message, variant) — variant is "success" | "error" | "info"
// (default). Purely additive: existing flash messages are untouched;
// this is for new JS-driven confirmations (spec #22) so pages don't need
// to reach for window.alert().
function showToast(message, variant) {
  let stack = document.getElementById("toast-stack");
  if (!stack) {
    stack = document.createElement("div");
    stack.id = "toast-stack";
    stack.setAttribute("role", "status");
    stack.setAttribute("aria-live", "polite");
    document.body.appendChild(stack);
  }
  const toast = document.createElement("div");
  toast.className = "nc-toast" + (variant === "success" ? " nc-toast-success" : variant === "error" ? " nc-toast-error" : "");
  toast.innerHTML = `<span></span><span class="nc-toast-close" aria-label="Dismiss">✕</span>`;
  toast.querySelector("span").textContent = message;
  toast.querySelector(".nc-toast-close").addEventListener("click", () => toast.remove());
  stack.appendChild(toast);
  requestAnimationFrame(() => toast.classList.add("is-visible"));
  setTimeout(() => {
    toast.classList.remove("is-visible");
    setTimeout(() => toast.remove(), 250);
  }, 4000);
}

// ---------------------------------------------------------------- Modals
// data-open="<id>" opens a dialog; data-close, a click outside or Escape
// closes it. The button that opened it gets the focus back.
(function () {
  let opener = null;

  function close(modal) {
    modal.classList.add("hidden");
    if (opener) { opener.focus(); opener = null; }
  }
  window.openModal = function (id, from) {
    const modal = document.getElementById(id);
    if (!modal) return;
    opener = from || document.activeElement;
    modal.classList.remove("hidden");
    const field = modal.querySelector("input:not([type=hidden]), select, textarea, button");
    if (field) field.focus();
  };
  document.addEventListener("click", (e) => {
    const trigger = e.target.closest("[data-open]");
    if (trigger) { openModal(trigger.dataset.open, trigger); return; }
    const modal = e.target.closest(".modal");
    if (modal && (e.target === modal || e.target.closest("[data-close]"))) close(modal);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") document.querySelectorAll(".modal:not(.hidden)").forEach(close);
  });
})();

// Forms marked data-confirm ask first; every form is sent only once.
document.addEventListener("submit", (e) => {
  const form = e.target;
  if (e.defaultPrevented) return;
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) { e.preventDefault(); return; }
  if (form.method === "post") {
    if (form.dataset.sent) { e.preventDefault(); return; }
    form.dataset.sent = "1";
  }
});
// Coming back with the browser's Back button must make forms usable again.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-sent]").forEach((form) => delete form.dataset.sent);
});

// ---------------------------------------------------------------- Voice search
// Shown only where the browser supports it. Chrome turns speech into text
// using its own online service; NearCart only receives the final words.
document.addEventListener("DOMContentLoaded", () => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) return;
  document.querySelectorAll("[data-voice]").forEach((button) => {
    button.classList.remove("hidden");
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.voice);
      const listener = new Recognition();
      listener.lang = "en-IN";
      button.classList.add("is-listening");
      listener.onresult = (event) => {
        input.value = event.results[0][0].transcript;
        input.form.requestSubmit();
      };
      listener.onerror = () => showToast("I could not hear that. Check the microphone and try again.", "error");
      listener.onend = () => button.classList.remove("is-listening");
      listener.start();
    });
  });
});

// Selects marked data-autosubmit apply as soon as they change.
document.addEventListener("change", (e) => {
  if (e.target.matches("[data-autosubmit]")) e.target.form.requestSubmit();
});
