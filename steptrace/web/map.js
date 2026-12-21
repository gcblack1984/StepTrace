/* Mappa StepTrace: sfondo (mappa o planimetria), step, tratti, segnaposti.
   Python chiama le funzioni di window.ST; la mappa risponde tramite il bridge Qt. */
(function () {
  "use strict";
  let bridge = null;
  let map = null;
  let crsKind = null;
  let cfg = { tileUrl: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attribution: "© OpenStreetMap" };
  let layers = { base: null, scene: null, area: null, pick: null, edit: null };
  let mode = null;          // null | {type:"point", purpose} | {type:"area"}
  let areaStart = null;
  let lastScene = null;
  let edit = null;          // tratto in modifica: {start, end, pts:[LatLng], tool, color}
  let freeLine = null;      // tratto a mano libera in corso

  const hint = document.getElementById("hint");
  const mapEl = document.getElementById("map");

  function showHint(text) { hint.textContent = text; hint.hidden = !text; }

  // ---- coordinate: mappa = lat/lng, planimetria = metri x,y con origine in alto a sinistra
  function toLL(pos) {
    if (!pos) return null;
    if (crsKind === "plan") return (pos.x == null) ? null : L.latLng(-pos.y, pos.x);
    return (pos.lat == null) ? null : L.latLng(pos.lat, pos.lng);
  }
  function fromLL(ll) {
    if (crsKind === "plan") return { x: round(ll.lng, 2), y: round(-ll.lat, 2) };
    return { lat: round(ll.lat, 6), lng: round(ll.lng, 6) };
  }
  function pointLL(p) { return crsKind === "plan" ? L.latLng(-p[1], p[0]) : L.latLng(p[0], p[1]); }
  function round(v, n) { const k = Math.pow(10, n); return Math.round(v * k) / k; }

  // punto a distanza d (metri) e direzione b (gradi) da ll
  function offset(ll, bearing, d) {
    const r = bearing * Math.PI / 180;
    if (crsKind === "plan") return L.latLng(ll.lat + d * Math.cos(r), ll.lng + d * Math.sin(r));
    const R = 6371000, lat1 = ll.lat * Math.PI / 180, lng1 = ll.lng * Math.PI / 180, dr = d / R;
    const lat2 = Math.asin(Math.sin(lat1) * Math.cos(dr) + Math.cos(lat1) * Math.sin(dr) * Math.cos(r));
    const lng2 = lng1 + Math.atan2(Math.sin(r) * Math.sin(dr) * Math.cos(lat1), Math.cos(dr) - Math.sin(lat1) * Math.sin(lat2));
    return L.latLng(lat2 * 180 / Math.PI, lng2 * 180 / Math.PI);
  }
  function wedge(ll, o) {
    const pts = [ll];
    const n = Math.max(6, Math.round(o.aperture / 5));
    for (let i = 0; i <= n; i++) pts.push(offset(ll, o.direction - o.aperture / 2 + o.aperture * i / n, o.range_m));
    return pts;
  }

  // ---- creazione mappa
  function build(kind) {
    if (map && crsKind === kind) return;
    if (map) { map.remove(); map = null; }
    crsKind = kind;
    map = L.map(mapEl, {
      crs: kind === "plan" ? L.CRS.Simple : L.CRS.EPSG3857,
      zoomControl: true, attributionControl: kind !== "plan",
      minZoom: kind === "plan" ? -5 : 2, maxZoom: kind === "plan" ? 6 : 19, zoomSnap: 0.25,
    });
    layers = { base: null, scene: L.layerGroup().addTo(map), area: null, pick: null, edit: L.layerGroup().addTo(map) };
    map.on("click", onClick);
    map.on("mousedown", onDown);
    map.on("mousemove", onMove);
    map.on("mouseup", onUp);
    map.doubleClickZoom.disable();
    if (kind === "map") map.setView([41.9, 12.5], 6);
  }

  function setBase(bg) {
    if (layers.base) { map.removeLayer(layers.base); layers.base = null; }
    if (bg.kind === "plan") {
      if (bg.planUrl && bg.planW && bg.planH) {
        const b = L.latLngBounds([[-bg.planH, 0], [0, bg.planW]]);
        layers.base = L.imageOverlay(bg.planUrl, b).addTo(map);
        map.setMaxBounds(b.pad(0.5));
      }
    } else {
      layers.base = L.tileLayer(cfg.tileUrl, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    }
  }

  function setArea(bounds) {
    if (layers.area) { map.removeLayer(layers.area); layers.area = null; }
    if (bounds && crsKind === "map") {
      layers.area = L.rectangle(bounds, { color: "#0E6E66", weight: 2, dashArray: "6 6", fillOpacity: 0.05, interactive: false }).addTo(map);
    }
  }

  // ---- disegno della storia
  function iconSvg(path, color) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="' + color + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="' + path + '"></path></svg>';
  }

  function drawScene(sc) {
    layers.scene.clearLayers();
    const all = [];
    // tratti
    (sc.segments || []).forEach(seg => {
      const pts = seg.points.map(p => toLL(p)).filter(Boolean);
      if (pts.length < 2) return;
      const op = seg.opacity == null ? 1 : seg.opacity;
      const style = seg.mode === "jump"
        ? { color: "#5B6168", weight: 2, dashArray: "2 6", opacity: 0.9 * op }
        : { color: seg.color, weight: seg.selected ? 6 : 3, opacity: (seg.selected ? 1 : 0.8) * op, dashArray: seg.mode === "gps" && !seg.selected ? "8 4" : null };
      if (seg.selected) L.polyline(pts, { color: "#F59E0B", weight: 12, opacity: 0.35, interactive: false }).addTo(layers.scene);
      L.polyline(pts, Object.assign({ interactive: false }, style)).addTo(layers.scene);
      if (seg.stepId && !edit) {
        L.polyline(pts, { color: "#000", weight: 14, opacity: 0.001 })
          .on("click", ev => { L.DomEvent.stopPropagation(ev); bridge && bridge.onSegmentClicked(seg.stepId); })
          .addTo(layers.scene);
      }
    });
    // segnaposti e coni
    (sc.steps || []).forEach(st => {
      const ll = toLL(st.pos);
      if (!ll) return;
      all.push(ll);
      const m = st.marker;
      if (m) {
        const mll = toLL(m.pos) || ll;
        if (m.orientation) {
          L.polygon(wedge(mll, m.orientation), { color: m.cone, weight: 1.5, fillOpacity: 0.12, interactive: false }).addTo(layers.scene);
        }
        if (mll !== ll) L.polyline([mll, ll], { color: m.color, weight: 1, dashArray: "3 4", interactive: false }).addTo(layers.scene);
        L.marker(mll, {
          icon: L.divIcon({ className: "", html: '<div class="st-marker" style="border-color:' + m.color + '">' + iconSvg(m.icon, m.color) + "</div>", iconSize: [28, 28], iconAnchor: [14, 34] }),
          title: m.title, keyboard: false,
        }).on("click", () => bridge && bridge.onStepClicked(st.id)).addTo(layers.scene);
        all.push(mll);
      }
    });
    // step numerati sopra a tutto
    (sc.steps || []).forEach(st => {
      const ll = toLL(st.pos);
      if (!ll) return;
      const w = Math.max(22, 8 + String(st.label).length * 7);
      L.marker(ll, {
        icon: L.divIcon({ className: "", html: '<div class="st-step' + (st.id === sc.selectedStepId ? " selected" : "") + '" style="width:' + w + 'px;height:22px;background:' + st.color + ';opacity:' + (st.opacity == null ? 1 : st.opacity) + '">' + st.label + "</div>", iconSize: [w, 22], iconAnchor: [w / 2, 11] }),
        title: st.title, keyboard: false, zIndexOffset: 1000,
      }).on("click", () => bridge && bridge.onStepClicked(st.id)).addTo(layers.scene);
    });
    return all;
  }

  // ---- interazione
  function onClick(e) {
    if (edit && !mode && edit.tool === "points") { edit.pts.push(e.latlng); drawEdit(); emitDraft(); return; }
    if (!mode || mode.type !== "point") return;
    const pos = fromLL(e.latlng);
    showPicked(pos);
    const purpose = mode.purpose;
    endMode();
    bridge && bridge.onPoint(purpose, JSON.stringify(pos));
  }
  function onDown(e) {
    if (edit && !mode && edit.tool === "free" && e.originalEvent.button === 0) {
      map.dragging.disable();
      freeLine = { pts: [e.latlng], line: L.polyline([e.latlng], { color: edit.color, weight: 3, interactive: false }).addTo(layers.edit) };
      return;
    }
    if (!mode || mode.type !== "area") return;
    areaStart = e.latlng;
    map.dragging.disable();
  }
  function onMove(e) {
    if (freeLine) {
      const last = map.latLngToContainerPoint(freeLine.pts[freeLine.pts.length - 1]);
      if (last.distanceTo(map.latLngToContainerPoint(e.latlng)) >= 4) { freeLine.pts.push(e.latlng); freeLine.line.addLatLng(e.latlng); }
      return;
    }
    if (!areaStart) return;
    setArea(L.latLngBounds(areaStart, e.latlng));
  }
  function onUp(e) {
    if (freeLine) {
      const raw = freeLine.pts;
      freeLine = null;
      map.dragging.enable();
      let add = simplifyPx(raw, 3);
      const near = (x, y) => map.latLngToContainerPoint(x).distanceTo(map.latLngToContainerPoint(y)) < 10;
      const prev = edit.pts.length ? edit.pts[edit.pts.length - 1] : edit.start;
      if (add.length && near(add[0], prev)) add = add.slice(1);              // parte dal punto precedente
      if (add.length && near(add[add.length - 1], edit.end)) add = add.slice(0, -1);   // finisce sullo step di arrivo
      edit.pts = edit.pts.concat(add);
      drawEdit();
      emitDraft();
      return;
    }
    if (!areaStart) return;
    const b = L.latLngBounds(areaStart, e.latlng);
    areaStart = null;
    map.dragging.enable();
    endMode();
    setArea(b);
    bridge && bridge.onArea(JSON.stringify([[round(b.getSouth(), 6), round(b.getWest(), 6)], [round(b.getNorth(), 6), round(b.getEast(), 6)]]));
  }
  function endMode() { mode = null; mapEl.classList.remove("picking"); showHint(""); }
  function showPicked(pos) {
    if (layers.pick) { map.removeLayer(layers.pick); layers.pick = null; }
    const ll = toLL(pos);
    if (ll) layers.pick = L.marker(ll, { icon: L.divIcon({ className: "", html: '<div class="st-pick"></div>', iconSize: [16, 16], iconAnchor: [8, 8] }), interactive: false }).addTo(map);
  }
  document.addEventListener("keydown", e => { if (e.key === "Escape" && mode) { endMode(); areaStart = null; map.dragging.enable(); } });

  // ---- modifica di un tratto
  function simplifyPx(lls, tol) {
    if (lls.length < 3) return lls.slice();
    const p = lls.map(ll => map.latLngToContainerPoint(ll));
    const keep = new Array(lls.length).fill(false);
    keep[0] = keep[lls.length - 1] = true;
    const stack = [[0, lls.length - 1]];
    while (stack.length) {
      const [i, j] = stack.pop();
      let best = -1, idx = -1;
      for (let k = i + 1; k < j; k++) {
        const d = L.LineUtil.pointToSegmentDistance(p[k], p[i], p[j]);
        if (d > best) { best = d; idx = k; }
      }
      if (best > tol) { keep[idx] = true; stack.push([i, idx], [idx, j]); }
    }
    return lls.filter((_, k) => keep[k]);
  }

  function emitDraft() {
    if (edit && bridge) bridge.onDraft(JSON.stringify(edit.pts.map(fromLL)));
  }

  function drawEdit() {
    layers.edit.clearLayers();
    if (!edit) return;
    const all = [edit.start].concat(edit.pts, [edit.end]);
    L.polyline(all, { color: "#F59E0B", weight: 12, opacity: 0.3, interactive: false }).addTo(layers.edit);
    L.polyline(all, { color: edit.color, weight: 4, opacity: 1 })
      .on("click", ev => {           // clic sulla linea: inserisce un punto nel tratto giusto
        L.DomEvent.stopPropagation(ev);
        const cp = map.latLngToContainerPoint(ev.latlng);
        let best = Infinity, at = 0;
        for (let k = 0; k < all.length - 1; k++) {
          const d = L.LineUtil.pointToSegmentDistance(cp, map.latLngToContainerPoint(all[k]), map.latLngToContainerPoint(all[k + 1]));
          if (d < best) { best = d; at = k; }
        }
        edit.pts.splice(at, 0, ev.latlng);
        drawEdit(); emitDraft();
      }).addTo(layers.edit);
    edit.pts.forEach((ll, i) => {
      const h = L.marker(ll, { draggable: true, keyboard: false, title: "Trascina per spostare, doppio clic per togliere",
        icon: L.divIcon({ className: "", html: '<div class="st-handle"></div>', iconSize: [12, 12], iconAnchor: [6, 6] }) });
      h.on("drag", ev => { edit.pts[i] = ev.target.getLatLng(); layers.edit.eachLayer(l => { if (l instanceof L.Polyline) l.setLatLngs([edit.start].concat(edit.pts, [edit.end])); }); });
      h.on("dragend", () => { drawEdit(); emitDraft(); });
      h.on("dblclick contextmenu", ev => { L.DomEvent.stopPropagation(ev); edit.pts.splice(i, 1); drawEdit(); emitDraft(); });
      h.addTo(layers.edit);
    });
  }

  // ---- API per Python
  window.ST = {
    configure(json) { cfg = Object.assign(cfg, JSON.parse(json)); if (crsKind === "map") setBase({ kind: "map" }); },
    setScene(json) {
      const sc = JSON.parse(json);
      const bg = sc.background || { kind: "map" };
      const kindChanged = crsKind !== bg.kind;
      build(bg.kind);
      if (kindChanged || JSON.stringify((lastScene || {}).background) !== JSON.stringify(bg) || !layers.base) setBase(bg);
      setArea(bg.kind === "map" ? bg.bounds : null);
      const pts = drawScene(sc);
      map.invalidateSize();
      if (sc.fit || kindChanged) {
        if (bg.kind === "plan" && bg.planW) map.fitBounds([[-bg.planH, 0], [0, bg.planW]]);
        else if (bg.bounds) map.fitBounds(bg.bounds);
        else if (pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.3), { maxZoom: 17 });
      }
      lastScene = sc;
    },
    startPick(purpose) { mode = { type: "point", purpose }; mapEl.classList.add("picking"); showHint("Clicca sulla mappa per scegliere il punto. Esc per annullare."); },
    startArea() { mode = { type: "area" }; mapEl.classList.add("picking"); showHint("Trascina per disegnare l'area della storia. Esc per annullare."); },
    showPicked(json) { showPicked(JSON.parse(json)); },
    clearPicked() { if (layers.pick) { map.removeLayer(layers.pick); layers.pick = null; } },
    search(lat, lng, zoom) { map.setView([lat, lng], zoom || 16); },
    _map() { return map; },
    editSegment(json) {
      const d = JSON.parse(json);
      edit = { start: toLL(d.start), end: toLL(d.end), pts: (d.points || []).map(toLL).filter(Boolean), tool: d.tool || "points", color: d.color || "#16191D" };
      mapEl.classList.toggle("drawing", true);
      drawEdit();
      if (lastScene) drawScene(lastScene);
      if (d.focus) map.fitBounds(L.latLngBounds([edit.start, edit.end].concat(edit.pts)).pad(0.4), { maxZoom: crsKind === "plan" ? 4 : 18 });
    },
    setTool(tool) { if (edit) edit.tool = tool; },
    undoPoint() { if (edit && edit.pts.length) { edit.pts.pop(); drawEdit(); emitDraft(); } },
    setDraft(json) { if (edit) { edit.pts = JSON.parse(json).map(toLL).filter(Boolean); drawEdit(); emitDraft(); } },
    endEdit() { edit = null; freeLine = null; mapEl.classList.remove("drawing"); if (layers.edit) layers.edit.clearLayers(); if (lastScene) drawScene(lastScene); },
  };

  build("map");
  setBase({ kind: "map" });
  // se la mappa nasce nascosta o ridimensionata, rifà l'inquadratura quando ha una dimensione vera
  let pendingFit = false;
  new ResizeObserver(() => {
    if (!map) return;
    map.invalidateSize();
    if (pendingFit && mapEl.clientWidth > 50 && lastScene) { pendingFit = false; window.ST.setScene(JSON.stringify(Object.assign({}, lastScene, { fit: true }))); }
  }).observe(mapEl);
  const origSet = window.ST.setScene;
  window.ST.setScene = function (json) {
    const sc = JSON.parse(json);
    if (sc.fit && mapEl.clientWidth < 50) pendingFit = true;
    origSet(json);
  };
  if (window.qt && window.QWebChannel) {
    new QWebChannel(qt.webChannelTransport, ch => { bridge = ch.objects.bridge; bridge.onReady(); });
  }
})();
