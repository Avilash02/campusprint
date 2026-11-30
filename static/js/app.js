/* CampusPrint — small progressive enhancements. Every page works without JS. */
(function () {
  "use strict";

  function icons() { if (window.lucide) window.lucide.createIcons({ attrs: { class: "icon" } }); }
  document.addEventListener("DOMContentLoaded", icons);

  /* Disable submit buttons after the first click to prevent duplicate submissions. */
  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (form.dataset.noLock !== undefined) return;
    if (form.dataset.submitted) { e.preventDefault(); return; }
    form.dataset.submitted = "1";
    form.querySelectorAll("button[type=submit]").forEach(function (b) {
      b.disabled = true;
      if (b.dataset.loading) b.textContent = b.dataset.loading;
    });
  });

  /* Re-enable buttons when the page is restored from the back/forward cache. */
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    document.querySelectorAll("form[data-submitted]").forEach(function (f) {
      delete f.dataset.submitted;
      f.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = false; });
    });
  });

  /* Confirmation prompts for destructive actions. */
  document.addEventListener("click", function (e) {
    const el = e.target.closest("[data-confirm]");
    if (el && !window.confirm(el.dataset.confirm)) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  /* Upload with drag & drop and a progress bar. Falls back to a normal form post. */
  document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("upload-form");
    if (!form) return;
    const zone = form.querySelector(".dropzone");
    const input = form.querySelector("input[type=file]");
    const bar = document.getElementById("upload-progress");
    const status = document.getElementById("upload-status");
    const maxBytes = parseInt(form.dataset.maxMb, 10) * 1024 * 1024;

    zone.addEventListener("click", function () { input.click(); });
    zone.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    ["dragenter", "dragover"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("drag"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove("drag"); });
    });
    zone.addEventListener("drop", function (e) { input.files = e.dataTransfer.files; send(); });
    input.addEventListener("change", send);

    function send() {
      if (!input.files.length) return;
      for (const f of input.files) {
        if (f.size > maxBytes) { status.textContent = "“" + f.name + "” is larger than " + form.dataset.maxMb + " MB."; status.className = "text-danger small mt-2"; input.value = ""; return; }
      }
      const xhr = new XMLHttpRequest();
      xhr.open("POST", form.action);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      xhr.upload.onprogress = function (e) {
        if (e.lengthComputable) { bar.parentElement.classList.remove("d-none"); bar.style.width = Math.round(e.loaded / e.total * 100) + "%"; }
      };
      xhr.onload = function () {
        if (xhr.status >= 400) {
          status.textContent = xhr.status === 413 ? "That file is too large." : "Upload failed. Please try again.";
          status.className = "text-danger small mt-2"; return;
        }
        window.location.reload();
      };
      xhr.onerror = xhr.onabort = function () {
        status.textContent = "Upload interrupted. Check your connection and try again.";
        status.className = "text-danger small mt-2";
        bar.parentElement.classList.add("d-none");
      };
      status.textContent = "Uploading…"; status.className = "text-muted small mt-2";
      xhr.send(new FormData(form));
    }
  });

  /* One-page order form: remember choices across uploads, show colour pages for "Mixed",
     and update every shop's price as options change. */
  document.addEventListener("DOMContentLoaded", function () {
    const form = document.getElementById("order-form");
    if (!form) return;
    const key = form.dataset.persist;
    const fields = function () { return form.querySelectorAll("input, select, textarea"); };

    function save() {
      const data = {};
      fields().forEach(function (el) {
        if (!el.name || el.name === "csrfmiddlewaretoken") return;
        if (el.type === "radio") { if (el.checked) data[el.name] = el.value; }
        else data[el.name] = el.value;
      });
      try { sessionStorage.setItem(key, JSON.stringify(data)); } catch (e) {}
    }
    function restore() {
      let data = null;
      try { data = JSON.parse(sessionStorage.getItem(key) || "null"); } catch (e) {}
      if (!data) return;
      fields().forEach(function (el) {
        if (!(el.name in data) || el.name === "csrfmiddlewaretoken") return;
        if (el.type === "radio") { if (!el.disabled) el.checked = el.value === data[el.name]; }
        else el.value = data[el.name];
      });
    }
    function toggleColour() {
      const mode = form.querySelector("[data-colour-mode] input:checked");
      const box = form.querySelector("[data-colour-pages]");
      if (box) box.classList.toggle("d-none", !(mode && mode.value === "custom"));
    }
    const money = function (v) {
      return (document.body.dataset.currency || "") + Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    };
    const button = form.querySelector("[data-submit-label]");
    function updateButton(prices) {
      const shop = form.querySelector("input[name=shop]:checked");
      const price = shop && prices ? prices[shop.value] : null;
      button.lastChild.textContent = price ? " Send order · " + money(price) : " Send order";
    }
    let timer = null, lastPrices = null;
    function refreshPrices() {
      clearTimeout(timer);
      timer = setTimeout(function () {
        fetch(form.dataset.pricesUrl, { method: "POST", body: new FormData(form), credentials: "same-origin" })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (d) {
            if (!d) return;
            document.querySelectorAll("[data-doc-error]").forEach(function (el) {
              const msg = d.errors[el.dataset.docError];
              el.textContent = msg || ""; el.classList.toggle("d-none", !msg);
            });
            if (d.invalid || Object.keys(d.errors).length) return;
            lastPrices = d.prices;
            Object.keys(d.prices).forEach(function (id) {
              const el = form.querySelector('[data-price-for="' + id + '"]');
              if (el) el.textContent = money(d.prices[id]);
            });
            updateButton(lastPrices);
          }).catch(function () {});
      }, 350);
    }

    if (form.hasAttribute("data-restore")) restore();
    toggleColour();
    refreshPrices();
    form.addEventListener("input", function () { save(); refreshPrices(); });
    form.addEventListener("change", function (e) {
      save(); toggleColour();
      if (e.target.name === "shop") updateButton(lastPrices); else refreshPrices();
    });
    form.addEventListener("submit", function () { try { sessionStorage.removeItem(key); } catch (e) {} });
  });

  /* Poll order status; reload when it changes. */
  document.addEventListener("DOMContentLoaded", function () {
    const el = document.querySelector("[data-poll-status]");
    if (!el) return;
    const url = el.dataset.pollStatus, current = el.dataset.current;
    setInterval(function () {
      if (document.hidden) return;
      fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d && d.status !== current) window.location.reload(); })
        .catch(function () {});
    }, 15000);
  });

  /* Shopkeeper dashboard: show a banner when new orders arrive. */
  document.addEventListener("DOMContentLoaded", function () {
    const el = document.querySelector("[data-poll-summary]");
    if (!el) return;
    const latest = el.dataset.latest || "";
    setInterval(function () {
      if (document.hidden) return;
      fetch(el.dataset.pollSummary, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (d && (d.latest || "") !== latest) {
            el.classList.remove("d-none");
            el.querySelector("[data-new-count]").textContent = d.tabs["new"];
          }
        }).catch(function () {});
    }, 20000);
  });

  /* Unread notification badge refresh. */
  document.addEventListener("DOMContentLoaded", function () {
    const bell = document.querySelector("[data-unread-url]");
    if (!bell) return;
    setInterval(function () {
      if (document.hidden) return;
      fetch(bell.dataset.unreadUrl, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (!d) return;
          let dot = bell.querySelector(".dot");
          if (d.unread > 0) {
            if (!dot) { dot = document.createElement("span"); dot.className = "dot"; bell.appendChild(dot); }
            dot.textContent = d.unread > 9 ? "9+" : d.unread;
          } else if (dot) { dot.remove(); }
        }).catch(function () {});
    }, 30000);
  });
})();
