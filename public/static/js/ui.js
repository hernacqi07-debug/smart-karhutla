/* Smart Karhutla — helper UI bersama (login + dashboard). Tanpa dependensi. */
(function () {
  "use strict";
  var root = document.documentElement;
  var reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- Escape HTML (semua teks dari pengguna wajib lewat sini) ---------- */
  window.esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };

  /* ---------- Tema: Otomatis / Terang / Gelap ---------- */
  var Theme = {
    pref: function () { try { return localStorage.getItem("karhutla_theme") || "auto"; } catch (e) { return "auto"; } },
    resolve: function (p) { return p === "dark" || (p === "auto" && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light"; },
    apply: function (p, animate) {
      try { localStorage.setItem("karhutla_theme", p); } catch (e) {}
      var next = this.resolve(p), changed = root.dataset.theme !== next;
      if (animate && changed && !reduceMotion) {
        root.classList.add("theming");
        setTimeout(function () { root.classList.remove("theming"); }, 650);
      }
      root.dataset.pref = p; root.dataset.theme = next;
      this.syncIcons();
      var seg = document.getElementById("theme-seg");
      if (seg) Seg.select(seg, p);
      if (changed) window.dispatchEvent(new CustomEvent("themechange", { detail: next }));
    },
    syncIcons: function () {
      var href = root.dataset.theme === "dark" ? "#i-moon" : "#i-sun";
      document.querySelectorAll(".theme-ic use").forEach(function (u) { u.setAttribute("href", href); });
      var ic = document.getElementById("theme-ic");
      if (ic) ic.querySelector("use").setAttribute("href", href);
    }
  };
  window.Theme = Theme;
  window.cycleTheme = function (btn) {
    Theme.apply(root.dataset.theme === "dark" ? "light" : "dark", true);
    if (btn) { btn.dataset.spin = "1"; setTimeout(function () { delete btn.dataset.spin; }, 650); }
  };
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
    if (Theme.pref() === "auto") Theme.apply("auto", true);
  });

  /* ---------- Segmented control dengan thumb yang meluncur ---------- */
  var Seg = {
    init: function (el) {
      if (el._seg) return; el._seg = true;
      if (!el.querySelector(".seg-thumb")) { var t = document.createElement("span"); t.className = "seg-thumb"; el.prepend(t); }
      Seg.sync(el, false);
      if (window.ResizeObserver) new ResizeObserver(function () { Seg.sync(el, false); }).observe(el);
    },
    sync: function (el, animate) {
      var a = el.querySelector("button.is-active") || el.querySelector("button"), th = el.querySelector(".seg-thumb");
      if (!a || !th || !a.offsetWidth) return;
      if (!animate) th.style.transition = "none";
      th.style.width = a.offsetWidth + "px";
      th.style.transform = "translateX(" + a.offsetLeft + "px)";
      if (!animate) { void th.offsetWidth; th.style.transition = ""; }
      el.dataset.active = a.dataset.v || "";
    },
    select: function (el, v) {
      if (!el) return;
      el.querySelectorAll("button").forEach(function (b) {
        var on = b.dataset.v === v; b.classList.toggle("is-active", on); b.setAttribute("aria-pressed", on);
      });
      Seg.sync(el, true);
    },
    initAll: function (scope) { (scope || document).querySelectorAll(".seg").forEach(Seg.init); }
  };
  window.Seg = Seg;

  /* ---------- Toast ala pulau dinamis ---------- */
  var toastTimer;
  window.showToast = function (msg, type) {
    if (type === true) type = "error";
    var el = document.getElementById("toast");
    if (!el) { el = document.createElement("div"); el.id = "toast"; el.setAttribute("role", "status"); el.setAttribute("aria-live", "polite"); document.body.appendChild(el); }
    var icon = type === "error" ? "i-alert" : type === "info" ? "i-info" : "i-check";
    el.className = "toast" + (type === "error" ? " error" : type === "info" ? " info" : "");
    el.innerHTML = '<span class="toast-ic"><svg class="ic"><use href="#' + icon + '"/></svg></span><span>' + esc(msg) + "</span>";
    void el.offsetWidth; el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 3600);
    if (navigator.vibrate && type !== "info") try { navigator.vibrate(type === "error" ? [14, 40, 14] : 12); } catch (e) {}
  };

  /* ---------- Angka yang menghitung naik ---------- */
  window.animateNumber = function (el, to, opts) {
    if (!el) return;
    opts = opts || {};
    var dec = opts.decimals || 0, from = parseFloat(el.dataset.v || "0") || 0, dur = reduceMotion ? 0 : (opts.duration || 1100);
    var suffix = opts.suffix || "";
    var fmt = function (n) { return n.toLocaleString("id-ID", { minimumFractionDigits: dec, maximumFractionDigits: dec }); };
    el.dataset.v = to;
    if (!dur) { el.innerHTML = fmt(to) + suffix; return; }
    var t0 = performance.now();
    (function tick(now) {
      var p = Math.min(1, (now - t0) / dur), e = p === 1 ? 1 : 1 - Math.pow(2, -10 * p);
      el.innerHTML = fmt(from + (to - from) * e) + suffix;
      if (p < 1) requestAnimationFrame(tick);
    })(t0);
  };

  /* ---------- Waktu relatif (SQLite menyimpan UTC) ---------- */
  window.timeAgo = function (s) {
    if (!s) return "";
    var str = String(s).trim().replace(" ", "T");
    if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(str)) str += "Z";
    var d = new Date(str), diff = (Date.now() - d.getTime()) / 1000;
    if (isNaN(diff)) return "";
    if (diff < 45) return "Baru saja";
    if (diff < 3600) return Math.round(diff / 60) + " menit lalu";
    if (diff < 86400) return Math.round(diff / 3600) + " jam lalu";
    if (diff < 86400 * 7) return Math.round(diff / 86400) + " hari lalu";
    return d.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
  };

  /* ---------- Status tombol: loading / done ---------- */
  window.btnState = function (btn, state, resetAfter) {
    if (!btn) return;
    if (state) btn.dataset.state = state; else delete btn.dataset.state;
    if (state === "done") setTimeout(function () { delete btn.dataset.state; }, resetAfter || 1500);
  };

  /* ---------- Ulangi animasi masuk (stagger) ---------- */
  window.replay = function (container) {
    var i = 0;
    container.querySelectorAll(".reveal").forEach(function (el) {
      el.style.setProperty("--i", i++);
      el.style.animation = "none"; void el.offsetWidth; el.style.animation = "";
    });
  };

  /* ---------- Kilau mengikuti kursor pada tombol & kartu ---------- */
  document.addEventListener("pointermove", function (e) {
    var t = e.target.closest && e.target.closest(".btn, .card.lit");
    if (!t) return;
    var r = t.getBoundingClientRect();
    t.style.setProperty("--mx", (e.clientX - r.left) + "px");
    t.style.setProperty("--my", (e.clientY - r.top) + "px");
  }, { passive: true });

  document.addEventListener("DOMContentLoaded", function () { Seg.initAll(); Theme.syncIcons(); var s = document.getElementById("theme-seg"); if (s) Seg.select(s, Theme.pref()); });
  window.addEventListener("load", function () { Seg.initAll(); });
})();
