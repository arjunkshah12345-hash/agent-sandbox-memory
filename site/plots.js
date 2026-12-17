/** Publication-quality SVG charts. No dependencies. Grayscale + one dark-blue accent. */
(function (root) {
  "use strict";

  var ACCENT = "#1a3a6b";
  var INK = "#000000";
  var GRID = "#cccccc";
  var MUTE = "#444444";
  var BAND = "rgba(26,58,107,0.12)";
  var FILL_A = "#333333";
  var FILL_B = ACCENT;
  var FONT = '"Times New Roman", Times, serif';

  function el(tag, attrs, kids) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (attrs[k] != null) n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function text(x, y, s, attrs) {
    var a = Object.assign({
      x: x, y: y, fill: INK, "font-family": FONT, "font-size": 11
    }, attrs || {});
    var t = el("text", a);
    t.textContent = s;
    return t;
  }

  function tipHost(container) {
    var tip = container.querySelector(".plot-tip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "plot-tip";
      container.appendChild(tip);
    }
    return tip;
  }

  function showTip(tip, html, x, y, box) {
    tip.innerHTML = html;
    tip.style.opacity = "1";
    var tw = tip.offsetWidth || 120, th = tip.offsetHeight || 28;
    var left = x + 12, top = y - th - 8;
    if (left + tw > box.width - 4) left = x - tw - 12;
    if (top < 4) top = y + 14;
    tip.style.left = Math.max(4, left) + "px";
    tip.style.top = Math.max(4, top) + "px";
  }

  function hideTip(tip) { tip.style.opacity = "0"; }

  function niceNum(range, round) {
    var exp = Math.floor(Math.log10(Math.max(range, 1e-12)));
    var f = range / Math.pow(10, exp);
    var nf = round
      ? (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10)
      : (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10);
    return nf * Math.pow(10, exp);
  }

  function ticksLinear(min, max, n) {
    if (!(max > min)) return [min];
    var range = niceNum(max - min, false);
    var step = niceNum(range / Math.max(n - 1, 1), true);
    var start = Math.ceil(min / step) * step;
    var out = [];
    for (var v = start; v <= max + step * 0.5; v += step) out.push(+v.toPrecision(12));
    if (!out.length) out = [min, max];
    return out;
  }

  function ticksLog(min, max) {
    var a = Math.floor(Math.log10(Math.max(min, 1e-12)));
    var b = Math.ceil(Math.log10(Math.max(max, min * 10)));
    var out = [];
    for (var e = a; e <= b; e++) out.push(Math.pow(10, e));
    return out;
  }

  function fmtBytes(b) {
    if (b == null || isNaN(b)) return "n/a";
    var x = Math.abs(b);
    if (x >= 1e6) return (b / 1e6).toFixed(x >= 1e7 ? 0 : 1) + " MB";
    if (x >= 1e3) return (b / 1e3).toFixed(x >= 1e4 ? 0 : 1) + " KB";
    return Math.round(b) + " B";
  }

  function fmtNum(v, digs) {
    if (v == null || isNaN(v)) return "n/a";
    if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString("en-US");
    return (+v).toFixed(digs == null ? 2 : digs);
  }

  function fmtPct(v) {
    if (v == null || isNaN(v)) return "n/a";
    var p = v <= 1.0001 ? v * 100 : v;
    return (p < 10 ? p.toFixed(2) : p.toFixed(1)) + "%";
  }

  function layout(container, opts) {
    opts = opts || {};
    var W = opts.width || 640;
    var H = opts.height || 320;
    var m = Object.assign({ l: 52, r: 16, t: 18, b: 46 }, opts.margin || {});
    container.innerHTML = "";
    container.classList.add("plot");
    container.style.position = "relative";
    // Omit height so the viewBox sets aspect ratio; SVG forbids height="auto".
    var svg = el("svg", {
      viewBox: "0 0 " + W + " " + H,
      width: "100%",
      role: "img",
      "aria-label": opts.aria || "chart"
    });
    container.appendChild(svg);
    var tip = tipHost(container);
    return { svg: svg, tip: tip, W: W, H: H, m: m, iw: W - m.l - m.r, ih: H - m.t - m.b };
  }

  function drawAxes(L, xTicks, yTicks, xMap, yMap, opts) {
    opts = opts || {};
    var g = el("g", { class: "axes" });
    L.svg.appendChild(g);
    g.appendChild(el("line", {
      x1: L.m.l, x2: L.m.l + L.iw, y1: L.m.t + L.ih, y2: L.m.t + L.ih,
      stroke: INK, "stroke-width": 1
    }));
    g.appendChild(el("line", {
      x1: L.m.l, x2: L.m.l, y1: L.m.t, y2: L.m.t + L.ih,
      stroke: INK, "stroke-width": 1
    }));
    xTicks.forEach(function (v) {
      var x = xMap(v);
      g.appendChild(el("line", {
        x1: x, x2: x, y1: L.m.t, y2: L.m.t + L.ih,
        stroke: GRID, "stroke-width": 0.75
      }));
      g.appendChild(el("line", {
        x1: x, x2: x, y1: L.m.t + L.ih, y2: L.m.t + L.ih + 5,
        stroke: INK, "stroke-width": 1
      }));
      var lab = opts.xFormat ? opts.xFormat(v) : String(v);
      g.appendChild(text(x, L.m.t + L.ih + 18, lab, {
        "text-anchor": "middle", fill: MUTE, "font-size": 10
      }));
    });
    yTicks.forEach(function (v) {
      var y = yMap(v);
      g.appendChild(el("line", {
        x1: L.m.l, x2: L.m.l + L.iw, y1: y, y2: y,
        stroke: GRID, "stroke-width": 0.75
      }));
      g.appendChild(el("line", {
        x1: L.m.l - 5, x2: L.m.l, y1: y, y2: y,
        stroke: INK, "stroke-width": 1
      }));
      var lab = opts.yFormat ? opts.yFormat(v) : String(v);
      g.appendChild(text(L.m.l - 8, y + 3.5, lab, {
        "text-anchor": "end", fill: MUTE, "font-size": 10
      }));
    });
    if (opts.xLabel) {
      g.appendChild(text(L.m.l + L.iw / 2, L.H - 6, opts.xLabel, {
        "text-anchor": "middle", "font-size": 11, fill: MUTE
      }));
    }
    if (opts.yLabel) {
      var yt = text(14, L.m.t + L.ih / 2, opts.yLabel, {
        "text-anchor": "middle", "font-size": 11, fill: MUTE,
        transform: "rotate(-90 14 " + (L.m.t + L.ih / 2) + ")"
      });
      g.appendChild(yt);
    }
  }

  function legend(L, items) {
    var g = el("g", { class: "legend" });
    var x = L.m.l + 8, y = L.m.t + 12;
    items.forEach(function (it, i) {
      var xx = x + i * 120;
      g.appendChild(el("rect", {
        x: xx, y: y - 8, width: 12, height: 12,
        fill: it.color, stroke: INK, "stroke-width": 0.5
      }));
      g.appendChild(text(xx + 16, y + 2, it.label, { "font-size": 11, fill: MUTE }));
    });
    L.svg.appendChild(g);
  }

  /** CDF of numeric samples. opts.logX for log x-axis. */
  function cdf(container, values, opts) {
    opts = opts || {};
    var vals = (values || []).slice().filter(function (v) { return v != null && !isNaN(v); }).sort(function (a, b) { return a - b; });
    if (!vals.length) { container.textContent = "No data."; return; }
    var L = layout(container, opts);
    var logX = !!opts.logX;
    var xmin = opts.xmin != null ? opts.xmin : vals[0];
    var xmax = opts.xmax != null ? opts.xmax : vals[vals.length - 1];
    if (logX) {
      xmin = Math.max(xmin, opts.floor || 1);
      xmax = Math.max(xmax, xmin * 10);
    }
    var xMap = logX
      ? function (v) {
          var a = Math.log10(Math.max(v, xmin));
          var a0 = Math.log10(xmin), a1 = Math.log10(xmax);
          return L.m.l + ((a - a0) / (a1 - a0)) * L.iw;
        }
      : function (v) { return L.m.l + ((v - xmin) / (xmax - xmin || 1)) * L.iw; };
    var yMap = function (f) { return L.m.t + (1 - f) * L.ih; };
    var xt = logX ? ticksLog(xmin, xmax) : ticksLinear(xmin, xmax, 6);
    xt = xt.filter(function (v) { return v >= xmin * 0.999 && v <= xmax * 1.001; });
    drawAxes(L, xt, [0, 0.25, 0.5, 0.75, 1], xMap, yMap, {
      xFormat: opts.xFormat || (logX ? fmtBytes : fmtNum),
      yFormat: function (v) { return Math.round(v * 100) + "%"; },
      xLabel: opts.xLabel || "",
      yLabel: opts.yLabel || "CDF"
    });
    var n = vals.length;
    var d = "";
    vals.forEach(function (v, i) {
      var x = xMap(Math.max(v, xmin));
      var y = yMap((i + 1) / n);
      d += (i ? " L " : "M ") + x.toFixed(2) + " " + y.toFixed(2);
    });
    L.svg.appendChild(el("path", {
      d: d, fill: "none", stroke: ACCENT, "stroke-width": 1.75
    }));
    var hit = el("circle", { r: 3.5, fill: ACCENT, opacity: 0 });
    var cross = el("line", { y1: L.m.t, y2: L.m.t + L.ih, stroke: MUTE, "stroke-width": 0.75, opacity: 0 });
    L.svg.appendChild(cross);
    L.svg.appendChild(hit);
    var overlay = el("rect", {
      x: L.m.l, y: L.m.t, width: L.iw, height: L.ih,
      fill: "transparent"
    });
    L.svg.appendChild(overlay);
    overlay.addEventListener("mousemove", function (ev) {
      var r = L.svg.getBoundingClientRect();
      var mx = (ev.clientX - r.left) / r.width * L.W;
      var i = 0;
      while (i < n - 1 && xMap(Math.max(vals[i], xmin)) < mx) i++;
      var v = vals[i], f = (i + 1) / n;
      var cx = xMap(Math.max(v, xmin)), cy = yMap(f);
      cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("opacity", 0.6);
      hit.setAttribute("cx", cx); hit.setAttribute("cy", cy); hit.setAttribute("opacity", 1);
      showTip(L.tip, (opts.tipFormat ? opts.tipFormat(v, f) :
        (Math.round(f * 100) + "% ≤ " + (opts.xFormat || fmtBytes)(v))),
        (cx / L.W) * r.width, (cy / L.H) * r.height, r);
    });
    overlay.addEventListener("mouseleave", function () {
      hideTip(L.tip); hit.setAttribute("opacity", 0); cross.setAttribute("opacity", 0);
    });
  }

  /**
   * Grouped bar chart.
   * categories: string[]
   * series: [{label, color?, values: number[], lo?: number[], hi?: number[]}]
   */
  function bars(container, categories, series, opts) {
    opts = opts || {};
    categories = categories || [];
    series = series || [];
    if (!categories.length || !series.length) { container.textContent = "No data."; return; }
    var L = layout(container, opts);
    var all = [];
    series.forEach(function (s) {
      (s.values || []).forEach(function (v, i) {
        all.push(v);
        if (s.hi && s.hi[i] != null) all.push(s.hi[i]);
      });
    });
    var ymin = opts.ymin != null ? opts.ymin : 0;
    var ymax = opts.ymax != null ? opts.ymax : Math.max.apply(null, all.concat([1]));
    var logY = !!opts.logY;
    if (logY) {
      ymin = Math.max(opts.ymin != null ? opts.ymin : Math.min.apply(null, all.filter(function (v) { return v > 0; })), opts.floor || 1);
      ymax = Math.max(ymax, ymin * 10);
    }
    var yMap = logY
      ? function (v) {
          var a = Math.log10(Math.max(v, ymin));
          var a0 = Math.log10(ymin), a1 = Math.log10(ymax);
          return L.m.t + (1 - (a - a0) / (a1 - a0)) * L.ih;
        }
      : function (v) { return L.m.t + (1 - (v - ymin) / (ymax - ymin || 1)) * L.ih; };
    var yt = logY ? ticksLog(ymin, ymax) : ticksLinear(ymin, ymax, 5);
    yt = yt.filter(function (v) { return v >= ymin * 0.999 && v <= ymax * 1.001; });
    drawAxes(L, [], yt, function () { return 0; }, yMap, {
      yFormat: opts.yFormat || (logY ? fmtBytes : fmtNum),
      yLabel: opts.yLabel || "",
      xLabel: opts.xLabel || ""
    });
    // x baseline already drawn; add category labels and bars
    var g = el("g", { class: "bars" });
    L.svg.appendChild(g);
    var nCat = categories.length, nSer = series.length;
    var slot = L.iw / nCat;
    var barW = Math.min(28, (slot * 0.7) / nSer);
    var colors = series.map(function (s, i) {
      return s.color || (i === 0 ? FILL_A : i === 1 ? FILL_B : MUTE);
    });
    categories.forEach(function (cat, ci) {
      var cx = L.m.l + slot * (ci + 0.5);
      g.appendChild(text(cx, L.m.t + L.ih + 16, cat, {
        "text-anchor": "middle", "font-size": 10, fill: MUTE
      }));
      series.forEach(function (s, si) {
        var v = s.values[ci];
        if (v == null || isNaN(v)) return;
        var x = cx - (nSer * barW) / 2 + si * barW;
        var y0 = yMap(logY ? ymin : ymin);
        var y1 = yMap(Math.max(v, logY ? ymin : ymin));
        var top = Math.min(y0, y1), h = Math.abs(y0 - y1);
        var rect = el("rect", {
          x: x, y: top, width: barW - 2, height: Math.max(h, 0.5),
          fill: colors[si], stroke: INK, "stroke-width": 0.5
        });
        g.appendChild(rect);
        if (s.lo && s.hi && s.lo[ci] != null && s.hi[ci] != null) {
          var yLo = yMap(Math.max(s.lo[ci], logY ? ymin : s.lo[ci]));
          var yHi = yMap(Math.max(s.hi[ci], logY ? ymin : s.hi[ci]));
          var mx = x + (barW - 2) / 2;
          g.appendChild(el("line", {
            x1: mx, x2: mx, y1: yHi, y2: yLo,
            stroke: INK, "stroke-width": 1
          }));
          g.appendChild(el("line", {
            x1: mx - 4, x2: mx + 4, y1: yHi, y2: yHi, stroke: INK, "stroke-width": 1
          }));
          g.appendChild(el("line", {
            x1: mx - 4, x2: mx + 4, y1: yLo, y2: yLo, stroke: INK, "stroke-width": 1
          }));
        }
        rect.addEventListener("mousemove", function (ev) {
          var r = L.svg.getBoundingClientRect();
          var html = "<b>" + cat + "</b> · " + s.label + "<br>" +
            (opts.tipFormat ? opts.tipFormat(v, s, cat) : (opts.yFormat || fmtNum)(v));
          if (s.lo && s.hi && s.lo[ci] != null) {
            html += "<br>95% CI: " + (opts.yFormat || fmtNum)(s.lo[ci]) +
              " – " + (opts.yFormat || fmtNum)(s.hi[ci]);
          }
          showTip(L.tip, html, ev.clientX - r.left, ev.clientY - r.top, r);
        });
        rect.addEventListener("mouseleave", function () { hideTip(L.tip); });
      });
    });
    legend(L, series.map(function (s, i) {
      return { label: s.label, color: colors[i] };
    }));
  }

  /**
   * Line chart with optional CI band and markers.
   * series: [{label, color?, x: number[], y: number[], lo?: number[], hi?: number[]}]
   */
  function lines(container, series, opts) {
    opts = opts || {};
    series = (series || []).filter(function (s) { return s && s.x && s.y && s.x.length; });
    if (!series.length) { container.textContent = "No data."; return; }
    var L = layout(container, opts);
    var xs = [], ys = [];
    series.forEach(function (s) {
      s.x.forEach(function (v) { xs.push(v); });
      s.y.forEach(function (v) { ys.push(v); });
      (s.lo || []).forEach(function (v) { if (v != null) ys.push(v); });
      (s.hi || []).forEach(function (v) { if (v != null) ys.push(v); });
    });
    var xmin = opts.xmin != null ? opts.xmin : Math.min.apply(null, xs);
    var xmax = opts.xmax != null ? opts.xmax : Math.max.apply(null, xs);
    var ymin = opts.ymin != null ? opts.ymin : Math.min.apply(null, ys.concat([0]));
    var ymax = opts.ymax != null ? opts.ymax : Math.max.apply(null, ys.concat([1]));
    if (ymax === ymin) ymax = ymin + 1;
    var xMap = function (v) { return L.m.l + ((v - xmin) / (xmax - xmin || 1)) * L.iw; };
    var yMap = function (v) { return L.m.t + (1 - (v - ymin) / (ymax - ymin || 1)) * L.ih; };
    var xt = opts.xTicks || ticksLinear(xmin, xmax, 6);
    var yt = opts.yTicks || ticksLinear(ymin, ymax, 5);
    drawAxes(L, xt, yt, xMap, yMap, {
      xFormat: opts.xFormat || fmtNum,
      yFormat: opts.yFormat || fmtPct,
      xLabel: opts.xLabel || "",
      yLabel: opts.yLabel || ""
    });
    var colors = series.map(function (s, i) {
      return s.color || (i === 0 ? ACCENT : FILL_A);
    });
    series.forEach(function (s, si) {
      var g = el("g", { class: "series" });
      L.svg.appendChild(g);
      if (s.lo && s.hi) {
        var band = "";
        for (var i = 0; i < s.x.length; i++) {
          band += (i ? " L " : "M ") + xMap(s.x[i]).toFixed(2) + " " + yMap(s.hi[i]).toFixed(2);
        }
        for (var j = s.x.length - 1; j >= 0; j--) {
          band += " L " + xMap(s.x[j]).toFixed(2) + " " + yMap(s.lo[j]).toFixed(2);
        }
        band += " Z";
        g.appendChild(el("path", {
          d: band, fill: s.band || BAND, stroke: "none"
        }));
      }
      var d = "";
      s.x.forEach(function (xv, i) {
        d += (i ? " L " : "M ") + xMap(xv).toFixed(2) + " " + yMap(s.y[i]).toFixed(2);
      });
      g.appendChild(el("path", {
        d: d, fill: "none", stroke: colors[si], "stroke-width": 1.75
      }));
      s.x.forEach(function (xv, i) {
        var c = el("circle", {
          cx: xMap(xv), cy: yMap(s.y[i]), r: 3.2,
          fill: "#fff", stroke: colors[si], "stroke-width": 1.5
        });
        g.appendChild(c);
        c.addEventListener("mousemove", function (ev) {
          var r = L.svg.getBoundingClientRect();
          var html = "<b>" + s.label + "</b><br>" +
            (opts.xLabel || "x") + "=" + (opts.xFormat || fmtNum)(xv) + "<br>" +
            (opts.tipFormat ? opts.tipFormat(s.y[i], s, xv) : (opts.yFormat || fmtPct)(s.y[i]));
          if (s.lo && s.hi) {
            html += "<br>95% CI: " + (opts.yFormat || fmtPct)(s.lo[i]) +
              " – " + (opts.yFormat || fmtPct)(s.hi[i]);
          }
          showTip(L.tip, html, ev.clientX - r.left, ev.clientY - r.top, r);
        });
        c.addEventListener("mouseleave", function () { hideTip(L.tip); });
      });
    });
    legend(L, series.map(function (s, i) {
      return { label: s.label, color: colors[i] };
    }));
  }

  /**
   * Stacked bar chart.
   * categories: string[]
   * stacks: [{label, color?, values: number[]}]
   */
  function stackedBars(container, categories, stacks, opts) {
    opts = opts || {};
    categories = categories || [];
    stacks = stacks || [];
    if (!categories.length || !stacks.length) { container.textContent = "No data."; return; }
    var L = layout(container, Object.assign({ margin: { l: 52, r: 16, t: 28, b: 46 } }, opts));
    var totals = categories.map(function (_, i) {
      return stacks.reduce(function (a, s) { return a + (s.values[i] || 0); }, 0);
    });
    var ymax = opts.ymax != null ? opts.ymax : Math.max.apply(null, totals.concat([1]));
    var yMap = function (v) { return L.m.t + (1 - v / (ymax || 1)) * L.ih; };
    var yt = ticksLinear(0, ymax, 5);
    drawAxes(L, [], yt, function () { return 0; }, yMap, {
      yFormat: opts.yFormat || fmtNum,
      yLabel: opts.yLabel || "",
      xLabel: opts.xLabel || ""
    });
    var g = el("g", { class: "stacked" });
    L.svg.appendChild(g);
    var slot = L.iw / categories.length;
    var barW = Math.min(48, slot * 0.55);
    var palette = [FILL_A, ACCENT, "#777777", "#aaaaaa", "#555555", "#999999"];
    categories.forEach(function (cat, ci) {
      var cx = L.m.l + slot * (ci + 0.5);
      var x = cx - barW / 2;
      var acc = 0;
      g.appendChild(text(cx, L.m.t + L.ih + 16, cat, {
        "text-anchor": "middle", "font-size": 10, fill: MUTE
      }));
      stacks.forEach(function (s, si) {
        var v = s.values[ci] || 0;
        if (!v) return;
        var y1 = yMap(acc + v), y0 = yMap(acc);
        var rect = el("rect", {
          x: x, y: y1, width: barW, height: Math.max(y0 - y1, 0.5),
          fill: s.color || palette[si % palette.length],
          stroke: INK, "stroke-width": 0.4
        });
        g.appendChild(rect);
        rect.addEventListener("mousemove", function (ev) {
          var r = L.svg.getBoundingClientRect();
          showTip(L.tip, "<b>" + cat + "</b> · " + s.label + "<br>" +
            (opts.tipFormat ? opts.tipFormat(v, s, cat) : fmtNum(v, 0)),
            ev.clientX - r.left, ev.clientY - r.top, r);
        });
        rect.addEventListener("mouseleave", function () { hideTip(L.tip); });
        acc += v;
      });
    });
    legend(L, stacks.map(function (s, i) {
      return { label: s.label, color: s.color || palette[i % palette.length] };
    }));
  }

  root.Plots = {
    cdf: cdf,
    bars: bars,
    lines: lines,
    stackedBars: stackedBars,
    fmtBytes: fmtBytes,
    fmtNum: fmtNum,
    fmtPct: fmtPct,
    ACCENT: ACCENT
  };
})(typeof window !== "undefined" ? window : this);
