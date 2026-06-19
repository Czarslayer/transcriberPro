/* ============================================================================
   Liquid Glass — real edge refraction (no behavior, visual only)
   Approach from the WWDC-25 "Liquid Glass in the browser" technique:
     convex squircle surface  ->  Snell's law (n=1.5)  ->  displacement field
     baked into an RGBA image  ->  SVG <feDisplacementMap>  ->  backdrop-filter.
   Chromium only (SVG filter as backdrop-filter). Elsewhere the CSS frosted
   fallback in styles.css stays in place.
   Targets: .liquid (markup) and .job (created by app.js — untouched).
============================================================================ */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const supportsURLBackdrop =
    !!(window.CSS && CSS.supports) &&
    (CSS.supports("backdrop-filter", 'url("#a")') ||
      CSS.supports("-webkit-backdrop-filter", 'url("#a")'));
  if (!supportsURLBackdrop) return; // keep frosted CSS fallback

  // hidden <svg> that holds every generated <filter>
  let defs = document.getElementById("liquid-glass-defs");
  if (!defs) {
    defs = document.createElementNS(NS, "svg");
    defs.id = "liquid-glass-defs";
    defs.setAttribute("aria-hidden", "true");
    defs.style.cssText =
      "position:absolute;width:0;height:0;overflow:hidden;pointer-events:none";
    (document.body || document.documentElement).appendChild(defs);
  }

  /* --- refraction magnitude vs. distance-from-edge (normalized 0..1) ------ */
  // convex squircle height  h(x) = (1 - (1-x)^4)^(1/4),  x: 0 edge -> 1 flat
  // slope -> angle of incidence -> Snell (air 1.0 -> glass 1.5) -> lateral shift
  const N2 = 1.5, SAMPLES = 320, SLOPE_CAP = 8;
  const LUT = new Float32Array(SAMPLES);
  (function buildLUT() {
    const h = (x) => {
      const u = 1 - Math.min(1, Math.max(0, x));
      return Math.pow(1 - Math.pow(u, 4), 0.25);
    };
    const tmp = new Float32Array(SAMPLES);
    let max = 0;
    for (let i = 0; i < SAMPLES; i++) {
      const t = i / (SAMPLES - 1), e = 1e-3;
      let slope = Math.abs((h(t + e) - h(t - e)) / (2 * e));
      slope = Math.min(SLOPE_CAP, slope);
      const th1 = Math.atan(slope);
      const th2 = Math.asin(Math.min(1, Math.sin(th1) / N2));
      const d = Math.tan(th1) - Math.tan(th2); // ∝ lateral displacement
      tmp[i] = d; if (d > max) max = d;
    }
    for (let i = 0; i < SAMPLES; i++) LUT[i] = max ? tmp[i] / max : 0;
  })();
  function mag(t) {
    if (t <= 0) return LUT[0];
    if (t >= 1) return 0;
    const f = t * (SAMPLES - 1), i = f | 0, fr = f - i;
    return LUT[i] * (1 - fr) + LUT[i + 1] * fr;
  }

  // signed distance to a rounded rectangle (neg inside)
  function sdf(px, py, hw, hh, r) {
    const qx = Math.abs(px) - (hw - r), qy = Math.abs(py) - (hh - r);
    const ax = Math.max(qx, 0), ay = Math.max(qy, 0);
    return Math.hypot(ax, ay) + Math.min(Math.max(qx, qy), 0) - r;
  }

  /* --- bake the displacement map image (cached by geometry) --------------- */
  const mapCache = new Map();
  function makeMap(W, H, r, bezel) {
    const key = W + "_" + H + "_" + r + "_" + bezel;
    if (mapCache.has(key)) return mapCache.get(key);
    const cv = document.createElement("canvas");
    cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d");
    const img = ctx.createImageData(W, H), data = img.data;
    const hw = W / 2, hh = H / 2, rad = Math.min(r, hw, hh), step = 1;
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const px = x + 0.5 - hw, py = y + 0.5 - hh;
        const o = (y * W + x) * 4;
        const dC = sdf(px, py, hw, hh, rad);
        const dist = -dC;
        if (dC >= 0 || dist >= bezel) {
          data[o] = 128; data[o + 1] = 128; data[o + 2] = 128; data[o + 3] = 255;
          continue;
        }
        // outward normal = grad(sdf); refraction samples outward at the rim
        const gx = sdf(px + step, py, hw, hh, rad) - sdf(px - step, py, hw, hh, rad);
        const gy = sdf(px, py + step, hw, hh, rad) - sdf(px, py - step, hw, hh, rad);
        const gl = Math.hypot(gx, gy) || 1;
        const m = mag(dist / bezel);
        const dx = (gx / gl) * m, dy = (gy / gl) * m;
        data[o]     = Math.max(0, Math.min(255, Math.round(128 + dx * 127)));
        data[o + 1] = Math.max(0, Math.min(255, Math.round(128 + dy * 127)));
        data[o + 2] = 128; data[o + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    const url = cv.toDataURL("image/png");
    mapCache.set(key, url);
    return url;
  }

  /* --- shared filters, keyed by full geometry (reused across elements) ---- */
  const filterIds = new Set();

  // one displacement pass + single-channel isolation (used for chromatic split)
  function dispPass(passScale, result) {
    const dm = document.createElementNS(NS, "feDisplacementMap");
    dm.setAttribute("in", "SourceGraphic");
    dm.setAttribute("in2", "map");
    dm.setAttribute("scale", passScale);
    dm.setAttribute("xChannelSelector", "R");
    dm.setAttribute("yChannelSelector", "G");
    dm.setAttribute("result", result);
    return dm;
  }
  function isolateChannel(inResult, row, result) {
    // row: 0=R, 1=G, 2=B — keep only that channel, preserve alpha
    const m = ["0 0 0 0 0", "0 0 0 0 0", "0 0 0 0 0", "0 0 0 1 0"];
    const one = ["1 0 0 0 0", "0 1 0 0 0", "0 0 1 0 0"][row];
    m[row] = one;
    const cm = document.createElementNS(NS, "feColorMatrix");
    cm.setAttribute("in", inResult);
    cm.setAttribute("type", "matrix");
    cm.setAttribute("values", m.join(" "));
    cm.setAttribute("result", result);
    return cm;
  }
  function blend(a, b, result) {
    const fb = document.createElementNS(NS, "feBlend");
    fb.setAttribute("in", a);
    fb.setAttribute("in2", b);
    fb.setAttribute("mode", "screen");
    fb.setAttribute("result", result);
    return fb;
  }

  function ensureFilter(id, W, H, mapUrl, scale, sat, blur, chroma) {
    if (filterIds.has(id)) return;
    const f = document.createElementNS(NS, "filter");
    f.setAttribute("id", id);
    f.setAttribute("filterUnits", "userSpaceOnUse");
    f.setAttribute("color-interpolation-filters", "sRGB");
    f.setAttribute("x", "0"); f.setAttribute("y", "0");
    f.setAttribute("width", W); f.setAttribute("height", H);

    const fe = document.createElementNS(NS, "feImage");
    fe.setAttribute("x", "0"); fe.setAttribute("y", "0");
    fe.setAttribute("width", W); fe.setAttribute("height", H);
    fe.setAttribute("preserveAspectRatio", "none");
    fe.setAttribute("result", "map");
    fe.setAttributeNS("http://www.w3.org/1999/xlink", "xlink:href", mapUrl);
    fe.setAttribute("href", mapUrl);
    f.appendChild(fe);

    if (chroma) {
      // prism dispersion: displace R/G/B by slightly different magnitudes, then
      // recombine. ~6% spread reads as a subtle rainbow fringe at the rim.
      f.appendChild(dispPass(scale,         "dR"));
      f.appendChild(isolateChannel("dR", 0, "rO"));
      f.appendChild(dispPass(scale * 1.06,  "dG"));
      f.appendChild(isolateChannel("dG", 1, "gO"));
      f.appendChild(dispPass(scale * 1.03,  "dB"));
      f.appendChild(isolateChannel("dB", 2, "bO"));
      f.appendChild(blend("rO", "gO", "rg"));
      f.appendChild(blend("rg", "bO", "disp"));
    } else {
      f.appendChild(dispPass(scale, "disp"));
    }

    const cm = document.createElementNS(NS, "feColorMatrix");
    cm.setAttribute("in", "disp");
    cm.setAttribute("type", "saturate");
    cm.setAttribute("values", sat);
    cm.setAttribute("result", "sat");

    const gb = document.createElementNS(NS, "feGaussianBlur");
    gb.setAttribute("in", "sat");
    gb.setAttribute("stdDeviation", blur);

    f.append(cm, gb);
    defs.appendChild(f);
    filterIds.add(id);
  }

  function apply(el) {
    const rect = el.getBoundingClientRect();
    const W = Math.round(rect.width), H = Math.round(rect.height);
    if (W < 12 || H < 12) return;
    const cs = getComputedStyle(el);
    let r = Math.round(Math.min(parseFloat(cs.borderTopLeftRadius) || 0, W / 2, H / 2));
    const small = Math.min(W, H);
    const scale = Math.round(+el.dataset.liquidScale || Math.min(88, Math.max(36, small * 0.85)));
    const blur  = (+el.dataset.liquidBlur  || 0.8);
    const sat   = (+el.dataset.liquidSat   || 1.85);
    let bezel = Math.round(+el.dataset.liquidBezel || Math.min(small * 0.85, r * 3 + 26));
    bezel = Math.max(8, bezel);
    // chromatic aberration: opt-in per element (hero surfaces only — 3× GPU cost)
    const chroma = el.dataset.liquidChroma !== undefined && el.dataset.liquidChroma !== "0";

    const mapUrl = makeMap(W, H, r, bezel);
    const id = "lg_" + [W, H, r, bezel, scale, Math.round(blur * 10), Math.round(sat * 10), chroma ? "c" : "0"].join("_");
    ensureFilter(id, W, H, mapUrl, scale, sat, blur, chroma);
    const val = "url(#" + id + ")";
    el.style.backdropFilter = val;
    el.style.webkitBackdropFilter = val;
  }

  const SELECTOR = ".liquid, .job";
  function applyAll() {
    document.querySelectorAll(SELECTOR).forEach(apply);
  }

  const run = () => requestAnimationFrame(applyAll);
  if (document.readyState !== "loading") run();
  else document.addEventListener("DOMContentLoaded", run);
  window.addEventListener("load", run);

  // fonts can shift sizes — re-bake once they settle
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(applyAll);

  let rz;
  window.addEventListener("resize", () => {
    clearTimeout(rz);
    rz = setTimeout(applyAll, 160);
  });

  // app.js rebuilds job cards on every poll — re-apply (cached, cheap) to new ones
  const jobs = document.getElementById("jobs");
  if (jobs) {
    const mo = new MutationObserver((muts) => {
      muts.forEach((m) =>
        m.addedNodes.forEach((n) => {
          if (n.nodeType === 1 && n.classList && n.classList.contains("job")) apply(n);
        })
      );
    });
    mo.observe(jobs, { childList: true });
  }
})();
