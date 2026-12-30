/* NARNA visual kit: plays a drawn animation or shows a 3D model, and saves it as MP4, GIF, or STL on the device.
   The page gives only the drawing. The player, the edit fields, and the encoders are here, so that they work the same in every app.
   Nothing is uploaded. This text is written inside a script element: never put a closing script tag or an HTML comment in it. */
(function () {
  "use strict";
  if (window.kit) return;
  var CDN = "https://cdn.jsdelivr.net/npm/";
  var THREE_AT = CDN + "three@0.188.0/";
  var map = document.createElement("script");
  map.type = "importmap";
  map.textContent = JSON.stringify({ imports: {
    "three": THREE_AT + "build/three.module.js",
    "three/addons/": THREE_AT + "examples/jsm/",
    "three-mesh-bvh": CDN + "three-mesh-bvh@0.10.1/build/index.module.js",
    "three-bvh-csg": CDN + "three-bvh-csg@0.0.19/build/index.module.js"
  } });
  document.head.appendChild(map);
  var fontLink = document.createElement("link");
  fontLink.rel = "stylesheet";
  fontLink.href = "https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;600;800&display=swap";
  document.head.appendChild(fontLink);
  var FONT = '"Be Vietnam Pro",system-ui,-apple-system,"Segoe UI",sans-serif';

  var english = /^en/i.test(document.documentElement.lang || navigator.language || "vi");
  var T = english ? {
    play: "Play", pause: "Pause", time: "Time", edit: "Edit", mp4: "Save MP4 video", gif: "Save GIF", stl: "Save STL for 3D printing",
    making: "Making the file", cancel: "Cancel", again: "Save again", saved: "The file is ready: ", failed: "The file was not made. ", stopped: "Cancelled.",
    broken: "This drawing has an error: ", loading: "Loading…", load: "A part of this page did not load. Check the network, then reload.",
    noVideo: "This browser cannot make a video. Open the link in Chrome, Edge, or Safari, or save a GIF.",
    codec: "This browser made a video that some apps cannot open. For Facebook, TikTok, or Zalo, open the link in Chrome, Edge, or Safari.",
    noWebgl: "This device cannot show 3D. Try another browser.", size: "Size", empty: "The model is empty.", gaps: "The model still has small gaps. Most print programs close them, but check the preview there before printing.", photo: "Choose a photo", badPhoto: "That photo cannot be opened."
  } : {
    play: "Phát", pause: "Dừng", time: "Thời điểm", edit: "Chỉnh sửa", mp4: "Tải video MP4", gif: "Tải ảnh GIF", stl: "Tải STL để in 3D",
    making: "Đang tạo tệp", cancel: "Hủy", again: "Lưu lại", saved: "Đã xong: ", failed: "Chưa tạo được tệp. ", stopped: "Đã hủy.",
    broken: "Hình này bị lỗi: ", loading: "Đang tải…", load: "Một phần của trang chưa tải được. Bạn kiểm tra mạng rồi tải lại trang nhé.",
    noVideo: "Trình duyệt này không tạo được video. Bạn mở link bằng Chrome, Edge hoặc Safari, hoặc tải ảnh GIF.",
    codec: "Video này có thể không mở được ở một số ứng dụng. Để đăng Facebook, TikTok hay Zalo, bạn mở link bằng Chrome, Edge hoặc Safari rồi tải lại.",
    noWebgl: "Máy này không hiển thị được 3D. Bạn thử trình duyệt khác nhé.", size: "Kích thước", empty: "Mô hình đang trống.", gaps: "Mô hình còn vài khe hở nhỏ. Phần mềm in thường tự vá được, nhưng bạn xem trước ở đó rồi hãy in nhé.", photo: "Chọn ảnh", badPhoto: "Không mở được ảnh này."
  };

  var CSS = ".nk{display:flex;flex-direction:column;height:100vh;height:100dvh;font:15px/1.4 " + FONT + ";color:#18181b;background:#f4f4f5}" +
    ".nk *{box-sizing:border-box}.nk-stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;padding:10px;overflow:hidden}" +
    ".nk-stage canvas{display:block;border-radius:10px;box-shadow:0 1px 10px rgba(0,0,0,.18);touch-action:none}" +
    ".nk-bar{padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:#fff;border-top:1px solid #e4e4e7;max-height:52vh;overflow:auto}" +
    ".nk-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}.nk-row:first-child{margin-top:0}.nk-row input[type=range]{flex:1;min-width:90px}" +
    ".nk button{min-height:40px;padding:8px 14px;border:1px solid #d4d4d8;border-radius:9px;background:#fff;color:#18181b;font:inherit;font-weight:600;cursor:pointer}" +
    ".nk button.main{background:#0e7490;border-color:#0e7490;color:#fff}.nk button:disabled{opacity:.5;cursor:default}" +
    ".nk :focus-visible{outline:2px solid #0e7490;outline-offset:2px}.nk summary{cursor:pointer;font-weight:600;padding:8px 0}" +
    ".nk label{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;margin:6px 0}.nk label span{min-width:110px}.nk label output{min-width:52px;text-align:right}" +
    ".nk input[type=text],.nk textarea,.nk select{flex:1;min-width:160px;min-height:38px;padding:7px 9px;border:1px solid #d4d4d8;border-radius:8px;font:inherit;color:inherit;background:#fff}" +
    ".nk label input[type=range]{flex:1;min-width:120px}.nk-note{margin:8px 0 0;font-size:14px;overflow-wrap:anywhere}.nk-note:empty{display:none}.nk [hidden]{display:none!important}" +
    "@media(max-width:480px){.nk-row button{flex:1}}";

  function el(tag, props, parent) { var n = document.createElement(tag); Object.assign(n, props || {}); if (parent) parent.appendChild(n); return n; }
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function mix(a, b, p) { return a + (b - a) * p; }
  function pause(ms) { return new Promise(function (ok) { setTimeout(ok, ms || 0); }); }
  function number(v, usual, low, high) { v = Number(v); return clamp(isFinite(v) && v > 0 ? v : usual, low, high); }
  var ready = new Promise(function (ok) { if (document.body) ok(); else document.addEventListener("DOMContentLoaded", ok); });
  var scripts = {};
  function script(src) {
    return scripts[src] || (scripts[src] = new Promise(function (ok, no) {
      el("script", { src: src, onload: ok, onerror: function () { delete scripts[src]; no(new Error(T.load)); } }, document.head);
    }));
  }
  function bring(name) { return import(name).catch(function () { throw new Error(T.load); }); }

  var EASE = {
    linear: function (x) { return x; }, in: function (x) { return x * x * x; }, out: function (x) { return 1 - Math.pow(1 - x, 3); },
    inout: function (x) { return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; },
    back: function (x) { return x === 0 ? 0 : 1 + 2.70158 * Math.pow(x - 1, 3) + 1.70158 * Math.pow(x - 1, 2); },
    bounce: function (x) { var n = 7.5625, d = 2.75; return x < 1 / d ? n * x * x : x < 2 / d ? n * (x -= 1.5 / d) * x + 0.75 : x < 2.5 / d ? n * (x -= 2.25 / d) * x + 0.9375 : n * (x -= 2.625 / d) * x + 0.984375; }
  };

  // What the drawing gets beside the canvas. The same time always gives the same picture, so the saved file matches the screen.
  function helpers(state) {
    return {
      mix: mix, clamp: clamp,
      // 0 before start, 1 after end, eased in between.
      p: function (start, end, ease) { var x = clamp((state.t - start) / Math.max(1e-6, end - start), 0, 1); return (EASE[ease] || EASE.out)(x); },
      // A fixed number from 0 to 1 for each n.
      random: function (n) { var x = Math.sin((n + 1) * 127.1) * 43758.5453; return x - Math.floor(x); }
    };
  }

  function wrap(c, text, width) {
    var lines = [];
    String(text).split("\n").forEach(function (part) {
      var line = "";
      part.split(/\s+/).forEach(function (word) {
        var next = line ? line + " " + word : word;
        if (line && c.measureText(next).width > width) { lines.push(line); line = word; } else line = next;
      });
      lines.push(line);
    });
    return lines;
  }

  function drawing(c, w, h) {
    return {
      // y is the top of the text. Long text wraps, then shrinks, so it never leaves the picture. Gives back the height used.
      text: function (text, x, y, o) {
        o = o || {};
        text = String(text == null ? "" : text);
        if (!text) return 0;
        var align = o.align || "center", edge = w * 0.05, size = o.size || w * 0.06, lines;
        var room = align === "center" ? 2 * Math.min(x, w - x) - 2 * edge : align === "right" ? x - edge : w - x - edge;
        var width = Math.max(20, Math.min(o.width || Infinity, room > 40 ? room : w - 2 * edge));
        var most = o.lines || 6;
        c.save();
        for (var i = 0; i < 24; i++) {
          c.font = (o.weight || 600) + " " + size + "px " + (o.font ? o.font + "," : "") + FONT;
          lines = wrap(c, text, width);
          var widest = Math.max.apply(null, lines.map(function (l) { return c.measureText(l).width; }));
          if (lines.length <= most && widest <= width) break;
          size *= 0.92;
        }
        var step = size * (o.line || 1.25);
        c.textAlign = align; c.textBaseline = "middle"; c.fillStyle = o.color || "#18181b";
        lines.forEach(function (l, n) { c.fillText(l, x, y + step * (n + 0.5)); });
        c.restore();
        return step * lines.length;
      },
      box: function (x, y, bw, bh, color, radius) {
        c.save(); c.fillStyle = color; c.beginPath(); c.roundRect(x, y, Math.max(0, bw), Math.max(0, bh), Math.min(radius || 0, Math.max(0, bw) / 2, Math.max(0, bh) / 2)); c.fill(); c.restore();
      },
      // Fills the box with the photo and cuts what is over. Without a photo it draws a plain card.
      photo: function (image, x, y, bw, bh, radius) {
        if (bw <= 0 || bh <= 0) return;
        c.save(); c.beginPath(); c.roundRect(x, y, bw, bh, Math.min(radius || 0, bw / 2, bh / 2)); c.clip();
        if (image && image.width) {
          var s = Math.max(bw / image.width, bh / image.height);
          c.drawImage(image, x + (bw - image.width * s) / 2, y + (bh - image.height * s) / 2, image.width * s, image.height * s);
        } else { c.fillStyle = "rgba(120,120,130,.25)"; c.fillRect(x, y, bw, bh); }
        c.restore();
      }
    };
  }

  function fileName(name, ext) {
    var base = String(name || document.title || "narna").replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 60) || "narna";
    return base + "." + ext;
  }
  async function save(blob, name) {
    // In a shared app the page around it saves the file, because the app's own frame may not.
    if (window.narna && typeof window.narna.save === "function") return window.narna.save(blob, name);
    var url = URL.createObjectURL(blob), a = el("a", { href: url, download: name }, document.body);
    a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
  }

  // ---------------------------------------------------------------- files

  var CODECS = [["avc", "avc1.640028"], ["avc", "avc1.640033"], ["avc", "avc1.4d0028"], ["avc", "avc1.42e028"], ["vp9", "vp09.00.40.08"], ["av1", "av01.0.08M.08"]];

  async function mp4(show, w, h, fps, seconds, step) {
    if (typeof VideoEncoder === "undefined") throw new Error(T.noVideo);
    await script(CDN + "mp4-muxer@5.2.2/build/mp4-muxer.js");
    var frames = Math.max(1, Math.round(seconds * fps)), last = null;
    for (var n = 0; n < CODECS.length; n++) {
      var config = { codec: CODECS[n][1], width: w, height: h, framerate: fps, bitrate: Math.round(clamp(w * h * fps * 0.13, 1.5e6, 14e6)) };
      try { if (!(await VideoEncoder.isConfigSupported(config)).supported) continue; } catch (e) { continue; }
      var target = new Mp4Muxer.ArrayBufferTarget(), bad = null;
      var muxer = new Mp4Muxer.Muxer({ target: target, video: { codec: CODECS[n][0], width: w, height: h, frameRate: fps }, fastStart: "in-memory" });
      var encoder = new VideoEncoder({ output: function (chunk, meta) { muxer.addVideoChunk(chunk, meta); }, error: function (e) { bad = e; } });
      try {
        encoder.configure(config);
        for (var i = 0; i < frames; i++) {
          step(i / frames);
          var frame = new VideoFrame(show(i / fps), { timestamp: Math.round(i * 1e6 / fps), duration: Math.round(1e6 / fps) });
          try { encoder.encode(frame, { keyFrame: i % (fps * 2) === 0 }); } finally { frame.close(); }
          do { await pause(); } while (!bad && encoder.encodeQueueSize > 4);
          if (bad) throw bad;
        }
        await encoder.flush();
        if (bad) throw bad;
        muxer.finalize();
        return { blob: new Blob([target.buffer], { type: "video/mp4" }), ext: "mp4", note: CODECS[n][0] === "avc" ? "" : T.codec };
      } catch (e) {
        if (e && (e.cancelled || e.drawing)) throw e;
        last = e; // Some devices say that they support a codec and then fail. Try the next one.
      } finally { if (encoder.state !== "closed") encoder.close(); }
    }
    if (last && window.console) console.warn("kit: video encoder", last);
    throw new Error(T.noVideo);
  }

  async function gif(show, w, h, seconds, step) {
    var lib = await bring(CDN + "gifenc@1.0.3/dist/gifenc.esm.js");
    var scale = Math.min(1, 600 / Math.max(w, h)), gw = Math.round(w * scale), gh = Math.round(h * scale);
    var small = el("canvas", { width: gw, height: gh }), c = small.getContext("2d", { willReadFrequently: true });
    // GIF time runs in hundredths of a second.
    var delay = 80, frames = Math.max(1, Math.round(seconds * 1000 / delay)), out = lib.GIFEncoder();
    c.imageSmoothingQuality = "high";
    for (var i = 0; i < frames; i++) {
      step(i / frames);
      c.fillStyle = "#fff"; c.fillRect(0, 0, gw, gh);
      c.drawImage(show(i * delay / 1000), 0, 0, gw, gh);
      var data = c.getImageData(0, 0, gw, gh).data, palette = lib.quantize(data, 256);
      out.writeFrame(lib.applyPalette(data, palette), gw, gh, { palette: palette, delay: delay });
      await pause();
    }
    out.finish();
    return { blob: new Blob([out.bytes()], { type: "image/gif" }), ext: "gif", note: "" };
  }

  // Cutting leaves corners that sit in the middle of a neighbour's edge. A printer reads those as gaps, so such an edge is split there.
  // Takes nine numbers for each triangle and gives back the same shape as [corner, corner, corner] triangles that share their corners.
  function closedAt(points, eps) {
    var grid = new Map(), at = [], faces = [], i;
    function corner(x, y, z) {
      var gx = Math.floor(x / eps), gy = Math.floor(y / eps), gz = Math.floor(z / eps), a, b, c, seen;
      for (a = -1; a < 2; a++) for (b = -1; b < 2; b++) for (c = -1; c < 2; c++) {
        seen = grid.get((gx + a) + "," + (gy + b) + "," + (gz + c));
        if (seen !== undefined && Math.hypot(at[seen][0] - x, at[seen][1] - y, at[seen][2] - z) <= eps) return seen;
      }
      grid.set(gx + "," + gy + "," + gz, at.length);
      return at.push([x, y, z]) - 1;
    }
    for (i = 0; i < points.length; i += 9) {
      var f = [corner(points[i], points[i + 1], points[i + 2]), corner(points[i + 3], points[i + 4], points[i + 5]), corner(points[i + 6], points[i + 7], points[i + 8])];
      if (f[0] !== f[1] && f[1] !== f[2] && f[0] !== f[2]) faces.push(f);
    }
    var gaps = 0;
    for (var round = 0; round < 12; round++) {
      var edges = new Map(), open = new Set(), next = [], split = 0;
      faces.forEach(function (f) { for (var e = 0; e < 3; e++) { var name = f[e] + "," + f[(e + 1) % 3]; edges.set(name, (edges.get(name) || 0) + 1); } });
      var alone = function (a, b) { return (edges.get(a + "," + b) || 0) > (edges.get(b + "," + a) || 0); };
      gaps = 0;
      faces.forEach(function (f) { for (var e = 0; e < 3; e++) if (alone(f[e], f[(e + 1) % 3])) { open.add(f[e]); open.add(f[(e + 1) % 3]); gaps++; } });
      // A very large model would hold the page up for long.
      if (!open.size || open.size * faces.length > 2e8) break;
      var loose = Array.from(open);
      faces.forEach(function (f) {
        for (var e = 0; e < 3; e++) {
          var a = f[e], b = f[(e + 1) % 3], c = f[(e + 2) % 3];
          if (!alone(a, b)) continue;
          var A = at[a], B = at[b], dx = B[0] - A[0], dy = B[1] - A[1], dz = B[2] - A[2], len = dx * dx + dy * dy + dz * dz, on = [];
          loose.forEach(function (v) {
            if (v === a || v === b || v === c) return;
            var V = at[v], px = V[0] - A[0], py = V[1] - A[1], pz = V[2] - A[2], along = (px * dx + py * dy + pz * dz) / len;
            if (along > 0 && along < 1 && Math.hypot(px - dx * along, py - dy * along, pz - dz * along) <= eps * 2) on.push([along, v]);
          });
          if (!on.length) continue;
          on.sort(function (x, y) { return x[0] - y[0]; });
          var line = [a].concat(on.map(function (x) { return x[1]; }), b);
          for (var n = 0; n + 1 < line.length; n++) next.push([line[n], line[n + 1], c]);
          split++;
          return;
        }
        next.push(f);
      });
      if (!split) break;
      faces = next;
    }
    return { gaps: gaps, faces: faces.map(function (f) { return [at[f[0]], at[f[1]], at[f[2]]]; }) };
  }
  // How near two corners must be to count as one depends on the shape, so a few distances are tried. All are far finer than a printer.
  function closed(points, size) {
    var best = null;
    [5e-5, 2e-5, 1e-4, 1e-5, 2e-4].some(function (part) {
      var made = closedAt(points, Math.max(size * part, 1e-6));
      if (!best || made.gaps < best.gaps) best = made;
      return best.gaps === 0;
    });
    return best;
  }

  // Printers put Z up and three.js puts Y up. The model is turned, set on the plate, and centred.
  function stl(THREE, root) {
    var points = [], v = new THREE.Vector3(), at = new THREE.Matrix4(), one = new THREE.Matrix4();
    root.updateWorldMatrix(true, true);
    var back = root.matrixWorld.clone().invert();
    root.traverseVisible(function (m) {
      if (!m.isMesh || m.userData.noPrint) return;
      var pos = m.geometry.attributes.position, index = m.geometry.index, n = index ? index.count : pos.count;
      for (var k = 0; k < (m.isInstancedMesh ? m.count : 1); k++) {
        at.multiplyMatrices(back, m.matrixWorld);
        if (m.isInstancedMesh) { m.getMatrixAt(k, one); at.multiply(one); }
        var flip = at.determinant() < 0;
        for (var i = 0; i + 2 < n; i += 3) {
          for (var j = 0; j < 3; j++) {
            var turn = i + (flip ? 2 - j : j);
            v.fromBufferAttribute(pos, index ? index.getX(turn) : turn).applyMatrix4(at);
            points.push(v.x, -v.z, v.y);
          }
        }
      }
    });
    if (!points.length) throw new Error(T.empty);
    var lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    points.forEach(function (x, i) { var a = i % 3; if (x < lo[a]) lo[a] = x; if (x > hi[a]) hi[a] = x; });
    var size = Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]), move = [-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]];
    var solid = closed(points, size), shapes = solid.faces, view = new DataView(new ArrayBuffer(84 + 50 * shapes.length)), p = 84, used = 0;
    shapes.forEach(function (f) {
      var q = f[0].concat(f[1], f[2]).map(function (x, i) { return Math.fround(x + move[i % 3]); });
      var ax = q[3] - q[0], ay = q[4] - q[1], az = q[5] - q[2], bx = q[6] - q[0], by = q[7] - q[1], bz = q[8] - q[2];
      var nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx, len = Math.hypot(nx, ny, nz) || 1;
      [nx / len, ny / len, nz / len].concat(q).forEach(function (x, i) { view.setFloat32(p + i * 4, x, true); });
      p += 50; used++;
    });
    view.setUint32(80, used, true);
    return { blob: new Blob([view.buffer.slice(0, p)], { type: "model/stl" }), ext: "stl", note: solid.gaps ? T.gaps : "" };
  }

  // ---------------------------------------------------------------- the page

  function fields(defs, onChange, parent) {
    var values = {}, names = Object.keys(defs || {});
    if (!names.length) return values;
    var box = el("details", {}, parent);
    el("summary", { textContent: T.edit }, box);
    names.forEach(function (name) {
      var d = defs[name];
      if (d === null || typeof d !== "object") d = { value: d };
      var row = el("label", {}, box), value = d.value, input, shown;
      el("span", { textContent: d.label || name }, row);
      values[name] = value;
      function set(next) { values[name] = next; if (shown) shown.textContent = next; onChange(); }
      if (d.photo) {
        values[name] = null;
        input = el("input", { type: "file", accept: "image/*", ariaLabel: (d.label || name) + ": " + T.photo }, row);
        shown = null;
        var said = el("output", {}, row);
        input.onchange = function () {
          if (!input.files[0]) return;
          said.textContent = "";
          createImageBitmap(input.files[0]).then(set, function () { said.textContent = T.badPhoto; });
        };
      } else if (Array.isArray(d.options)) {
        input = el("select", {}, row);
        d.options.forEach(function (o) { el("option", { textContent: o, value: o }, input); });
        input.value = value === undefined ? d.options[0] : value;
        values[name] = d.options[Math.max(0, input.selectedIndex)];
        input.onchange = function () { set(d.options[input.selectedIndex]); };
      } else if (typeof value === "number") {
        var span = Math.abs(value) || 10;
        input = el("input", { type: "range" }, row);
        input.min = d.min === undefined ? 0 : d.min; input.max = d.max === undefined ? span * 3 : d.max; input.step = d.step || "any"; input.value = value;
        shown = el("output", { textContent: value }, row);
        input.oninput = function () { set(Math.round(Number(input.value) * 100) / 100); };
      } else if (typeof value === "boolean") {
        input = el("input", { type: "checkbox", checked: value }, row);
        input.onchange = function () { set(input.checked); };
      } else if (/^#[0-9a-f]{6}$/i.test(value || "")) {
        input = el("input", { type: "color", value: value }, row);
        input.oninput = function () { set(input.value); };
      } else {
        values[name] = value = value == null ? "" : String(value);
        input = value.indexOf("\n") >= 0 ? el("textarea", { rows: 3 }, row) : el("input", { type: "text" }, row);
        input.value = value; input.maxLength = 300;
        input.oninput = function () { set(input.value); };
      }
    });
    return values;
  }

  // show(t) draws one moment and gives back the canvas. files lists what can be saved.
  function player(o) {
    el("style", { textContent: CSS }, document.head);
    document.body.style.margin = "0";
    var root = el("div", { className: "nk" }, document.body), stage = el("div", { className: "nk-stage" }, root), bar = el("div", { className: "nk-bar" }, root);
    var note = el("p", { className: "nk-note", textContent: T.loading }); note.setAttribute("role", "status");
    var ui = { stage: stage, busy: false, playing: false, t: 0, note: note };
    var play = null, range = null, started = 0, broken = false;

    ui.values = fields(o.settings, function () { broken = false; note.textContent = ""; if (o.onChange) o.onChange(); if (!ui.busy) ui.draw(ui.t); }, bar);
    ui.fail = function (e) { broken = true; ui.stop(); note.textContent = T.broken + String(e && e.message || e).slice(0, 200); if (window.console) console.error("kit:", e); };
    ui.draw = function (t) { ui.t = t; if (range) range.value = t; try { o.show(t); } catch (e) { ui.fail(e); } };
    ui.stop = function () { ui.playing = false; if (play) play.textContent = T.play; };
    ui.start = function () { if (ui.busy || broken) return; ui.playing = true; play.textContent = T.pause; started = performance.now() - ui.t * 1000; requestAnimationFrame(tick); };
    function tick(now) {
      if (!ui.playing) return;
      ui.draw(Math.max(0, (now - started) / 1000) % o.seconds);
      requestAnimationFrame(tick);
    }

    ui.open = function () {
      var row = el("div", { className: "nk-row" }, null);
      bar.insertBefore(row, bar.firstChild);
      play = el("button", { type: "button", textContent: T.play, onclick: function () { if (ui.playing) ui.stop(); else ui.start(); } }, row);
      range = el("input", { type: "range", min: 0, max: o.seconds, step: 0.01, value: 0, ariaLabel: T.time, oninput: function () { ui.stop(); ui.draw(Number(range.value)); } }, row);
      var saves = el("div", { className: "nk-row" }, bar), cancel = el("button", { type: "button", textContent: T.cancel, hidden: true }), again = el("button", { type: "button", textContent: T.again, hidden: true });
      var stopped = false;
      cancel.onclick = function () { stopped = true; };
      Object.keys(o.files).forEach(function (kind, n) {
        el("button", { type: "button", className: n ? "" : "main", textContent: T[kind], onclick: function () { make(kind); } }, saves);
      });
      saves.append(cancel, again);
      bar.appendChild(note);
      note.textContent = "";
      function step(part) {
        if (stopped) throw Object.assign(new Error(T.stopped), { cancelled: true });
        note.textContent = T.making + " " + Math.round(part * 100) + "%";
      }
      async function make(kind) {
        var was = ui.t, playing = ui.playing;
        ui.stop(); ui.busy = true; stopped = false; again.hidden = true; cancel.hidden = false; note.textContent = T.making;
        var locked = Array.from(bar.querySelectorAll("button,input,select,textarea")).filter(function (n) { return n !== cancel && n !== again; });
        locked.forEach(function (n) { n.disabled = true; });
        try {
          if (o.before) o.before();
          var made = await o.files[kind](step, function (t) { try { return o.show(t); } catch (e) { e.drawing = true; throw e; } });
          var name = fileName(o.name, made.ext);
          var keep = async function () {
            note.textContent = T.saved + name + ". " + made.note;
            try { await save(made.blob, name); } catch (e) { if (String(e && e.message) !== "cancelled") note.textContent = T.failed + String(e && e.message || ""); }
          };
          again.hidden = false; again.onclick = keep;
          keep();
        } catch (e) {
          note.textContent = e && e.cancelled ? T.stopped : T.failed + String(e && e.message || "").slice(0, 200);
        } finally {
          if (o.after) o.after();
          locked.forEach(function (n) { n.disabled = false; });
          cancel.hidden = true; ui.busy = false;
          ui.draw(was);
          if (playing) ui.start();
        }
      }
      ui.draw(0);
      if (!broken && !matchMedia("(prefers-reduced-motion: reduce)").matches) ui.start();
    };
    bar.appendChild(note);
    return ui;
  }

  function fit(canvas, stage, w, h) {
    function go() {
      var s = Math.min((stage.clientWidth - 20) / w, (stage.clientHeight - 20) / h);
      if (s > 0) { canvas.style.width = Math.floor(w * s) + "px"; canvas.style.height = Math.floor(h * s) + "px"; }
    }
    new ResizeObserver(go).observe(stage); go();
  }

  function even(v) { return Math.max(2, Math.round(v / 2) * 2); }

  async function motion(o) {
    await ready;
    var size = Array.isArray(o.size) ? o.size : [1080, 1920], less = Math.min(1, 1920 / Math.max(number(size[0], 1080, 64, 8000), number(size[1], 1920, 64, 8000)));
    var w = even(number(size[0], 1080, 64, 8000) * less), h = even(number(size[1], 1920, 64, 8000) * less);
    var seconds = number(o.seconds, 6, 0.5, 60), fps = Math.round(number(o.fps, 30, 10, 60));
    var canvas = el("canvas", { width: w, height: h }), c = canvas.getContext("2d"), state = { t: 0 };
    var k = Object.assign({ w: w, h: h, seconds: seconds }, helpers(state), drawing(c, w, h)), ui;
    function show(t) {
      state.t = t;
      c.reset ? c.reset() : (c.setTransform(1, 0, 0, 1, 0, 0), c.clearRect(0, 0, w, h));
      c.fillStyle = "#fff"; c.fillRect(0, 0, w, h);
      k.s = ui.values;
      o.draw(c, t, k);
      return canvas;
    }
    ui = player({
      name: o.name, seconds: seconds, settings: o.settings, show: show,
      files: {
        mp4: function (step, draw) { return mp4(draw, w, h, fps, seconds, step); },
        gif: function (step, draw) { return gif(draw, w, h, seconds, step); }
      }
    });
    canvas.setAttribute("role", "img"); canvas.setAttribute("aria-label", o.name || document.title);
    ui.stage.appendChild(canvas); fit(canvas, ui.stage, w, h);
    // The canvas does not wait for a font by itself, and the first pictures would use another one.
    await new Promise(function (ok) {
      function fonts() { Promise.all([400, 600, 800].map(function (n) { return document.fonts.load(n + ' 40px "Be Vietnam Pro"', "aếạđ"); })).then(ok, ok); }
      if (fontLink.sheet) fonts(); else { fontLink.addEventListener("load", fonts); fontLink.addEventListener("error", ok); }
      setTimeout(ok, 3000);
    });
    ui.open();
  }

  async function model(o) {
    await ready;
    var root = null, holder, seat, THREE, renderer, scene, camera, orbit, ui, first = true, dirty = true, info, state = { t: 0 }, seconds = number(o.seconds, 6, 0.5, 60);
    var side = 1080, canvas = el("canvas"), k = helpers(state);
    function disposeAll(x) { x.traverse(function (m) { if (m.geometry) m.geometry.dispose(); }); }
    function rebuild() {
      var made = o.build(THREE, ui.values, k);
      if (Array.isArray(made)) { var g = new THREE.Group(); made.forEach(function (m) { g.add(m); }); made = g; }
      if (!made || !made.isObject3D) throw new Error(T.empty);
      if (root) { seat.remove(root); disposeAll(root); }
      root = made; holder.rotation.set(0, 0, 0); seat.position.set(0, 0, 0); seat.add(root); holder.updateWorldMatrix(true, true);
      var box = new THREE.Box3().setFromObject(holder);
      if (box.isEmpty()) throw new Error(T.empty);
      var dims = box.getSize(new THREE.Vector3()), mid = box.getCenter(new THREE.Vector3()), r = Math.max(dims.length() / 2, 1e-3);
      seat.position.set(-mid.x, -box.min.y, -mid.z);
      var round = function (x) { return Math.round(x * 10) / 10; };
      info.textContent = T.size + ": " + round(dims.x) + " × " + round(dims.z) + " × " + round(dims.y) + " " + (o.unit || "mm");
      orbit.target.set(0, dims.y / 2, 0);
      if (first) camera.position.set(r * 1.7, dims.y / 2 + r * 1.3, r * 2.6);
      camera.near = r / 100; camera.far = r * 40; camera.updateProjectionMatrix();
      if (scene.userData.floor) scene.remove(scene.userData.floor);
      var floor = scene.userData.floor = new THREE.GridHelper(r * 4, 20, 0xa1a1aa, 0xd4d4d8);
      floor.position.y = -r * 0.002; scene.add(floor);
      first = false;
    }
    function show(t) {
      if (dirty) { rebuild(); dirty = false; }
      state.t = t;
      if (o.animate) o.animate(root, t, k); else holder.rotation.y = t / seconds * Math.PI * 2;
      orbit.update();
      renderer.render(scene, camera);
      return canvas;
    }
    ui = player({
      name: o.name, seconds: seconds, settings: o.settings, show: show, onChange: function () { dirty = true; },
      before: function () { orbit.enabled = false; }, after: function () { orbit.enabled = true; },
      files: {
        stl: async function (_step, draw) { draw(0); return stl(THREE, seat); },
        mp4: function (step, draw) { return mp4(draw, side, side, 30, seconds, step); },
        gif: function (step, draw) { return gif(draw, side, side, seconds, step); }
      }
    });
    canvas.setAttribute("role", "img"); canvas.setAttribute("aria-label", o.name || document.title);
    ui.stage.appendChild(canvas); fit(canvas, ui.stage, 1, 1);
    try {
      THREE = await bring("three");
      var controls = await bring("three/addons/controls/OrbitControls.js"), csg = await bring("three-bvh-csg");
      try { renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true, preserveDrawingBuffer: true }); } catch (e) { throw new Error(T.noWebgl); }
      renderer.setPixelRatio(1); renderer.setSize(side, side, false);
      fit(canvas, ui.stage, 1, 1);
      scene = new THREE.Scene(); scene.background = new THREE.Color(o.background || "#eef2f5");
      scene.add(new THREE.HemisphereLight(0xffffff, 0x9aa5b1, 2.2));
      camera = new THREE.PerspectiveCamera(35, 1, 0.1, 1000); scene.add(camera);
      var key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(1, 1.6, 1.2); camera.add(key); camera.add(key.target); key.target.position.set(0, 0, -1);
      holder = new THREE.Group(); seat = new THREE.Group(); holder.add(seat); scene.add(holder);
      orbit = new controls.OrbitControls(camera, canvas);
      orbit.addEventListener("start", function () { if (!o.animate) ui.stop(); });
      orbit.addEventListener("change", function () { if (!ui.playing && !ui.busy && renderer && !dirty) renderer.render(scene, camera); });
      var tool = new csg.Evaluator(); tool.attributes = ["position", "normal"]; tool.useGroups = false; tool.useCDTClipping = true;
      var brush = function (m) {
        m.updateWorldMatrix(true, false);
        var geometry = m.geometry.clone().applyMatrix4(m.matrixWorld), made = new csg.Brush(geometry, Array.isArray(m.material) ? m.material[0] : m.material);
        made.updateMatrixWorld();
        return made;
      };
      var combine = function (parts, how) {
        return parts.reduce(function (a, b) { var made = tool.evaluate(a, b, how); made.updateMatrixWorld(); return made; });
      };
      var solid = function (x) {
        var found = []; x.updateWorldMatrix(true, true);
        x.traverse(function (m) { if (m.isMesh) found.push(brush(m)); });
        if (!found.length) throw new Error(T.empty);
        return combine(found, csg.ADDITION);
      };
      k.mesh = function (geometry, color, x, y, z) {
        var m = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: color || "#0e7490", roughness: 0.55, metalness: 0.05 }));
        m.position.set(x || 0, y || 0, z || 0);
        return m;
      };
      k.join = function () { return combine(Array.from(arguments).map(solid), csg.ADDITION); };
      k.cut = function () { return combine(Array.from(arguments).map(solid), csg.SUBTRACTION); };
    } catch (e) { ui.note.textContent = String(e && e.message || e); return; }
    info = el("p", { className: "nk-note" });
    ui.open();
    ui.note.before(info);
  }

  function safe(run) { return function (o) { return run(o || {}).catch(function (e) { ready.then(function () { el("p", { textContent: T.broken + String(e && e.message || e), style: "padding:16px" }, document.body); }); if (window.console) console.error("kit:", e); }); }; }
  window.kit = { motion: safe(motion), model: safe(model) };
})();
