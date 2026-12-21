/* Riproduzione StepTrace. Python passa i dati con PLAYER.load(json); la pagina chiede a Python
   di aprire i file di un segnaposto (bridge.openMarker) e gli rimanda testi e icone modificati. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const ICON_PLAY = '<svg viewBox="0 0 24 24"><path d="M7 4v16l13-8z"/></svg>';
  const ICON_PAUSE = '<svg viewBox="0 0 24 24"><rect x="6" y="5" width="4" height="14"/><rect x="14" y="5" width="4" height="14"/></svg>';
  const KIND_ICON = {
    foto: "M3 7h18v13H3zM12 10a3.5 3.5 0 100 7 3.5 3.5 0 000-7zM8 7l2-3h4l2 3",
    video: "M2 6h14v12H2zM16 10l6-3v10l-6-3z",
    audio: "M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2",
  };
  const COLORS = ["#16191D", "#FFFFFF", "#B42318", "#1D4ED8", "#0E6E66", "#B45309", "#6D28D9"];

  let bridge = null, map = null, plan = false;
  let D = null;                           // dati della storia
  const S = { t: 0, playing: false, mode: "all", speed: 60, follow: true, zoomOffset: 0, sel: null, gpsPawn: null, last: 0 };
  const L_ = { pawns: {}, trails: {}, routes: null, markers: [], rings: [], anns: {}, base: null, cones: null };
  let annots = [];
  let lastFocus = 0, lastPanel = 0, sendTimer = null;

  // ------------------------------------------------------------ utilità
  const toLL = p => plan ? L.latLng(-p[1], p[0]) : L.latLng(p[0], p[1]);
  const fromLL = ll => plan ? [round(ll.lng, 2), round(-ll.lat, 2)] : [round(ll.lat, 6), round(ll.lng, 6)];
  const round = (v, n) => Math.round(v * Math.pow(10, n)) / Math.pow(10, n);
  const pawn = id => D.pawns.find(p => p.id === id);
  const visible = id => S.mode === "all" || S.mode === id;
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const svg = (d, color, w) => '<svg viewBox="0 0 24 24" style="stroke:' + color + ';fill:none;stroke-width:' + (w || 2) + ';stroke-linecap:round;stroke-linejoin:round"><path d="' + d + '"/></svg>';

  function clockOf(t) {
    const d = new Date(new Date(D.start).getTime() + t * 1000);
    const p = n => String(n).padStart(2, "0");
    return { time: p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds()),
             date: p(d.getDate()) + "/" + p(d.getMonth() + 1) + "/" + d.getFullYear() };
  }
  function shortTime(t) { return clockOf(t).time.slice(0, 5); }

  function posAt(frames, t) {
    if (!frames || !frames.length || t < frames[0][0]) return null;
    for (let i = 1; i < frames.length; i++) {
      const a = frames[i - 1], b = frames[i];
      if (t < b[0]) {
        if (b[3]) return [a[1], a[2]];
        const k = b[0] > a[0] ? (t - a[0]) / (b[0] - a[0]) : 1;
        return [a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
      }
    }
    const l = frames[frames.length - 1];
    return [l[1], l[2]];
  }
  function hookedTo(id, t) {
    const h = (D.hooks[id] || []).find(x => x.t0 <= t && t < x.t1);
    return h ? h.target : null;
  }
  function offset(ll, bearing, d) {
    const r = bearing * Math.PI / 180;
    if (plan) return L.latLng(ll.lat + d * Math.cos(r), ll.lng + d * Math.sin(r));
    const R = 6371000, la1 = ll.lat * Math.PI / 180, lo1 = ll.lng * Math.PI / 180, dr = d / R;
    const la2 = Math.asin(Math.sin(la1) * Math.cos(dr) + Math.cos(la1) * Math.sin(dr) * Math.cos(r));
    const lo2 = lo1 + Math.atan2(Math.sin(r) * Math.sin(dr) * Math.cos(la1), Math.cos(dr) - Math.sin(la1) * Math.sin(la2));
    return L.latLng(la2 * 180 / Math.PI, lo2 * 180 / Math.PI);
  }
  function wedge(ll, o) {
    const pts = [ll], n = Math.max(6, Math.round(o.aperture / 5));
    for (let i = 0; i <= n; i++) pts.push(offset(ll, o.direction - o.aperture / 2 + o.aperture * i / n, o.range_m));
    return pts;
  }

  // ------------------------------------------------------------ mappa
  function buildMap(cfg) {
    plan = D.background.kind === "plan";
    if (map) map.remove();
    map = L.map("map", { crs: plan ? L.CRS.Simple : L.CRS.EPSG3857, zoomControl: false, attributionControl: !plan,
                         minZoom: plan ? -5 : 2, maxZoom: plan ? 6 : 19, zoomSnap: 0.25 });
    if (plan) {
      const bg = D.background;
      if (bg.planUrl) L.imageOverlay(bg.planUrl, [[-bg.planH, 0], [0, bg.planW]]).addTo(map);
    } else {
      L.tileLayer(cfg.tileUrl, { maxZoom: 19, attribution: cfg.attribution || "© OpenStreetMap" }).addTo(map);
    }
    map.on("dragstart", () => { if (S.follow) setFollow(false); });
    map.on("zoomend", updateZoomLabel);
    map.on("move zoom", drawAskLine);
    map.on("moveend zoomend", placeAsk);
    map.on("click", () => { if (S.sel) selectAnn(null); $("picker").hidden = true; });
    fitAll(false);
  }
  function allBounds() {
    const pts = [];
    D.steps.forEach(s => pts.push(toLL(s.pos)));
    D.markers.forEach(m => pts.push(toLL(m.pos)));
    if (plan && D.background.planW) return L.latLngBounds([[-D.background.planH, 0], [0, D.background.planW]]);
    if (!plan && D.background.bounds) return L.latLngBounds(D.background.bounds);
    return pts.length ? L.latLngBounds(pts).pad(0.15) : null;
  }
  function fitAll(animate) {
    const b = allBounds();
    if (b) map.fitBounds(b, { animate: !!animate, maxZoom: plan ? 4 : 18 });
  }

  // ------------------------------------------------------------ livelli statici (per modo)
  function buildStatic() {
    if (L_.routes) map.removeLayer(L_.routes);
    if (L_.cones) map.removeLayer(L_.cones);
    L_.markers.forEach(m => map.removeLayer(m.layer));
    L_.rings.forEach(r => map.removeLayer(r.layer));
    L_.markers = []; L_.rings = [];
    L_.routes = L.layerGroup().addTo(map);
    L_.cones = L.layerGroup().addTo(map);

    D.pawns.forEach(p => {
      if (!visible(p.id)) return;
      const fr = D.frames[p.id] || [];
      let part = [], parts = [], jumps = [];
      fr.forEach((f, i) => {
        if (f[3] && i > 0) { if (part.length > 1) parts.push(part); jumps.push([toLL([fr[i - 1][1], fr[i - 1][2]]), toLL([f[1], f[2]])]); part = []; }
        part.push(toLL([f[1], f[2]]));
      });
      if (part.length > 1) parts.push(part);
      if (parts.length) L.polyline(parts, { color: p.color, weight: 2.5, opacity: 0.55, dashArray: "6 6", interactive: false }).addTo(L_.routes);
      if (jumps.length) L.polyline(jumps, { color: "#5B6168", weight: 2, opacity: 0.9, dashArray: "2 6", interactive: false }).addTo(L_.routes);
    });

    D.markers.forEach(m => {
      if (!visible(m.pawn)) return;
      const p = pawn(m.pawn);
      if (m.orientation) L.polygon(wedge(toLL(m.pos), m.orientation), { color: m.cone, weight: 1.5, fillOpacity: 0.13, interactive: false }).addTo(L_.cones);
      const layer = L.marker(toLL(m.pos), { icon: markerIcon(m, p, false), keyboard: false, zIndexOffset: 500 }).addTo(map);
      layer.on("click", () => { pause(); S.t = m.t; render(true); openMarker(m); });
      if (m.info) {
        const kinds = [...new Set(m.files.map(f => f.kind))].join(", ");
        const files = m.files.length === 1 ? "1 file" : m.files.length + " file" + (kinds ? ": " + kinds : "");
        layer.bindTooltip('<div class="h">' + shortTime(m.t) + " · " + esc(p.name) + '</div><div class="t">' + esc(m.type) +
          '</div><div class="b">' + esc(m.info).replace(/\n/g, "<br>") + '</div><div class="f">' + files + " · clic per aprire</div>",
          { className: "tip", direction: "right", offset: [18, -14], opacity: 1 });
      }
      L_.markers.push({ m, layer, reached: null });
    });

    if (S.mode === "all") {
      D.overlaps.forEach(e => {
        const label = { incontro: "Incontro", aggancio: "Aggancio", sgancio: "Sgancio" }[e.kind] + " " + shortTime(e.t0);
        const layer = L.marker(toLL(e.pos), { icon: ringIcon(label, false), interactive: false, keyboard: false }).addTo(map);
        L_.rings.push({ e, layer, hot: null, label });
      });
    }

    // pedine e scie
    Object.values(L_.pawns).forEach(l => map.removeLayer(l));
    Object.values(L_.trails).forEach(l => map.removeLayer(l));
    L_.pawns = {}; L_.trails = {};
    D.pawns.forEach(p => {
      if (!visible(p.id)) return;
      L_.trails[p.id] = L.polyline([], { color: p.color, weight: 5, opacity: 0.95, lineCap: "round", lineJoin: "round", interactive: false }).addTo(map);
      L_.pawns[p.id] = L.marker([0, 0], { icon: pawnIcon(p, p.name, "#FFFFFF"), keyboard: false, zIndexOffset: 1000, interactive: false });
      L_.pawns[p.id]._label = p.name;
    });
    buildLegend();
  }
  function markerIcon(m, p, reached) {
    const n = m.files.length > 1 ? '<span class="n">' + m.files.length + "</span>" : "";
    const color = reached ? "#FFFFFF" : p.color;
    return L.divIcon({ className: "", iconSize: [32, 32], iconAnchor: [16, 40],
      html: '<div class="mk" style="border-color:' + p.color + ";background:" + (reached ? p.color : "#FFFFFF") + '">' + svg(m.icon, color) + n + "</div>" });
  }
  function ringIcon(label, hot) {
    return L.divIcon({ className: "", iconSize: [0, 0], html: '<div class="ring"><div class="c' + (hot ? " hot" : "") + '"></div><span class="l">' + esc(label) + "</span></div>" });
  }
  function pawnIcon(p, label, ring) {
    return L.divIcon({ className: "", iconSize: [0, 0], html: '<div class="pawn"><div class="d" style="background:' + p.color + ";border-color:" + ring + '"></div><span class="l" style="background:' + p.color + '">' + esc(label) + "</span></div>" });
  }
  function buildLegend() {
    const items = ['<span><svg width="22" height="6"><path d="M0 3H22" stroke="#3D434A" stroke-width="3" stroke-dasharray="5 4"/></svg>Percorso</span>',
      '<span><svg width="22" height="6"><path d="M0 3H22" stroke="#5B6168" stroke-width="2" stroke-dasharray="2 5" stroke-linecap="round"/></svg>Salto</span>'];
    if (D.markers.some(m => m.orientation && m.cone === "#2563EB")) items.push('<span><svg width="16" height="12" viewBox="0 0 20 16"><path d="M2 14 L18 4 A10 10 0 0 1 18 14 Z" fill="#2563EB" fill-opacity=".25" stroke="#2563EB"/></svg>Telecamera</span>');
    if (D.markers.some(m => m.orientation && m.cone === "#7C3AED")) items.push('<span><svg width="16" height="12" viewBox="0 0 20 16"><path d="M2 14 L18 2 A16 16 0 0 1 18 14 Z" fill="#7C3AED" fill-opacity=".2" stroke="#7C3AED"/></svg>Cella</span>');
    if (D.overlaps.length) items.push('<span><span style="width:12px;height:12px;border-radius:50%;border:2px dashed #B45309"></span>Incontro, aggancio, sgancio</span>');
    $("legend").innerHTML = items.join("");
  }

  // ------------------------------------------------------------ disegno a ogni fotogramma
  function trailOf(frames, t) {
    const parts = []; let part = [];
    for (let i = 0; i < frames.length && frames[i][0] <= t; i++) {
      const f = frames[i];
      if (f[3] && i > 0) { if (part.length > 1) parts.push(part); part = []; }
      part.push(toLL([f[1], f[2]]));
    }
    const p = posAt(frames, t);
    if (p) part.push(toLL(p));
    if (part.length > 1) parts.push(part);
    return parts;
  }

  function render(force) {
    const t = S.t;
    D.pawns.forEach(p => {
      if (!visible(p.id)) return;
      const mk = L_.pawns[p.id], fr = D.frames[p.id] || [];
      const pos = posAt(fr, t);
      L_.trails[p.id].setLatLngs(trailOf(fr, t));
      const target = hookedTo(p.id, t);
      const hideHooked = target && S.mode === "all" && visible(target);
      if (!pos || hideHooked) { if (map.hasLayer(mk)) map.removeLayer(mk); return; }
      mk.setLatLng(toLL(pos));
      // etichetta: se qualcuno è agganciato a questa pedina, lo si dice
      const riders = D.pawns.filter(q => q.id !== p.id && hookedTo(q.id, t) === p.id && visible(q.id));
      let label = p.name, ring = "#FFFFFF";
      if (riders.length && S.mode === "all") { label = p.name + " con " + riders.map(r => r.name).join(", "); ring = riders[0].color; }
      if (target && S.mode !== "all") label = p.name + " su " + (pawn(target) || {}).name;
      if (mk._label !== label) { mk.setIcon(pawnIcon(p, label, ring)); mk._label = label; }
      if (!map.hasLayer(mk)) mk.addTo(map);
    });
    L_.markers.forEach(x => {
      const r = t >= x.m.t;
      if (r !== x.reached) { x.reached = r; x.layer.setIcon(markerIcon(x.m, pawn(x.m.pawn), r)); }
    });
    L_.rings.forEach(x => {
      const hot = t >= x.e.t0 - 60 && t <= x.e.t1 + 60;
      if (hot !== x.hot) { x.hot = hot; x.layer.setIcon(ringIcon(x.label, hot)); }
    });
    renderAnnotations();
    const c = clockOf(t);
    $("clock").textContent = c.time;
    $("date").textContent = c.date;
    $("range").value = Math.round(t);
    $("play").innerHTML = S.playing ? ICON_PAUSE : ICON_PLAY;
    const now = performance.now();
    if (force || now - lastPanel > 150) { lastPanel = now; renderRail(); renderCursor(); }
    if (S.follow && (force || now - lastFocus > 400)) { lastFocus = now; focus(force); }
  }

  // ------------------------------------------------------------ messa a fuoco automatica
  function focus(instant) {
    const pts = [];
    D.pawns.forEach(p => {
      if (!visible(p.id)) return;
      const fr = D.frames[p.id] || [];
      const pos = posAt(fr, S.t);
      if (pos) pts.push(toLL(pos));
      const next = D.steps.find(s => s.pawn === p.id && s.t > S.t);
      if (pos && next) pts.push(toLL(next.pos));
    });
    if (!pts.length) return;
    const b = L.latLngBounds(pts);
    let z = map.getBoundsZoom(b.pad(0.35), false);
    z = Math.min(z, plan ? 4 : 17) + S.zoomOffset;
    z = Math.max(map.getMinZoom(), Math.min(map.getMaxZoom(), z));
    const c = b.getCenter();
    const moved = map.latLngToContainerPoint(c).distanceTo(map.latLngToContainerPoint(map.getCenter()));
    if (instant || moved > 25 || Math.abs(map.getZoom() - z) >= 0.5) {
      map.setView(c, z, { animate: !instant, duration: 0.6, easeLinearity: 0.5 });
    }
  }
  function setFollow(on) {
    S.follow = on;
    if (on) S.zoomOffset = 0;
    $("follow").classList.toggle("on", on);
    $("follow").textContent = on ? "Segue le pedine" : "Segui le pedine";
    if (on) focus(false);
  }
  function updateZoomLabel() {
    if (!map) return;
    $("zlabel").textContent = "z " + round(map.getZoom(), 1);
  }

  // ------------------------------------------------------------ colonna destra
  function renderRail() {
    const vs = D.steps.filter(s => visible(s.pawn));
    let cur = -1;
    vs.forEach((s, i) => { if (s.t <= S.t) cur = i; });
    $("stepCount").textContent = (cur + 1) + " di " + vs.length;
    const hasGps = !plan && gpsPawns().length > 0;
    const vn = D.notes.filter(n => visible(n.pawn));
    const hasNotes = vn.length > 0;
    $("gpsBox").hidden = !hasGps;
    $("notesBox").hidden = !hasNotes;
    const rn = hasGps && hasNotes ? 6 : (hasGps || hasNotes ? 8 : 16);
    const rs = Math.max(0, Math.min(vs.length - rn, cur - 2));
    $("railSteps").innerHTML = vs.slice(rs, rs + rn).map((s, j) => {
      const i = rs + j, p = pawn(s.pawn);
      const m = D.markers.find(x => x.stepId === s.id);
      const what = m ? " · " + m.type : s.link === "hook" ? " · aggancio" : s.link === "unhook" ? " · sgancio" : "";
      const ov = S.mode === "all" ? D.overlaps.find(e => e.pawns.includes(s.pawn) && Math.abs(e.t0 - s.t) <= 120 && e.kind === "incontro") : null;
      const ovTxt = ov ? '<span class="ov">Incontro con ' + esc(pawn(ov.pawns.find(x => x !== s.pawn)).name) + "</span>" : "";
      return '<button class="srow' + (i === cur ? " cur" : s.t > S.t ? " fut" : "") + '" data-t="' + s.t + '"><span class="tm">' + clockOf(s.t).time +
        '</span><span class="dot" style="background:' + p.color + '"></span><span class="tt"><span>' + esc(p.name + what) + "</span>" + ovTxt + "</span></button>";
    }).join("");
    if (hasGps) renderGps(hasNotes ? 6 : 14);
    if (hasNotes) {
      let ci = -1;
      vn.forEach((n, i) => { if (n.t <= S.t) ci = i; });
      const nn = hasGps ? 3 : 8;
      const ns = Math.max(0, Math.min(vn.length - nn, ci - 1));
      $("noteRows").innerHTML = vn.slice(ns, ns + nn).map((n, j) => {
        const c = ns + j === ci;
        return '<div class="note' + (c ? " cur" : n.t > S.t ? " fut" : "") + '"><span class="h">' + clockOf(n.t).time + " · " + esc(pawn(n.pawn).name) + "</span><span>" + esc(n.text) + "</span></div>";
      }).join("");
    }
  }
  function gpsPawns() { return D.pawns.filter(p => visible(p.id) && (D.gps[p.id] || []).length); }
  function renderGps(rows) {
    const list = gpsPawns();
    const sel = $("gpsPawn");
    const ids = list.map(p => p.id).join(",");
    if (sel.dataset.ids !== ids) {
      sel.dataset.ids = ids;
      sel.innerHTML = list.map(p => '<option value="' + p.id + '">' + esc(p.name) + "</option>").join("");
    }
    sel.hidden = list.length < 2;
    if (!list.find(p => p.id === S.gpsPawn)) S.gpsPawn = list[0].id;
    sel.value = S.gpsPawn;
    $("gpsTitle").textContent = "GPS " + pawn(S.gpsPawn).name;
    const pts = D.gps[S.gpsPawn];
    let ci = -1;
    pts.forEach((q, i) => { if (q[0] <= S.t) ci = i; });
    const active = ci >= 0 && S.t <= pts[pts.length - 1][0] + 60;
    const start = Math.max(0, Math.min(pts.length - rows, ci - Math.floor(rows / 2)));
    $("gpsRows").innerHTML = pts.slice(start, start + rows).map((q, j) => {
      const i = start + j;
      const cls = i === ci && active ? " cur" : q[0] > S.t ? " fut" : (i % 2 ? " alt" : "");
      return '<div class="gpsrow' + cls + '"><span>' + clockOf(q[0]).time + "</span><span>" + q[1].toFixed(5) + ", " + q[2].toFixed(5) +
        "</span><span>" + (q[3] == null ? "" : Math.round(q[3])) + "</span></div>";
    }).join("");
  }

  // ------------------------------------------------------------ timeline
  function buildTimeline() {
    const dur = D.duration;
    $("range").max = Math.ceil(dur);
    const ticks = [];
    for (let i = 0; i <= 4; i++) ticks.push("<span>" + shortTime(dur * i / 4) + "</span>");
    $("ticks").innerHTML = ticks.join("");
    // densità: 12 blocchi
    const n = 12, size = dur / n;
    const ev = [];
    D.steps.filter(s => visible(s.pawn)).forEach(s => { ev.push(s.t); if (s.hasMarker) ev.push(s.t); });
    const pal = [["#ECEEEA", "#5B6168"], ["#CFE7E3", "#0B5A53"], ["#8FD3C9", "#10231F"], ["#2E9488", "#FFFFFF"], ["#0B5A53", "#FFFFFF"]];
    const counts = [];
    for (let b = 0; b < n; b++) counts.push(ev.filter(x => (x >= b * size && x < (b + 1) * size) || (b === n - 1 && x >= dur)).length);
    const max = Math.max(4, ...counts);
    $("density").innerHTML = counts.map((c, b) => {
      const lvl = c === 0 ? 0 : Math.min(4, Math.ceil(c / max * 4));
      return '<div data-b="' + b + '" title="' + shortTime(b * size) + "–" + shortTime((b + 1) * size) + ": " + c + ' eventi" style="background:' + pal[lvl][0] + ";color:" + pal[lvl][1] + '">' + (c || "") + "</div>";
    }).join("") + '<span class="cursor" id="cur1"></span>';
    // corsie
    const lp = D.pawns.filter(p => visible(p.id));
    $("laneNames").innerHTML = lp.map(p => '<span><span class="dot" style="background:' + p.color + '"></span>' + esc(p.name) + "</span>").join("");
    $("lanes").style.height = (Math.max(1, lp.length) * 16) + "px";
    const pct = t => (t / dur * 100) + "%";
    let html = "";
    lp.forEach((p, li) => {
      const top = li * 16;
      (D.lanes[p.id] || []).forEach(s => {
        const tg = s.target ? pawn(s.target) : null;
        const bg = s.mode === "hook" ? "repeating-linear-gradient(90deg," + p.color + " 0 4px," + (tg ? tg.color : "#999") + " 4px 8px)"
          : s.mode === "jump" ? "repeating-linear-gradient(90deg,#9AA0A6 0 3px,transparent 3px 6px)" : p.color;
        html += '<span class="sg" style="left:' + pct(s.t0) + ";width:" + pct(s.t1 - s.t0) + ";top:" + (top + 4) + "px;background:" + bg + '"></span>';
      });
      D.markers.filter(m => m.pawn === p.id).forEach(m => {
        html += '<span class="dt" title="' + clockOf(m.t).time + " " + esc(m.type) + '" style="left:' + pct(m.t) + ";top:" + (top + 1) + "px;background:" + p.color + ';border-radius:50%"></span>';
      });
      if (S.mode === "all") D.overlaps.filter(e => e.pawns.includes(p.id)).forEach(e => {
        html += '<span class="dt" title="' + esc(e.kind) + " " + clockOf(e.t0).time + '" style="left:' + pct(e.t0) + ";top:" + (top + 1) + 'px;background:#F59E0B;border-radius:2px"></span>';
      });
    });
    $("lanes").innerHTML = html + '<span class="cursor" id="cur2"></span>';
    // velocità: tutta la storia in circa un minuto di default
    const opts = [1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200, 21600];
    const label = v => v < 60 ? v + "×" : v < 3600 ? (v / 60) + " min/s" : (v / 3600) + " h/s";
    const def = opts.reduce((a, b) => Math.abs(b - dur / 60) < Math.abs(a - dur / 60) ? b : a, opts[0]);
    $("speed").innerHTML = opts.map(v => '<option value="' + v + '"' + (v === def ? " selected" : "") + ">" + label(v) + "</option>").join("");
    S.speed = def;
  }
  function renderCursor() {
    const p = (S.t / D.duration * 100) + "%";
    const c1 = $("cur1"), c2 = $("cur2");
    if (c1) c1.style.left = p;
    if (c2) c2.style.left = p;
    const b = Math.min(11, Math.floor(S.t / (D.duration / 12)));
    document.querySelectorAll("#density div").forEach(d => d.classList.toggle("cur", +d.dataset.b === b));
  }

  // ------------------------------------------------------------ riproduzione
  function tick(now) {
    const dt = S.last ? (now - S.last) / 1000 : 0;
    S.last = now;
    if (S.playing && D) {
      const nt = Math.min(D.duration, S.t + dt * S.speed);
      const hit = D.markers.filter(m => visible(m.pawn) && m.t > S.t && m.t <= nt).sort((a, b) => a.t - b.t)[0];
      if (hit) { S.t = hit.t; pause(); render(true); askMarker(hit); }
      else {
        S.t = nt;
        if (nt >= D.duration) pause();
        render(false);
      }
    }
    requestAnimationFrame(tick);
  }
  function play() {
    hideAsk();
    if (S.t >= D.duration) S.t = 0;
    S.playing = true;
    render(true);
  }
  function pause() { S.playing = false; $("play").innerHTML = ICON_PLAY; }
  function seek(t) { hideAsk(); pause(); S.t = Math.max(0, Math.min(D.duration, t)); render(true); }
  function openMarker(m) { hideAsk(); if (bridge) bridge.openMarker(m.stepId); }

  // Arrivo a un segnaposto: piccolo popup, i file si aprono solo se richiesti.
  let asking = null;
  function askMarker(m) {
    asking = m;
    const p = pawn(m.pawn);
    const kinds = { foto: 0, video: 0, audio: 0, altro: 0 };
    m.files.forEach(f => { kinds[f.kind] = (kinds[f.kind] || 0) + 1; });
    const parts = Object.entries(kinds).filter(([, n]) => n).map(([k, n]) => n + " " + k);
    $("askHead").textContent = shortTime(m.t) + " · " + (p ? p.name : "");
    $("askType").textContent = m.type;
    $("askInfo").textContent = m.info || "";
    $("askInfo").hidden = !m.info;
    $("askFiles").textContent = m.files.length ? (m.files.length === 1 ? "1 file: " : m.files.length + " file: ") + parts.join(", ") : "Nessun file allegato";
    $("askOpen").disabled = !m.files.length && !m.info;
    const box = $("ask");
    box.hidden = false;
    placeAsk();
    $("askOpen").focus();
  }
  // Il riquadro va nella parte di mappa più libera: lontano da percorsi, pedine, segnaposti e comandi.
  function placeAsk() {
    if (!asking || $("ask").hidden) return;
    const box = $("ask"), wrap = $("mapwrap");
    const W = wrap.clientWidth, H = wrap.clientHeight, w = box.offsetWidth, h = box.offsetHeight;
    const wr = wrap.getBoundingClientRect();
    const block = [];
    ["tools", "zoom", "legend"].forEach(id => { const el = $(id); if (el && !el.hidden) block.push(el.getBoundingClientRect()); });
    wrap.querySelectorAll(".leaflet-control-zoom, .leaflet-control-attribution").forEach(el => block.push(el.getBoundingClientRect()));
    const blocks = block.filter(r => r.width && r.height).map(r => ({ x: r.left - wr.left - 8, y: r.top - wr.top - 8, w: r.width + 16, h: r.height + 16 }));
    // punti da non coprire: percorsi campionati ogni 14 px, segnaposti, pedine
    const pts = [], heavy = [];
    const cp = ll => map.latLngToContainerPoint(toLL(ll));
    D.pawns.forEach(p => {
      if (!visible(p.id)) return;
      const fr = D.frames[p.id] || [];
      for (let i = 1; i < fr.length; i++) {
        if (fr[i][3]) continue;
        const a = cp([fr[i - 1][1], fr[i - 1][2]]), b = cp([fr[i][1], fr[i][2]]);
        const n = Math.max(1, Math.ceil(a.distanceTo(b) / 14));
        for (let k = 0; k <= n; k++) pts.push([a.x + (b.x - a.x) * k / n, a.y + (b.y - a.y) * k / n]);
      }
      const now = posAt(fr, S.t);
      if (now) { const q = cp(now); heavy.push([q.x, q.y, 40]); }
    });
    D.markers.forEach(m => {
      if (!visible(m.pawn)) return;
      const q = cp(m.pos);
      heavy.push([q.x, q.y, 12]);
      if (m.orientation) {                      // campo di telecamere e celle: meglio non coprirlo
        const c = toLL(m.pos), o = m.orientation;
        for (const f of [0.35, 0.7, 1]) for (let k = 0; k <= 6; k++) {
          const e = map.latLngToContainerPoint(offset(c, o.direction - o.aperture / 2 + o.aperture * k / 6, o.range_m * f));
          heavy.push([e.x, e.y, 0.6]);
        }
      }
    });
    if (S.mode === "all") D.overlaps.forEach(e => { if (e.t0 <= S.t + 60) { const q = cp(e.pos); heavy.push([q.x, q.y, 8], [q.x + 50, q.y + 30, 4]); } });
    D.pawns.forEach(p => {                       // etichetta della pedina a destra del pallino
      if (!visible(p.id)) return;
      const now = posAt(D.frames[p.id] || [], S.t);
      if (now) { const q = cp(now); for (let dx = 30; dx <= 150; dx += 30) heavy.push([q.x + dx, q.y, 6]); }
    });
    annots.forEach(a => { if (annVisible(a)) { const q = cp(a.pos); heavy.push([q.x, q.y, 6], [q.x + 40, q.y, 6], [q.x - 40, q.y, 6]); } });
    const target = cp(asking.pos);
    heavy.push([target.x, target.y, 60]);
    const pad = 14;
    let best = null;
    for (let y = 8; y <= H - h - 8; y += 16) {
      for (let x = 8; x <= W - w - 8; x += 16) {
        let score = 0;
        const x0 = x - pad, y0 = y - pad, x1 = x + w + pad, y1 = y + h + pad;
        for (const b of blocks) if (x < b.x + b.w && x + w > b.x && y < b.y + b.h && y + h > b.y) score += 10000;
        if (score >= 10000) continue;
        for (const q of pts) if (q[0] > x0 && q[0] < x1 && q[1] > y0 && q[1] < y1) score += 1;
        for (const q of heavy) if (q[0] > x0 && q[0] < x1 && q[1] > y0 && q[1] < y1) score += q[2];
        const cx = x + w / 2, cy = y + h / 2;
        score += Math.hypot(cx - target.x, cy - target.y) / 400;      // a parità, vicino al segnaposto
        if (!best || score < best.s) best = { s: score, x, y };
      }
    }
    if (!best) best = { x: Math.max(8, W - w - 8), y: 8 };
    box.style.left = best.x + "px"; box.style.top = best.y + "px";
    drawAskLine();
  }
  // filo che collega il riquadro al segnaposto
  function drawAskLine() {
    const line = $("askLine");
    if (!asking || $("ask").hidden) { line.setAttribute("visibility", "hidden"); return; }
    const box = $("ask"), t = map.latLngToContainerPoint(toLL(asking.pos));
    const x = box.offsetLeft, y = box.offsetTop, w = box.offsetWidth, h = box.offsetHeight;
    const ex = Math.max(x, Math.min(x + w, t.x)), ey = Math.max(y, Math.min(y + h, t.y));
    const l = line.querySelector("line"), c = line.querySelector("circle");
    l.setAttribute("x1", ex); l.setAttribute("y1", ey); l.setAttribute("x2", t.x); l.setAttribute("y2", t.y);
    c.setAttribute("cx", t.x); c.setAttribute("cy", t.y);
    line.setAttribute("visibility", Math.hypot(ex - t.x, ey - t.y) > 24 ? "visible" : "hidden");
  }
  function hideAsk() { asking = null; const b = $("ask"); if (b) b.hidden = true; const l = $("askLine"); if (l) l.setAttribute("visibility", "hidden"); }

  // ------------------------------------------------------------ testi e icone
  function annVisible(a) {
    if (a.visibility !== "steps") return true;
    return a.steps.some(id => {
      const s = D.steps.find(x => x.id === id);
      if (!s) return false;
      const next = D.steps.find(x => x.pawn === s.pawn && x.t > s.t);
      return S.t >= s.t && (!next || S.t < next.t);
    });
  }
  function annHtml(a) {
    const rot = "transform:rotate(" + a.rotation + "deg);";
    if (a.kind === "icon") {
      const ic = D.icons.find(i => i.id === a.icon) || {};
      const inner = ic.url ? '<img src="' + ic.url + '" width="' + a.size + '" height="' + a.size + '">' :
        '<svg width="' + a.size + '" height="' + a.size + '" viewBox="0 0 24 24" style="fill:none;stroke:' + a.color + ';stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round"><path d="' + (ic.path || "") + '"/></svg>';
      return '<div class="ann' + (S.sel === a.id ? " sel" : "") + '" style="' + rot + '">' + inner + "</div>";
    }
    return '<div class="ann' + (S.sel === a.id ? " sel" : "") + '" style="' + rot + "font-family:'" + a.font + "',sans-serif;font-size:" + a.size + "px;color:" + a.color +
      (a.color.toUpperCase() === "#FFFFFF" ? ";text-shadow:0 0 3px #000" : ";text-shadow:0 0 3px #fff") + '">' + esc(a.text) + "</div>";
  }
  function renderAnnotations() {
    annots.forEach(a => {
      let m = L_.anns[a.id];
      const on = annVisible(a);
      const opacity = on ? 1 : (S.sel === a.id ? 0.35 : 0);
      const html = annHtml(a);
      if (!m) {
        m = L.marker(toLL(a.pos), { draggable: !S.readOnly, keyboard: false, zIndexOffset: 800, interactive: !S.readOnly,
          icon: L.divIcon({ className: "", html, iconSize: null }) }).addTo(map);
        m._html = html;
        m.on("click", e => { L.DomEvent.stopPropagation(e); selectAnn(a.id); });
        m.on("dragstart", () => selectAnn(a.id));
        m.on("dragend", e => { a.pos = fromLL(e.target.getLatLng()); sendAnnots(); });
        L_.anns[a.id] = m;
      }
      if (m._html !== html) { m.setIcon(L.divIcon({ className: "", html, iconSize: null })); m._html = html; }
      m.setOpacity(opacity);
      const el = m.getElement();
      if (el) el.style.pointerEvents = opacity === 0 ? "none" : "auto";
    });
    Object.keys(L_.anns).forEach(id => { if (!annots.find(a => a.id === id)) { map.removeLayer(L_.anns[id]); delete L_.anns[id]; } });
  }
  function newId() { return Math.random().toString(16).slice(2, 14); }
  function addAnn(a) {
    a = Object.assign({ id: newId(), pos: fromLL(map.getCenter()), rotation: 0, visibility: "always", steps: [] }, a);
    annots.push(a);
    selectAnn(a.id);
    sendAnnots();
  }
  function selectAnn(id) {
    S.sel = id;
    $("picker").hidden = true;
    const a = annots.find(x => x.id === id);
    $("props").hidden = !a;
    if (a) {
      $("pText").hidden = $("pFont").hidden = a.kind !== "text";
      $("aText").value = a.text || "";
      $("aFont").value = a.font || "Segoe UI";
      $("aSize").value = a.size; $("aSizeL").textContent = a.size + " px";
      $("aRot").value = a.rotation; $("aRotL").textContent = a.rotation + "°";
      $("aColors").innerHTML = COLORS.map(c => '<button data-c="' + c + '" class="' + (c === a.color ? "on" : "") + '" style="background:' + c + '" title="' + c + '"></button>').join("") +
        '<input type="color" id="aCustom" value="' + a.color + '" title="Altro colore">';
      $("visAlways").classList.toggle("on", a.visibility !== "steps");
      $("visSteps").classList.toggle("on", a.visibility === "steps");
      $("stepList").hidden = a.visibility !== "steps";
      $("stepList").innerHTML = D.steps.map(s => '<label><input type="checkbox" data-s="' + s.id + '"' + (a.steps.includes(s.id) ? " checked" : "") + '><span style="font-family:Consolas">' +
        shortTime(s.t) + '</span><span class="dot" style="background:' + pawn(s.pawn).color + '"></span>' + esc(pawn(s.pawn).name) + "</label>").join("");
    }
    renderAnnotations();
  }
  function updSel(fn) {
    const a = annots.find(x => x.id === S.sel);
    if (!a) return;
    fn(a);
    renderAnnotations();
    sendAnnots();
  }
  function sendAnnots() {
    clearTimeout(sendTimer);
    sendTimer = setTimeout(() => { if (bridge) bridge.annotationsChanged(JSON.stringify(annots)); }, 300);
  }

  // ------------------------------------------------------------ comandi
  function wire() {
    $("play").onclick = () => S.playing ? pause() : play();
    $("range").oninput = e => seek(+e.target.value);
    $("speed").onchange = e => { S.speed = +e.target.value; };
    const seekClick = e => { const r = e.currentTarget.getBoundingClientRect(); seek((e.clientX - r.left) / r.width * D.duration); };
    $("density").onclick = seekClick;
    $("lanes").onclick = seekClick;
    $("railSteps").onclick = e => { const b = e.target.closest(".srow"); if (b) seek(+b.dataset.t); };
    $("gpsPawn").onchange = e => { S.gpsPawn = e.target.value; renderRail(); };
    $("follow").onclick = () => setFollow(!S.follow);
    $("zin").onclick = () => { if (S.follow) { S.zoomOffset += 1; focus(false); } else map.zoomIn(); };
    $("zout").onclick = () => { if (S.follow) { S.zoomOffset -= 1; focus(false); } else map.zoomOut(); };
    $("zfit").onclick = () => { setFollow(false); fitAll(true); };
    $("addText").onclick = () => addAnn({ kind: "text", text: "Nuovo testo", font: "Segoe UI", color: "#16191D", size: 18 });
    $("addIcon").onclick = () => {
      const pk = $("picker");
      pk.hidden = !pk.hidden;
      pk.innerHTML = D.icons.map(i => '<button data-i="' + i.id + '">' + (i.url ? '<img src="' + i.url + '">' : svg(i.path, "#16191D", 1.8)) + esc(i.name) + "</button>").join("") ||
        '<span class="muted">Nessuna icona: caricale in Impostazioni.</span>';
    };
    $("picker").onclick = e => { const b = e.target.closest("button"); if (b) addAnn({ kind: "icon", icon: b.dataset.i, color: "#16191D", size: 28 }); };
    $("aText").oninput = e => updSel(a => { a.text = e.target.value; });
    $("aFont").onchange = e => updSel(a => { a.font = e.target.value; });
    $("aSize").oninput = e => updSel(a => { a.size = +e.target.value; $("aSizeL").textContent = a.size + " px"; });
    $("aRot").oninput = e => updSel(a => { a.rotation = +e.target.value; $("aRotL").textContent = a.rotation + "°"; });
    $("aColors").onclick = e => { const b = e.target.closest("button"); if (b) { updSel(a => { a.color = b.dataset.c; }); selectAnn(S.sel); } };
    $("aColors").oninput = e => { if (e.target.id === "aCustom") updSel(a => { a.color = e.target.value; }); };
    $("visAlways").onclick = () => { updSel(a => { a.visibility = "always"; }); selectAnn(S.sel); };
    $("visSteps").onclick = () => {
      updSel(a => {
        a.visibility = "steps";
        if (!a.steps.length) a.steps = D.steps.filter(s => { const n = D.steps.find(x => x.pawn === s.pawn && x.t > s.t); return S.t >= s.t && (!n || S.t < n.t); }).map(s => s.id);
      });
      selectAnn(S.sel);
    };
    $("stepList").onchange = e => { const id = e.target.dataset.s; if (id) updSel(a => { a.steps = e.target.checked ? a.steps.concat(id) : a.steps.filter(x => x !== id); }); };
    $("aDel").onclick = () => { annots = annots.filter(a => a.id !== S.sel); selectAnn(null); sendAnnots(); };
    $("aDone").onclick = () => selectAnn(null);
    $("askOpen").onclick = () => { if (asking) openMarker(asking); };
    $("askGo").onclick = () => play();
    document.addEventListener("keydown", e => {
      if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
      if (asking && e.key === "Enter") { e.preventDefault(); openMarker(asking); return; }
      if (asking && e.key === "Escape") { e.preventDefault(); play(); return; }
      if (e.code === "Space") { e.preventDefault(); S.playing ? pause() : play(); }
      if (e.key === "ArrowRight") { const s = D.steps.find(x => visible(x.pawn) && x.t > S.t + 0.5); if (s) seek(s.t); }
      if (e.key === "ArrowLeft") { const s = D.steps.filter(x => visible(x.pawn) && x.t < S.t - 0.5).pop(); seek(s ? s.t : 0); }
    });
  }
  function buildModes() {
    const items = [{ id: "all", name: "Tutte le pedine" }].concat(D.pawns);
    $("modes").innerHTML = items.map(p => '<button data-m="' + p.id + '" class="' + (S.mode === p.id ? "on" : "") + '">' +
      (p.color ? '<span class="dot" style="background:' + p.color + '"></span>' : "") + esc(p.name) + "</button>").join("");
    $("modes").onclick = e => {
      const b = e.target.closest("button");
      if (!b) return;
      S.mode = b.dataset.m;
      buildModes(); buildStatic(); buildTimeline(); render(true);
    };
  }

  // ------------------------------------------------------------ API per Python
  window.PLAYER = {
    load(json, cfgJson) {
      D = JSON.parse(json);
      const cfg = JSON.parse(cfgJson || "{}");
      S.readOnly = !!cfg.readOnly;
      $("tools").hidden = S.readOnly;
      annots = (D.annotations || []).map(a => Object.assign({ steps: [] }, a));
      S.t = 0; S.mode = "all"; S.sel = null;
      L_.anns = {};
      buildMap(cfg);
      buildModes();
      buildStatic();
      buildTimeline();
      setFollow(true);
      $("props").hidden = true;
      render(true);
      updateZoomLabel();
    },
    resume() { play(); },
    pause() { pause(); },
    asking() { return asking ? asking.stepId : null; },
    state() { return { t: S.t, playing: S.playing, mode: S.mode, follow: S.follow, zoom: map && map.getZoom(), annots: annots.length }; },
    seek(t) { seek(t); },
    _map() { return map; },
  };

  wire();
  requestAnimationFrame(tick);
  if (window.qt && window.QWebChannel) {
    new QWebChannel(qt.webChannelTransport, ch => { bridge = ch.objects.bridge; bridge.onReady(); });
  }
})();
