/* site.js — injects config.json values into the static pages.
   - [data-config="key"]        -> sets element text to config[key] (if non-empty)
   - [data-config-href="key"]   -> sets href to config[key]; the element is
                                   revealed only when the value is non-empty.
   Contact buttons are hidden in the static HTML and only shown when their
   config value exists, so empty placeholders never render as dead links.
   Also powers the category filter on index.html and the photo gallery on
   listing pages. No external dependencies. */
(function () {
  "use strict";

  function configPath() {
    var p = window.location.pathname;
    if (p.indexOf("/listings/") !== -1 || p.indexOf("/guides/") !== -1)
      return "../../config.json";
    if (p === "/" || p === "/index.html")
      return "config.json";
    return "../config.json";
  }

  function applyConfig(config) {
    if (!config || typeof config !== "object") return;
    document.querySelectorAll("[data-config]").forEach(function (el) {
      var v = config[el.getAttribute("data-config")];
      if (typeof v === "string" && v.length > 0) el.textContent = v;
    });
    document.querySelectorAll("[data-config-href]").forEach(function (el) {
      var v = config[el.getAttribute("data-config-href")];
      if (typeof v === "string" && v.length > 0) {
        el.setAttribute("href", v);
        el.removeAttribute("hidden");
      } else {
        el.setAttribute("hidden", "");
      }
    });
  }

  function initFilters() {
    var grid = document.getElementById("catalog-grid");
    if (!grid) return;
    var buttons = document.querySelectorAll(".filter-btn");
    var emptyMsg = document.getElementById("grid-empty");
    var search = document.getElementById("catalog-search");
    var activeCat = "all";
    var query = "";
    function apply() {
      var visible = 0;
      grid.querySelectorAll(".card").forEach(function (card) {
        var cats = (card.getAttribute("data-cats") || "").split(" ");
        var title = (card.querySelector("h3") || { textContent: "" }).textContent.toLowerCase();
        var show = (activeCat === "all" || cats.indexOf(activeCat) !== -1) &&
          (!query || title.indexOf(query) !== -1);
        card.style.display = show ? "" : "none";
        if (show) visible++;
      });
      if (emptyMsg) emptyMsg.hidden = visible !== 0;
    }
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        buttons.forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        activeCat = btn.getAttribute("data-filter");
        apply();
      });
    });
    if (search) search.addEventListener("input", function (e) {
      query = e.target.value.trim().toLowerCase();
      apply();
    });
  }

  function initDescToggle() {
    var desc = document.getElementById("listing-desc");
    var btn = document.getElementById("desc-toggle");
    if (!desc || !btn) return;
    desc.classList.add("collapsed");
    btn.addEventListener("click", function () {
      var collapsed = desc.classList.toggle("collapsed");
      btn.textContent = collapsed ? "View more" : "Show less";
    });
    // Only offer the toggle when the text actually overflows. Reading
    // scrollHeight forces a synchronous layout, so defer the measurement
    // until the browser is idle to keep it off the load critical path.
    function measure() {
      if (desc.scrollHeight <= desc.clientHeight + 4) {
        desc.classList.remove("collapsed");
        return;
      }
      btn.hidden = false;
    }
    if ("requestIdleCallback" in window) {
      requestIdleCallback(measure, { timeout: 2000 });
    } else {
      setTimeout(measure, 0);
    }
  }

  function initShare() {
    var btn = document.getElementById("share-listing");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var url = window.location.href;
      if (navigator.share) {
        navigator.share({ title: document.title, url: url }).catch(function () {});
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () {
          btn.textContent = "Link copied!";
          setTimeout(function () { btn.textContent = "Share this listing"; }, 2000);
        });
      }
    });
  }

  function initGallery() {
    var main = document.getElementById("gallery-main");
    var gallery = document.querySelector(".gallery");
    if (!main || !gallery) return;
    var photos = [main.getAttribute("src")];
    var thumbs = Array.prototype.slice.call(document.querySelectorAll(".thumb"));
    thumbs.forEach(function (t) { photos.push(t.getAttribute("data-full")); });
    var idx = 0;
    function show(i) {
      idx = (i + photos.length) % photos.length;
      main.src = photos[idx];
      thumbs.forEach(function (t, ti) {
        t.classList.toggle("current", ti + 1 === idx);
      });
    }
    thumbs.forEach(function (thumb) {
      thumb.addEventListener("click", function () {
        if (thumb.classList.contains("thumb-more")) {
          var strip = thumb.closest(".thumbs");
          if (strip) strip.classList.remove("collapsed");
          thumb.classList.remove("thumb-more");
          thumb.removeAttribute("data-remaining");
        }
        show(photos.indexOf(thumb.getAttribute("data-full")));
      });
    });
    // Swipe left/right on the gallery to move between photos.
    var startX = null;
    gallery.addEventListener("touchstart", function (e) {
      if (e.touches.length === 1) startX = e.touches[0].clientX;
    }, { passive: true });
    gallery.addEventListener("touchend", function (e) {
      if (startX === null) return;
      var dx = e.changedTouches[0].clientX - startX;
      startX = null;
      if (Math.abs(dx) > 40) show(idx + (dx < 0 ? 1 : -1));
    });
  }

  function initLightbox() {
    var gallery = document.querySelector(".gallery");
    var main = document.getElementById("gallery-main");
    if (!gallery || !main) return;
    var photos = [main.getAttribute("src")];
    Array.prototype.forEach.call(document.querySelectorAll(".thumb"), function (t) {
      var full = t.getAttribute("data-full");
      if (full) photos.push(full);
    });
    var lb = document.createElement("div");
    lb.className = "lightbox";
    lb.setAttribute("hidden", "");
    lb.innerHTML =
      '<button type="button" class="lb-btn lb-close" aria-label="Close">\u00d7</button>' +
      '<button type="button" class="lb-btn lb-prev" aria-label="Previous photo">\u2039</button>' +
      '<img class="lb-img" alt="Enlarged listing photo">' +
      '<button type="button" class="lb-btn lb-next" aria-label="Next photo">\u203a</button>';
    document.body.appendChild(lb);
    var img = lb.querySelector(".lb-img");
    var idx = 0;
    function show(i) {
      idx = (i + photos.length) % photos.length;
      img.src = photos[idx];
    }
    function open() {
      var i = photos.indexOf(main.getAttribute("src"));
      show(i === -1 ? 0 : i);
      lb.hidden = false;
      document.body.style.overflow = "hidden";
    }
    function close() {
      lb.hidden = true;
      document.body.style.overflow = "";
      // leave the gallery on the photo the lightbox was viewing
      if (idx > 0) {
        var thumb = document.querySelector('.thumb[data-full="' + photos[idx] + '"]');
        if (thumb) thumb.click(); else main.src = photos[idx];
      } else {
        main.src = photos[0];
      }
    }
    lb.querySelector(".lb-close").addEventListener("click", close);
    lb.querySelector(".lb-prev").addEventListener("click", function (e) { e.stopPropagation(); show(idx - 1); });
    lb.querySelector(".lb-next").addEventListener("click", function (e) { e.stopPropagation(); show(idx + 1); });
    lb.addEventListener("click", function (e) { if (e.target === lb) close(); });
    document.addEventListener("keydown", function (e) {
      if (lb.hidden) return;
      if (e.key === "Escape") close();
      else if (e.key === "ArrowLeft") show(idx - 1);
      else if (e.key === "ArrowRight") show(idx + 1);
    });
    // Tap (not swipe) on the main photo opens the lightbox.
    var tX = null, tY = null;
    main.addEventListener("touchstart", function (e) {
      if (e.touches.length === 1) { tX = e.touches[0].clientX; tY = e.touches[0].clientY; }
    }, { passive: true });
    main.addEventListener("touchend", function (e) {
      if (tX === null) return;
      var dx = e.changedTouches[0].clientX - tX, dy = e.changedTouches[0].clientY - tY;
      tX = tY = null;
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) open();
    });
    main.addEventListener("click", open);
  }

  function initCatTiles() {
    document.querySelectorAll("[data-goto-filter]").forEach(function (tile) {
      tile.addEventListener("click", function () {
        var key = tile.getAttribute("data-goto-filter");
        var btn = document.querySelector('.filter-btn[data-filter="' + key + '"]');
        if (btn) btn.click();
        var target = document.getElementById("catalog");
        if (target) target.scrollIntoView({ behavior: "smooth" });
      });
    });
  }

  function initReviewsModal() {
    var openBtn = document.getElementById("reviews-open");
    var modal = document.getElementById("reviews-modal");
    if (!openBtn || !modal) return;
    function open() {
      modal.removeAttribute("hidden");
      document.body.style.overflow = "hidden";
      var close = modal.querySelector(".modal-close");
      if (close) close.focus();
    }
    function close() {
      modal.setAttribute("hidden", "");
      document.body.style.overflow = "";
      openBtn.focus();
    }
    openBtn.addEventListener("click", open);
    modal.addEventListener("click", function (e) {
      if (e.target === modal || e.target.hasAttribute("data-close-modal")) close();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !modal.hasAttribute("hidden")) close();
    });
  }

  function initDirectionsChooser() {
    var chooser = document.getElementById("dir-chooser");
    var links = document.querySelectorAll(".directions-link");
    if (!chooser || !links.length) return;
    var lastFocused = null;
    function open(link) {
      lastFocused = link;
      chooser.removeAttribute("hidden");
      document.body.style.overflow = "hidden";
      var first = chooser.querySelector(".dir-option");
      if (first) first.focus();
    }
    function close() {
      chooser.setAttribute("hidden", "");
      document.body.style.overflow = "";
      if (lastFocused) lastFocused.focus();
    }
    links.forEach(function (link) {
      link.addEventListener("click", function (e) {
        // Let modified clicks (new tab/window) use the Google Maps href.
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        open(link);
      });
    });
    chooser.addEventListener("click", function (e) {
      if (e.target.hasAttribute("data-dir-close") ||
          e.target.classList.contains("dir-option")) close();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !chooser.hasAttribute("hidden")) close();
    });
  }

  // Merry Christmas popup (homepage only; markup only exists there).
  // Christmas Day 2026 only: never before Dec 25 00:00 CT and never after
  // Dec 25 11:59pm CT (epoch 1798264800 = midnight CT Dec 26). Shows once
  // per visitor per day via a localStorage date key, ~1s after load.
  function initXmasPopup() {
    var popup = document.getElementById("xmas-popup");
    if (!popup) return;
    var now = Date.now();
    if (now < 1798178400000 || now >= 1798264800000) return;
    var d = new Date();
    var key = "cades-xmas-popup-" + d.getFullYear() + "-" +
      ("0" + (d.getMonth() + 1)).slice(-2) + "-" +
      ("0" + d.getDate()).slice(-2);
    try {
      if (window.localStorage.getItem(key)) return;
    } catch (e) { /* storage unavailable: still show once this load */ }
    var closeBtn = popup.querySelector(".xmas-popup-x");
    var shopBtn = popup.querySelector(".xmas-popup-btn");
    var flown = false;
    // Santa sleigh fly-across, fired once when the popup closes (any
    // method). Hand-drawn inline SVG silhouette: Santa + gift sack,
    // four galloping reindeer (Rudolph's glowing nose on the lead),
    // reins, runners, and a twinkling star/snow trail. Cream/gold
    // with orange accents; pointer-events none, removes itself after
    // the ~6s flight. Same Christmas Day 2026 gate as the popup;
    // skipped entirely for prefers-reduced-motion.
    function flySanta() {
      if (flown) return;
      flown = true;
      if (Date.now() >= 1798264800000) return;
      if (window.matchMedia &&
          window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      function leg(d, delay) {
        return '<path class="flyby-leg" style="animation-delay:' + delay +
          's" d="' + d + '" fill="none" stroke="#08294d" stroke-width="10.5" ' +
          'stroke-linecap="round"/>' +
          '<path class="flyby-leg" style="animation-delay:' + delay +
          's" d="' + d + '" fill="none" stroke="currentColor" ' +
          'stroke-width="6.5" stroke-linecap="round"/>';
      }
      function deer(x, y, s, fill, delay, rudolph) {
        var nose = rudolph
          ? '<circle class="flyby-nose-glow" cx="130" cy="7" r="12" ' +
            'fill="#ff2d2d" opacity="0.45"/>' +
            '<circle cx="130" cy="7" r="5.5" fill="#ff2d2d" ' +
            'stroke="#08294d" stroke-width="1.5"/>'
          : '<circle cx="128" cy="7" r="3" fill="#08294d" opacity="0.75"/>';
        return '<g transform="translate(' + x + ',' + y + ') scale(' + s +
          ')" color="' + fill + '"><g class="flyby-deer" ' +
          'style="animation-delay:' + delay + 's">' +
          leg("M24,52 C15,66 8,76 -3,84", delay) +
          leg("M36,54 C34,70 38,82 49,90", delay + 0.28) +
          leg("M84,52 C94,64 104,72 116,76", delay + 0.14) +
          leg("M73,54 C75,70 71,82 61,90", delay + 0.42) +
          '<path d="M12,32 C2,28 -5,18 -3,8 C5,12 11,21 13,29 Z" fill="' +
          fill + '" stroke="#08294d" stroke-width="2.2" stroke-linejoin="round"/>' +
          '<path d="M12,34 C14,20 32,12 56,12 L76,14 C84,6 94,-4 104,-8 ' +
          'L122,-2 C131,1 132,10 124,14 L110,18 C104,28 96,40 88,48 ' +
          'C80,56 66,60 48,59 L28,57 C16,55 10,47 12,34 Z" fill="' + fill +
          '" stroke="#08294d" stroke-width="2.2" stroke-linejoin="round"/>' +
          '<g fill="none" stroke="#c9a227" stroke-width="4" ' +
          'stroke-linecap="round">' +
          '<path d="M101,-7 C95,-27 83,-40 67,-46"/>' +
          '<path d="M91,-24 L77,-31"/><path d="M82,-36 L72,-47"/>' +
          '<path d="M110,-7 C108,-25 100,-38 88,-46"/>' +
          '<path d="M103,-25 L91,-33"/></g>' +
          '<ellipse cx="98" cy="3" rx="8" ry="4" fill="' + fill +
          '" stroke="#08294d" stroke-width="1.8" ' +
          'transform="rotate(-32 98 3)"/>' +
          '<path d="M78,15 C85,28 85,42 78,55" fill="none" ' +
          'stroke="#f97316" stroke-width="6" stroke-linecap="round"/>' +
          '<circle cx="82" cy="51" r="4.5" fill="#ffc531" ' +
          'stroke="#08294d" stroke-width="1.5"/>' +
          '<circle cx="114" cy="4" r="2.2" fill="#08294d"/>' + nose +
          '</g></g>';
      }
      function spark(x, y, s, delay, color) {
        return '<g transform="translate(' + x + ',' + y + ') scale(' + s +
          ')"><path class="flyby-spark" style="animation-delay:' + delay +
          's" d="M0,-11 C1.6,-3.4 3.4,-1.6 11,0 C3.4,1.6 1.6,3.4 0,11 ' +
          'C-1.6,3.4 -3.4,1.6 -11,0 C-3.4,-1.6 -1.6,-3.4 0,-11 Z" fill="' +
          color + '"/></g>';
      }
      function snow(x, y, r, delay) {
        return '<circle class="flyby-spark" style="animation-delay:' + delay +
          's" cx="' + x + '" cy="' + y + '" r="' + r + '" fill="#ffffff"/>';
      }
      var svg =
        '<svg viewBox="0 0 740 215" aria-hidden="true" focusable="false">' +
        // Twinkling star + snow trail behind the sleigh.
        spark(30, 82, 1, 0, "#ffc531") + spark(58, 112, 0.75, 0.35, "#fff7e6") +
        spark(22, 138, 0.85, 0.7, "#ff9a3d") + spark(66, 70, 0.6, 0.2, "#ffc531") +
        spark(48, 162, 0.7, 0.55, "#fff7e6") + spark(78, 142, 0.55, 0.9, "#ffc531") +
        snow(14, 104, 3, 0.15) + snow(42, 92, 2.4, 0.6) + snow(70, 96, 2.8, 0.3) +
        snow(34, 178, 2.6, 0.8) + snow(64, 182, 2.2, 0.45) + snow(10, 162, 2.2, 0.25) +
        // Reins from Santa's hand to each reindeer's harness.
        '<g fill="none" stroke="#ffc531" stroke-width="3.2" ' +
        'stroke-linecap="round" opacity="0.95">' +
        '<path d="M210,104 Q272,130 336,120"/>' +
        '<path d="M210,104 Q330,126 446,100"/>' +
        '<path d="M210,104 Q386,128 552,120"/>' +
        '<path d="M210,104 Q440,122 659,96"/></g>' +
        // Reindeer team, Rudolph in the lead.
        deer(262, 94, 0.9, "#f3d894", 0, false) +
        deer(374, 74, 0.95, "#ffeec2", 0.18, false) +
        deer(480, 94, 0.9, "#f7e3b0", 0.36, false) +
        deer(587, 70, 1, "#fff3d6", 0.54, true) +
        // Gift sack with presents peeking out.
        '<g stroke="#08294d" stroke-width="2.2" stroke-linejoin="round">' +
        '<rect x="88" y="30" width="24" height="24" rx="3" fill="#f97316" ' +
        'transform="rotate(-14 100 42)"/>' +
        '<rect x="114" y="24" width="22" height="22" rx="3" fill="#0f5cab" ' +
        'transform="rotate(12 125 35)"/></g>' +
        '<path d="M96,32 L104,54 M86,42 L110,42" stroke="#fff7e6" ' +
        'stroke-width="3" transform="rotate(-14 100 42)"/>' +
        '<path d="M92,120 C72,106 70,72 88,54 C100,42 124,40 136,52 ' +
        'C150,66 148,100 136,118 C124,132 104,132 92,120 Z" fill="#e8b64c" ' +
        'stroke="#08294d" stroke-width="2.4" stroke-linejoin="round"/>' +
        '<circle cx="112" cy="47" r="7" fill="#c9a227" stroke="#08294d" ' +
        'stroke-width="2"/>' +
        // Santa: orange coat, cream beard, hat, arm out on the reins.
        '<path d="M138,130 C134,102 142,78 160,68 C178,60 194,72 196,92 ' +
        'L198,130 Z" fill="#f97316" stroke="#08294d" stroke-width="2.4" ' +
        'stroke-linejoin="round"/>' +
        '<path d="M137,110 L197,110 L198,122 L137,122 Z" fill="#08294d"/>' +
        '<rect x="162" y="109" width="14" height="14" rx="2" fill="none" ' +
        'stroke="#ffc531" stroke-width="3"/>' +
        '<path d="M180,84 C194,92 203,98 210,104" fill="none" ' +
        'stroke="#f97316" stroke-width="12" stroke-linecap="round"/>' +
        '<circle cx="211" cy="105" r="6.5" fill="#fff7e6" stroke="#08294d" ' +
        'stroke-width="2"/>' +
        '<circle cx="168" cy="52" r="15" fill="#ffe3c2" stroke="#08294d" ' +
        'stroke-width="2.2"/>' +
        '<path d="M152,50 C149,74 158,90 171,92 C185,90 191,72 186,52 ' +
        'C179,63 159,63 152,50 Z" fill="#fff7e6" stroke="#08294d" ' +
        'stroke-width="2.2" stroke-linejoin="round"/>' +
        '<circle cx="179" cy="56" r="4" fill="#ff9a3d"/>' +
        '<circle cx="174" cy="49" r="2.2" fill="#08294d"/>' +
        '<path d="M149,45 C151,24 167,11 186,15 C199,18 206,30 201,41 ' +
        'C188,34 163,36 149,45 Z" fill="#e4572e" stroke="#08294d" ' +
        'stroke-width="2.2" stroke-linejoin="round"/>' +
        '<path d="M147,46 C163,37 188,35 202,42" fill="none" ' +
        'stroke="#fff7e6" stroke-width="8" stroke-linecap="round"/>' +
        '<circle cx="202" cy="40" r="7" fill="#fff7e6" stroke="#08294d" ' +
        'stroke-width="2"/>' +
        // Sleigh: navy body, gold trim and curled runner, twinkle lights.
        '<path d="M98,128 C86,114 88,98 102,90" fill="none" stroke="#c9a227" ' +
        'stroke-width="6" stroke-linecap="round"/>' +
        '<path d="M96,126 L226,126 C238,126 244,136 238,148 ' +
        'C230,162 210,168 186,168 L126,168 C106,168 94,156 92,140 ' +
        'C91,132 92,126 96,126 Z" fill="#0b3a6b" stroke="#c9a227" ' +
        'stroke-width="2.6" stroke-linejoin="round"/>' +
        '<path d="M95,134 L233,134" stroke="#ff9a3d" stroke-width="4" ' +
        'stroke-linecap="round"/>' +
        '<path d="M138,152 C150,142 166,142 172,150 C177,157 170,164 161,162 ' +
        'C154,160 154,152 160,150" fill="none" stroke="#ffc531" ' +
        'stroke-width="3" stroke-linecap="round"/>' +
        '<circle class="flyby-spark" cx="112" cy="134" r="4" fill="#ff5a5a"/>' +
        '<circle class="flyby-spark" style="animation-delay:0.3s" cx="146" ' +
        'cy="134" r="4" fill="#ffc531"/>' +
        '<circle class="flyby-spark" style="animation-delay:0.6s" cx="180" ' +
        'cy="134" r="4" fill="#4ade80"/>' +
        '<circle class="flyby-spark" style="animation-delay:0.9s" cx="214" ' +
        'cy="134" r="4" fill="#6aa9ff"/>' +
        '<path d="M128,168 L124,188 M192,168 L196,188" stroke="#c9a227" ' +
        'stroke-width="5" stroke-linecap="round"/>' +
        '<path d="M82,194 L228,194 C247,194 255,183 251,170 ' +
        'C248,161 238,159 234,166" fill="none" stroke="#e8b64c" ' +
        'stroke-width="6" stroke-linecap="round"/>' +
        '</svg>';
      var el = document.createElement("div");
      el.className = "santa-flyby";
      el.setAttribute("aria-hidden", "true");
      el.innerHTML = svg;
      document.body.appendChild(el);
      var done = false;
      function remove() {
        if (done) return;
        done = true;
        if (el.parentNode) el.parentNode.removeChild(el);
      }
      el.addEventListener("animationend", function (e) {
        if (e.target === el) remove();
      });
      setTimeout(remove, 6600);
    }
    function close() {
      if (popup.hasAttribute("hidden")) return;
      popup.setAttribute("hidden", "");
      document.body.style.overflow = "";
      flySanta();
    }
    popup.querySelectorAll("[data-xmas-close]").forEach(function (el) {
      el.addEventListener("click", function () {
        close();
      });
    });
    document.addEventListener("keydown", function (e) {
      if (popup.hasAttribute("hidden")) return;
      if (e.key === "Escape") { close(); return; }
      if (e.key === "Tab" && closeBtn && shopBtn) {
        // Keep focus inside the dialog (close X <-> greeting button).
        if (e.shiftKey && document.activeElement === closeBtn) {
          e.preventDefault(); shopBtn.focus();
        } else if (!e.shiftKey && document.activeElement === shopBtn) {
          e.preventDefault(); closeBtn.focus();
        }
      }
    });
    setTimeout(function () {
      try { window.localStorage.setItem(key, "seen"); } catch (e) {}
      popup.removeAttribute("hidden");
      document.body.style.overflow = "hidden";
      if (closeBtn) closeBtn.focus();
    }, 1000);
  }

  // End of Year Sale date gate (Dec 26 00:00 - Dec 31 11:59pm CT).
  // The inline <head> script sets .eoy-on/.eoy-ny/.eoy-over before first
  // paint; this re-applies at each boundary for pages left open across
  // midnight and swaps "Is this still available?" SMS links to the sale
  // price while the sale is on.
  var EOY_START = 1798264800000, EOY_NY = 1798524000000, EOY_END = 1798783200000;
  function applyEoyGate() {
    var n = Date.now(), root = document.documentElement;
    root.classList.toggle("eoy-on", n >= EOY_START && n < EOY_END);
    root.classList.toggle("eoy-ny", n >= EOY_NY && n < EOY_END);
    root.classList.toggle("eoy-over", n >= EOY_END);
    if (n >= EOY_START && n < EOY_END) {
      document.querySelectorAll("[data-eoy-href]").forEach(function (el) {
        el.setAttribute("href", el.getAttribute("data-eoy-href"));
      });
    }
    var next = n < EOY_START ? EOY_START : n < EOY_NY ? EOY_NY :
               n < EOY_END ? EOY_END : 0;
    if (next) setTimeout(applyEoyGate, Math.min(next - n + 250, 2147483647));
  }

  // Happy New Year popup (homepage only; markup only exists there).
  // Jan 1, 2027 CT only, once per visitor that day, pure greeting.
  // Fireworks (canvas) fire once when it closes; skipped entirely for
  // prefers-reduced-motion.
  function initNyPopup() {
    var popup = document.getElementById("ny-popup");
    if (!popup) return;
    var now = Date.now();
    if (now < EOY_END || now >= EOY_END + 86400000) return;
    var key = "cades-ny-popup-2027-01-01";
    try {
      if (window.localStorage.getItem(key)) return;
    } catch (e) { /* storage unavailable: still show once this load */ }
    var closeBtn = popup.querySelector(".xmas-popup-x");
    var greetBtn = popup.querySelector(".ny-popup-btn");
    var fired = false;
    function fireworks() {
      if (fired) return;
      fired = true;
      if (window.matchMedia &&
          window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      var canvas = document.createElement("canvas");
      canvas.className = "ny-fireworks";
      canvas.setAttribute("aria-hidden", "true");
      document.body.appendChild(canvas);
      var ctx = canvas.getContext("2d");
      var W = canvas.width = window.innerWidth;
      var H = canvas.height = window.innerHeight;
      var colors = ["#ffc531", "#f97316", "#fff7e6", "#6aa9ff", "#ff9a3d"];
      var parts = [], rockets = [], start = Date.now(), lastLaunch = 0;
      function launch(t) {
        rockets.push({
          x: W * (0.15 + Math.random() * 0.7), y: H,
          vy: -(H * 0.012 + Math.random() * H * 0.004),
          targetY: H * (0.15 + Math.random() * 0.35),
          color: colors[Math.floor(Math.random() * colors.length)]
        });
        lastLaunch = t;
      }
      function burst(r) {
        for (var i = 0; i < 70; i++) {
          var a = (i / 70) * Math.PI * 2 + Math.random() * 0.1;
          var sp = 1.5 + Math.random() * 4.2;
          parts.push({ x: r.x, y: r.y, vx: Math.cos(a) * sp,
            vy: Math.sin(a) * sp, life: 1,
            decay: 0.008 + Math.random() * 0.01, color: r.color });
        }
      }
      function frame(t) {
        var elapsed = Date.now() - start;
        ctx.clearRect(0, 0, W, H);
        if (elapsed < 2600 && t - lastLaunch > 420) launch(t);
        rockets = rockets.filter(function (r) {
          r.y += r.vy;
          ctx.fillStyle = r.color;
          ctx.beginPath(); ctx.arc(r.x, r.y, 3, 0, Math.PI * 2); ctx.fill();
          if (r.y <= r.targetY) { burst(r); return false; }
          return true;
        });
        parts = parts.filter(function (pt) {
          pt.x += pt.vx; pt.y += pt.vy; pt.vy += 0.045; pt.vx *= 0.985;
          pt.life -= pt.decay;
          if (pt.life <= 0) return false;
          ctx.globalAlpha = Math.max(pt.life, 0);
          ctx.fillStyle = pt.color;
          ctx.beginPath(); ctx.arc(pt.x, pt.y, 2.4, 0, Math.PI * 2); ctx.fill();
          return true;
        });
        ctx.globalAlpha = 1;
        if (elapsed < 5200 && (rockets.length || parts.length || elapsed < 2600)) {
          requestAnimationFrame(frame);
        } else if (canvas.parentNode) {
          canvas.parentNode.removeChild(canvas);
        }
      }
      requestAnimationFrame(frame);
      setTimeout(function () {
        if (canvas.parentNode) canvas.parentNode.removeChild(canvas);
      }, 6000);
    }
    function close() {
      if (popup.hasAttribute("hidden")) return;
      popup.setAttribute("hidden", "");
      document.body.style.overflow = "";
      fireworks();
    }
    popup.querySelectorAll("[data-ny-close]").forEach(function (el) {
      el.addEventListener("click", close);
    });
    document.addEventListener("keydown", function (e) {
      if (popup.hasAttribute("hidden")) return;
      if (e.key === "Escape") { close(); return; }
      if (e.key === "Tab" && closeBtn && greetBtn) {
        if (e.shiftKey && document.activeElement === closeBtn) {
          e.preventDefault(); greetBtn.focus();
        } else if (!e.shiftKey && document.activeElement === greetBtn) {
          e.preventDefault(); closeBtn.focus();
        }
      }
    });
    setTimeout(function () {
      try { window.localStorage.setItem(key, "seen"); } catch (e) {}
      popup.removeAttribute("hidden");
      document.body.style.overflow = "hidden";
      if (closeBtn) closeBtn.focus();
    }, 1000);
  }

  document.addEventListener("DOMContentLoaded", function () {
    applyEoyGate();
    initNyPopup();
    initXmasPopup();
    initDirectionsChooser();
    initFilters();
    initCatTiles();
    initGallery();
    initLightbox();
    initReviewsModal();
    initShare();
    initDescToggle();
    fetch(configPath())
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(applyConfig)
      .catch(function () { /* keep baked-in placeholders */ });
  });
})();
