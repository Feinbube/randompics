// Immersive WebXR mode for the stereo viewer. The photo becomes a
// world-locked panel whose vertices are pushed along the view axis by the
// depth map, so each eye and every head position gets real parallax from
// geometry. This is a separate WebGL context on its own canvas: the pointer
// driven 2.5D mesh in viewer.js is untouched and stays the default.

window.RPXr = (function () {
  const VERT = `#version 300 es
in vec2 a_uv;
uniform sampler2D u_depth;
uniform mat4 u_mvp;
uniform vec2 u_size;
uniform float u_anchor;
uniform float u_relief;
out vec2 v_uv;
void main() {
  float d = texture(u_depth, a_uv).r;
  float edge = smoothstep(0.0, 0.02, a_uv.x) * smoothstep(0.0, 0.02, 1.0 - a_uv.x)
             * smoothstep(0.0, 0.02, a_uv.y) * smoothstep(0.0, 0.02, 1.0 - a_uv.y);
  vec3 pos = vec3((a_uv.x - 0.5) * u_size.x,
                  (a_uv.y - 0.5) * u_size.y,
                  (d - u_anchor) * u_relief * edge);
  gl_Position = u_mvp * vec4(pos, 1.0);
  v_uv = a_uv;
}`;

  const FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_photo;
out vec4 outColor;
void main() {
  outColor = texture(u_photo, v_uv);
}`;

  const RAW_VERT = `#version 300 es
in vec2 a_uv;
uniform mat4 u_mvp;
uniform vec2 u_size;
uniform float u_uoffset;
out vec2 v_uv;
void main() {
  v_uv = vec2(u_uoffset + a_uv.x * 0.5, a_uv.y);
  vec3 pos = vec3((a_uv.x - 0.5) * u_size.x, (a_uv.y - 0.5) * u_size.y, 0.0);
  gl_Position = u_mvp * vec4(pos, 1.0);
}`;

  const RAW_FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_photo;
out vec4 outColor;
void main() {
  outColor = texture(u_photo, v_uv);
}`;

  const BAR_VERT = `#version 300 es
in vec2 a_uv;
uniform mat4 u_mvp;
uniform vec2 u_size;
out vec2 v_uv;
void main() {
  v_uv = a_uv;
  vec3 pos = vec3((a_uv.x - 0.5) * u_size.x, (a_uv.y - 0.5) * u_size.y, 0.0);
  gl_Position = u_mvp * vec4(pos, 1.0);
}`;

  const BAR_FRAG = `#version 300 es
precision highp float;
in vec2 v_uv;
uniform sampler2D u_bar;
out vec4 outColor;
void main() {
  outColor = texture(u_bar, v_uv);
}`;

  const TINT_FRAG = `#version 300 es
precision highp float;
uniform vec4 u_color;
out vec4 outColor;
void main() {
  outColor = u_color;
}`;

  const GRID_X = 240;
  const GRID_Y = 180;
  const DISTANCE = 2.0;      // metres from the viewer to the photo plane
  const MAX_WIDTH = 1.7;     // metres; a 4:3 photo is 46° x 35° at DISTANCE
  const MAX_HEIGHT = 1.3;
  const RAW_WIDTH = 2.4;     // metres; the raw pair hangs like the Beam window
  const RAW_HEIGHT = 1.8;
  const BAR_WIDTH = 1.4;     // control strip under the picture
  const BAR_HEIGHT = 0.26;
  const BAR_GAP = 0.06;
  const WINDOW_KEY = "rp.xr.window.v2";   // v2: back to eye level, old poses ignored
  const WINDOW_DEFAULT = { x: 0, y: 0, z: -3 };   // metres in the session's local space

  // Column-major 4x4 helpers, the layout WebXR and WebGL expect.
  function multiply(a, b) {
    const out = new Float32Array(16);
    for (let column = 0; column < 4; column += 1) {
      for (let row = 0; row < 4; row += 1) {
        out[column * 4 + row] =
          a[row] * b[column * 4] +
          a[4 + row] * b[column * 4 + 1] +
          a[8 + row] * b[column * 4 + 2] +
          a[12 + row] * b[column * 4 + 3];
      }
    }
    return out;
  }

  function translation(x, y, z) {
    const out = new Float32Array(16);
    out[0] = 1; out[5] = 1; out[10] = 1; out[15] = 1;
    out[12] = x; out[13] = y; out[14] = z;
    return out;
  }

  function compile(gl, type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(shader));
    }
    return shader;
  }

  function create(canvas, barLabels) {
    const barText = Array.isArray(barLabels) && barLabels.length === 3
      ? barLabels : ["◀  Zurück", "Weiter  ▶", "✕  Beenden"];
    const state = {
      session: null, pending: null, layer: null, refSpace: null,
      gl: null, prog: null, loc: {}, photo: null, depth: null,
      indexCount: 0, ready: false, anchor: 0.5, relief: 0.6,
      finished: true, generation: 0, onEnd: null, starting: false, startToken: 0,
      scene: null, depthImage: null, sbs: null, size: null,
      mode: "depth", vao: null, raw: null, bar: null, hover: null,
      window: loadWindow(), lastSave: 0,
    };

    function clamp(value, low, high) {
      return Math.max(low, Math.min(high, value));
    }

    // The window pose survives sessions: what the user arranged once stays put.
    function loadWindow() {
      try {
        const stored = JSON.parse(localStorage.getItem(WINDOW_KEY) || "null");
        if (stored && ["x", "y", "z"].every((key) => Number.isFinite(stored[key]))) {
          return {
            x: clamp(stored.x, -5, 5),
            y: clamp(stored.y, -2, 5),
            z: clamp(stored.z, -8, -1),
          };
        }
      } catch (error) {
        /* storage unavailable */
      }
      return { ...WINDOW_DEFAULT };
    }

    function saveWindow() {
      try {
        localStorage.setItem(WINDOW_KEY, JSON.stringify(state.window));
      } catch (error) {
        /* storage unavailable */
      }
      state.lastSave = performance.now();
    }

    // Left stick moves the window sideways and up/down; the right stick pushes
    // it away and pulls it closer. Trigger/grip stay free for navigation.
    function applySticks(dt) {
      const session = state.session;
      if (!session || !session.inputSources || !dt) return;
      let moved = false;
      for (const source of session.inputSources) {
        const pad = source.gamepad;
        if (!pad || !pad.axes || pad.axes.length < 2) continue;
        const ax = pad.axes.length >= 4 ? pad.axes[2] : pad.axes[0];
        const ay = pad.axes.length >= 4 ? pad.axes[3] : pad.axes[1];
        if (Math.abs(ax) < 0.15 && Math.abs(ay) < 0.15) continue;
        const step = 0.8 * dt;
        if (source.handedness === "right") {
          state.window.z = clamp(state.window.z - ay * step, -8, -1);
        } else {
          state.window.x = clamp(state.window.x + ax * step, -5, 5);
          state.window.y = clamp(state.window.y - ay * step, -2, 5);
        }
        moved = true;
      }
      if (moved && performance.now() - state.lastSave > 1000) saveWindow();
    }

    function createProgram(gl, vertexSource, fragmentSource) {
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

    function buildGrid(gl, prog) {
      const verts = new Float32Array((GRID_X + 1) * (GRID_Y + 1) * 2);
      let v = 0;
      for (let y = 0; y <= GRID_Y; y += 1) {
        for (let x = 0; x <= GRID_X; x += 1) {
          verts[v++] = x / GRID_X;
          verts[v++] = y / GRID_Y;
        }
      }
      const indices = new Uint32Array(GRID_X * GRID_Y * 6);
      let i = 0;
      for (let y = 0; y < GRID_Y; y += 1) {
        for (let x = 0; x < GRID_X; x += 1) {
          const a = y * (GRID_X + 1) + x;
          const b = a + 1;
          const c = a + GRID_X + 1;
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
      state.vao = vao;
      state.indexCount = indices.length;
    }

    // Full-quad VAO for the raw stereo mode; the eye's half of the texture is
    // selected by a u-offset and the quad hangs as a flat window in space.
    function buildRawQuad(gl, prog) {
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([
        0, 0, 1, 0, 0, 1, 1, 1,
      ]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "a_uv");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      return vao;
    }

    function buildBarTexture(gl) {
      const surface = document.createElement("canvas");
      surface.width = 1536;
      surface.height = 256;
      const ctx = surface.getContext("2d");
      ctx.fillStyle = "#101216";
      ctx.fillRect(0, 0, surface.width, surface.height);
      const labels = barText;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "600 62px sans-serif";
      for (let i = 0; i < 3; i += 1) {
        const x = i * 512;
        ctx.fillStyle = "#191c21";
        ctx.fillRect(x + 10, 22, 492, 212);
        ctx.strokeStyle = "#3a4048";
        ctx.lineWidth = 4;
        ctx.strokeRect(x + 10, 22, 492, 212);
        ctx.fillStyle = "#f2eee6";
        ctx.fillText(labels[i], x + 256, 132);
      }
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, surface);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }

    function createTexture(gl, internal, format) {
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return { texture: tex, internal, format };
    }

    // The context is xrCompatible from the start, so makeXRCompatible() does
    // not force a context loss on the usual iGPU-page/dGPU-headset split.
    // If a loss happens anyway, the resources are rebuilt on restore.
    function ensureContext() {
      if (state.gl) return state.gl;
      const gl = canvas.getContext("webgl2", {
        antialias: true, alpha: false, xrCompatible: true,
      });
      if (!gl) return null;
      state.gl = gl;
      canvas.addEventListener("webglcontextlost", (event) => {
        event.preventDefault();
        state.ready = false;
      });
      canvas.addEventListener("webglcontextrestored", () => {
        if (!buildResources()) return;
        if (state.mode === "raw" && state.sbs) uploadRaw(state.sbs);
        else if (state.scene) uploadDepth(state.scene, state.depthImage);
      });
      return gl;
    }

    function buildResources() {
      const gl = state.gl;
      if (!gl) return false;
      state.prog = createProgram(gl, VERT, FRAG);
      state.loc = {
        mvp: gl.getUniformLocation(state.prog, "u_mvp"),
        size: gl.getUniformLocation(state.prog, "u_size"),
        anchor: gl.getUniformLocation(state.prog, "u_anchor"),
        relief: gl.getUniformLocation(state.prog, "u_relief"),
      };
      gl.uniform1i(gl.getUniformLocation(state.prog, "u_photo"), 0);
      gl.uniform1i(gl.getUniformLocation(state.prog, "u_depth"), 1);
      state.photo = createTexture(gl, gl.RGBA8, gl.RGBA);
      state.depth = createTexture(gl, gl.R8, gl.RED);
      buildGrid(gl, state.prog);
      const rawProg = createProgram(gl, RAW_VERT, RAW_FRAG);
      state.raw = {
        prog: rawProg,
        vao: buildRawQuad(gl, rawProg),
        loc: {
          mvp: gl.getUniformLocation(rawProg, "u_mvp"),
          size: gl.getUniformLocation(rawProg, "u_size"),
          uoffset: gl.getUniformLocation(rawProg, "u_uoffset"),
        },
      };
      gl.useProgram(rawProg);
      gl.uniform1i(gl.getUniformLocation(rawProg, "u_photo"), 0);
      const barProg = createProgram(gl, BAR_VERT, BAR_FRAG);
      const tintProg = createProgram(gl, BAR_VERT, TINT_FRAG);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      state.bar = {
        prog: barProg,
        tint: tintProg,
        vao: buildRawQuad(gl, barProg),
        tintVao: buildRawQuad(gl, tintProg),
        texture: buildBarTexture(gl),
        loc: {
          mvp: gl.getUniformLocation(barProg, "u_mvp"),
          size: gl.getUniformLocation(barProg, "u_size"),
        },
        tintLoc: {
          mvp: gl.getUniformLocation(tintProg, "u_mvp"),
          size: gl.getUniformLocation(tintProg, "u_size"),
          color: gl.getUniformLocation(tintProg, "u_color"),
        },
      };
      gl.useProgram(barProg);
      gl.uniform1i(gl.getUniformLocation(barProg, "u_bar"), 0);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.enable(gl.SCISSOR_TEST);
      state.ready = true;
      return true;
    }

    function uploadDepth(scene, depth) {
      state.scene = scene;
      state.depthImage = depth;
      const gl = state.gl;
      if (!gl || !state.ready) return;
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, state.photo.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, state.photo.internal, state.photo.format,
                    gl.UNSIGNED_BYTE, scene);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, state.depth.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, state.depth.internal, state.depth.format,
                    gl.UNSIGNED_BYTE, depth);

      // Fit the photo into a comfortable angular size instead of filling the
      // whole field of view; a 4:3 frame stays 4:3 on the panel.
      const aspect = (scene.naturalWidth || 4) / (scene.naturalHeight || 3);
      let width = MAX_WIDTH;
      let height = width / aspect;
      if (height > MAX_HEIGHT) {
        height = MAX_HEIGHT;
        width = height * aspect;
      }
      state.size = { width, height };
    }

    function uploadRaw(image) {
      state.sbs = image;
      const gl = state.gl;
      if (!gl || !state.ready) return;
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, state.photo.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, state.photo.internal, state.photo.format,
                    gl.UNSIGNED_BYTE, image);
      // Each eye gets one half; the halves are square-pixel crops of the pair.
      state.size = {
        width: (image.naturalWidth || 2) / 2,
        height: image.naturalHeight || 1,
      };
    }

    function frame(time, frameState) {
      const session = state.session;
      if (!session || !state.layer) return;
      let pose = null;
      try {
        pose = frameState.getViewerPose(state.refSpace);
      } catch (error) {
        pose = null;
      }
      const now = performance.now();
      const dt = state.lastFrame ? Math.min((now - state.lastFrame) / 1000, 0.1) : 0;
      state.lastFrame = now;
      // One bad frame must not stop the loop: a dead rAF chain leaves a frozen
      // image with a live session and no error anywhere.
      try {
        if (state.session === session && pose && state.ready) {
          if (state.mode === "raw") applySticks(dt);
          updateHover(frameState);
          draw(pose);
        }
      } catch (error) {
        /* skip this frame */
      }
      try {
        session.requestAnimationFrame(frame);
      } catch (error) {
        /* the session ended between the pose query and the next frame */
      }
    }

    function draw(pose) {
      if (!state.size) return;
      if (state.mode === "raw") {
        drawRaw(pose);
        return;
      }
      const gl = state.gl;
      const layer = state.layer;
      if (canvas.width !== layer.framebufferWidth) canvas.width = layer.framebufferWidth;
      if (canvas.height !== layer.framebufferHeight) canvas.height = layer.framebufferHeight;
      gl.bindFramebuffer(gl.FRAMEBUFFER, layer.framebuffer);
      gl.useProgram(state.prog);
      gl.bindVertexArray(state.vao);
      const model = translation(0, 0, -DISTANCE);
      gl.uniform2f(state.loc.size, state.size.width, state.size.height);
      gl.uniform1f(state.loc.anchor, state.anchor);
      gl.uniform1f(state.loc.relief, state.relief);
      for (const view of pose.views) {
        const viewport = layer.getViewport(view);
        if (!viewport) continue;
        gl.viewport(viewport.x, viewport.y, viewport.width, viewport.height);
        gl.scissor(viewport.x, viewport.y, viewport.width, viewport.height);
        gl.clearColor(0, 0, 0, 1);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.useProgram(state.prog);
        gl.bindVertexArray(state.vao);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, state.photo.texture);
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, state.depth.texture);
        const modelView = multiply(view.transform.inverse.matrix, model);
        gl.uniformMatrix4fv(state.loc.mvp, false, multiply(view.projectionMatrix, modelView));
        gl.drawElements(gl.TRIANGLES, state.indexCount, gl.UNSIGNED_INT, 0);
        drawBar(gl, view, barPose());
      }
    }

    // The raw window keeps a fixed angular size while its pose is movable.
    function rawWindowSize() {
      const aspect = (state.size ? state.size.width / state.size.height : 4 / 3);
      let width = RAW_WIDTH;
      let height = width / aspect;
      if (height > RAW_HEIGHT) {
        height = RAW_HEIGHT;
        width = height * aspect;
      }
      return { width, height };
    }

    function barPose() {
      if (state.mode === "raw") {
        const { height } = rawWindowSize();
        return {
          x: state.window.x,
          y: state.window.y - height / 2 - BAR_GAP - BAR_HEIGHT / 2,
          z: state.window.z,
          w: BAR_WIDTH,
          h: BAR_HEIGHT,
        };
      }
      const height = state.size ? state.size.height : MAX_HEIGHT;
      return {
        x: 0,
        y: -height / 2 - BAR_GAP - BAR_HEIGHT / 2,
        z: -DISTANCE,
        w: BAR_WIDTH,
        h: BAR_HEIGHT,
      };
    }

    // Hover is a ray-plane hit against the control strip: controllers and hands
    // both expose a targetRaySpace, so aiming + trigger activates a button.
    function updateHover(frameState) {
      const session = state.session;
      if (!session || !session.inputSources) {
        state.hover = null;
        return;
      }
      const pose = barPose();
      let hit = null;
      for (const source of session.inputSources) {
        if (!source.targetRaySpace) continue;
        let ray = null;
        try {
          ray = frameState.getPose(source.targetRaySpace, state.refSpace);
        } catch (error) {
          ray = null;
        }
        if (!ray) continue;
        const m = ray.transform.matrix;
        const dz = -m[10];
        if (Math.abs(dz) < 1e-5) continue;
        const t = (pose.z - m[14]) / dz;
        if (t <= 0) continue;
        const lx = m[12] - m[8] * t - pose.x;
        const ly = m[13] - m[9] * t - pose.y;
        if (Math.abs(lx) <= pose.w / 2 && Math.abs(ly) <= pose.h / 2) {
          hit = Math.min(2, Math.max(0, Math.floor((lx + pose.w / 2) / (pose.w / 3))));
          break;
        }
      }
      state.hover = hit;
    }

    function drawBar(gl, view, pose) {
      const bar = state.bar;
      if (!bar || !bar.texture) return;
      const model = translation(pose.x, pose.y, pose.z);
      const viewModel = multiply(view.transform.inverse.matrix, model);
      gl.useProgram(bar.prog);
      gl.bindVertexArray(bar.vao);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, bar.texture);
      gl.uniformMatrix4fv(bar.loc.mvp, false, multiply(view.projectionMatrix, viewModel));
      gl.uniform2f(bar.loc.size, pose.w, pose.h);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      if (state.hover !== null) {
        const cellW = pose.w / 3;
        const centreX = pose.x - pose.w / 2 + (state.hover + 0.5) * cellW;
        const mark = translation(centreX, pose.y, pose.z + 0.002);
        gl.useProgram(bar.tint);
        gl.bindVertexArray(bar.tintVao);
        gl.uniformMatrix4fv(bar.tintLoc.mvp, false,
          multiply(view.projectionMatrix, multiply(view.transform.inverse.matrix, mark)));
        gl.uniform2f(bar.tintLoc.size, cellW - 0.02, pose.h - 0.02);
        gl.uniform4f(bar.tintLoc.color, 0.64, 0.33, 0.18, 0.45);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
    }

    // Raw stereo: each eye gets its own half of the pair on a flat window at
    // RAW_DISTANCE, like the Beam viewer. No depth, no synthetic parallax.
    function drawRaw(pose) {
      const gl = state.gl;
      const layer = state.layer;
      if (canvas.width !== layer.framebufferWidth) canvas.width = layer.framebufferWidth;
      if (canvas.height !== layer.framebufferHeight) canvas.height = layer.framebufferHeight;
      gl.bindFramebuffer(gl.FRAMEBUFFER, layer.framebuffer);
      gl.useProgram(state.raw.prog);
      gl.bindVertexArray(state.raw.vao);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, state.photo.texture);
      const { width, height } = rawWindowSize();
      const model = translation(state.window.x, state.window.y, state.window.z);
      const bar = barPose();
      pose.views.forEach((view, index) => {
        const viewport = layer.getViewport(view);
        if (!viewport) return;
        gl.viewport(viewport.x, viewport.y, viewport.width, viewport.height);
        gl.scissor(viewport.x, viewport.y, viewport.width, viewport.height);
        gl.clearColor(0, 0, 0, 1);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.useProgram(state.raw.prog);
        gl.bindVertexArray(state.raw.vao);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, state.photo.texture);
        gl.uniform2f(state.raw.loc.size, width, height);
        const modelView = multiply(view.transform.inverse.matrix, model);
        gl.uniformMatrix4fv(state.raw.loc.mvp, false, multiply(view.projectionMatrix, modelView));
        const eye = view.eye || (index === 0 ? "left" : "right");
        gl.uniform1f(state.raw.loc.uoffset, eye === "right" ? 0.5 : 0);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        drawBar(gl, view, bar);
      });
    }

    function showDepth(scene, depth, anchor) {
      state.anchor = typeof anchor === "number" ? anchor : 0.5;
      uploadDepth(scene, depth);
    }

    function showRaw(image) {
      uploadRaw(image);
    }

    async function start(options) {
      if (state.session || state.pending || state.starting) return false;
      if (!navigator.xr || typeof navigator.xr.requestSession !== "function") {
        throw new Error("WebXR wird nicht unterstützt");
      }
      const gl = ensureContext();
      if (!gl) throw new Error("WebGL2 fehlt");

      // The session request needs the click's user activation, so it comes
      // before any other await. The token makes this start cancellable: end()
      // bumps it, and a start whose token moved on must not open a session.
      state.starting = true;
      const token = (state.startToken += 1);
      let session;
      try {
        session = await navigator.xr.requestSession("immersive-vr");
      } catch (error) {
        state.starting = false;
        if (token !== state.startToken) return false;
        throw error;
      }
      if (token !== state.startToken) {
        state.starting = false;
        session.end().catch(() => {});
        return false;
      }
      const generation = (state.generation += 1);
      state.pending = session;
      state.finished = false;
      state.onEnd = options.onEnd;
      session.addEventListener("end", () => finish(generation));
      try {
        await gl.makeXRCompatible();
        if (state.finished) { state.starting = false; return false; }
        if (!state.ready) buildResources();
        state.session = session;
        state.pending = null;
        state.layer = new XRWebGLLayer(session, gl, {
          antialias: true, alpha: false, depth: true, framebufferScaleFactor: 1.0,
        });
        session.updateRenderState({ baseLayer: state.layer });
        state.refSpace = await session.requestReferenceSpace("local");
        if (state.finished) { state.starting = false; return false; }
        state.mode = options.mode === "raw" ? "raw" : "depth";
        state.anchor = typeof options.anchor === "number" ? options.anchor : 0.5;
        state.relief = Math.max(0, Math.min(0.9, Number(options.relief) || 0));
        const payload = await options.images();
        if (state.finished) { state.starting = false; return false; }
        if (state.mode === "raw") uploadRaw(payload[0]);
        else uploadDepth(payload[0], payload[1]);
        session.addEventListener("selectstart", () => {
          if (state.hover === 0) {
            if (options.onPrev) options.onPrev();
            return;
          }
          if (state.hover === 2) {
            session.end().catch(() => {});
            return;
          }
          if (options.onNext) options.onNext();
        });
        session.addEventListener("squeezestart", () => options.onPrev && options.onPrev());
        session.requestAnimationFrame(frame);
        state.starting = false;
        return true;
      } catch (error) {
        state.starting = false;
        try { await session.end(); } catch (ignored) { /* already closed */ }
        finish(generation, options.onEnd);
        throw error;
      }
    }

    // generation guards against a late 'end' from a previous session clearing
    // the state of a newer one.
    function finish(generation, onEnd) {
      if (generation !== undefined && generation !== state.generation) return;
      if (state.finished) return;
      state.finished = true;
      state.starting = false;
      if (state.mode === "raw") saveWindow();
      state.session = null;
      state.pending = null;
      state.layer = null;
      state.refSpace = null;
      const callback = onEnd || state.onEnd;
      state.onEnd = null;
      if (callback) callback();
    }

    function end() {
      // Also covers the windows where start() is still awaiting: before
      // requestSession resolves, cancel the pending start; after it resolves,
      // end the session it opened.
      const session = state.session || state.pending;
      if (!session) {
        // No session yet: cancel the in-flight start instead.
        state.startToken += 1;
        state.starting = false;
        return;
      }
      const generation = state.generation;
      session.end().catch(() => finish(generation));
    }

    return { start, showDepth, showRaw, end };
  }

  function supported() {
    if (!navigator.xr || typeof navigator.xr.isSessionSupported !== "function") {
      return Promise.resolve(false);
    }
    return navigator.xr.isSessionSupported("immersive-vr").catch(() => false);
  }

  return { create, supported };
})();
