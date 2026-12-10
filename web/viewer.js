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

  // Folds all matte textures into two: the object coverage 1 - prod(1 - m_i) and
  // the plate coverage 1 - prod(1 - smoothstep(0.6, 1, m_i)). Every object pass
  // and every plate pass draws the same colour from the same texture, so
  // successive ONE/ONE_MINUS_SRC_ALPHA draws only ever accumulate this coverage
  // term. Baking it once at load replaces up to 2N full-mesh draws per frame
  // (N = 8 mattes meant 17 draws of ~1.4M triangles) with three.
  const COMBINE_VERT = `#version 300 es
out vec2 v_uv;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  v_uv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

  const COMBINE_FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_m;
uniform float u_smooth;
out vec4 outColor;
void main() {
  float m = texture(u_m, v_uv).r;
  if (u_smooth > 0.5) m = smoothstep(0.6, 1.0, m);
  outColor = vec4(m);
}`;

  // ---- Renderer 2 -----------------------------------------------------------------------------
  // The v1 mesh is a rubber sheet: every quad between a near and a far vertex is stretched across the depth step,
  // dragging background into the subject (halos, trees that thicken and thin) and folding over itself (black cuts).
  // v2 keeps the same displacement but (a) z-tests by depth so the nearer surface always wins, (b) culls folded
  // (back-facing) triangles, (c) discards fragments whose texture is magnified more than STRETCH_MAX (the rubber
  // band) so the plate behind shows instead, and (d) displaces by a depth map that was snapped to the photo's
  // colour edges once at load (joint bilateral), so the step sits on the subject's real silhouette.
  const VERT2 = `#version 300 es
in vec2 a_uv;
uniform sampler2D u_depth;
uniform vec2 u_fit;
uniform float u_amp;
uniform float u_parallax;
uniform float u_eye;
uniform float u_cap;
uniform float u_anchor;
uniform float u_overscan;
uniform float u_zscale;   // 0 for the plate pass (it sits behind everything)
out vec2 v_uv;
void main() {
  float d = texture(u_depth, a_uv).r;
  float edge = smoothstep(0.0, 0.015, a_uv.x) * smoothstep(0.0, 0.015, 1.0 - a_uv.x);
  vec2 pos = (a_uv * 2.0 - 1.0) * u_fit;
  float shift = (d - u_anchor) * u_amp * (u_parallax - u_eye) * edge;
  if (u_cap > 0.0) shift = clamp(shift, -u_cap, u_cap);
  pos.x -= shift;
  pos *= u_overscan;
  gl_Position = vec4(pos, 0.9 - 1.8 * d * u_zscale, 1.0);
  v_uv = a_uv;
}`;

  const FRAG2 = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_photo;
uniform float u_alpha;
uniform vec2 u_nominal;   // uv per screen pixel when nothing is stretched
uniform float u_kill;     // minimum acceptable texture density (1 = unstretched); 0 disables
out vec4 outColor;
void main() {
  if (u_kill > 0.0) {
    vec2 dx = dFdx(v_uv);
    vec2 dy = dFdy(v_uv);
    float rho = abs(dx.x * dy.y - dx.y * dy.x) / (u_nominal.x * u_nominal.y);
    if (rho < u_kill) discard;
  }
  vec3 rgb = texture(u_photo, v_uv).rgb;
  outColor = vec4(rgb * u_alpha, u_alpha);
}`;

  // One-off: snap the depth map to the photo's colour edges (joint bilateral filter at scene resolution).
  const REFINE_FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_photo;
uniform sampler2D u_depth;
uniform vec2 u_px;
uniform float u_rad;
uniform float u_sc;
out vec4 outColor;
void main() {
  vec3 c0 = texture(u_photo, v_uv).rgb;
  float sw = 0.0;
  float sd = 0.0;
  for (int j = -4; j <= 4; j++) {
    for (int i = -4; i <= 4; i++) {
      vec2 off = vec2(float(i), float(j)) * (u_rad / 4.0);
      vec2 uv = v_uv + off * u_px;
      vec3 c = texture(u_photo, uv).rgb;
      vec3 dc = c - c0;
      float w = exp(-dot(dc, dc) / u_sc) * exp(-dot(off, off) / (u_rad * u_rad * 0.7));
      sw += w;
      sd += w * texture(u_depth, uv).r;
    }
  }
  outColor = vec4(sd / max(sw, 1e-4));
}`;

  const STRETCH_MAX = 2.6;       // discard texture magnified more than this
  const REFINE_RADIUS = 18;      // scene pixels
  const REFINE_COLOR = 0.012;    // colour tolerance (squared rgb distance)

  // Drawing-buffer budget. A 4K display at devicePixelRatio 2 would otherwise
  // shade ~33M pixels per pass on a phone-class GPU and trigger a GPU reset.
  const MAX_PIXELS = 6e6;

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
      paused: false, running: false, dirty: true, renderer: 2,
      tune: { stretch: 2.6, refine: 1, rad: 18, sc: 0.012, cull: 1, z: 1 },
      lost: false,
      // The decoded source images. The GPU textures are derived from these, so
      // a lost WebGL context (phone backgrounded, GPU reset) can be rebuilt
      // without refetching anything.
      src: { scene: null, depth: null, right: null, layers: null },
    };

    function createProgram(gl, vertexSource = VERT, fragmentSource = FRAG) {
      const prog = gl.createProgram();
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, vertexSource));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, fragmentSource));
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

    // `data` textures (depth, mattes) must reach the shader byte-for-byte, so the
    // browser's colour-profile conversion is switched off for their upload.
    function textureFrom(image, internal, format, data = false) {
      const gl = state.gl;
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      if (data) gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      gl.texImage2D(gl.TEXTURE_2D, 0, internal, format, gl.UNSIGNED_BYTE, image);
      if (data) gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.BROWSER_DEFAULT_WEBGL);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }

    // Programs, uniform locations and the two meshes: everything that dies with
    // the GL context and is rebuilt after a restore.
    function buildGlResources() {
      const gl = state.gl;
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
      // Renderer 2 (see VERT2): optional, falls back to renderer 1 if the driver rejects it.
      state.prog2 = null;
      state.refine = null;
      try {
        state.prog2 = createProgram(gl, VERT2, FRAG2);
        gl.uniform1i(gl.getUniformLocation(state.prog2, "u_photo"), 0);
        gl.uniform1i(gl.getUniformLocation(state.prog2, "u_depth"), 1);
        const u = (n) => gl.getUniformLocation(state.prog2, n);
        state.loc2 = {
          fit: u("u_fit"), amp: u("u_amp"), parallax: u("u_parallax"), eye: u("u_eye"), cap: u("u_cap"),
          anchor: u("u_anchor"), overscan: u("u_overscan"), zscale: u("u_zscale"), alpha: u("u_alpha"),
          nominal: u("u_nominal"), kill: u("u_kill"),
        };
        const refineProg = createProgram(gl, COMBINE_VERT, REFINE_FRAG);
        gl.uniform1i(gl.getUniformLocation(refineProg, "u_photo"), 0);
        gl.uniform1i(gl.getUniformLocation(refineProg, "u_depth"), 1);
        state.refine = {
          prog: refineProg, vao: gl.createVertexArray(),
          px: gl.getUniformLocation(refineProg, "u_px"),
          rad: gl.getUniformLocation(refineProg, "u_rad"),
          sc: gl.getUniformLocation(refineProg, "u_sc"),
        };
      } catch (error) {
        state.prog2 = null;
        state.refine = null;
      }
      // The matte combiner is optional: without it the layered path falls back
      // to one draw per matte.
      state.combine = null;
      try {
        const prog = createProgram(gl, COMBINE_VERT, COMBINE_FRAG);
        gl.uniform1i(gl.getUniformLocation(prog, "u_m"), 0);
        state.combine = {
          prog, vao: gl.createVertexArray(),
          smooth: gl.getUniformLocation(prog, "u_smooth"),
        };
      } catch (error) {
        state.combine = null;
      }
      gl.useProgram(state.prog);
    }

    function initGl() {
      if (state.gl) return true;
      let gl = null;
      try {
        gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
      } catch (error) {
        gl = null;
      }
      if (!gl) return false;
      state.gl = gl;
      try {
        buildGlResources();
      } catch (error) {
        // A driver that rejects the shaders: report "no WebGL" so the caller
        // shows the still image instead of a blank canvas.
        state.gl = null;
        state.prog = null;
        return false;
      }
      canvas.addEventListener("webglcontextlost", (event) => {
        // preventDefault asks the browser to restore the context later.
        event.preventDefault();
        state.lost = true;
        state.textures = {};
        state.layers = null;
      });
      canvas.addEventListener("webglcontextrestored", () => {
        try {
          buildGlResources();
          state.lost = false;
          uploadAll();
        } catch (error) {
          return;   // stays lost: the next restore event retries
        }
        state.dirty = true;
        resize();
        start();
      });
      resize();
      start();
      if (typeof ResizeObserver === "function") {
        // The canvas box changes without a window resize (fonts loading, the
        // lightbox opening, a layout shift): keep the drawing buffer in step.
        new ResizeObserver(() => resize(true)).observe(canvas);
      }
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

    function resize(fromObserver = false) {
      if (!state.gl) return;
      const rect = canvas.getBoundingClientRect();
      // A hidden canvas measures 0x0: the observer must not shrink the buffer to
      // nothing, and explicit callers keep the old window-size fallback.
      if (fromObserver && (rect.width < 1 || rect.height < 1)) return;
      const width = Math.max(1, rect.width || window.innerWidth);
      const height = Math.max(1, rect.height || window.innerHeight);
      let dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (width * height * dpr * dpr > MAX_PIXELS) dpr = Math.sqrt(MAX_PIXELS / (width * height));
      const pixelWidth = Math.max(1, Math.round(width * dpr));
      const pixelHeight = Math.max(1, Math.round(height * dpr));
      // Assigning canvas.width clears the buffer even when the value is the
      // same, so only touch it on a real change.
      if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
      }
      state.dirty = true;
      if (!state.lost) state.gl.viewport(0, 0, canvas.width, canvas.height);
    }

    function fit() {
      const { w, h } = state.image;
      const scale = state.fitMode === "cover"
        ? Math.max(canvas.width / w, canvas.height / h)
        : Math.min(canvas.width / w, canvas.height / h);
      return [(w * scale) / canvas.width, (h * scale) / canvas.height];
    }

    // Renderer 2: plate behind, then the photo warped by the edge-snapped depth with a z-buffer, folded triangles
    // culled and stretched fragments discarded; at the far end the real right eye is composited the same way.
    function render2(fx, fy, amp) {
      const gl = state.gl;
      const L = state.loc2;
      const cap = state.disparity > 0 ? (state.disparity / state.image.w) * (2 * fx) : 0;
      const overscan = 1.03;
      gl.useProgram(state.prog2);
      gl.bindVertexArray(state.grid.vao);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.uniform2f(L.fit, fx, fy);
      gl.uniform1f(L.amp, amp);
      gl.uniform1f(L.anchor, state.anchor);
      gl.uniform1f(L.overscan, overscan);
      gl.uniform1f(L.cap, cap);
      gl.uniform2f(L.nominal, 1 / (fx * canvas.width * overscan), 1 / (fy * canvas.height * overscan));
      gl.clearColor(0, 0, 0, 0);
      gl.clearDepth(1);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      const bind = (unit, texture) => {
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, texture);
      };
      const draw = (grid) => {
        gl.bindVertexArray(grid.vao);
        gl.drawElements(gl.TRIANGLES, grid.count, gl.UNSIGNED_INT, 0);
      };
      // The grid's triangles are clockwise on screen; a fold reverses them to counter-clockwise.
      gl.frontFace(gl.CW);
      gl.cullFace(gl.BACK);
      // 1. Underlay: the inpainted plate (or, without layers, the plain photo) with no culling of stretch:
      // whatever the foreground gives up shows this.
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.disable(gl.CULL_FACE);
      gl.uniform1f(L.zscale, 0);
      gl.uniform1f(L.parallax, state.parallax);
      gl.uniform1f(L.eye, 0);
      gl.uniform1f(L.alpha, 1);
      gl.uniform1f(L.kill, 0);
      if (state.layers) {
        bind(0, state.layers.plateScene);
        bind(1, state.layers.plateDepth);
        draw(state.gridCoarse);
      } else {
        bind(0, state.textures.photo);
        bind(1, state.textures.depth);
        draw(state.grid);
      }
      // 2. Foreground: photo at the refined depth, nearer wins, rubber bands dropped.
      if (state.tune.z) gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LESS);
      if (state.tune.cull) gl.enable(gl.CULL_FACE);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.uniform1f(L.zscale, 1);
      gl.uniform1f(L.kill, state.tune.stretch > 0 ? 1 / state.tune.stretch : 0);
      bind(0, state.textures.photo);
      bind(1, state.textures.depth2);
      draw(state.grid);
      // 3. Far end: the real right eye, same rules, drawn over the left composite.
      const mix = !state.textures.right ? 0 : smoothstep(0.98, 1, state.parallax);
      if (mix > 0.001) {
        gl.clear(gl.DEPTH_BUFFER_BIT);
        gl.uniform1f(L.eye, 1);
        gl.uniform1f(L.alpha, mix);
        bind(0, state.textures.right);
        draw(state.grid);
      }
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.CULL_FACE);
      gl.disable(gl.BLEND);
      gl.frontFace(gl.CCW);
      gl.useProgram(state.prog);
    }

    function render(now) {
      if (state.paused) {
        state.running = false;
        return;
      }
      requestAnimationFrame(render);
      if (!state.gl || !state.prog || state.lost) return;
      const gl = state.gl;
      if (!state.image) {
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        return;
      }
      // Nothing uploaded yet (before load(), or between a context restore and
      // its texture upload): drawing would sample unbound textures.
      if (!state.textures.photo || !state.textures.depth) return;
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
      if (state.renderer === 2 && !state.depthMode && state.prog2 && state.textures.depth2) {
        render2(fx, fy, amp);
        return;
      }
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
        // 2. Background plate: the scene with the objects inpainted away, at the
        // background's own depth, drawn only where an object's matte covers.
        // 3. Objects: the scene texture with the matte as alpha, drawn over the
        // plate. Both passes use the pre-combined coverage textures (one draw
        // each); QA switches and a failed combiner use one draw per matte.
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        if (layers.combined && !fix) {
          gl.uniform1f(state.loc.useMask, 1);
          bind(0, layers.plateScene);
          bind(1, layers.plateDepth);
          bind(2, layers.combined.plate);
          drawPlate();
          bind(0, state.textures.photo);
          bind(1, state.textures.depth);
          bind(2, layers.combined.object);
          gl.uniform1f(state.loc.flat, -1);
          drawScene();
        } else {
          gl.uniform1f(state.loc.useMask, 2);
          bind(0, layers.plateScene);
          bind(1, layers.plateDepth);
          for (let i = 0; i < layers.masks.length && fix !== "N"; i += 1) {
            bind(2, layers.masks[i]);
            drawPlate();
          }
          gl.uniform1f(state.loc.useMask, 1);
          bind(0, state.textures.photo);
          bind(1, state.textures.depth);
          for (let i = 0; i < layers.masks.length; i += 1) {
            bind(2, layers.masks[i]);
            const md = state.maskDepths[i];
            gl.uniform1f(state.loc.flat, fix === "B" && typeof md === "number" ? md : -1);
            drawScene();
          }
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
        // Bind both units explicitly. Relying on what the last frame (or the last
        // texture upload, which binds on whichever unit is active) left behind made
        // the depth view show a matte when it was switched on right after the
        // layers loaded.
        bind(0, state.textures.photo);
        bind(1, state.textures.depth);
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

    // ---- GPU upload (derived from state.src, so it can be redone on restore) ----

    function deleteTex(tex) {
      if (tex && state.gl && !state.lost) state.gl.deleteTexture(tex);
    }

    function uploadPhoto() {
      const gl = state.gl;
      if (!gl || state.lost) return;
      deleteTex(state.textures.photo);
      deleteTex(state.textures.depth);
      state.textures.photo = null;
      state.textures.depth = null;
      if (!state.src.scene || !state.src.depth) return;
      state.textures.photo = textureFrom(state.src.scene, gl.RGBA8, gl.RGBA);
      state.textures.depth = textureFrom(state.src.depth, gl.R8, gl.RED, true);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, state.textures.photo);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, state.textures.depth);
      if (state.renderer === 2) bakeDepth2();
    }

    // Renderer 2: depth snapped to the photo's colour edges, at scene resolution.
    function bakeDepth2() {
      const gl = state.gl;
      deleteTex(state.textures.depth2);
      state.textures.depth2 = null;
      const r = state.refine;
      if (!r || !state.textures.photo || !state.textures.depth || state.lost) return;
      const w = state.src.scene.naturalWidth;
      const h = state.src.scene.naturalHeight;
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, w, h, 0, gl.RED, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      const fbo = gl.createFramebuffer();
      const previous = gl.getParameter(gl.VIEWPORT);
      let ok = true;
      try {
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
        if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw new Error("fbo");
        gl.viewport(0, 0, w, h);
        gl.disable(gl.BLEND);
        gl.disable(gl.DEPTH_TEST);
        gl.useProgram(r.prog);
        gl.bindVertexArray(r.vao);
        gl.uniform2f(r.px, 1 / w, 1 / h);
        gl.uniform1f(r.rad, state.tune.rad);
        gl.uniform1f(r.sc, state.tune.sc);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, state.textures.photo);
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, state.textures.depth);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      } catch (error) {
        ok = false;
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.deleteFramebuffer(fbo);
      gl.viewport(previous[0], previous[1], previous[2], previous[3]);
      gl.useProgram(state.prog);
      gl.bindVertexArray(state.grid.vao);
      if (!ok || gl.getError() !== gl.NO_ERROR) {
        gl.deleteTexture(tex);
        return;
      }
      state.textures.depth2 = tex;
    }

    function uploadRight() {
      const gl = state.gl;
      if (!gl || state.lost) return;
      deleteTex(state.textures.right);
      state.textures.right = state.src.right
        ? textureFrom(state.src.right, gl.RGBA8, gl.RGBA) : null;
    }

    // Bakes the object and plate coverage textures from the individual mattes
    // (see COMBINE_FRAG). Returns null if the GPU cannot render to R8, in which
    // case the viewer draws one pass per matte.
    function bakeCombined(masks, sizeSource) {
      const gl = state.gl;
      const combine = state.combine;
      if (!combine || !masks.length) return null;
      const width = sizeSource.naturalWidth || sizeSource.width;
      const height = sizeSource.naturalHeight || sizeSource.height;
      if (!width || !height) return null;
      const target = () => {
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, width, height, 0, gl.RED, gl.UNSIGNED_BYTE, null);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        return tex;
      };
      const object = target();
      const plate = target();
      const fbo = gl.createFramebuffer();
      const previous = gl.getParameter(gl.VIEWPORT);
      let ok = true;
      try {
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.viewport(0, 0, width, height);
        gl.useProgram(combine.prog);
        gl.bindVertexArray(combine.vao);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        gl.activeTexture(gl.TEXTURE0);
        for (const [tex, smooth] of [[object, 0], [plate, 1]]) {
          gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
          if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
            ok = false;
            break;
          }
          gl.clearColor(0, 0, 0, 0);
          gl.clear(gl.COLOR_BUFFER_BIT);
          gl.uniform1f(combine.smooth, smooth);
          for (const mask of masks) {
            gl.bindTexture(gl.TEXTURE_2D, mask);
            gl.drawArrays(gl.TRIANGLES, 0, 3);
          }
        }
      } catch (error) {
        ok = false;
      }
      gl.disable(gl.BLEND);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.deleteFramebuffer(fbo);
      gl.viewport(previous[0], previous[1], previous[2], previous[3]);
      gl.useProgram(state.prog);
      gl.bindVertexArray(state.grid.vao);
      if (!ok || gl.getError() !== gl.NO_ERROR) {
        gl.deleteTexture(object);
        gl.deleteTexture(plate);
        return null;
      }
      return { object, plate };
    }

    function uploadLayers() {
      const gl = state.gl;
      if (!gl || state.lost) return;
      dropLayerTextures();
      const source = state.src.layers;
      if (!source) return;
      const masks = source.masks.map((image) => textureFrom(image, gl.R8, gl.RED, true));
      state.layers = {
        plateScene: textureFrom(source.plateScene, gl.RGBA8, gl.RGBA),
        plateDepth: textureFrom(source.plateDepth, gl.R8, gl.RED, true),
        masks,
        combined: bakeCombined(masks, source.masks[0] || source.plateScene),
      };
    }

    function uploadAll() {
      uploadPhoto();
      uploadRight();
      uploadLayers();
    }

    function load(scene, depth, anchor) {
      if (!initGl()) return false;
      state.dirty = true;
      // The previous photo's right eye and layers must not leak into this one.
      state.src = { scene, depth, right: null, layers: null };
      dropLayerTextures();
      deleteTex(state.textures.right);
      state.textures.right = null;
      state.disparity = 0;
      state.maskDepths = [];
      uploadPhoto();
      state.image = { w: scene.naturalWidth, h: scene.naturalHeight };
      state.anchor = typeof anchor === "number" ? anchor : 0.5;
      resize();
      return true;
    }

    function setStrength(value) { state.strength = value; state.dirty = true; }

    // Drop the layered textures (photo change, clear, fallback to the
    // single-layer render).
    function dropLayerTextures() {
      const layers = state.layers;
      state.layers = null;
      if (!layers) return;
      deleteTex(layers.plateScene);
      deleteTex(layers.plateDepth);
      for (const mask of layers.masks) deleteTex(mask);
      if (layers.combined) {
        deleteTex(layers.combined.object);
        deleteTex(layers.combined.plate);
      }
    }

    function dropLayers() {
      state.src.layers = null;
      dropLayerTextures();
    }

    // The inpainted background plate (scene + depth) and the object mattes,
    // loaded after the photo is on screen. Until this succeeds the viewer keeps
    // the single-layer mesh, so an older build or share snapshot still renders.
    function setLayers(plateScene, plateDepth, maskImages) {
      if (!initGl() || !state.src.scene) return false;
      state.dirty = true;
      state.src.layers = { plateScene, plateDepth, masks: maskImages };
      uploadLayers();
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
      if (!initGl() || !state.src.scene) return;
      state.dirty = true;
      state.src.right = image;
      uploadRight();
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
      deleteTex(state.textures.photo);
      deleteTex(state.textures.depth);
      deleteTex(state.textures.right);
      deleteTex(state.textures.depth2);
      state.textures = {};
      dropLayers();
      state.src = { scene: null, depth: null, right: null, layers: null };
      state.image = null;
      state.disparity = 0;
      if (state.lost) return;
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

    // 1 = original rubber-sheet mesh, 2 = z-tested, stretch-culled mesh over an edge-snapped depth.
    function setRenderer(n) {
      state.renderer = n === 2 ? 2 : 1;
      if (state.renderer === 2 && state.textures.photo && !state.textures.depth2) bakeDepth2();
      state.dirty = true;
    }

    // QA / tuning: { stretch, refine, rad, sc }; changing refine/rad/sc rebakes the refined depth.
    function setTune(o) {
      Object.assign(state.tune, o);
      if (state.renderer === 2 && state.textures.photo) bakeDepth2();
      state.dirty = true;
    }

    function setFix(mode) {
      state.fix = mode || "";
      state.dirty = true;
    }

    return { load, resize, clear, setStrength, setFit, setSway, setDepthMode, setTarget,
             notePointer, setPaused, setRight, setDisparity, setLayers,
             setMaskDepths, setFix, setRenderer, setTune };
  }

  return { create };
})();
