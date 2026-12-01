// Coverage map: a spider chart plus a plain-language list. The chart is drawn from the same data the server builds
// (app/coverage_map.py). Distance from the centre shows how well covered an area is: the outer ring is "Looks good",
// the middle is "Partly covered", near the centre is a gap. A hollow dashed dot at the centre means "Not sure yet".
// No numbers are shown. Everything is drawn with DOM calls and textContent, never innerHTML.
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";

  function svg(tag, attrs, text) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function radar(areas) {
    var W = 440, H = 300, cx = W / 2, cy = H / 2 + 4, radius = 100, levels = 4, n = areas.length;
    var root = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "class": "cmap-svg",
      "aria-label": tr("Coverage map.") + " " + areas.map(function (a) { return a.label + ": " + a.tag; }).join(". ") + "." });
    function pt(r, i) {
      var a = (Math.PI * 2 * i) / n - Math.PI / 2;
      return { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) };
    }
    function ring(level) {
      return areas.map(function (_, i) { var p = pt((radius * level) / levels, i); return p.x.toFixed(1) + "," + p.y.toFixed(1); }).join(" ");
    }
    for (var l = 1; l <= levels; l++) root.appendChild(svg("polygon", { points: ring(l), "class": "radar-ring" }));
    areas.forEach(function (_, i) {
      var p = pt(radius, i);
      root.appendChild(svg("line", { x1: cx, y1: cy, x2: p.x.toFixed(1), y2: p.y.toFixed(1), "class": "radar-spoke" }));
    });
    // the filled shape follows the areas we know about; unknown areas sit at the centre so they never look "covered"
    var shape = areas.map(function (a, i) {
      var p = pt((radius * Math.max(a.value, 8)) / 100, i); return p.x.toFixed(1) + "," + p.y.toFixed(1);
    }).join(" ");
    root.appendChild(svg("polygon", { points: shape, "class": "radar-shape" }));
    areas.forEach(function (a, i) {
      var p = pt((radius * Math.max(a.value, 8)) / 100, i);
      root.appendChild(svg("circle", { cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: 6, "class": "cmap-dot cmap-" + a.status }));
      var lp = pt(radius + 24, i);
      var anchor = Math.abs(lp.x - cx) < 8 ? "middle" : (lp.x > cx ? "start" : "end");
      root.appendChild(svg("text", { x: lp.x.toFixed(1), y: (lp.y + 3).toFixed(1), "text-anchor": anchor, "class": "radar-label" }, a.label));
    });
    return root;
  }

  function legend() {
    var wrap = el("ul", "cmap-legend plain-list");
    [["covered", tr("Looks good")], ["partial", tr("Partly covered")], ["gap", tr("Gap to cover")], ["unknown", tr("Not sure yet")]].forEach(function (x) {
      var li = el("li", "small");
      li.appendChild(el("span", "cmap-key cmap-" + x[0]));
      li.appendChild(document.createTextNode(" " + x[1]));
      wrap.appendChild(li);
    });
    return wrap;
  }

  var CHIP = { covered: "chip-success", partial: "chip-info", gap: "chip-danger", unknown: "chip-muted" };

  function list(areas, onChange) {
    var ul = el("ul", "plain-list cmap-areas");
    areas.forEach(function (a) {
      var li = el("li", "cmap-area cmap-area-" + a.status); li.id = "area-" + a.key;
      var head = el("div", "cmap-area-head");
      head.appendChild(el("strong", null, a.label));
      head.appendChild(el("span", "chip " + CHIP[a.status], a.tag));
      li.appendChild(head);
      li.appendChild(el("p", "small", a.headline + " " + a.why));
      if (a.status === "gap" || a.status === "partial") li.appendChild(el("p", "small cmap-next", a.next));
      if (onChange && a.status === "unknown") {
        var b = el("button", "linklike", tr("Tell me about this")); b.type = "button";
        b.addEventListener("click", function () { onChange(a.key); });
        li.appendChild(b);
      }
      ul.appendChild(li);
    });
    return ul;
  }

  function render(root, data, options) {
    options = options || {};
    root.textContent = "";
    var wrap = el("div", "cmap");
    var sum = el("p", "cmap-summary", data.summary.sentence); sum.id = "map-summary";
    wrap.appendChild(sum);
    var fig = el("figure", "cmap-figure"); fig.appendChild(radar(data.areas)); fig.appendChild(legend());
    wrap.appendChild(fig);
    if (data.summary.good.length) wrap.appendChild(el("p", "small cmap-good", tr("Looks good: {areas}.", {areas: data.summary.good.join(", ")})));
    wrap.appendChild(list(data.areas, options.onChange));
    root.appendChild(wrap);
  }

  window.CoverageMap = { render: render };
  var auto = document.getElementById("map-data"), host = document.getElementById("coverage-map-dashboard");
  if (auto && host) render(host, JSON.parse(auto.textContent));
})();
