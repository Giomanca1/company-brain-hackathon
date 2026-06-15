/**
 * Knowledge graph — GET /graph, warm espresso styling.
 */
(function () {
  "use strict";

  const BRAIN_ID = "__al_dente_brain__";

  const LABEL_FONT = {
    color: "#FBE7A6",
    face: "Avenir Next",
    background: "rgba(10, 27, 69, 0.82)",
    strokeWidth: 3,
    strokeColor: "rgba(10, 27, 69, 0.95)",
    align: "center",
  };

  const COLORS = {
    brain: { bg: "#2B9AB8", border: "#7BD9EF" },
    customer: { bg: "#F6B73C", border: "#FFCC66" },
    product: { bg: "#FFF4DC", border: "#E8D4A8" },
    raw_material: { bg: "#5E8C61", border: "#7BA87E" },
    supplier: { bg: "#C4893A", border: "#E8A84C" },
  };

  function brainImage() {
    const svg = `
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 160">
        <rect width="160" height="160" rx="80" fill="#EAFBFF"/>
        <path d="M45 88c-16-8-16-33 2-41 3-18 28-22 39-8 14-13 40-5 41 15 18 6 17 32 1 40 3 18-20 31-35 20-12 13-38 8-42-10-7-1-12-7-6-16z" fill="#12313A" stroke="#2B9AB8" stroke-width="5"/>
        <path d="M80 39v76M56 61h24M48 82h32M88 56h28M88 76h34M88 98h25" fill="none" stroke="#7BD9EF" stroke-width="5" stroke-linecap="round"/>
        <circle cx="56" cy="61" r="5" fill="#FFE08A"/>
        <circle cx="48" cy="82" r="5" fill="#FFE08A"/>
        <circle cx="116" cy="56" r="5" fill="#FFE08A"/>
        <circle cx="122" cy="76" r="5" fill="#FFE08A"/>
        <circle cx="113" cy="98" r="5" fill="#FFE08A"/>
      </svg>`;
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }

  function esc(s) {
    const d = document.createElement("div");
    d.textContent = String(s ?? "");
    return d.innerHTML;
  }

  function shortLabel(value, max = 22) {
    const s = String(value || "");
    return s.length > max ? s.slice(0, max - 1) + "…" : s;
  }

  const ZOOM_HIDE_PRODUCTS = 0.58;
  const FIT_PADDING = 110;

  function defaultLabel(type, id, fullLabel) {
    if (type === "customer") return "";
    if (type === "product" || type === "raw_material") return id || shortLabel(fullLabel, 14);
    return shortLabel(fullLabel, type === "supplier" ? 16 : 20);
  }

  function seedPosition(index, total) {
    const angle = (index / total) * Math.PI * 2 + (index % 3) * 0.35;
    const radius = 160 + (index % 6) * 52;
    return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
  }

  function setStats(nodes, edges) {
    const el = document.getElementById("graph-stats");
    if (!el) return;
    const counts = nodes.reduce((acc, n) => {
      acc[n.type] = (acc[n.type] || 0) + 1;
      return acc;
    }, {});
    const parts = Object.entries(counts).map(([k, v]) => `${v} ${k.replace("_", " ")}`);
    el.textContent = `${nodes.length} nodes · ${edges.length} links · ${parts.join(" · ")}`;
  }

  function setDetail(node, neighbors, edgeCount) {
    const detail = document.getElementById("graph-detail");
    if (!detail || !node) return;
    const meta = node.meta || {};
    const metaRows = Object.entries(meta).slice(0, 8).map(([k, v]) => (
      `<div class="detail-row"><strong>${esc(k)}</strong><span>${esc(v)}</span></div>`
    )).join("");
    const pills = neighbors.slice(0, 14).map((n) => (
      `<span class="neighbor-pill">${esc(shortLabel(n.label || n.id, 20))}</span>`
    )).join("");
    detail.innerHTML = `
      <span class="detail-kicker">${esc(node.type || "node")}</span>
      <h3>${esc(node.label || node.id)}</h3>
      <p class="detail-id">${esc(node.id)} · ${edgeCount} link${edgeCount === 1 ? "" : "s"}</p>
      <div class="detail-meta">${metaRows || `<div class="detail-row"><strong>type</strong><span>${esc(node.type)}</span></div>`}</div>
      <div class="neighbor-list">${pills || '<span class="neighbor-pill muted">No neighbors</span>'}</div>
    `;
  }

  function setOverview(data, counts) {
    const detail = document.getElementById("graph-detail");
    if (!detail) return;
    detail.innerHTML = `
      <span class="detail-kicker">Snapshot</span>
      <h3>${data.nodes.length} nodes</h3>
      <p class="detail-id">${(data.edges || []).length} relationships across the company network.</p>
      <div class="detail-meta">
        ${Object.entries(counts).map(([k, v]) => `<div class="detail-row"><strong>${esc(k.replace("_", " "))}</strong><span>${esc(v)}</span></div>`).join("")}
      </div>
      <p class="detail-hint">SKU codes label products at medium zoom; zoom in or hover for full names. Double-click the customer cluster to expand.</p>
    `;
  }

  async function load() {
    const el = document.getElementById("graph-network");
    if (!el) return;

    let data;
    try {
      const res = await fetch("/graph");
      if (!res.ok) throw new Error("HTTP " + res.status);
      data = await res.json();
    } catch {
      el.innerHTML = '<p class="graph-fallback">Graph unavailable — could not reach /graph.</p>';
      return;
    }

    if (!data.nodes?.length || typeof vis === "undefined") {
      el.innerHTML = '<p class="graph-fallback">Graph unavailable.</p>';
      return;
    }

    const sourceEdges = data.edges || [];
    const edges = sourceEdges.concat(data.nodes.map((n, i) => ({
      id: `brain-${i}`,
      source: BRAIN_ID,
      target: n.id,
      label: "",
      brainLink: true,
    })));
    setStats(data.nodes, sourceEdges);

    const brainNode = {
      id: BRAIN_ID,
      label: "Al Dente Brain",
      type: "brain",
      meta: {
        role: "Central company brain",
        sources: "CRM, ERP, calls, KB",
      },
    };

    const graphNodes = [brainNode].concat(data.nodes);
    const nodeById = new Map(graphNodes.map((n) => [n.id, n]));
    const neighborsById = new Map();
    edges.forEach((e) => {
      if (!neighborsById.has(e.source)) neighborsById.set(e.source, new Set());
      if (!neighborsById.has(e.target)) neighborsById.set(e.target, new Set());
      neighborsById.get(e.source).add(e.target);
      neighborsById.get(e.target).add(e.source);
    });

    const counts = data.nodes.reduce((acc, n) => {
      acc[n.type] = (acc[n.type] || 0) + 1;
      return acc;
    }, {});
    setOverview(data, counts);

    const edgeBaseColor = new Map();
    let currentZoom = 1;

    function labelForZoom(row) {
      if (!row || row.nodeType === "brain") return row?.label || "";
      if (row.nodeType === "product" && currentZoom < ZOOM_HIDE_PRODUCTS) return "";
      return row.defaultLabel || "";
    }

    const nodes = new vis.DataSet(graphNodes.map((n, i) => {
      const c = COLORS[n.type] || { bg: "#B8A98F", border: "#FFCC66" };
      const fullLabel = n.label || n.id;
      if (n.type === "brain") {
        return {
          id: n.id,
          nodeType: "brain",
          fullLabel,
          label: "Al Dente\nBrain",
          title: "The company brain",
          shape: "circularImage",
          image: brainImage(),
          size: 44,
          x: 0,
          y: 0,
          fixed: { x: true, y: true },
          color: { border: c.border, background: c.bg },
          font: { ...LABEL_FONT, size: 12, bold: true },
          margin: 14,
        };
      }
      const isCustomer = n.type === "customer";
      const isProduct = n.type === "product";
      const defLabel = defaultLabel(n.type, n.id, fullLabel);
      const pos = seedPosition(i - 1, graphNodes.length - 1);
      return {
        id: n.id,
        nodeType: n.type,
        fullLabel,
        defaultLabel: defLabel,
        label: defLabel,
        title: `${n.type}: ${fullLabel}`,
        x: pos.x,
        y: pos.y,
        color: {
          background: c.bg,
          border: c.border,
          highlight: { background: c.bg, border: "#FFCC66" },
        },
        font: { ...LABEL_FONT, size: isProduct ? 10 : isCustomer ? 10 : 11 },
        margin: isProduct ? 18 : 14,
        widthConstraint: { maximum: isProduct ? 72 : 96 },
        size: isCustomer ? 10 : isProduct ? 16 : n.type === "raw_material" ? 18 : 20,
        shape: n.type === "supplier" ? "diamond"
          : n.type === "customer" ? "dot"
          : n.type === "raw_material" ? "box" : "ellipse",
      };
    }));

    const visEdges = new vis.DataSet(edges.map((e, i) => {
      const id = e.id || i;
      const color = e.brainLink
        ? { color: "rgba(79,195,224,0.14)", highlight: "#7BD9EF", hover: "#7BD9EF" }
        : { color: "rgba(255,200,100,0.16)", highlight: "#FFC23D", hover: "#FFDD7A" };
      edgeBaseColor.set(id, color);
      return {
        id,
        from: e.source,
        to: e.target,
        label: "",
        title: e.label || (e.brainLink ? "brain link" : ""),
        font: { color: "#FBE7A6", size: 0 },
        color,
        arrows: e.brainLink ? undefined : { to: { enabled: true, scaleFactor: 0.35 } },
        dashes: e.brainLink ? [4, 7] : false,
        smooth: { type: "continuous", roundness: e.brainLink ? 0.5 : 0.2 },
        physics: !e.brainLink,
        length: e.brainLink ? undefined : 200,
      };
    }));

    const net = new vis.Network(el, { nodes, edges: visEdges }, {
      autoResize: false,
      physics: {
        barnesHut: {
          gravitationalConstant: -20000,
          centralGravity: 0.05,
          springLength: 260,
          springConstant: 0.028,
          avoidOverlap: 1,
          damping: 0.52,
        },
        stabilization: { iterations: 450, fit: false },
      },
      layout: { improvedLayout: true },
      interaction: {
        hover: true,
        tooltipDelay: 80,
        navigationButtons: false,
        zoomView: true,
        hideEdgesOnDrag: true,
      },
      nodes: {
        borderWidth: 2,
        scaling: {
          min: 8,
          max: 22,
          label: {
            enabled: true,
            min: 0,
            max: 11,
            maxVisible: 14,
            drawThreshold: 2,
          },
        },
      },
      edges: { width: 1, chosen: false },
    });

    const hoverLabels = new Set();
    let focusActive = false;

    function showFullLabel(id) {
      const row = nodes.get(id);
      if (!row || row.nodeType === "brain" || !row.fullLabel) return;
      const max = row.nodeType === "customer" ? 26 : 32;
      nodes.update({ id, label: shortLabel(row.fullLabel, max) });
      hoverLabels.add(id);
    }

    function restoreLabel(id) {
      const row = nodes.get(id);
      if (!row || row.nodeType === "brain") return;
      nodes.update({ id, label: labelForZoom(row) });
      hoverLabels.delete(id);
    }

    function clearHoverLabels() {
      [...hoverLabels].forEach(restoreLabel);
    }

    function applyZoomLabels(scale) {
      currentZoom = scale;
      if (focusActive || hoverLabels.size) return;
      nodes.getIds().forEach((id) => {
        const row = nodes.get(id);
        if (!row || row.nodeType === "brain" || row.nodeType === "cluster") return;
        const next = labelForZoom(row);
        if (row.label !== next) nodes.update({ id, label: next });
      });
    }

    function applyFocus(selectedId) {
      const focusIds = new Set([selectedId]);
      (neighborsById.get(selectedId) || []).forEach((nid) => focusIds.add(nid));

      nodes.getIds().forEach((id) => {
        const dim = !focusIds.has(id);
        nodes.update({ id, opacity: dim ? 0.14 : 1 });
      });

      visEdges.getIds().forEach((eid) => {
        const e = visEdges.get(eid);
        const lit = focusIds.has(e.from) && focusIds.has(e.to);
        const base = edgeBaseColor.get(eid) || e.color;
        if (lit) {
          visEdges.update({ id: eid, color: base });
        } else {
          const brainEdge = e.from === BRAIN_ID || e.to === BRAIN_ID;
          visEdges.update({
            id: eid,
            color: {
              color: brainEdge ? "rgba(79,195,224,0.05)" : "rgba(255,200,100,0.05)",
              highlight: base.highlight || base.color,
              hover: base.hover || base.color,
            },
          });
        }
      });

      focusActive = true;
    }

    function clearFocus() {
      if (!focusActive) return;
      nodes.getIds().forEach((id) => nodes.update({ id, opacity: 1 }));
      visEdges.getIds().forEach((eid) => {
        const base = edgeBaseColor.get(eid);
        if (base) visEdges.update({ id: eid, color: base });
      });
      focusActive = false;
    }

    function initSearch() {
      const searchInput = document.getElementById("graph-search");
      const resultsEl = document.getElementById("graph-search-results");
      if (!searchInput || !resultsEl) return;

      const searchable = graphNodes
        .filter((n) => n.type !== "brain")
        .map((n) => ({ id: n.id, label: n.label || n.id, type: n.type }));

      function findMatches(q) {
        const lower = q.trim().toLowerCase();
        if (!lower) return [];
        return searchable.filter((n) =>
          n.label.toLowerCase().includes(lower) || n.id.toLowerCase().includes(lower)
        ).slice(0, 8);
      }

      function renderResults(matches) {
        resultsEl.innerHTML = matches.map((m) => (
          `<button type="button" class="graph-search-hit" data-id="${esc(m.id)}">` +
          `${esc(shortLabel(m.label, 40))}<small>${esc(m.type.replace("_", " "))}</small></button>`
        )).join("");
      }

      function focusNode(id) {
        const n = nodeById.get(id);
        if (!n) return;

        const run = () => {
          net.selectNodes([id]);
          net.focus(id, {
            scale: 1.12,
            animation: { duration: 480, easingFunction: "easeInOutQuad" },
          });
          resultsEl.innerHTML = "";
          searchInput.value = n.label || n.id;
        };

        if (n.type === "customer" && net.isCluster("CLUSTER_CUSTOMERS")) {
          net.openCluster("CLUSTER_CUSTOMERS");
          setTimeout(run, 280);
          return;
        }
        run();
      }

      searchInput.addEventListener("input", () => {
        renderResults(findMatches(searchInput.value));
      });

      resultsEl.addEventListener("click", (e) => {
        const btn = e.target.closest(".graph-search-hit");
        if (btn?.dataset.id) focusNode(btn.dataset.id);
      });

      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          const matches = findMatches(searchInput.value);
          if (matches[0]) focusNode(matches[0].id);
        }
        if (e.key === "Escape") {
          resultsEl.innerHTML = "";
          searchInput.blur();
        }
      });

      document.addEventListener("click", (e) => {
        if (!e.target.closest(".graph-search-wrap")) resultsEl.innerHTML = "";
      });
    }

    function clusterCustomers() {
      const customerCount = counts.customer || 0;
      if (customerCount < 2) return;
      net.cluster({
        joinCondition: (opts) => opts.nodeType === "customer",
        clusterNodeProperties: {
          id: "CLUSTER_CUSTOMERS",
          nodeType: "cluster",
          label: `${customerCount} Customers`,
          title: "Double-click to expand customers",
          shape: "dot",
          size: 38,
          font: { ...LABEL_FONT, size: 12, bold: true },
          color: { background: COLORS.customer.bg, border: COLORS.customer.border },
        },
        processProperties: (clustOpts, childNodes) => {
          clustOpts.label = `${childNodes.length} Customers`;
          return clustOpts;
        },
      });
    }

    function fitGraph(animate = true) {
      const opts = { padding: FIT_PADDING };
      if (animate) {
        opts.animation = { duration: 600, easingFunction: "easeInOutQuad" };
      }
      net.fit(opts);
      applyZoomLabels(net.getScale());
    }

    window.addEventListener("aldente:graph-open", () => {
      setTimeout(() => fitGraph(true), 120);
    });

    net.once("stabilizationIterationsDone", () => {
      net.setOptions({ physics: { enabled: false } });
      clusterCustomers();
      initSearch();
      fitGraph(true);
    });

    net.on("zoom", (params) => applyZoomLabels(params.scale));

    net.on("hoverNode", (params) => {
      clearHoverLabels();
      showFullLabel(params.node);
    });

    net.on("blurNode", () => clearHoverLabels());

    net.on("selectNode", (params) => {
      clearHoverLabels();
      const id = params.nodes[0];
      showFullLabel(id);
      const neighborIds = Array.from(neighborsById.get(id) || []);
      neighborIds.slice(0, 6).forEach(showFullLabel);
      applyFocus(id);

      if (net.isCluster(id)) {
        const childCount = net.getNodesInCluster(id).length;
        const detail = document.getElementById("graph-detail");
        if (detail) {
          detail.innerHTML = `
            <span class="detail-kicker">cluster</span>
            <h3>${childCount} Customers</h3>
            <p class="detail-id">Grouped for readability. Double-click this cluster to expand individual customers.</p>
          `;
        }
        return;
      }

      const node = nodeById.get(id);
      const neighbors = neighborIds.map((nid) => nodeById.get(nid)).filter(Boolean);
      setDetail(node, neighbors, neighborIds.length);
    });

    net.on("deselectNode", () => {
      clearHoverLabels();
      clearFocus();
      setOverview(data, counts);
    });

    net.on("doubleClick", (params) => {
      if (params.nodes.length === 1 && net.isCluster(params.nodes[0])) {
        net.openCluster(params.nodes[0]);
        clearHoverLabels();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", load);
})();
