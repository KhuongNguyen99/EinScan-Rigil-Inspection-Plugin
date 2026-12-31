(() => {
  const el = id => document.getElementById(id);
  function node(type, text, cls) {
    const item = document.createElement(type);
    if (text !== undefined) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  }
  function button(text, action, title, cls) {
    const item = node("button", text, cls);
    if (title) { item.title = title; item.setAttribute("aria-label", title); }
    item.addEventListener("click", action);
    return item;
  }
  function picture(src) {
    const img = node("img");
    img.alt = "";
    if (/^data:image\/(?:jpeg|png|webp);base64,/i.test(src)) img.src = src;
    return img;
  }
  const components = report.components;
  const rows = components.flatMap((part, index) =>
    part.measurements.map(m => ({...m, index, part, flagged:!!m.callout, absent:m.missing || m.readings.some(r => r.missing)})));
  const byTag = new Map();
  for (const row of rows) {
    for (const reading of row.readings) byTag.set(reading.tag, {row, reading});
    if (!byTag.has(row.tag)) byTag.set(row.tag, {row, reading:row.readings[0]});
  }
  const groups = [
    {label:"All", matches:() => true},
    {label:"Callouts", matches:m => m.flagged},
    {label:report.partial ? "Incomplete" : "Not measured", matches:m => m.absent}
  ];
  groups.forEach(g => g.count = rows.filter(g.matches).length);
  const partLabel = part => part.part + (part.revision !== "" && part.revision != null ? " / Rev " + part.revision : "");
  const shortName = (part, i) => i === 0 && components.length > 1 && part.part === report.part ? "Assembly" : (part.name || part.part);
  let group = 0, active = null, reading = null, page = 0, scan = 0, visible = [];
  const query = el("query");
  const matching = v => v.toLowerCase().includes(query.value.trim().toLowerCase());
  const matches = row => groups[group].matches(row) && (matching(row.feature) || matching(row.tag) || row.readings.some(r => matching(r.tag)));
  const onPhone = () => matchMedia("(max-width: 940px)").matches;

  function heading() {
    document.title = report.part + " · Dimensional Check Report";
    if (report.logo || report.company) {
      el("identity").append(report.logo ? picture(report.logo) : report.company);
      el("identity").hidden = false;
    }
    el("reportRev").textContent = "Revision " + report.report_revision;
    el("partTitle").textContent = [report.part, report.revision !== "" && report.revision != null ? "Drawing Rev " + report.revision : "", report.name].filter(Boolean).join(" / ");
    if (report.date_label) el("dateCaption").textContent = report.date_label;
    for (const key of ["inspector", "date"]) {
      if (!report[key]) continue;
      el(key).textContent = report[key];
      el(key).parentNode.hidden = false;
    }
    if (report.pdf?.startsWith("data:application/pdf;base64,")) {
      el("pdf").href = report.pdf;
      el("pdf").download = report.pdf_name;
      el("pdf").hidden = false;
    }
    for (const legend of document.querySelectorAll(".legend")) legend.append(node("span","Callout"),node("span","Unmeasured"));
    components.forEach((part,i) => {
      const name = shortName(part, i);
      el("components").append(button(name, () => choosePage(i), partLabel(part)));
      const display = (part.part === report.part ? "" : part.part + " · ") + part.name + " / Rev " + part.revision;
      el("pagePick").add(new Option((i+1) + " / " + components.length + "   " + display, i));
    });
    el("pagePick").onchange = event => choosePage(Number(event.target.value));
    document.querySelectorAll("[data-step]").forEach(b => b.onclick = () => choosePage(page + Number(b.dataset.step)));
    document.querySelectorAll("[data-close]").forEach(b => b.onclick = () => b.closest("dialog").close());
    el("overview").onclick = () => el("summaryDialog").showModal();
    el("dimensions").onclick = () => mode(false);
    el("open3d").onclick = () => mode(true);
    el("reset").onclick = () => filter(0, true);
    query.oninput = () => filter(group, false);
    groups.forEach((g,i) => {
      const ctrl = button(g.label, () => filter(i, false));
      ctrl.append(node("span",g.count));
      el("filters").append(ctrl);
    });
  }
  function mode(orbit) {
    el("cloud").hidden = !orbit;
    el("measurements").hidden = el("evidence").hidden = orbit;
    el("open3d").setAttribute("aria-pressed",orbit);
    el("dimensions").setAttribute("aria-pressed",!orbit);
    if (orbit) orbitView.draw();
    else if (active) reveal();
  }
  function summary() {
    const units = new Set(rows.map(row => row.unit));
    el("summaryUnits").textContent = [units.has("in") && "Lengths in inches (in)", units.has("mm") && "Lengths in millimeters (mm)", units.has("deg") && "Angles in degrees (°)"].filter(Boolean).join("　/　");
    el("totals").append(...["Part","Dimensions","Callouts",groups[2].label].map(t => node("span",t)),node("b",report.part));
    groups.forEach((g,i) => el("totals").append(button(g.count, () => {
      el("summaryDialog").close(); mode(false); filter(i,true);
    }, g.label + " dimensions")));
    components.forEach((part,i) => {
      const ctrl = button("", () => { el("summaryDialog").close(); choosePage(i); });
      const name = node("span");
      name.append(node("strong",shortName(part,i)),node("small",partLabel(part)));
      if (part.thumbnail) ctrl.append(picture(part.thumbnail));
      ctrl.append(name);
      el("partIndex").append(ctrl);
    });
    const list = el("focusList");
    if (!groups[1].count) { list.textContent = "No callouts"; return; }
    const head = node("div",null,"focusHead");
    head.append(...["Tag","Feature","Value","Deviation from nominal","Review focus"].map(t => node("span", t)));
    list.append(head);
    for (const row of rows.filter(groups[1].matches)) {
      const ctrl = button("", e => {
        const instance = row.readings[e.target.dataset.instance] || row.readings[0];
        el("summaryDialog").close(); go(instance.tag);
      }, "", "focusRow");
      // One grid track per physical location, even when a long tag wraps.
      ctrl.style.setProperty("--locations",row.readings.length);
      ctrl.append(node("span",row.feature,"feature"),node("span",row.callout,"focus"),node("span","→","arrow"));
      row.readings.forEach((r,index) => {
        const cells = [node("span",r.tag,r.missing ? "flag missing" : "flag"), node("span",r.value,"values"),
          node("span",r.deviation,r.violation ? "offsets violation" : "offsets")];
        for (const cell of cells) {
          cell.dataset.instance = index;
          cell.style.gridRow = index + 1;
          ctrl.append(cell);
        }
      });
      list.append(ctrl);
    }
  }

  // Each instance remains selectable as a distinct reading inside a single feature row.
  function measurementTable() {
    const table = el("tablebox").querySelector("table");
    // Reserve space for the actual widest strings. Keep compact reports fluid.
    const probe = document.createElement("canvas").getContext("2d");
    probe.font = "700 13px " + getComputedStyle(table).fontFamily;
    const width = s => Math.ceil(probe.measureText(s).width);
    let tagWidth = 0, valueWidth = 0, devWidth = 0;
    for (const row of rows) for (const r of row.readings) {
      tagWidth = Math.max(tagWidth,width(r.tag));
      valueWidth = Math.max(valueWidth,width(r.value));
      devWidth = Math.max(devWidth,width(r.deviation) + (r.violation ? 17 : 0));
    }
    if (tagWidth > 38 || valueWidth > 56 || devWidth > 72) {
      document.body.style.setProperty("--wide-tag",tagWidth + 14 + "px");
      table.classList.add("wide");
      table.style.setProperty("--wide-value",Math.max(67,valueWidth+20) + "px");
      table.style.setProperty("--wide-dev",Math.max(82,devWidth+20) + "px");
    }
    for (const row of rows) {
      const tr = node("tr",null,row.flagged ? "flag" : "");
      row.tr = tr;
      tr.onclick = event => go(event.target.closest("[data-reading]")?.dataset.reading || row.readings[0].tag);
      const columns = Array.from({length:5}, () => node("td"));
      columns[1].textContent = row.feature;
      const nominal = row.nominal.split(/ (?=±|[−+-]\d)/);
      nominal.forEach(line => columns[2].append(node("div",line)));
      for (const r of row.readings) {
        const cells = [node("button", r.tag, r.missing ? "missing" : ""),
          node("button",r.value),node("button",r.deviation,r.violation ? "violation" : "")];
        byTag.get(r.tag).button = cells[0];
        if (r.violation) {
          const arrow = node("i", r.violation === "high" ? "▲" : "▼");
          arrow.setAttribute("aria-label", r.violation === "high" ? "Above limit" : "Below limit");
          cells[2].prepend(arrow);
        }
        cells.forEach((cell,i) => {
          cell.dataset.reading = r.tag;
          cell.title = row.feature + " · " + r.tag;
          if (i) cell.tabIndex = -1;
          columns[[0,3,4][i]].append(cell);
        });
      }
      tr.append(...columns);
      el("rows").append(tr);
    }
  }
  function filter(i, clear) {
    group = i;
    if (clear) query.value = "";
    visible = rows.filter(matches);
    for (const row of rows) row.tr.hidden = !matches(row);
    Array.from(el("filters").children).forEach((b,k) => b.setAttribute("aria-pressed",i === k));
    el("empty").hidden = !!visible.length;
    el("selection").hidden = el("toEvidence").hidden = !visible.length;
    el("statusLine").textContent = visible.length === rows.length ? rows.length + (rows.length === 1 ? " dimension" : " dimensions") : visible.length + " of " + rows.length + " shown";
    if (visible.length) {
      const row = visible[0];
      const target = row.readings.find(r => matching(r.tag) && (i !== 2 || r.missing));
      go((target || row.readings[0]).tag);
    } else {
      active?.tr.classList.remove("selected");
      active = reading = null;
      mark();
    }
  }
  function reveal() {
    const box = el("tablebox");
    const header = box.querySelector("thead").offsetHeight;
    const target = active.tr.offsetHeight > box.clientHeight - header ? byTag.get(reading.tag).button : active.tr;
    const top = target.getBoundingClientRect().top - box.getBoundingClientRect().top;
    const height = target.offsetHeight;
    if (top < header || top + height > box.clientHeight) box.scrollTop += top - Math.max(header, (box.clientHeight - height + header) / 2);
    const links = el("tagLinks"), link = links.querySelector("[aria-pressed=true]");
    if (link && links.scrollHeight > links.clientHeight) {
      const offset = link.getBoundingClientRect().top - links.getBoundingClientRect().top;
      if (offset < 0 || offset + link.offsetHeight > links.clientHeight)
        links.scrollTop += offset - (links.clientHeight - link.offsetHeight) / 2;
    }
  }
  function choosePage(i) {
    if (!components[i]) return;
    const row = visible.find(r => r.index === i) || rows.find(r => r.index === i);
    if (row) go((group === 2 && row.readings.find(r => r.missing) || row.readings[0]).tag);
  }
  function go(tag) {
    const hit = byTag.get(tag);
    if (!hit) return;
    if (!visible.includes(hit.row)) filter(0,true);
    if (!el("cloud").hidden) mode(false);
    if (active) {
      active.tr.classList.remove("selected");
      active.tr.querySelectorAll(".current").forEach(cell => cell.classList.remove("current"));
    }
    const changedPage = !active || page !== hit.row.index;
    active = hit.row; reading = hit.reading;
    page = active.index;
    const scans = active.part.scans || [];
    const target = scans.findIndex(s => s.tags.has(reading.tag) || s.tags.has(active.tag));
    const next = target >= 0 ? target : changedPage ? 0 : scan;
    const changedView = changedPage || next !== scan;
    scan = next;
    active.tr.classList.add("selected");
    active.tr.querySelectorAll("[data-reading]").forEach(cell => cell.classList.toggle("current",active.readings.length > 1 && cell.dataset.reading === reading.tag));
    const detail = node("div");
    detail.append(node("b",reading.tag,reading.missing ? "missing" : active.flagged ? "flag" : ""), node("strong",active.feature));
    if (active.part.part !== report.part) detail.append(node("span",active.part.part));
    el("selection").replaceChildren(detail);
    if (active.limits) {
      const line = node("div");
      line.append(node("span","Limits"),node("strong",active.limits));
      el("selection").append(line);
    }
    if (active.callout) el("selection").append(node("div",active.callout,"note"));
    el("toEvidence").textContent = "View " + reading.tag + " ↓";
    if (changedPage) componentLinks();
    if (changedView) panels();
    mark(); reveal();
  }
  function componentLinks() {
    el("pagePick").value = String(page);
    document.querySelectorAll("[data-step]").forEach(b => b.disabled = !components[page + Number(b.dataset.step)]);
    Array.from(el("components").children).forEach((b,i) => b.setAttribute("aria-current",page === i));
    const selected = el("components").children[page];
    if (selected) {
      const holder = el("components");
      const pos = selected.getBoundingClientRect().left - holder.getBoundingClientRect().left;
      if (pos < 0 || pos + selected.offsetWidth > holder.clientWidth) holder.scrollLeft += pos - 16;
    }
    el("tagLinks").replaceChildren();
    for (const row of rows.filter(m => m.index === page)) {
      for (const r of row.readings) el("tagLinks").append(button(r.tag, () => go(r.tag), row.feature + " · " + r.tag, r.missing ? "missing" : row.flagged ? "flag" : ""));
    }
  }
  function mark() {
    const id = reading?.tag;
    for (const g of document.querySelectorAll("svg [data-tag]")) g.classList.toggle("marked",g.dataset.tag === id || g.dataset.tag === active?.tag);
    for (const b of el("tagLinks").children) b.setAttribute("aria-pressed",b.textContent === id);
    const caption = el("drawingSelection");
    if (caption) caption.textContent = active ? id + " · " + active.nominal.split(" ")[0] : "";
    el("inspectView").textContent = id ? id + " diagram ↗" : "Diagram ↗";
  }

  // The renderer supplies a small SVG vocabulary with encoded raster panels.
  // Treat source metadata as text and never insert an arbitrary markup fragment.
  function prepareArtwork(item) {
    const xml = new DOMParser().parseFromString(item.svg, "image/svg+xml");
    const svg = xml.documentElement;
    if (svg.localName !== "svg") throw new Error("Invalid report panel");
    const allowed = new Set(["svg","g","image","rect","path","text","circle","polygon","line","polyline"]);
    for (const v of [svg,...svg.querySelectorAll("*")]) {
      if (!allowed.has(v.localName) || v.namespaceURI !== "http://www.w3.org/2000/svg") throw new Error("Unexpected panel content");
      for (const a of v.attributes) {
        if (/^(on|style|id)/i.test(a.localName) ||
            (a.localName === "href" ? !/^data:image\/(?:png|jpeg|webp);base64,/i.test(a.value) : /url\s*\(/i.test(a.value))) throw new Error("Unsafe panel attribute");
      }
    }
    item.art = document.importNode(svg,true);
    item.tags = new Set(Array.from(svg.querySelectorAll("[data-tag]"), g => g.dataset.tag));
  }
  function enlargeButton(action) {
    const b = button("",action,"Enlarge","enlarge");
    const svg = document.querySelector("#overview svg").cloneNode(true);
    svg.querySelector("use").setAttribute("href","#i-fit");
    b.append(svg);
    return b;
  }
  // A common fit/zoom scale with independent pan for each pane.
  function zoomTools(parent, change) {
    const group = node("div",null,"zoomGroup");
    const decrease = button("−",() => change(-1),"Zoom out");
    const increase = button("+",() => change(1),"Zoom in");
    group.append(decrease,button("Fit",() => change(0),"Fit view"),increase);
    parent.append(group);
    return scale => { decrease.disabled = scale <= 1; increase.disabled = scale >= 8; };
  }
  function artworkControls(name) {
    const state = {views:[], scale:1};
    function apply(view) {
      const {stage,svg} = view;
      const dx = (state.scale-1)*stage.clientWidth/2, dy = (state.scale-1)*stage.clientHeight/2;
      view.x = Math.min(dx,Math.max(-dx,view.x));
      view.y = Math.min(dy,Math.max(-dy,view.y));
      svg.style.transform = "translate(" + view.x + "px," + view.y + "px) scale(" + state.scale + ")";
      stage.classList.toggle("pannable",state.scale > 1);
    }
    function change(dir) {
      const old = state.scale;
      state.scale = dir ? Math.min(8, Math.max(1, old * 1.5**dir)) : 1;
      for (const view of state.views) {
        view.x *= state.scale/old; view.y *= state.scale/old; apply(view);
      }
      update(state.scale);
    }
    const update = zoomTools(el(name), change);
    state.reset = () => { state.views = []; change(0); };
    state.add = (stage, item, title) => {
      const svg = item.art.cloneNode(true);
      svg.setAttribute("aria-label",title);
      const view = {stage, svg, x:0, y:0};
      state.views.push(view);
      stage.replaceChildren(svg);
      let drag = null, moved = false;
      stage.onpointerdown = event => {
        moved = false;
        if (state.scale <= 1) return;
        drag = [event.clientX,event.clientY,view.x,view.y];
      };
      stage.onpointermove = event => {
        if (!drag) return;
        const x = event.clientX-drag[0], y = event.clientY-drag[1];
        if (moved || Math.abs(x) + Math.abs(y) > 4) {
          moved = true;
          stage.setPointerCapture(event.pointerId);
          view.x = drag[2] + x; view.y = drag[3] + y; apply(view);
        }
      };
      stage.onpointerup = stage.onpointercancel = stage.onlostpointercapture = () => { drag = null; };
      stage.onwheel = event => {
        if (onPhone() && state.scale === 1 && !event.ctrlKey) return;
        event.preventDefault(); change(Math.sign(-event.deltaY));
      };
      stage.onclick = event => {
        if (moved) return;
        const tag = event.target.closest("[data-tag]")?.dataset.tag;
        if (tag) go(tag === active?.tag ? reading.tag : tag);
      };
      stage.ondblclick = () => change(state.scale > 1 ? 0 : 1);
      apply(view);
    };
    return state;
  }
  const mainZoom = artworkControls("zoom"), detailZoom = artworkControls("detailZoom");
  function enlarge(item, title) {
    el("detailTitle").textContent = title;
    detailZoom.reset();
    detailZoom.add(el("detailStage"),item,title);
    el("detail").showModal();
    mark();
  }
  function panels() {
    const part = components[page], views = el("views");
    const pair = part.paired && part.scans.length === 2;
    views.classList.toggle("paired",pair);
    views.replaceChildren();
    mainZoom.reset();
    function pane(item, label, selected) {
      const box = node("div",null,"pane" + (selected ? " activePane" : ""));
      const title = node("div",null,"paneTitle");
      const stage = node("div",null,"stage");
      box.append(title,stage);
      views.append(box);
      mainZoom.add(stage,item,label);
      return title;
    }
    const title = pane(part.drawing,"Drawing",false);
    const tag = node("strong");
    tag.id = "drawingSelection";
    title.append(node("span","Drawing" + (part.part !== report.part ? " · " + part.part : "")),tag);
    const enlargeDrawing = () => enlarge(part.drawing,"Drawing · " + part.part);
    el("zoom").querySelector(".enlarge")?.remove();
    el("zoom").append(enlargeButton(enlargeDrawing));
    const open = enlargeButton(enlargeDrawing);
    open.classList.add("mobile");
    title.append(open);
    part.scans.forEach((item,i) => {
      if (!pair && i !== scan) return;
      const label = "Scan · " + item.title;
      const header = pane(item,label,i === scan);
      header.append(node("span","Scan"));
      if (pair || part.scans.length === 1) {
        header.append(node(pair ? "b" : "strong",item.title));
      } else {
        part.scans.forEach((candidate,j) => {
          const b = button(candidate.title,() => { scan = j; panels(); mark(); });
          b.setAttribute("aria-pressed",j === scan);
          header.append(b);
        });
      }
      header.append(enlargeButton(() => enlarge(item,label)));
    });
    el("inspectView").onclick = () => {
      const item = part.scans[scan];
      if (reading && (item.tags.has(reading.tag) || item.tags.has(active.tag))) enlarge(item,"Scan · " + item.title);
      else enlargeDrawing();
    };
  }

  // Local, orthographic rendering of sampled points, with depth and fit derived
  // from the supplied cloud. No mesh, synthetic surface, or inferred readings.
  function cloudControls(points) {
    const canvas = el("orbit"), ctx = canvas.getContext("2d");
    const min = [Infinity,Infinity,Infinity], max = min.map(v => -v);
    points.forEach(p => p.forEach((x,i) => { min[i] = Math.min(x,min[i]); max[i] = Math.max(x,max[i]); }));
    const center = max.map((x,i) => (x + min[i]) / 2);
    const radius = Math.hypot(...max.map((x,i) => x - center[i])) || 1;
    const xyz = points.map(p => p.map((x,i) => (x-center[i])/radius));
    const palette = Array.from({length:64}, (_,i) => "rgb(" + (15+i*1.45) + "," + (50+i*1.7) + "," + (67+i*1.7) + ")");
    const poses = [["Iso",-.72,.56],["Front",0,0],["Side",Math.PI/2,0],["Top",0,Math.PI/2]];
    let yaw = poses[0][1], pitch = poses[0][2], x = 0, y = 0, scale = 1, pending = false;
    function paint() {
      pending = false;
      const dpr = Math.min(devicePixelRatio,2);
      const w = canvas.width = canvas.clientWidth*dpr, h = canvas.height = canvas.clientHeight*dpr;
      if (!w || !h) return;
      const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
      const k = Math.min(w,h)*.46*scale, cx = w/2+x*dpr, cz = h/2+y*dpr;
      const size = Math.max(1.5,dpr*Math.max(1.2, Math.min(4,k/Math.sqrt(xyz.length))));
      const layers = palette.map(() => []);
      for (const p of xyz) {
        const u = p[0]*cy - p[1]*sy, v = p[0]*sy + p[1]*cy;
        const a = cx + k*u, b = cz - k*(p[2]*cp - v*sp);
        if (a < 0 || b < 0 || a > w || b > h) continue;
        layers[Math.round((v*cp+p[2]*sp+1)*31.5)].push(a,b);
      }
      for (let z = 0; z < layers.length; z++) {
        const layer = layers[z]; ctx.fillStyle = palette[z];
        for (let i = 0; i < layer.length; i+=2) ctx.fillRect(layer[i],layer[i+1],size,size);
      }
    }
    function draw() {
      if (pending || el("cloud").hidden) return;
      pending = true; requestAnimationFrame(paint);
    }
    function zoom(dir) {
      scale = dir ? Math.min(8,Math.max(1,scale * 1.3**dir)) : 1;
      if (!dir) x = y = 0;
      update(scale); draw();
    }
    const update = zoomTools(el("orbitZoom"),zoom);
    function orient(dx,dy) {
      yaw += dx; pitch += dy;
      Array.from(el("poses").children).forEach((b,i) => b.setAttribute("aria-pressed",yaw === poses[i][1] && pitch === poses[i][2]));
      draw();
    }
    for (const [name,a,b] of poses) {
      el("poses").append(button(name, () => { yaw = a; pitch = b; orient(0,0); zoom(0); }));
    }
    orient(0,0); zoom(0);
    let drag;
    canvas.onpointerdown = event => {
      canvas.setPointerCapture(event.pointerId);
      drag = {x:event.clientX,y:event.clientY,pan:event.shiftKey || event.button === 2};
    };
    canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = () => { drag = null; };
    canvas.onpointermove = event => {
      if (!drag) return;
      const dx = event.clientX-drag.x, dy = event.clientY-drag.y;
      drag.x = event.clientX; drag.y = event.clientY;
      if (drag.pan) { x+=dx; y+=dy; draw(); }
      else orient(dx*.009,dy*.009);
    };
    canvas.onwheel = event => { event.preventDefault(); zoom(Math.sign(-event.deltaY)); };
    canvas.oncontextmenu = event => event.preventDefault();
    canvas.onkeydown = event => {
      if (event.key === "+" || event.key === "-") zoom(event.key === "+" ? 1 : -1);
      else if (event.key.startsWith("Arrow")) {
        event.preventDefault();
        orient((event.key==="ArrowRight")*.1-(event.key==="ArrowLeft")*.1,(event.key==="ArrowDown")*.1-(event.key==="ArrowUp")*.1);
      }
    };
    new ResizeObserver(draw).observe(canvas);
    el("open3d").hidden = false;
    return {draw};
  }

  for (const part of components) [part.drawing,...part.scans].forEach(prepareArtwork);
  const orbitView = report.cloud?.length ? cloudControls(report.cloud) : null;
  heading();
  summary();
  measurementTable();
  filter(0,true);
})();
