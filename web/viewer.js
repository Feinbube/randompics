// 2.5D stereo viewer: the photo is a grid whose vertices are pushed sideways
// by a stereo-derived depth map, so pointer movement reveals real parallax.
// Shared by the public gallery (app.js) and the admin review preview, so both
// render exactly the same picture.

window.RPViewer = (function () {
  const VERT = `#version 300 es
in vec2 a_uv;
uniform sampler2D u_depth;
uniform vec2 u_fit;
uniform float u_amp;
uniform float u_parallax;
uniform float u_eye;
uniform float u_cap;
uniform float u_dilate;
uniform float u_anchor;
uniform float u_overscan;
uniform float u_flat;   // >=0: rigid depth for this pass (one matte), else per-pixel
uniform float u_foldk;
uniform float u_gridx;  // >0: cap the per-vertex shift step (no mesh fold)
out vec2 v_uv;
float tapMax(vec2 uv, float r) {
  float d = texture(u_depth, uv).r;
  if (r <= 0.0) return d;
  // Distance penalty: the near edge's influence fades out over the radius
  // instead of filling it at full depth, so the background is deformed as a
  // smooth ramp rather than dragged along in a hard band (the "halo").
  float k = 0.9 / r;
  for (float f = 0.25; f < 1.01; f += 0.25) {
    float o = r * f;
    d = max(d, texture(u_depth, uv + vec2(o, 0.0)).r - k * o);
    d = max(d, texture(u_depth, uv - vec2(o, 0.0)).r - k * o);
  }
  return d;
}
void main() {
  float d0 = u_flat >= 0.0 ? u_flat : texture(u_depth, a_uv).r;
  float d = d0;
  if (u_dilate > 0.0) {
    // Expand the near mask far enough to reach the neighbour that is about to
    // move, but no further: the radius is that neighbour's own travel, not the
    // travel of a hypothetical depth-1 pixel (a mid-ground dinosaur would
    // otherwise drag a 2x too wide band of foliage with its plates).
    float rho = u_dilate;
    if (u_cap > 0.0) rho = min(rho, u_cap / (2.0 * u_fit.x));
    float d1 = tapMax(a_uv, rho);
    float r1 = clamp(max(d0, d1) - u_anchor, 0.0, 1.0) * u_amp * abs(u_parallax - u_eye) / (2.0 * u_fit.x);
    r1 = min(r1, rho);
    d = tapMax(a_uv, r1);
  }
  float edge = smoothstep(0.0, 0.015, a_uv.x) * smoothstep(0.0, 0.015, 1.0 - a_uv.x);
  vec2 pos = (a_uv * 2.0 - 1.0) * u_fit;
  // u_eye = 0 for the left photo (base view), 1 for the right eye texture that
  // is cross-faded in at the far end of the range.
  float shift = (d - u_anchor) * u_amp * (u_parallax - u_eye) * edge;
  if (u_cap > 0.0) shift = clamp(shift, -u_cap, u_cap);
  pos.x -= shift;
  pos *= u_overscan;
  gl_Position = vec4(pos, 0.0, 1.0);
  v_uv = a_uv;
}`;

  const FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_photo;
uniform sampler2D u_depth;
uniform sampler2D u_mask;
uniform float u_use_mask;   // 0 plain, 1 object matte, 2 plate (alpha = matte cover)
uniform float u_alpha;
uniform int u_mode;
out vec4 outColor;
void main() {
  if (u_mode == 1) {
    outColor = vec4(vec3(texture(u_depth, v_uv).r), 1.0);
    return;
  }
  vec3 rgb = texture(u_photo, v_uv).rgb;
  float a = u_alpha;
  if (u_use_mask > 1.5) {
    // The plate pass only fills the object footprint: its alpha is this
    // object's matte, so the untouched scene stays behind everything else (no
    // second JPEG generation over the open background).
    // Only where the matte is (nearly) full: at the feathered silhouette a
    // fractional plate alpha would blend the inpainted background colour into
    // the object's own rim, which reads as a blue fringe on sky-backed
    // subjects. Disocclusion strips sit inside the footprint, where the matte is 1.
    a *= smoothstep(0.6, 1.0, texture(u_mask, v_uv).r);
  } else if (u_use_mask > 0.5) {
    a *= texture(u_mask, v_uv).r;
  }
  outColor = vec4(rgb * a, a);
}`;

  const BASE_AMP = 0.03;
  // Vertex spacing sets how finely a depth step follows the image edge. At
  // 320×240 a near edge broke into ~6 px facets at strong parallax (the pillar
  // in the UnitedXR hall); 960×720 hides the tessellation, and coarse pointers
  // (phones) get 640×480 to keep the vertex load down.
  const COARSE = window.matchMedia("(pointer: coarse)").matches;
  const GRID_X = COARSE ? 640 : 960;
  const GRID_Y = COARSE ? 480 : 720;
  // QA hook: ?grid=N caps the mesh resolution, so headless screenshots on a
  // software rasterizer (SwiftShader) can reach a settled frame. Shipped pages
  // never pass it.
  const QA_GRID = Math.round(Number(new URLSearchParams(window.location.search).get("grid")));
  const FINE_X = QA_GRID >= 16 ? Math.min(GRID_X, QA_GRID) : GRID_X;
  const FINE_Y = QA_GRID >= 16 ? Math.max(16, Math.round(FINE_X * GRID_Y / GRID_X)) : GRID_Y;
  // The plate is smooth background (its depth has no object steps), so it is
  // drawn on a much coarser mesh. With one plate draw per object matte the
  // fine grid would multiply the vertex load by N for no visible gain.
  const PLATE_GRID_X = 240;
  const PLATE_GRID_Y = 180;

  function compile(gl, type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(shader));
    }
    return shader;
  }

  function smoothstep(a, b, x) {
    const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
  }

  function create(canvas) {
    const state = {
      gl: null, prog: null, loc: {}, textures: {},
      image: { w: 1, h: 1 }, anchor: 0.5, disparity: 0,
      strength: 1, sway: true, depthMode: false, fitMode: "contain",
      parallax: 0, target: 0, lastPointer: 0,
      layers: null, maskDepths: [], fix: "",
      paused: false, running: false, dirty: true,
    };

    function createProgram(gl) {
      const prog = gl.createProgram();
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VERT));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        throw new Error(gl.getProgramInfoLog(prog));
      }
      gl.useProgram(prog);
      return prog;
    }

    function buildGrid(gl, prog, gx, gy) {
      const verts = new Float32Array((gx + 1) * (gy + 1) * 2);
      let v = 0;
      for (let y = 0; y <= gy; y += 1) {
        for (let x = 0; x <= gx; x += 1) {
          verts[v++] = x / gx;
          verts[v++] = y / gy;
        }
      }
      const indices = new Uint32Array(gx * gy * 6);
      let i = 0;
      for (let y = 0; y < gy; y += 1) {
        for (let x = 0; x < gx; x += 1) {
          const a = y * (gx + 1) + x;
          const b = a + 1;
          const c = a + gx + 1;
          const d = c + 1;
          indices[i++] = a; indices[i++] = c; indices[i++] = b;
          indices[i++] = b; indices[i++] = c; indices[i++] = d;
        }
      }
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "a_uv");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
      return { vao, count: indices.length };
    }

    function textureFrom(image, internal, format) {
      const gl = state.gl;
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, internal, format, gl.UNSIGNED_BYTE, image);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }

    function initGl() {
      if (state.gl) return true;
      const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
      if (!gl) return false;
      state.gl = gl;
      state.prog = createProgram(gl);
      state.loc = {
        fit: gl.getUniformLocation(state.prog, "u_fit"),
        amp: gl.getUniformLocation(state.prog, "u_amp"),
        parallax: gl.getUniformLocation(state.prog, "u_parallax"),
        overscan: gl.getUniformLocation(state.prog, "u_overscan"),
        flat: gl.getUniformLocation(state.prog, "u_flat"),
        foldk: gl.getUniformLocation(state.prog, "u_foldk"),
        gridx: gl.getUniformLocation(state.prog, "u_gridx"),
        anchor: gl.getUniformLocation(state.prog, "u_anchor"),
        mode: gl.getUniformLocation(state.prog, "u_mode"),
        eye: gl.getUniformLocation(state.prog, "u_eye"),
        cap: gl.getUniformLocation(state.prog, "u_cap"),
        dilate: gl.getUniformLocation(state.prog, "u_dilate"),
        alpha: gl.getUniformLocation(state.prog, "u_alpha"),
        useMask: gl.getUniformLocation(state.prog, "u_use_mask"),
      };
      gl.uniform1i(gl.getUniformLocation(state.prog, "u_photo"), 0);
      gl.uniform1i(gl.getUniformLocation(state.prog, "u_depth"), 1);
      gl.uniform1i(gl.getUniformLocation(state.prog, "u_mask"), 2);
      state.grid = buildGrid(gl, state.prog, FINE_X, FINE_Y);
      state.gridCoarse = buildGrid(gl, state.prog, PLATE_GRID_X, PLATE_GRID_Y);
      gl.bindVertexArray(state.grid.vao);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      resize();
      start();
      return true;
    }

    // One animation loop per viewer; paused viewers (closed lightbox, hero
    // scrolled out of view) stop drawing instead of burning frames in the background.
    function start() {
      if (state.running || state.paused || !state.gl) return;
      state.running = true;
      render.last = 0;
      requestAnimationFrame(render);
    }

    function resize() {
      if (!state.gl) return;
      state.dirty = true;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(1, rect.width || window.innerWidth);
      const height = Math.max(1, rect.height || window.innerHeight);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      state.gl.viewport(0, 0, canvas.width, canvas.height);
    }

    function fit() {
      const { w, h } = state.image;
      const scale = state.fitMode === "cover"
        ? Math.max(canvas.width / w, canvas.height / h)
        : Math.min(canvas.width / w, canvas.height / h);
      return [(w * scale) / canvas.width, (h * scale) / canvas.height];
    }

    function render(now) {
      if (state.paused) {
        state.running = false;
        return;
      }
      requestAnimationFrame(render);
      if (!state.gl || !state.prog) return;
      const gl = state.gl;
      if (!state.image) {
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        return;
      }
      const dt = Math.min((now - (render.last || now)) / 1000, 0.1);
      render.last = now;

      if (state.sway && now - state.lastPointer > 2500 && !state.depthMode) {
        state.target = 0.55 * Math.sin((now / 1000) * 0.55);
      }
      state.parallax += (state.target - state.parallax) * (1 - Math.exp(-dt * 6));
      // A settled viewer draws nothing until something changes: the layered
      // renderer issues one plate and one object draw per matte (up to 8 each),
      // and a static frame would pay for all of them every rAF.
      const settled = !state.sway && !state.depthMode
        && Math.abs(state.target - state.parallax) < 0.0005;
      if (settled && !state.dirty) return;
      state.dirty = false;

      const [fx, fy] = fit();
      const amp = BASE_AMP * state.strength;
      const near = Math.max(0, 1 - state.anchor);
      // Layered mode draws the inpainted plate and the object mattes, so it
      // does not need the near-mask expansion at all.
      const layers = state.depthMode ? null : state.layers;
      // UV radius for the near-mask expansion: the mesh travel at full depth,
      // converted from NDC to UV (a fit < 1 shrinks the image, so the same
      // scene-pixel travel is a larger fraction of it).
      const dilateFor = (p) => (state.depthMode || layers ? 0 : near * amp * Math.abs(p) / (2 * fx));
      gl.uniform2f(state.loc.fit, fx, fy);
      gl.uniform1f(state.loc.amp, amp);
      gl.uniform1f(state.loc.anchor, state.anchor);
      gl.uniform1f(state.loc.parallax, state.depthMode ? 0 : state.parallax);
      gl.uniform1f(state.loc.overscan, 1.03);
      // QA switch: ?fix=A clamps the depth slope (near-mask expansion) in layered
      // mode, ?fix=B moves each matte rigidly at its mean depth. Both target the
      // same defect: a depth dip inside a thin subject edge makes the quad mesh
      // fold, so a sliver of background is stretched through the subject.
      const fix = state.fix || "";
      gl.uniform1f(state.loc.flat, -1);
      gl.uniform1f(state.loc.foldk, fix === "G" ? 0.9 : 0.0);
      gl.uniform1f(state.loc.gridx, FINE_X);
      gl.uniform1i(state.loc.mode, state.depthMode ? 1 : 0);
      // The virtual camera may travel the real disparity at most; beyond that
      // every near object pixel would be invented rather than merely warped.
      const cap = state.disparity > 0 ? (state.disparity / state.image.w) * (2 * fx) : 0;
      gl.uniform1f(state.loc.cap, state.depthMode ? 0 : cap);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);

      const bind = (unit, texture) => {
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, texture);
      };
      const drawScene = () => {
        gl.bindVertexArray(state.grid.vao);
        gl.drawElements(gl.TRIANGLES, state.grid.count, gl.UNSIGNED_INT, 0);
      };
      const drawPlate = () => {
        gl.bindVertexArray(state.gridCoarse.vao);
        gl.drawElements(gl.TRIANGLES, state.gridCoarse.count, gl.UNSIGNED_INT, 0);
      };
      // All colour passes write premultiplied alpha; the plate writes alpha 1
      // so the canvas stays opaque across the whole frame.
      const blendOver = () => {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      };

      if (layers) {
        // 1. Base: the untouched left-eye scene at its own depth. Everything the
        // layers do not cover stays exactly this texture (a background rendered
        // from the plate would be a second JPEG generation and band gradients).
        gl.disable(gl.BLEND);
        gl.uniform1f(state.loc.eye, 0);
        gl.uniform1f(state.loc.dilate, fix === "A" ? dilateFor(state.parallax) : 0);
        gl.uniform1f(state.loc.alpha, 1);
        gl.uniform1f(state.loc.useMask, 0);
        bind(0, state.textures.photo);
        bind(1, state.textures.depth);
        drawScene();
        // 2. Background plate, once per matte: the scene with the object
        // inpainted away, at the background's own depth, drawn only where that
        // object's matte covers (alpha = smoothstep(matte)). Successive
        // ONE/ONE_MINUS_SRC_ALPHA draws accumulate 1 - prod(1 - m_i), so the
        // footprint is opaque wherever any object can uncover the base.
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        gl.uniform1f(state.loc.useMask, 2);
        bind(0, layers.plateScene);
        bind(1, layers.plateDepth);
        for (let i = 0; i < layers.masks.length && fix !== "N"; i += 1) {
          bind(2, layers.masks[i]);
          drawPlate();
        }
        // 3. Objects, far to near, each the scene texture with its own matte as
        // alpha. A nearer matte is drawn last; adjacent mattes overlap through
        // their hysteresis growth, so the plate cannot show at a shared seam.
        gl.uniform1f(state.loc.useMask, 1);
        bind(0, state.textures.photo);
        bind(1, state.textures.depth);
        for (let i = 0; i < layers.masks.length; i += 1) {
          bind(2, layers.masks[i]);
          const md = state.maskDepths[i];
          gl.uniform1f(state.loc.flat, fix === "B" && typeof md === "number" ? md : -1);
          drawScene();
        }
        gl.uniform1f(state.loc.flat, -1);
        gl.uniform1f(state.loc.useMask, 0);
        gl.disable(gl.BLEND);
      } else {
        // Base view: the left photo.
        gl.disable(gl.BLEND);
        gl.uniform1f(state.loc.eye, 0);
        gl.uniform1f(state.loc.alpha, 1);
        gl.uniform1f(state.loc.useMask, 0);
        gl.uniform1f(state.loc.dilate, dilateFor(state.parallax));
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, state.textures.photo);
        drawScene();
      }

      // Far end of the range: fade in the real right eye, so the disoccluded
      // side is real pixels instead of stretched background.
      const mix = state.depthMode || !state.textures.right ? 0
        : smoothstep(0.98, 1, state.parallax);
      if (mix > 0.001) {
        blendOver();
        gl.uniform1f(state.loc.eye, 1);
        gl.uniform1f(state.loc.alpha, mix);
        gl.uniform1f(state.loc.useMask, 0);
        gl.uniform1f(state.loc.dilate, layers ? 0 : dilateFor(state.parallax - 1));
        bind(0, state.textures.right);
        drawScene();
        gl.disable(gl.BLEND);
      }
    }

    function load(scene, depth, anchor) {
      if (!initGl()) return false;
      state.dirty = true;
      const gl = state.gl;
      if (state.textures.photo) gl.deleteTexture(state.textures.photo);
      if (state.textures.depth) gl.deleteTexture(state.textures.depth);
      // The previous photo's right eye must not leak into this one.
      if (state.textures.right) {
        gl.deleteTexture(state.textures.right);
        state.textures.right = null;
      }
      dropLayers();
      state.disparity = 0;
      state.textures.photo = textureFrom(scene, gl.RGBA8, gl.RGBA);
      state.textures.depth = textureFrom(depth, gl.R8, gl.RED);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, state.textures.photo);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, state.textures.depth);
      state.image = { w: scene.naturalWidth, h: scene.naturalHeight };
      state.anchor = typeof anchor === "number" ? anchor : 0.5;
      resize();
      return true;
    }

    function setStrength(value) { state.strength = value; state.dirty = true; }

    // Drop the layered textures (photo change, clear, fallback to the
    // single-layer render).
    function dropLayers() {
      const gl = state.gl;
      if (!gl || !state.layers) {
        state.layers = null;
        return;
      }
      gl.deleteTexture(state.layers.plateScene);
      gl.deleteTexture(state.layers.plateDepth);
      for (const mask of state.layers.masks) gl.deleteTexture(mask);
      state.layers = null;
    }

    // The inpainted background plate (scene + depth) and the object mattes,
    // loaded after the photo is on screen. Until this succeeds the viewer keeps
    // the single-layer mesh, so an older build or share snapshot still renders.
    function setLayers(plateScene, plateDepth, maskImages) {
      if (!initGl() || !state.textures.photo) return false;
      const gl = state.gl;
      state.dirty = true;
      dropLayers();
      state.layers = {
        plateScene: textureFrom(plateScene, gl.RGBA8, gl.RGBA),
        plateDepth: textureFrom(plateDepth, gl.R8, gl.RED),
        masks: maskImages.map((image) => textureFrom(image, gl.R8, gl.RED)),
      };
      return true;
    }

    // Hard limit for the virtual camera travel, in scene pixels. Works without
    // the right eye too (old build, share snapshot): the view is still bounded.
    function setDisparity(px) {
      state.disparity = Number(px) > 0 ? Number(px) : 0;
      state.dirty = true;
    }

    // The real right eye, loaded after the photo is on screen. A missing file
    // (older build, share snapshot) simply means no far-end fade.
    function setRight(image, disparity) {
      if (!initGl() || !state.textures.photo) return;
      const gl = state.gl;
      state.dirty = true;
      if (state.textures.right) gl.deleteTexture(state.textures.right);
      state.textures.right = textureFrom(image, gl.RGBA8, gl.RGBA);
      setDisparity(disparity);
    }

    function setFit(mode) { state.fitMode = mode === "cover" ? "cover" : "contain"; state.dirty = true; }

    function setSway(on) {
      state.sway = on;
      if (!on) state.target = state.parallax;
      state.dirty = true;
    }

    function setDepthMode(on) { state.depthMode = on; state.dirty = true; }

    // Drop the textures and blank the buffer. A paused viewer otherwise keeps
    // its last frame when its canvas is reused for another photo.
    function clear() {
      const gl = state.gl;
      if (!gl) return;
      state.dirty = true;
      if (state.textures.photo) gl.deleteTexture(state.textures.photo);
      if (state.textures.depth) gl.deleteTexture(state.textures.depth);
      if (state.textures.right) gl.deleteTexture(state.textures.right);
      state.textures = {};
      dropLayers();
      state.image = null;
      state.disparity = 0;
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
    }

    function setTarget(value) { state.target = value; state.dirty = true; }

    function notePointer(value) {
      state.lastPointer = typeof value === "number" ? value : performance.now();
    }

    function setPaused(on) {
      state.paused = Boolean(on);
      if (!state.paused) start();
    }

    function setMaskDepths(list) {
      state.maskDepths = Array.isArray(list) ? list : [];
      state.dirty = true;
    }

    function setFix(mode) {
      state.fix = mode || "";
      state.dirty = true;
    }

    return { load, resize, clear, setStrength, setFit, setSway, setDepthMode, setTarget,
             notePointer, setPaused, setRight, setDisparity, setLayers,
             setMaskDepths, setFix };
  }

  return { create };
})();
