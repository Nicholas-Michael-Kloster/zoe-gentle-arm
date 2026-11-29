/* zoe-gentle-arm — Original Zero-CDN WebGL1 Binary STL 3D Viewer
 * 100% original from-scratch DataView binary STL parser, 4x4 matrix math,
 * non-indexed WebGL1 renderer, and 2D depth-sorted canvas fallback.
 * Zero animation loops: renders synchronously on load and user interaction only.
 */
(function (global) {
  "use strict";

  const MAX_STL_BYTES = 50 * 1024 * 1024;
  const DEG2RAD = Math.PI / 180;

  // Fallback embedded catalog in case manifest.json fetch is unavailable (e.g. file://)
  const FALLBACK_MANIFEST = {
    pediatric_sizes: {
      small: { age_range_years: "4-6", forearm_length_mm: 160.0, liner_allowance_mm: 2.8, growth_slot_travel_mm: 20.0, palm_width_mm: 54.0 },
      medium: { age_range_years: "7-9", forearm_length_mm: 190.0, liner_allowance_mm: 3.0, growth_slot_travel_mm: 25.0, palm_width_mm: 62.0 },
      large: { age_range_years: "10-12", forearm_length_mm: 225.0, liner_allowance_mm: 3.2, growth_slot_travel_mm: 30.0, palm_width_mm: 70.0 }
    },
    stl_parts: [
      { id: "transradial_assembly_M", label: "Transradial Assembly (Medium, 7-9y)", path: "./cad/stl/transradial_assembly_M.stl", color_hex: "#256d9c", size_key: "medium", is_assembly: true },
      { id: "full_arm_assembly_M", label: "Full-Arm Above-Elbow Assembly (Medium, 7-9y)", path: "./cad/stl/full_arm_assembly_M.stl", color_hex: "#256d9c", size_key: "medium", is_assembly: true },
      { id: "transradial_assembly_S", label: "Transradial Assembly (Small, 4-6y)", path: "./cad/stl/transradial_assembly_S.stl", color_hex: "#2c82a8", size_key: "small", is_assembly: true },
      { id: "transradial_assembly_L", label: "Transradial Assembly (Large, 10-12y)", path: "./cad/stl/transradial_assembly_L.stl", color_hex: "#1d5b86", size_key: "large", is_assembly: true },
      { id: "forearm_socket_M", label: "Forearm Socket Shell (Medium)", path: "./cad/stl/forearm_socket_M.stl", color_hex: "#2b78a6", size_key: "medium", is_assembly: false },
      { id: "washable_liner_spacer_M", label: "Breathable Washable Liner Spacer (Medium)", path: "./cad/stl/washable_liner_spacer_M.stl", color_hex: "#3ba89f", size_key: "medium", is_assembly: false },
      { id: "passive_clutch_assembly", label: "Passive Force-Limiting Clutch (1.5-3.0 N)", path: "./cad/stl/passive_clutch_assembly.stl", color_hex: "#d97724", size_key: "all", is_assembly: false },
      { id: "compliant_palm_M", label: "Compliant Palm Block (Medium)", path: "./cad/stl/compliant_palm_M.stl", color_hex: "#3b65b0", size_key: "medium", is_assembly: false },
      { id: "pinch_free_fingers_M", label: "Pinch-Free Articulated Fingers (Medium)", path: "./cad/stl/pinch_free_fingers_M.stl", color_hex: "#4d8fd6", size_key: "medium", is_assembly: false },
      { id: "upper_arm_cuff_M", label: "Above-Elbow Humeral Cuff (Medium)", path: "./cad/stl/upper_arm_cuff_M.stl", color_hex: "#546b82", size_key: "medium", is_assembly: false },
      { id: "hinged_elbow_joint_M", label: "Pinch-Free Hinged Elbow Joint (0-135 deg, Medium)", path: "./cad/stl/hinged_elbow_joint_M.stl", color_hex: "#6a7f96", size_key: "medium", is_assembly: false },
      { id: "humeral_growth_rail_M", label: "5-Position Humeral Growth Rail (Medium)", path: "./cad/stl/humeral_growth_rail_M.stl", color_hex: "#7c8ea3", size_key: "medium", is_assembly: false }
    ]
  };

  function hexToRgb01(hex) {
    const clean = (hex || "#256d9c").replace("#", "");
    const num = parseInt(clean.length === 6 ? clean : "256d9c", 16);
    return [((num >> 16) & 255) / 255, ((num >> 8) & 255) / 255, (num & 255) / 255];
  }

  // --- Original Strict Binary STL Parser ---
  function computeSmoothNormals(positions, flatNormals) {
    const vertCount = positions.length / 3;
    const smooth = new Float32Array(positions.length);
    const accum = new Map();

    for (let i = 0; i < vertCount; i++) {
      const i3 = i * 3;
      const qx = Math.round(positions[i3] * 1e4);
      const qy = Math.round(positions[i3 + 1] * 1e4);
      const qz = Math.round(positions[i3 + 2] * 1e4);
      const key = qx + "|" + qy + "|" + qz;
      let entry = accum.get(key);
      if (!entry) {
        entry = [0, 0, 0];
        accum.set(key, entry);
      }
      entry[0] += flatNormals[i3];
      entry[1] += flatNormals[i3 + 1];
      entry[2] += flatNormals[i3 + 2];
    }

    for (let i = 0; i < vertCount; i++) {
      const i3 = i * 3;
      const qx = Math.round(positions[i3] * 1e4);
      const qy = Math.round(positions[i3 + 1] * 1e4);
      const qz = Math.round(positions[i3 + 2] * 1e4);
      const key = qx + "|" + qy + "|" + qz;
      const entry = accum.get(key);
      const len = Math.hypot(entry[0], entry[1], entry[2]);
      if (len > 1e-10) {
        smooth[i3] = entry[0] / len;
        smooth[i3 + 1] = entry[1] / len;
        smooth[i3 + 2] = entry[2] / len;
      } else {
        smooth[i3] = flatNormals[i3];
        smooth[i3 + 1] = flatNormals[i3 + 1];
        smooth[i3 + 2] = flatNormals[i3 + 2];
      }
    }
    return smooth;
  }

  function parseBinaryStl(arrayBuffer, maxBytes) {
    const limit = typeof maxBytes === "number" ? maxBytes : MAX_STL_BYTES;
    if (!(arrayBuffer instanceof ArrayBuffer)) {
      throw new Error("Expected ArrayBuffer for binary STL");
    }
    const byteLength = arrayBuffer.byteLength;
    if (byteLength === 0) {
      throw new Error("STL file is empty (0 bytes)");
    }
    if (byteLength > limit) {
      throw new Error("STL file exceeds " + Math.round(limit / (1024 * 1024)) + " MB safety limit");
    }
    if (byteLength < 84) {
      throw new Error("Invalid STL: file shorter than 84-byte binary header (" + byteLength + " bytes)");
    }

    const headerBytes = new Uint8Array(arrayBuffer, 0, 80);
    let headerText = "";
    if (typeof TextDecoder !== "undefined") {
      headerText = new TextDecoder("ascii").decode(headerBytes);
    } else {
      for (let i = 0; i < 80; i++) headerText += String.fromCharCode(headerBytes[i]);
    }
    headerText = headerText.replace(/\0/g, "").trim();

    const view = new DataView(arrayBuffer);
    const triCount = view.getUint32(80, true);
    const expectedBytes = 84 + triCount * 50;

    if (headerText.toLowerCase().startsWith("solid") && expectedBytes !== byteLength) {
      throw new Error("ASCII STL is not supported; please provide a binary .stl file");
    }
    if (triCount === 0) {
      throw new Error("Binary STL contains 0 triangles");
    }
    if (expectedBytes !== byteLength) {
      throw new Error(
        "Binary STL byte-length mismatch: expected " + expectedBytes +
        " bytes for " + triCount + " triangles, got " + byteLength + " bytes"
      );
    }

    const positions = new Float32Array(triCount * 9);
    const flatNormals = new Float32Array(triCount * 9);

    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    let totalAreaMm2 = 0.0;
    let totalVol6 = 0.0;
    let cxAcc = 0.0, cyAcc = 0.0, czAcc = 0.0;

    let offset = 84;
    for (let t = 0; t < triCount; t++) {
      const snx = view.getFloat32(offset, true);
      const sny = view.getFloat32(offset + 4, true);
      const snz = view.getFloat32(offset + 8, true);

      const x0 = view.getFloat32(offset + 12, true);
      const y0 = view.getFloat32(offset + 16, true);
      const z0 = view.getFloat32(offset + 20, true);

      const x1 = view.getFloat32(offset + 24, true);
      const y1 = view.getFloat32(offset + 28, true);
      const z1 = view.getFloat32(offset + 32, true);

      const x2 = view.getFloat32(offset + 36, true);
      const y2 = view.getFloat32(offset + 40, true);
      const z2 = view.getFloat32(offset + 44, true);

      if (
        !Number.isFinite(x0) || !Number.isFinite(y0) || !Number.isFinite(z0) ||
        !Number.isFinite(x1) || !Number.isFinite(y1) || !Number.isFinite(z1) ||
        !Number.isFinite(x2) || !Number.isFinite(y2) || !Number.isFinite(z2)
      ) {
        throw new Error("Binary STL contains non-finite vertex coordinates at triangle " + t);
      }

      offset += 50;

      const base = t * 9;
      positions[base] = x0; positions[base + 1] = y0; positions[base + 2] = z0;
      positions[base + 3] = x1; positions[base + 4] = y1; positions[base + 5] = z1;
      positions[base + 6] = x2; positions[base + 7] = y2; positions[base + 8] = z2;

      if (x0 < minX) minX = x0; if (y0 < minY) minY = y0; if (z0 < minZ) minZ = z0;
      if (x1 < minX) minX = x1; if (y1 < minY) minY = y1; if (z1 < minZ) minZ = z1;
      if (x2 < minX) minX = x2; if (y2 < minY) minY = y2; if (z2 < minZ) minZ = z2;

      if (x0 > maxX) maxX = x0; if (y0 > maxY) maxY = y0; if (z0 > maxZ) maxZ = z0;
      if (x1 > maxX) maxX = x1; if (y1 > maxY) maxY = y1; if (z1 > maxZ) maxZ = z1;
      if (x2 > maxX) maxX = x2; if (y2 > maxY) maxY = y2; if (z2 > maxZ) maxZ = z2;

      const e1x = x1 - x0, e1y = y1 - y0, e1z = z1 - z0;
      const e2x = x2 - x0, e2y = y2 - y0, e2z = z2 - z0;
      const nx = e1y * e2z - e1z * e2y;
      const ny = e1z * e2x - e1x * e2z;
      const nz = e1x * e2y - e1y * e2x;
      const dblArea = Math.hypot(nx, ny, nz);

      totalAreaMm2 += 0.5 * dblArea;

      // Signed volume * 6 = dot(v0, cross(v1, v2))
      const c12x = y1 * z2 - z1 * y2;
      const c12y = z1 * x2 - x1 * z2;
      const c12z = x1 * y2 - y1 * x2;
      const v6 = x0 * c12x + y0 * c12y + z0 * c12z;
      totalVol6 += v6;
      cxAcc += v6 * (x0 + x1 + x2) * 0.25;
      cyAcc += v6 * (y0 + y1 + y2) * 0.25;
      czAcc += v6 * (z0 + z1 + z2) * 0.25;

      let fnx, fny, fnz;
      if (dblArea > 1e-12) {
        fnx = nx / dblArea;
        fny = ny / dblArea;
        fnz = nz / dblArea;
      } else {
        const slen = Math.hypot(snx, sny, snz);
        if (slen > 1e-12 && Number.isFinite(slen)) {
          fnx = snx / slen; fny = sny / slen; fnz = snz / slen;
        } else {
          fnx = 0; fny = 0; fnz = 1;
        }
      }

      flatNormals[base] = fnx; flatNormals[base + 1] = fny; flatNormals[base + 2] = fnz;
      flatNormals[base + 3] = fnx; flatNormals[base + 4] = fny; flatNormals[base + 5] = fnz;
      flatNormals[base + 6] = fnx; flatNormals[base + 7] = fny; flatNormals[base + 8] = fnz;
    }

    const bboxMin = [minX, minY, minZ];
    const bboxMax = [maxX, maxY, maxZ];
    const bboxSize = [maxX - minX, maxY - minY, maxZ - minZ];
    const bboxCenter = [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5];
    const centroid = Math.abs(totalVol6) > 1e-9
      ? [cxAcc / totalVol6, cyAcc / totalVol6, czAcc / totalVol6]
      : bboxCenter.slice();

    const smoothNormals = computeSmoothNormals(positions, flatNormals);

    return {
      header: headerText || "(empty ASCII header)",
      triCount: triCount,
      vertexCount: triCount * 3,
      byteLength: byteLength,
      positions: positions,
      flatNormals: flatNormals,
      smoothNormals: smoothNormals,
      bboxMin: bboxMin,
      bboxMax: bboxMax,
      bboxSize: bboxSize,
      bboxCenter: bboxCenter,
      centroid: centroid,
      volumeCm3: totalVol6 / 6000.0,
      surfaceAreaCm2: totalAreaMm2 / 100.0
    };
  }

  // --- Original Column-Major 4x4 Matrix Math ---
  function mat4Identity() {
    return new Float32Array([
      1, 0, 0, 0,
      0, 1, 0, 0,
      0, 0, 1, 0,
      0, 0, 0, 1
    ]);
  }

  function mat4Multiply(a, b) {
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      const b0 = b[c * 4];
      const b1 = b[c * 4 + 1];
      const b2 = b[c * 4 + 2];
      const b3 = b[c * 4 + 3];
      out[c * 4] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3;
      out[c * 4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3;
      out[c * 4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3;
      out[c * 4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3;
    }
    return out;
  }

  function mat4Translate(tx, ty, tz) {
    return new Float32Array([
      1, 0, 0, 0,
      0, 1, 0, 0,
      0, 0, 1, 0,
      tx, ty, tz, 1
    ]);
  }

  function mat4RotateY(rad) {
    const c = Math.cos(rad);
    const s = Math.sin(rad);
    return new Float32Array([
      c, 0, -s, 0,
      0, 1, 0, 0,
      s, 0, c, 0,
      0, 0, 0, 1
    ]);
  }

  function mat4Perspective(fovYRad, aspect, near, far) {
    const f = 1.0 / Math.tan(fovYRad * 0.5);
    const nf = 1.0 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0
    ]);
  }

  function mat4LookAt(eye, target, up) {
    let fx = target[0] - eye[0];
    let fy = target[1] - eye[1];
    let fz = target[2] - eye[2];
    const flen = Math.hypot(fx, fy, fz) || 1;
    fx /= flen; fy /= flen; fz /= flen;

    let sx = fy * up[2] - fz * up[1];
    let sy = fz * up[0] - fx * up[2];
    let sz = fx * up[1] - fy * up[0];
    const slen = Math.hypot(sx, sy, sz) || 1;
    sx /= slen; sy /= slen; sz /= slen;

    const ux = sy * fz - sz * fy;
    const uy = sz * fx - sx * fz;
    const uz = sx * fy - sy * fx;

    return new Float32Array([
      sx, ux, -fx, 0,
      sy, uy, -fy, 0,
      sz, uz, -fz, 0,
      -(sx * eye[0] + sy * eye[1] + sz * eye[2]),
      -(ux * eye[0] + uy * eye[1] + uz * eye[2]),
      (fx * eye[0] + fy * eye[1] + fz * eye[2]),
      1
    ]);
  }

  function mat4Normal3x3(m) {
    // Upper-left 3x3 inverse transpose (rigid rotation/translation safe)
    const a00 = m[0], a01 = m[4], a02 = m[8];
    const a10 = m[1], a11 = m[5], a12 = m[9];
    const a20 = m[2], a21 = m[6], a22 = m[10];

    const b01 = a22 * a11 - a12 * a21;
    const b11 = -a22 * a10 + a12 * a20;
    const b21 = a21 * a10 - a11 * a20;
    let det = a00 * b01 + a01 * b11 + a02 * b21;
    if (Math.abs(det) < 1e-10) {
      return new Float32Array([1, 0, 0, 0, 1, 0, 0, 0, 1]);
    }
    det = 1.0 / det;
    // Transpose of inverse in column-major order
    return new Float32Array([
      b01 * det,
      b11 * det,
      b21 * det,
      (-a22 * a01 + a02 * a21) * det,
      (a22 * a00 - a02 * a20) * det,
      (-a21 * a00 + a01 * a20) * det,
      (a12 * a01 - a02 * a11) * det,
      (-a12 * a00 + a02 * a10) * det,
      (a11 * a00 - a01 * a10) * det
    ]);
  }

  function transformPointMat4(m, p) {
    const x = p[0], y = p[1], z = p[2];
    return [
      m[0] * x + m[4] * y + m[8] * z + m[12],
      m[1] * x + m[5] * y + m[9] * z + m[13],
      m[2] * x + m[6] * y + m[10] * z + m[14]
    ];
  }

  // --- WebGL1 Renderer ---
  const VERT_SRC = [
    "attribute vec3 aPosition;",
    "attribute vec3 aNormal;",
    "uniform mat4 uModel;",
    "uniform mat4 uViewProj;",
    "uniform mat3 uNormalMat;",
    "varying vec3 vWorldPos;",
    "varying vec3 vNormal;",
    "void main(void) {",
    "  vec4 wp = uModel * vec4(aPosition, 1.0);",
    "  vWorldPos = wp.xyz;",
    "  vNormal = normalize(uNormalMat * aNormal);",
    "  gl_Position = uViewProj * wp;",
    "}"
  ].join("\n");

  const FRAG_SRC = [
    "precision mediump float;",
    "uniform vec3 uColor;",
    "uniform vec3 uViewPos;",
    "varying vec3 vWorldPos;",
    "varying vec3 vNormal;",
    "void main(void) {",
    "  vec3 N = normalize(vNormal);",
    "  if (!gl_FrontFacing) N = -N;",
    "  vec3 L1 = normalize(vec3(0.55, -0.65, 0.85));",
    "  vec3 L2 = normalize(vec3(-0.70, 0.50, 0.30));",
    "  vec3 V = normalize(uViewPos - vWorldPos);",
    "  vec3 H = normalize(L1 + V);",
    "  float diff1 = max(dot(N, L1), 0.0);",
    "  float diff2 = max(dot(N, L2), 0.0);",
    "  float spec = pow(max(dot(N, H), 0.0), 36.0) * 0.22;",
    "  float hemi = 0.24 + 0.06 * (N.z * 0.5 + 0.5);",
    "  vec3 rgb = uColor * (hemi + 0.64 * diff1 + 0.24 * diff2) + vec3(1.0, 0.98, 0.95) * spec;",
    "  gl_FragColor = vec4(clamp(rgb, 0.0, 1.0), 1.0);",
    "}"
  ].join("\n");

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const msg = gl.getShaderInfoLog(sh) || "Shader compile error";
      gl.deleteShader(sh);
      throw new Error(msg);
    }
    return sh;
  }

  function createWebGLRenderer(canvas) {
    const opts = { antialias: true, alpha: false, preserveDrawingBuffer: true };
    const gl = canvas.getContext("webgl", opts) || canvas.getContext("experimental-webgl", opts);
    if (!gl) return null;

    const vs = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(prog) || "Program link error");
    }

    const loc = {
      aPosition: gl.getAttribLocation(prog, "aPosition"),
      aNormal: gl.getAttribLocation(prog, "aNormal"),
      uModel: gl.getUniformLocation(prog, "uModel"),
      uViewProj: gl.getUniformLocation(prog, "uViewProj"),
      uNormalMat: gl.getUniformLocation(prog, "uNormalMat"),
      uColor: gl.getUniformLocation(prog, "uColor"),
      uViewPos: gl.getUniformLocation(prog, "uViewPos")
    };

    const meshBuffers = new WeakMap();

    function ensureBuffers(parsedMesh) {
      let entry = meshBuffers.get(parsedMesh);
      if (!entry) {
        const posBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
        gl.bufferData(gl.ARRAY_BUFFER, parsedMesh.positions, gl.STATIC_DRAW);

        const flatBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, flatBuf);
        gl.bufferData(gl.ARRAY_BUFFER, parsedMesh.flatNormals, gl.STATIC_DRAW);

        const smoothBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, smoothBuf);
        gl.bufferData(gl.ARRAY_BUFFER, parsedMesh.smoothNormals, gl.STATIC_DRAW);

        entry = { posBuf: posBuf, flatBuf: flatBuf, smoothBuf: smoothBuf };
        meshBuffers.set(parsedMesh, entry);
      }
      return entry;
    }

    function render(sceneItems, camera, shadingMode) {
      const dpr = Math.min(2.0, global.devicePixelRatio || 1);
      const rect = canvas.getBoundingClientRect();
      const cssW = Math.max(200, Math.round(rect.width || canvas.clientWidth || 640));
      const cssH = Math.max(180, Math.round(rect.height || canvas.clientHeight || 420));
      const targetW = Math.round(cssW * dpr);
      const targetH = Math.round(cssH * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }

      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.enable(gl.DEPTH_TEST);
      gl.clearColor(0.92, 0.95, 0.98, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

      if (!sceneItems || sceneItems.length === 0) return;

      const eye = computeCameraEye(camera);
      const aspect = canvas.width / Math.max(1, canvas.height);
      const near = Math.max(0.5, camera.distance * 0.01);
      const far = Math.max(2000, camera.distance * 25.0);
      const proj = mat4Perspective(40 * DEG2RAD, aspect, near, far);
      const view = mat4LookAt(eye, camera.target, [0, 0, 1]);
      const viewProj = mat4Multiply(proj, view);

      gl.useProgram(prog);
      gl.uniformMatrix4fv(loc.uViewProj, false, viewProj);
      gl.uniform3fv(loc.uViewPos, eye);

      for (let i = 0; i < sceneItems.length; i++) {
        const item = sceneItems[i];
        const bufs = ensureBuffers(item.mesh);

        gl.uniformMatrix4fv(loc.uModel, false, item.modelMatrix);
        gl.uniformMatrix3fv(loc.uNormalMat, false, mat4Normal3x3(item.modelMatrix));
        gl.uniform3fv(loc.uColor, item.colorRgb);

        gl.bindBuffer(gl.ARRAY_BUFFER, bufs.posBuf);
        gl.enableVertexAttribArray(loc.aPosition);
        gl.vertexAttribPointer(loc.aPosition, 3, gl.FLOAT, false, 0, 0);

        gl.bindBuffer(gl.ARRAY_BUFFER, shadingMode === "flat" ? bufs.flatBuf : bufs.smoothBuf);
        gl.enableVertexAttribArray(loc.aNormal);
        gl.vertexAttribPointer(loc.aNormal, 3, gl.FLOAT, false, 0, 0);

        gl.drawArrays(gl.TRIANGLES, 0, item.mesh.vertexCount);
      }
    }

    return { gl: gl, render: render };
  }

  // --- 2D Canvas Depth-Sorted Fallback Renderer ---
  function renderFallback2D(canvas, sceneItems, camera) {
    if (!canvas) return;
    const dpr = Math.min(2.0, global.devicePixelRatio || 1);
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(200, Math.round(rect.width || canvas.clientWidth || 640));
    const cssH = Math.max(180, Math.round(rect.height || canvas.clientHeight || 420));
    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#eaf1f8";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    if (!sceneItems || sceneItems.length === 0) return;

    const eye = computeCameraEye(camera);
    const aspect = canvas.width / Math.max(1, canvas.height);
    const near = Math.max(0.5, camera.distance * 0.01);
    const far = Math.max(2000, camera.distance * 25.0);
    const proj = mat4Perspective(40 * DEG2RAD, aspect, near, far);
    const view = mat4LookAt(eye, camera.target, [0, 0, 1]);
    const viewProj = mat4Multiply(proj, view);

    let totalTris = 0;
    for (let i = 0; i < sceneItems.length; i++) totalTris += sceneItems[i].mesh.triCount;
    const maxDrawTris = 2600;
    const stride = Math.max(1, Math.floor(totalTris / maxDrawTris));

    const drawList = [];
    const light = [0.5, -0.55, 0.67];

    for (let s = 0; s < sceneItems.length; s++) {
      const item = sceneItems[s];
      const pos = item.mesh.positions;
      const nrm = item.mesh.flatNormals;
      const mvp = mat4Multiply(viewProj, item.modelMatrix);
      const nmat = mat4Normal3x3(item.modelMatrix);
      const col = item.colorRgb;

      for (let t = 0; t < item.mesh.triCount; t += stride) {
        const b = t * 9;
        const p0 = projectVertex(mvp, pos[b], pos[b + 1], pos[b + 2], canvas.width, canvas.height);
        const p1 = projectVertex(mvp, pos[b + 3], pos[b + 4], pos[b + 5], canvas.width, canvas.height);
        const p2 = projectVertex(mvp, pos[b + 6], pos[b + 7], pos[b + 8], canvas.width, canvas.height);
        if (!p0 || !p1 || !p2) continue;

        const fnx = nmat[0] * nrm[b] + nmat[3] * nrm[b + 1] + nmat[6] * nrm[b + 2];
        const fny = nmat[1] * nrm[b] + nmat[4] * nrm[b + 1] + nmat[7] * nrm[b + 2];
        const fnz = nmat[2] * nrm[b] + nmat[5] * nrm[b + 1] + nmat[8] * nrm[b + 2];
        const len = Math.hypot(fnx, fny, fnz) || 1;
        const dot = Math.abs((fnx * light[0] + fny * light[1] + fnz * light[2]) / len);
        const shade = 0.35 + 0.65 * dot;

        drawList.push({
          depth: (p0[2] + p1[2] + p2[2]) / 3,
          p0: p0,
          p1: p1,
          p2: p2,
          fill: "rgb(" + Math.round(col[0] * 255 * shade) + "," + Math.round(col[1] * 255 * shade) + "," + Math.round(col[2] * 255 * shade) + ")"
        });
      }
    }

    drawList.sort((a, b) => b.depth - a.depth);
    for (let i = 0; i < drawList.length; i++) {
      const tri = drawList[i];
      ctx.beginPath();
      ctx.moveTo(tri.p0[0], tri.p0[1]);
      ctx.lineTo(tri.p1[0], tri.p1[1]);
      ctx.lineTo(tri.p2[0], tri.p2[1]);
      ctx.closePath();
      ctx.fillStyle = tri.fill;
      ctx.fill();
    }
  }

  function projectVertex(mvp, x, y, z, w, h) {
    const cx = mvp[0] * x + mvp[4] * y + mvp[8] * z + mvp[12];
    const cy = mvp[1] * x + mvp[5] * y + mvp[9] * z + mvp[13];
    const cz = mvp[2] * x + mvp[6] * y + mvp[10] * z + mvp[14];
    const cw = mvp[3] * x + mvp[7] * y + mvp[11] * z + mvp[15];
    if (cw <= 1e-4) return null;
    const ndcX = cx / cw;
    const ndcY = cy / cw;
    const ndcZ = cz / cw;
    return [(ndcX * 0.5 + 0.5) * w, (0.5 - ndcY * 0.5) * h, ndcZ];
  }

  function computeCameraEye(camera) {
    const cosP = Math.cos(camera.pitch);
    const sinP = Math.sin(camera.pitch);
    const cosY = Math.cos(camera.yaw);
    const sinY = Math.sin(camera.yaw);
    return [
      camera.target[0] + camera.distance * cosP * cosY,
      camera.target[1] + camera.distance * cosP * sinY,
      camera.target[2] + camera.distance * sinP
    ];
  }

  // --- Viewer Controller ---
  const viewerState = {
    manifest: FALLBACK_MANIFEST,
    cache: new Map(),
    mode: "transradial",
    sizeKey: "medium",
    singlePartId: "transradial_assembly_M",
    explodeMm: 0,
    shading: "smooth",
    customMesh: null,
    customFilename: null,
    webglAvailable: true,
    camera: {
      yaw: -52 * DEG2RAD,
      pitch: 24 * DEG2RAD,
      distance: 460,
      radius: 160,
      target: [140, 5, 10]
    },
    activeScene: [],
    lastError: null
  };

  function showViewerError(msg) {
    viewerState.lastError = msg || null;
    const el = document.getElementById("viewer-error-banner");
    if (!el) return;
    if (msg) {
      el.textContent = msg;
      el.hidden = false;
    } else {
      el.textContent = "";
      el.hidden = true;
    }
  }

  function partMetaById(id) {
    const list = viewerState.manifest.stl_parts || FALLBACK_MANIFEST.stl_parts;
    for (let i = 0; i < list.length; i++) {
      if (list[i].id === id) return list[i];
    }
    return list[0];
  }

  async function fetchStlCached(partId) {
    const meta = partMetaById(partId);
    if (viewerState.cache.has(meta.path)) {
      return { meta: meta, mesh: viewerState.cache.get(meta.path) };
    }
    const resp = await fetch(meta.path);
    if (!resp.ok) {
      throw new Error("Failed to fetch " + meta.path + " (HTTP " + resp.status + ")");
    }
    const buf = await resp.arrayBuffer();
    const mesh = parseBinaryStl(buf, MAX_STL_BYTES);
    viewerState.cache.set(meta.path, mesh);
    return { meta: meta, mesh: mesh };
  }

  function buildTransradialItems(loadedMap, explodeMm, prefixMatrix) {
    const e = explodeMm;
    const specs = [
      { id: "forearm_socket_M", tx: 0.0, ty: 0.0, tz: 0.0 },
      { id: "washable_liner_spacer_M", tx: -0.85 * e, ty: 0.0, tz: 0.0 },
      { id: "passive_clutch_assembly", tx: 60.04, ty: 0.0, tz: 38.2 + 0.65 * e },
      { id: "compliant_palm_M", tx: 190.35 + 0.55 * e, ty: 0.0, tz: 0.0 },
      { id: "pinch_free_fingers_M", tx: 229.55 + 1.05 * e, ty: 0.0, tz: 0.0 }
    ];
    return specs.map((sp) => {
      const entry = loadedMap.get(sp.id);
      const local = mat4Translate(sp.tx, sp.ty, sp.tz);
      const model = prefixMatrix ? mat4Multiply(prefixMatrix, local) : local;
      return {
        id: sp.id,
        meta: entry.meta,
        mesh: entry.mesh,
        modelMatrix: model,
        colorRgb: hexToRgb01(entry.meta.color_hex)
      };
    });
  }

  function computeSceneBounds(items) {
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    let totalTris = 0;
    let totalBytes = 0;
    let totalVol = 0;
    let totalArea = 0;

    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      const bmin = it.mesh.bboxMin;
      const bmax = it.mesh.bboxMax;
      const corners = [
        [bmin[0], bmin[1], bmin[2]], [bmax[0], bmin[1], bmin[2]],
        [bmin[0], bmax[1], bmin[2]], [bmax[0], bmax[1], bmin[2]],
        [bmin[0], bmin[1], bmax[2]], [bmax[0], bmin[1], bmax[2]],
        [bmin[0], bmax[1], bmax[2]], [bmax[0], bmax[1], bmax[2]]
      ];
      for (let c = 0; c < 8; c++) {
        const p = transformPointMat4(it.modelMatrix, corners[c]);
        if (p[0] < minX) minX = p[0]; if (p[1] < minY) minY = p[1]; if (p[2] < minZ) minZ = p[2];
        if (p[0] > maxX) maxX = p[0]; if (p[1] > maxY) maxY = p[1]; if (p[2] > maxZ) maxZ = p[2];
      }
      totalTris += it.mesh.triCount;
      totalBytes += it.mesh.byteLength;
      totalVol += it.mesh.volumeCm3;
      totalArea += it.mesh.surfaceAreaCm2;
    }

    const center = [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5];
    const size = [maxX - minX, maxY - minY, maxZ - minZ];
    const radius = Math.max(15, 0.5 * Math.hypot(size[0], size[1], size[2]));
    return { min: [minX, minY, minZ], max: [maxX, maxY, maxZ], size: size, center: center, radius: radius, totalTris: totalTris, totalBytes: totalBytes, totalVol: totalVol, totalArea: totalArea };
  }

  function fitCameraToScene(bounds) {
    viewerState.camera.target = bounds.center.slice();
    viewerState.camera.radius = bounds.radius;
    viewerState.camera.yaw = -52 * DEG2RAD;
    viewerState.camera.pitch = 24 * DEG2RAD;
    const halfFov = 20 * DEG2RAD;
    viewerState.camera.distance = (bounds.radius / Math.sin(halfFov)) * 1.15;
  }

  let renderer = null;
  let canvasEl = null;
  let fallbackCanvasEl = null;

  function drawCurrentScene() {
    if (viewerState.webglAvailable && renderer) {
      renderer.render(viewerState.activeScene, viewerState.camera, viewerState.shading);
    } else if (fallbackCanvasEl) {
      renderFallback2D(fallbackCanvasEl, viewerState.activeScene, viewerState.camera);
    }
  }

  function updateTelemetry(items, bounds) {
    const setText = (id, txt) => {
      const el = document.getElementById(id);
      if (el) el.textContent = txt;
    };
    const primary = items[0];
    if (!primary) return;

    const label = items.length > 1
      ? (viewerState.mode === "full_arm"
        ? "Full-Arm Above-Elbow Exploded Assembly (8 Medium STLs)"
        : "Transradial Exploded Assembly (5 Medium STLs)")
      : (viewerState.mode === "custom" && viewerState.customFilename ? "Local File: " + viewerState.customFilename : primary.meta.label);

    setText("tel-active-name", label);
    setText("tel-header", items.length === 1 ? primary.mesh.header : primary.mesh.header + " (+" + (items.length - 1) + " subparts)");
    setText("tel-tris", bounds.totalTris.toLocaleString() + " tris (" + (bounds.totalTris * 3).toLocaleString() + " verts)");
    setText("tel-bytes", bounds.totalBytes.toLocaleString() + " bytes (" + (bounds.totalBytes / 1024).toFixed(1) + " KB)");
    setText("tel-bbox-min", "(" + bounds.min.map((v) => v.toFixed(2)).join(", ") + ") mm");
    setText("tel-bbox-max", "(" + bounds.max.map((v) => v.toFixed(2)).join(", ") + ") mm");
    setText("tel-bbox-size", bounds.size.map((v) => v.toFixed(2)).join(" x ") + " mm");

    if (items.length === 1) {
      setText("tel-centroid", "(" + primary.mesh.centroid.map((v) => v.toFixed(2)).join(", ") + ") mm");
    } else {
      setText("tel-centroid", "(" + bounds.center.map((v) => v.toFixed(2)).join(", ") + ") mm (assembly center)");
    }
    setText("tel-volume", bounds.totalVol.toFixed(2) + " cm^3");
    setText("tel-area", bounds.totalArea.toFixed(2) + " cm^2");

    const szSpec = (viewerState.manifest.pediatric_sizes || FALLBACK_MANIFEST.pediatric_sizes)[viewerState.sizeKey];
    if (szSpec) {
      let sizeSummary =
        viewerState.sizeKey.toUpperCase() + " (" + szSpec.age_range_years + "y): Forearm " +
        szSpec.forearm_length_mm + " mm | Liner " + szSpec.liner_allowance_mm +
        " mm | Growth Travel " + szSpec.growth_slot_travel_mm + " mm | Palm " + szSpec.palm_width_mm + " mm";
      if (viewerState.mode === "full_arm" && (viewerState.sizeKey === "small" || viewerState.sizeKey === "large")) {
        sizeSummary += " (3D mesh uses Medium baseline; S/L presets are transradial-only)";
      }
      setText("tel-size-summary", sizeSummary);
    }

    const explodeSlider = document.getElementById("ctrl-explode");
    const explodeNote = document.getElementById("explode-note");
    const isExplodable = viewerState.mode === "full_arm" || (viewerState.mode === "transradial" && viewerState.sizeKey === "medium");
    if (explodeSlider) explodeSlider.disabled = !isExplodable;
    if (explodeNote) {
      explodeNote.textContent = isExplodable
        ? "Separation: " + viewerState.explodeMm + " mm"
        : "Whole-mesh S/L/Single view (switch to Medium Transradial or Full-Arm for multi-part explode)";
    }

    document.querySelectorAll("[data-vmode-btn]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-vmode-btn") === viewerState.mode);
    });
    document.querySelectorAll("[data-vsize-btn]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-vsize-btn") === viewerState.sizeKey);
    });
    document.querySelectorAll("[data-shading-btn]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-shading-btn") === viewerState.shading);
    });
    const partSelect = document.getElementById("ctrl-part-select");
    if (partSelect && viewerState.mode === "single") {
      partSelect.value = viewerState.singlePartId;
    }
  }

  async function rebuildScene(refitCamera) {
    showViewerError(null);
    try {
      let items = [];
      if (viewerState.mode === "custom" && viewerState.customMesh) {
        items = [{
          id: "custom",
          meta: { label: viewerState.customFilename || "Custom STL", color_hex: "#256d9c" },
          mesh: viewerState.customMesh,
          modelMatrix: mat4Identity(),
          colorRgb: hexToRgb01("#256d9c")
        }];
      } else if (viewerState.mode === "single") {
        const loaded = await fetchStlCached(viewerState.singlePartId);
        items = [{
          id: loaded.meta.id,
          meta: loaded.meta,
          mesh: loaded.mesh,
          modelMatrix: mat4Identity(),
          colorRgb: hexToRgb01(loaded.meta.color_hex)
        }];
      } else if (viewerState.mode === "transradial") {
        if (viewerState.sizeKey === "small" || viewerState.sizeKey === "large") {
          const targetId = viewerState.sizeKey === "small" ? "transradial_assembly_S" : "transradial_assembly_L";
          const loaded = await fetchStlCached(targetId);
          items = [{
            id: targetId,
            meta: loaded.meta,
            mesh: loaded.mesh,
            modelMatrix: mat4Identity(),
            colorRgb: hexToRgb01(loaded.meta.color_hex)
          }];
        } else {
          const ids = [
            "forearm_socket_M",
            "washable_liner_spacer_M",
            "passive_clutch_assembly",
            "compliant_palm_M",
            "pinch_free_fingers_M"
          ];
          const entries = await Promise.all(ids.map(fetchStlCached));
          const map = new Map(entries.map((e) => [e.meta.id, e]));
          items = buildTransradialItems(map, viewerState.explodeMm, null);
        }
      } else if (viewerState.mode === "full_arm") {
        const ids = [
          "upper_arm_cuff_M",
          "humeral_growth_rail_M",
          "hinged_elbow_joint_M",
          "forearm_socket_M",
          "washable_liner_spacer_M",
          "passive_clutch_assembly",
          "compliant_palm_M",
          "pinch_free_fingers_M"
        ];
        const entries = await Promise.all(ids.map(fetchStlCached));
        const map = new Map(entries.map((e) => [e.meta.id, e]));
        const e = viewerState.explodeMm;

        const cuff = map.get("upper_arm_cuff_M");
        const rail = map.get("humeral_growth_rail_M");
        const elbow = map.get("hinged_elbow_joint_M");

        items.push({
          id: "upper_arm_cuff_M",
          meta: cuff.meta,
          mesh: cuff.mesh,
          modelMatrix: mat4Translate(-179.0 - 0.8 * e, 0.0, 0.0),
          colorRgb: hexToRgb01(cuff.meta.color_hex)
        });
        items.push({
          id: "humeral_growth_rail_M",
          meta: rail.meta,
          mesh: rail.mesh,
          modelMatrix: mat4Translate(-60.0, 0.0, 25.675 + 0.55 * e),
          colorRgb: hexToRgb01(rail.meta.color_hex)
        });
        items.push({
          id: "hinged_elbow_joint_M",
          meta: elbow.meta,
          mesh: elbow.mesh,
          modelMatrix: mat4Identity(),
          colorRgb: hexToRgb01(elbow.meta.color_hex)
        });

        // Distal transradial group: first translate local, then translate (+44 + 0.45*e, 0, 0), then rotateY(-25 deg)
        const elbowPrefix = mat4Multiply(
          mat4RotateY(-25.0 * DEG2RAD),
          mat4Translate(44.0 + 0.45 * e, 0.0, 0.0)
        );
        items = items.concat(buildTransradialItems(map, e, elbowPrefix));
      }

      viewerState.activeScene = items;
      const bounds = computeSceneBounds(items);
      if (refitCamera) {
        fitCameraToScene(bounds);
      }
      updateTelemetry(items, bounds);
      drawCurrentScene();
    } catch (err) {
      showViewerError(err && err.message ? err.message : String(err));
    }
  }

  function handleLocalStlFile(file) {
    if (!file) return;
    if (file.size > MAX_STL_BYTES) {
      showViewerError("Selected file exceeds 50 MB limit (" + file.size + " bytes)");
      return;
    }
    const reader = new FileReader();
    reader.onload = function () {
      try {
        const mesh = parseBinaryStl(reader.result, MAX_STL_BYTES);
        viewerState.customMesh = mesh;
        viewerState.customFilename = file.name;
        viewerState.mode = "custom";
        rebuildScene(true);
      } catch (err) {
        showViewerError("Invalid STL file (" + file.name + "): " + (err && err.message ? err.message : String(err)));
      }
    };
    reader.onerror = function () {
      showViewerError("Could not read file: " + file.name);
    };
    reader.readAsArrayBuffer(file);
  }

  function attachPointerControls(targetCanvas) {
    if (!targetCanvas) return;
    let dragging = false;
    let panMode = false;
    let lastX = 0;
    let lastY = 0;

    targetCanvas.addEventListener("contextmenu", (ev) => ev.preventDefault());

    targetCanvas.addEventListener("pointerdown", (ev) => {
      dragging = true;
      panMode = ev.button === 2 || ev.button === 1 || ev.shiftKey;
      lastX = ev.clientX;
      lastY = ev.clientY;
      if (targetCanvas.setPointerCapture) {
        try { targetCanvas.setPointerCapture(ev.pointerId); } catch (_) {}
      }
    });

    targetCanvas.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      const dx = ev.clientX - lastX;
      const dy = ev.clientY - lastY;
      lastX = ev.clientX;
      lastY = ev.clientY;

      if (panMode || ev.shiftKey) {
        const eye = computeCameraEye(viewerState.camera);
        let fx = viewerState.camera.target[0] - eye[0];
        let fy = viewerState.camera.target[1] - eye[1];
        let fz = viewerState.camera.target[2] - eye[2];
        const fl = Math.hypot(fx, fy, fz) || 1;
        fx /= fl; fy /= fl; fz /= fl;

        let rx = fy * 1 - fz * 0;
        let ry = fz * 0 - fx * 1;
        let rz = fx * 0 - fy * 0;
        const rl = Math.hypot(rx, ry, rz) || 1;
        rx /= rl; ry /= rl; rz /= rl;

        const ux = ry * fz - rz * fy;
        const uy = rz * fx - rx * fz;
        const uz = rx * fy - ry * fx;

        const scale = viewerState.camera.distance * 0.0014;
        viewerState.camera.target[0] += (-dx * rx + dy * ux) * scale;
        viewerState.camera.target[1] += (-dx * ry + dy * uy) * scale;
        viewerState.camera.target[2] += (-dx * rz + dy * uz) * scale;
      } else {
        viewerState.camera.yaw -= dx * 0.0075;
        viewerState.camera.pitch = Math.max(-85 * DEG2RAD, Math.min(85 * DEG2RAD, viewerState.camera.pitch + dy * 0.0075));
      }
      drawCurrentScene();
    });

    const endDrag = () => { dragging = false; };
    targetCanvas.addEventListener("pointerup", endDrag);
    targetCanvas.addEventListener("pointercancel", endDrag);

    targetCanvas.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      const minD = viewerState.camera.radius * 0.35;
      const maxD = viewerState.camera.radius * 8.0;
      const factor = Math.exp(ev.deltaY * 0.0012);
      viewerState.camera.distance = Math.max(minD, Math.min(maxD, viewerState.camera.distance * factor));
      drawCurrentScene();
    }, { passive: false });
  }

  async function initViewer() {
    canvasEl = document.getElementById("stl-canvas");
    fallbackCanvasEl = document.getElementById("stl-fallback-canvas");
    if (!canvasEl) return; // Not on viewer.html

    // Parse query params (?mode=transradial|full_arm|single&size=S|M|L&part=...)
    const params = new URLSearchParams(global.location ? global.location.search : "");
    const qMode = params.get("mode");
    const qSize = (params.get("size") || "").toUpperCase();
    const qPart = params.get("part");

    if (qMode === "full_arm" || qMode === "transradial" || qMode === "single") {
      viewerState.mode = qMode;
    }
    if (qSize === "S" || qSize === "SMALL") viewerState.sizeKey = "small";
    else if (qSize === "L" || qSize === "LARGE") viewerState.sizeKey = "large";
    else if (qSize === "M" || qSize === "MEDIUM") viewerState.sizeKey = "medium";

    if (qPart) {
      viewerState.singlePartId = qPart;
      viewerState.mode = "single";
    }

    // Load manifest.json if served over HTTP
    try {
      const mResp = await fetch("./assets/manifest.json");
      if (mResp.ok) {
        viewerState.manifest = await mResp.json();
      }
    } catch (_) {
      // Retain FALLBACK_MANIFEST silently
    }

    // Populate single-part dropdown from manifest
    const partSelect = document.getElementById("ctrl-part-select");
    if (partSelect) {
      partSelect.innerHTML = "";
      (viewerState.manifest.stl_parts || FALLBACK_MANIFEST.stl_parts).forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.label + " (" + p.triangles.toLocaleString() + " tris)";
        partSelect.appendChild(opt);
      });
      partSelect.value = viewerState.singlePartId;
      partSelect.addEventListener("change", () => {
        viewerState.singlePartId = partSelect.value;
        viewerState.mode = "single";
        viewerState.customFilename = null;
        viewerState.customMesh = null;
        rebuildScene(true);
      });
    }

    // Initialize WebGL1 or graceful 2D Canvas fallback
    try {
      renderer = createWebGLRenderer(canvasEl);
    } catch (_) {
      renderer = null;
    }

    const fallbackBanner = document.getElementById("webgl-fallback-banner");
    if (!renderer) {
      viewerState.webglAvailable = false;
      canvasEl.hidden = true;
      if (fallbackCanvasEl) fallbackCanvasEl.hidden = false;
      if (fallbackBanner) fallbackBanner.hidden = false;
    } else {
      viewerState.webglAvailable = true;
      canvasEl.hidden = false;
      if (fallbackCanvasEl) fallbackCanvasEl.hidden = true;
      if (fallbackBanner) fallbackBanner.hidden = true;
      canvasEl.addEventListener("webglcontextlost", (ev) => {
        ev.preventDefault();
        viewerState.webglAvailable = false;
        canvasEl.hidden = true;
        if (fallbackCanvasEl) fallbackCanvasEl.hidden = false;
        if (fallbackBanner) fallbackBanner.hidden = false;
        drawCurrentScene();
      });
    }

    attachPointerControls(canvasEl);
    attachPointerControls(fallbackCanvasEl);

    // Wire UI buttons & controls
    document.querySelectorAll("[data-vmode-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.getAttribute("data-vmode-btn");
        viewerState.mode = nextMode;
        if (nextMode !== "custom") {
          viewerState.customFilename = null;
          viewerState.customMesh = null;
        }
        rebuildScene(true);
      });
    });

    document.querySelectorAll("[data-vsize-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        viewerState.sizeKey = btn.getAttribute("data-vsize-btn");
        if (viewerState.mode === "single" || viewerState.mode === "custom") {
          viewerState.mode = "transradial";
          viewerState.customFilename = null;
          viewerState.customMesh = null;
        }
        rebuildScene(true);
      });
    });

    document.querySelectorAll("[data-shading-btn]").forEach((btn) => {
      btn.addEventListener("click", () => {
        viewerState.shading = btn.getAttribute("data-shading-btn");
        document.querySelectorAll("[data-shading-btn]").forEach((b) => {
          b.classList.toggle("active", b.getAttribute("data-shading-btn") === viewerState.shading);
        });
        drawCurrentScene();
      });
    });

    const explodeSlider = document.getElementById("ctrl-explode");
    if (explodeSlider) {
      explodeSlider.addEventListener("input", () => {
        viewerState.explodeMm = parseFloat(explodeSlider.value);
        rebuildScene(false);
      });
    }

    const btnExplodePreset = document.getElementById("btn-toggle-explode");
    if (btnExplodePreset) {
      btnExplodePreset.addEventListener("click", () => {
        if (viewerState.mode === "single" || viewerState.mode === "custom") {
          viewerState.mode = "transradial";
          viewerState.customFilename = null;
          viewerState.customMesh = null;
        }
        if (viewerState.mode === "transradial" && viewerState.sizeKey !== "medium") {
          viewerState.sizeKey = "medium";
        }
        viewerState.explodeMm = viewerState.explodeMm > 0 ? 0 : 48;
        if (explodeSlider) explodeSlider.value = String(viewerState.explodeMm);
        rebuildScene(false);
      });
    }

    const btnReset = document.getElementById("btn-reset-cam");
    if (btnReset) {
      btnReset.addEventListener("click", () => {
        if (viewerState.activeScene.length > 0) {
          fitCameraToScene(computeSceneBounds(viewerState.activeScene));
          drawCurrentScene();
        }
      });
    }

    const btnZoomIn = document.getElementById("btn-zoom-in");
    if (btnZoomIn) {
      btnZoomIn.addEventListener("click", () => {
        viewerState.camera.distance = Math.max(viewerState.camera.radius * 0.35, viewerState.camera.distance * 0.8);
        drawCurrentScene();
      });
    }

    const btnZoomOut = document.getElementById("btn-zoom-out");
    if (btnZoomOut) {
      btnZoomOut.addEventListener("click", () => {
        viewerState.camera.distance = Math.min(viewerState.camera.radius * 8.0, viewerState.camera.distance * 1.25);
        drawCurrentScene();
      });
    }

    // Local file drop & picker
    const fileInput = document.getElementById("ctrl-local-stl");
    if (fileInput) {
      fileInput.addEventListener("change", () => {
        if (fileInput.files && fileInput.files[0]) {
          handleLocalStlFile(fileInput.files[0]);
        }
      });
    }

    const dropZone = document.getElementById("stl-drop-zone");
    if (dropZone) {
      dropZone.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        dropZone.classList.add("dragover");
      });
      dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
      dropZone.addEventListener("drop", (ev) => {
        ev.preventDefault();
        dropZone.classList.remove("dragover");
        if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]) {
          handleLocalStlFile(ev.dataTransfer.files[0]);
        }
      });
    }

    global.addEventListener("resize", () => drawCurrentScene());

    await rebuildScene(true);
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initViewer);
    } else {
      initViewer();
    }
  }

  global.ZoeStlViewer = Object.freeze({
    parseBinaryStl: parseBinaryStl,
    computeSmoothNormals: computeSmoothNormals,
    mat4Identity: mat4Identity,
    mat4Multiply: mat4Multiply,
    mat4Translate: mat4Translate,
    mat4RotateY: mat4RotateY,
    handleLocalStlFile: handleLocalStlFile,
    setMode: function (mode) {
      viewerState.mode = mode;
      if (mode !== "custom") {
        viewerState.customFilename = null;
        viewerState.customMesh = null;
      }
      return rebuildScene(true);
    },
    setSizeKey: function (sizeKey) {
      viewerState.sizeKey = sizeKey;
      if (viewerState.mode === "single" || viewerState.mode === "custom") {
        viewerState.mode = "transradial";
        viewerState.customFilename = null;
        viewerState.customMesh = null;
      }
      return rebuildScene(true);
    },
    setExplodeMm: function (mm) {
      viewerState.explodeMm = mm;
      const sl = document.getElementById("ctrl-explode");
      if (sl) sl.value = String(mm);
      return rebuildScene(false);
    },
    getState: function () {
      return {
        mode: viewerState.mode,
        sizeKey: viewerState.sizeKey,
        singlePartId: viewerState.singlePartId,
        explodeMm: viewerState.explodeMm,
        shading: viewerState.shading,
        webglAvailable: viewerState.webglAvailable,
        activePartCount: viewerState.activeScene.length,
        activePartIds: viewerState.activeScene.map((s) => s.id),
        lastError: viewerState.lastError
      };
    }
  });
})(typeof window !== "undefined" ? window : globalThis);
