// The circle of agents. It only draws what app.js passes in, and knows nothing about the rules.
//
// Everything is measured in page pixels: place agents on an oval, then draw the background,
// the links and the orbs from back to front. three.js talks to the graphics card.
import * as THREE from "/vendor/three.module.js";

const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const SPACE = {side: 64, label: 44};      // room to leave around the oval for words
const V2 = (x = 0, y = 0) => new THREE.Vector2(x, y);
const toward = (now, goal, speed) => now + (goal - now) * Math.min(1, speed);
const shortest = angle => Math.atan2(Math.sin(angle), Math.cos(angle));

// ---------------------------------------------------------------- shaders
const FLAT = `varying vec2 at; void main(){ at = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`;

const BACKGROUND = `varying vec2 at; uniform float t; uniform vec2 size, middle, mouse;
  float cloud(vec2 p, vec2 c, float r) { float d = length(p - c) / r; return exp(-d * d); }
  void main() {
    vec2 p = at * size; float u = max(size.x, size.y);
    vec2 sway = vec2(sin(t * .11), cos(t * .09)) * u * .04;
    vec3 c = vec3(.915, .885, .995);
    c = mix(c, vec3(.80, .74, .985), .75 * cloud(p, vec2(.02, .95) * size + sway, u * .34));
    c = mix(c, vec3(.83, .77, .99), .75 * cloud(p, vec2(.86, .05) * size - sway, u * .36));
    c = mix(c, vec3(1., .925, .76), .62 * cloud(p, vec2(.70, 1.02) * size + sway.yx, u * .24));
    c = mix(c, vec3(1., .945, .84), .55 * cloud(p, vec2(.16, .02) * size - sway.yx, u * .22));
    c = mix(c, vec3(1.), .92 * cloud(p, middle, u * .24));
    c = mix(c, vec3(1.), .55 * cloud(p, mouse, u * .07));
    c += (fract(sin(dot(gl_FragCoord.xy, vec2(12.99, 78.23))) * 43758.5) - .5) / 200.;
    gl_FragColor = vec4(c, 1.); }`;

// The light around an orb. d = 1 is the edge of the glass.
const AURA = `varying vec2 at; uniform vec3 tint; uniform float trust, work, hover, bad, t, px;
  float ring(float d, float r, float half_) { return smoothstep(half_ + px, half_, abs(d - r)); }
  void main() {
    float d = length(at) * 2.6, angle = fract(atan(at.x, at.y) / 6.28318 + 1.);
    float lit = max(work, hover * .75);
    vec3 gold = vec3(.93, .62, .04), berry = vec3(.80, .05, .30), signal = mix(gold, berry, bad);
    float outside = max(0., d - 1.);
    vec3 c = mix(tint, signal, work * .8);
    float a = exp(-outside * 3.4) * (.30 + .45 * lit) * smoothstep(2.55, 1.6, d);

    float track = ring(d, 1.17, .012), full = ring(d, 1.17, .032) * step(angle, trust);
    vec3 meter = trust < .095 ? berry : gold;
    c = mix(c, vec3(.55, .47, .75), track * .5); a = max(a, track * .5);
    c = mix(c, meter, full); a = max(a, full);

    float sweep = .55 + .45 * pow(.5 + .5 * cos(6.28318 * (angle - t * .35)), 3.);
    float circle = ring(d, 1.40, .034) * work, soft = exp(-pow((d - 1.40) / .13, 2.)) * work * .55;
    c = mix(c, signal, max(circle, soft)); c = mix(c, vec3(1., .97, .86), circle * sweep * .45 * (1. - bad));
    a = max(a, max(circle * sweep, soft));
    float wave = fract(t * .45), ripple = ring(d, 1.40 + wave * .95, .014) * work * (1. - wave) * .8;
    c = mix(c, signal, ripple); a = max(a, ripple);
    gl_FragColor = vec4(c, a); }`;

const ORB_VERTEX = `varying vec3 n; void main(){ n = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`;
const ORB = `varying vec3 n; uniform vec3 tint; uniform float lit, t, seed;
  void main() {
    vec3 m = normalize(n); float edge = 1. - m.z;
    vec2 p = m.xy * (.75 + .5 * edge) + seed;                                  // slow silk inside the glass
    float a = sin(p.x * 2.6 + sin(p.y * 2.1 + t * .5) * 1.5 + t * .3), b = sin(p.y * 3.1 - t * .35 + a * 1.3);
    float silk = smoothstep(-.7, 1., a * .55 + b * .45);
    vec3 deep = tint * tint * .82, pale = mix(tint, vec3(1.), .72);
    vec3 c = mix(tint, pale, silk * .85);
    c = mix(c, deep, smoothstep(.30, 1., edge) * .62);
    float heart = exp(-dot(m.xy - vec2(-.08, .10), m.xy - vec2(-.08, .10)) * 3.6);
    c = mix(c, vec3(1., .985, .95), heart * (.42 + .42 * lit));                // brighter when working
    c += pow(max(0., dot(m, normalize(vec3(.35, -.85, .30)))), 3.) * .20 * pale;   // light coming back up
    gl_FragColor = vec4(c, 1.); }`;

// The picture inside the glass: a rendered object with a soft shadow behind it.
const PICTURE = `varying vec2 at; uniform sampler2D map; uniform vec3 tint; uniform float off;
  void main() {
    vec2 uv = at * .5 + .5; vec4 c = texture2D(map, uv, -.8);
    float shade = smoothstep(1., .75, max(abs(at.x), abs(at.y))) * texture2D(map, uv + vec2(-.025, .045), 3.5).a * .42 * (1. - c.a);
    c.rgb = mix(c.rgb, vec3(dot(c.rgb, vec3(.33))), off * .8);
    gl_FragColor = vec4(c.rgb + tint * tint * .35 * shade, c.a + shade); }`;

// A link is a curved ribbon a few pixels wide. u runs from the giver to the receiver.
const LINK_VERTEX = `uniform vec2 a, b, c; uniform float wide; varying float u, d; varying vec2 along;
  void main() { u = position.x; float v = 1. - u;
    vec2 p = v * v * a + 2. * v * u * b + u * u * c, way = normalize(2. * v * (b - a) + 2. * u * (c - b));
    d = position.y * wide; gl_Position = projectionMatrix * modelViewMatrix * vec4(p + vec2(-way.y, way.x) * d, 0., 1.); }`;
const LINK = `varying float u, d; uniform float t, len, lit, cut, bad, plain, grown, show;
  void main() {
    if (u > grown) discard;
    float left = (grown - u) * len, half_ = mix(1.6, 2.5, lit), tip = 13. + 3. * lit;
    if (plain > .5) half_ = mix(.9, 2.2, lit); else if (left < tip && cut < .5) half_ = left * .52;                                 // the arrow head
    float body = smoothstep(half_ + .7, half_ - .7, abs(d));
    float beat = fract(u * len / 110. - t * mix(.35, 1., lit)), pulse = pow(beat, 4.) * smoothstep(1., .86, beat) * 1.6;
    vec3 violet = vec3(.43, .28, .87), gold = vec3(.93, .60, .02), berry = vec3(.80, .05, .30);
    vec3 c = mix(mix(violet, gold, pulse * .8), mix(gold, vec3(1., .93, .66), pulse), lit);
    float glow = exp(-d * d / mix(26., 75., lit)) * mix(.20, .62, lit);
    if (plain > .5) { c = plain > 1.5 ? vec3(.58, .50, .72) : mix(vec3(.90, .66, .20), c, lit); glow *= .35 + .65 * lit; }
    if (bad > .5) c = berry;
    if (cut > .5) { c = berry; float gap = smoothstep(11., 13., abs(u - .5) * len);
      body *= gap * step(.42, fract(u * len / 13.)); glow *= .7 * gap;
      vec2 x = vec2((u - .5) * len, d); x = vec2(x.x + x.y, x.x - x.y) * .7071;      // a small cross in the gap
      float cross_ = max(smoothstep(2.2, 1.0, abs(x.x)) * step(abs(x.y), 7.), smoothstep(2.2, 1.0, abs(x.y)) * step(abs(x.x), 7.));
      body = max(body, cross_); }
    gl_FragColor = vec4(c, max(body, glow) * show); }`;

const STAR_VERTEX = `attribute vec3 shade; attribute float phase; uniform float t, sharp, turn; uniform vec2 size, mouse; varying vec3 c; varying float a;
  void main() { vec2 p = vec2(fract(position.x + turn * position.z * .05 + t * .0012 * position.z), position.y) * size;
    float near = exp(-pow(length(p - mouse) / 120., 2.)), blink = pow(.5 + .5 * sin(t * (.5 + phase * .9) + phase * 40.), 2.);
    gl_Position = projectionMatrix * viewMatrix * vec4(p, 0., 1.); c = shade; a = min(1., .22 + .68 * blink + near * .7);
    gl_PointSize = sharp * (9. + position.z * 19.) * (.65 + .35 * blink + near * .8); }`;
const STAR = `varying vec3 c; varying float a; void main() { vec2 p = abs(gl_PointCoord - .5) * 2.;
    float star = smoothstep(1., .72, sqrt(p.x) + sqrt(p.y)), glow = exp(-dot(p, p) * 9.) * .35;
    gl_FragColor = vec4(c, max(star, glow) * a); }`;

function studio(renderer) {        // soft boxes of light, so the glass has something to reflect
  const room = new THREE.Scene(); room.background = new THREE.Color("#171022");
  const lamp = (colour, power, x, y, z, w, h) => {
    const light = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({color: new THREE.Color(colour).multiplyScalar(power), side: THREE.DoubleSide}));
    light.position.set(x, y, z); light.lookAt(0, 0, 0); room.add(light);
  };
  lamp("#ffffff", 9, -5, 6, 6, 3.4, 2.4); lamp("#ffe9bd", 3, 7, -2, 3, .7, 6); lamp("#ffffff", 2.5, 0, 9, -2, 8, 4); lamp("#cdbcff", 2, -7, -3, -1, 2, 6);
  const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(room, .03).texture;
  maker.dispose();
  return map;
}

// ------------------------------------------------------------------- the scene
export function createScene(canvas, {place, pick, tell}) {
  const renderer = new THREE.WebGLRenderer({canvas, antialias: true, powerPreference: "high-performance"});
  let sharpness = Math.min(devicePixelRatio, 1.75);
  const scene = new THREE.Scene(), camera = new THREE.OrthographicCamera(0, 1, 1, 0, -500, 500);
  scene.environment = studio(renderer);

  const shared = {t: {value: 0}, size: {value: V2(1, 1)}, middle: {value: V2()}, mouse: {value: V2(-999, -999)}};
  const paint = (vertexShader, fragmentShader, uniforms, extra) =>
    new THREE.ShaderMaterial({vertexShader, fragmentShader, uniforms, transparent: true, depthTest: false, depthWrite: false, ...extra});
  const add = (geometry, material, order, parent = scene) => {
    const mesh = new THREE.Mesh(geometry, material); mesh.renderOrder = order; mesh.frustumCulled = false; parent.add(mesh); return mesh;
  };
  const square = new THREE.PlaneGeometry(2, 2), corner = new THREE.PlaneGeometry(1, 1).translate(.5, .5, 0), ball = new THREE.SphereGeometry(1, 64, 40);
  const ribbon = new THREE.PlaneGeometry(1, 2, 72, 1).translate(.5, 0, 0);
  const sheen = new THREE.MeshPhysicalMaterial({color: "#000", roughness: .06, transparent: true, depthTest: false, depthWrite: false,
    blending: THREE.AdditiveBlending, clearcoat: 1, clearcoatRoughness: .02});       // reflections only

  const wall = add(corner, paint(FLAT, BACKGROUND, shared, {transparent: false}), -10);
  const oval = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(Array.from({length: 120}, (_, i) =>
    new THREE.Vector3(Math.sin(i * Math.PI / 60), Math.cos(i * Math.PI / 60), 0))),
    new THREE.LineBasicMaterial({color: "#8f78d8", transparent: true, opacity: .28, depthTest: false}));
  oval.renderOrder = -8; oval.frustumCulled = false; scene.add(oval);

  // --- twinkling stars, brighter near the cursor ---
  const starUniforms = {...shared, sharp: {value: 1}, turn: {value: 0}};
  (() => {
    const count = 110, places = [], shades = [], phases = [], colours = ["#d99a12", "#f0b52e", "#7a58e6", "#9b80f2", "#ffffff"].map(c => new THREE.Color(c).convertLinearToSRGB());
    for (let i = 0; i < count; i++) {
      places.push(Math.random(), Math.random(), Math.random() ** 2); phases.push(Math.random());
      const c = colours[i % colours.length]; shades.push(c.r, c.g, c.b);
    }
    const geometry = new THREE.BufferGeometry();
    [["position", places, 3], ["shade", shades, 3], ["phase", phases, 1]].forEach(([name, list, n]) => geometry.setAttribute(name, new THREE.Float32BufferAttribute(list, n)));
    const stars = new THREE.Points(geometry, paint(STAR_VERTEX, STAR, starUniforms)); stars.frustumCulled = false; stars.renderOrder = -9; scene.add(stars);
  })();

  const pictures = new Map(), loader = new THREE.TextureLoader();
  function pictureAt(url) {
    if (!pictures.has(url)) { const map = loader.load(url); map.premultiplyAlpha = true; map.anisotropy = 4; pictures.set(url, map); }
    return pictures.get(url);
  }

  const orbs = new Map(), links = new Map();
  const circle = {x: 0, y: 0, wide: 1, tall: 1, orb: 30};     // where the circle sits on the page
  let desk = {x: 0, y: 0, w: 0, h: 0}, letter = desk;          // the cheque and the complaint, so links can reach their edges
  let yaw = 0, push = 0, time = 0, high = 1, next = null, run = null, hovered = null, pointed = null, homing = false;

  function makeOrb(member) {
    const group = new THREE.Group(), tint = new THREE.Color(member.tint).convertLinearToSRGB();
    const aura = {tint: {value: tint.clone()}, trust: {value: 0}, work: {value: 0}, hover: {value: 0}, bad: {value: 0}, px: {value: .02}, t: shared.t};
    const glass = {tint: {value: tint.clone()}, lit: {value: 0}, seed: {value: member.name.length * 1.7 + member.name.charCodeAt(0)}, t: shared.t};
    const inside = {map: {value: pictureAt(member.picture)}, tint: glass.tint, off: {value: 0}};
    const parts = [add(square, paint(FLAT, AURA, aura), 0, group), add(ball, paint(ORB_VERTEX, ORB, glass, {depthTest: false}), 0, group), add(square, paint(FLAT, PICTURE, inside, {premultipliedAlpha: true}), 0, group), add(ball, sheen, 0, group)];
    parts[0].scale.setScalar(2.6); parts[0].position.z = -1; parts[2].scale.setScalar(.84); parts[2].position.z = 1;
    scene.add(group);
    const orb = {group, parts, aura, glass, inside, turn: member.turn, size: .01, side: 0, x: 0, y: 0, r: 1, front: 0};
    orbs.set(member.name, orb);
    return orb;
  }

  function drawLink(key, info) {
    let link = links.get(key);
    if (!link) {
      const uniforms = {a: {value: V2()}, b: {value: V2()}, c: {value: V2()}, wide: {value: 20}, len: {value: 1}, lit: {value: 0}, cut: {value: 0},
        bad: {value: 0}, plain: {value: info.maker ? 2 : info.cheque || info.complaint ? 1 : 0}, grown: {value: calm ? 1 : 0}, show: {value: 1}, t: shared.t};
      link = {uniforms, mesh: add(ribbon, paint(LINK_VERTEX, LINK, uniforms, {side: THREE.DoubleSide}), 0)};
      links.set(key, link);
    }
    Object.assign(link, info);
  }

  // ------------------------------------------------------- what app.js tells us
  function update(data) {
    const names = data.members.map(m => m.name);
    if (data.run !== run) { run = data.run; yaw = shortest(yaw); push = 0; homing = true; }   // every story starts from the same view
    next = data;
    for (const [name, orb] of orbs) if (!names.includes(name)) { scene.remove(orb.group); orb.parts.slice(0, 3).forEach(p => p.material.dispose()); orbs.delete(name); }
    data.members.forEach(m => { (orbs.get(m.name) || makeOrb(m)).member = m; });
    links.forEach(link => { link.wanted = false; });
    data.links.forEach(l => drawLink(`${l.from}>${l.to}>${l.cut}`, {...l, wanted: true, lit: false, wrong: false}));
    desk = data.desk; letter = data.letter;
    if (letter.w) drawLink(`letter>${data.run}`, {from: "Mutale", to: "Mutale", complaint: true, wanted: true, lit: Boolean(data.complaint), wrong: false, passing: true});
    data.makers.forEach(({from, to}) => drawLink(`${from}>made>${to}`, {from, to, maker: true, wanted: true, lit: false, wrong: false, passing: true}));
    data.team.forEach(name => drawLink(`cheque>${name}`, {from: name, to: name, cheque: true, wanted: true, lit: name === data.holder, wrong: name === data.holder && data.trouble, passing: true}));
    if (data.beam) {
      const {from, to, bad, cut} = data.beam;
      const known = [...links.values()].find(l => l.wanted && !l.maker && ((l.from === from && l.to === to) || (l.from === to && l.to === from)));
      if (known) Object.assign(known, {lit: true, wrong: bad}); else drawLink(`${from}>${to}>now`, {from, to, wanted: true, lit: true, wrong: bad, cut, passing: true});
    }
  }

  // --------------------------------------------------------- dragging and clicking
  let held = null, travelled = 0;
  const spotOf = e => { const box = canvas.getBoundingClientRect(); return {x: e.clientX - box.left, y: e.clientY - box.top}; };
  const orbUnder = p => [...orbs].filter(([, o]) => Math.hypot(o.x - p.x, o.y - p.y) < o.r * 1.35).sort((a, b) => b[1].front - a[1].front)[0]?.[0];
  function linkUnder(p) {
    for (const link of links.values()) for (let u = .06; link.wanted && link.at && u < .97; u += .03) {
      const q = link.at(u); if (Math.hypot(q.x - p.x, q.y - p.y) < 13) return link;
    }
    return null;
  }
  function look(p) {
    shared.mouse.value.set(p.x, high - p.y); hovered = orbUnder(p) || null; pointed = hovered ? null : linkUnder(p);
    canvas.style.cursor = hovered ? "pointer" : "";
  }
  canvas.onpointerdown = e => { held = spotOf(e); travelled = 0; push = 0; homing = false; canvas.setPointerCapture(e.pointerId); canvas.classList.add("held"); };
  canvas.onpointermove = e => {
    const p = spotOf(e); look(p);
    if (!held) return;
    const across = p.x - held.x; travelled += Math.abs(across) + Math.abs(p.y - held.y); held = p; push = across / circle.wide; yaw += push;
  };
  canvas.onpointerup = e => { held = null; canvas.classList.remove("held"); if (travelled < 6) { const name = orbUnder(spotOf(e)); if (name) pick(name); } };
  canvas.onpointercancel = () => { held = null; canvas.classList.remove("held"); };
  canvas.onpointerleave = () => { hovered = pointed = null; shared.mouse.value.set(-999, -999); };

  // --------------------------------------------------------------- where things go
  let room = {left: 0, top: 0, width: 1, height: 1};
  function resize(free) {      // free = the space between the panels, in page pixels
    const box = canvas.getBoundingClientRect(); if (!box.width) return;
    room = free; high = box.height;
    renderer.setPixelRatio(sharpness); renderer.setSize(box.width, high, false);
    camera.right = box.width; camera.top = high; camera.updateProjectionMatrix();
    wall.scale.set(1, 1, 1); wall.geometry = corner; shared.size.value.set(box.width, high); starUniforms.sharp.value = sharpness;
    wall.scale.set(box.width, high, 1);
    const small = room.width < 500;
    circle.orb = Math.max(22, Math.min(room.width * .052, room.height * .079, 50));
    circle.wide = Math.min(room.width / 2 - (small ? 52 : SPACE.side + circle.orb * 1.3), 520);
    const edge = circle.orb * 1.3 + SPACE.label;
    circle.tall = Math.min((room.height - 2 * edge) / 2, circle.wide * (small ? 1 : .66));
    circle.x = room.left + room.width / 2; circle.y = room.top + room.height / 2;
    shared.middle.value.set(circle.x, high - circle.y);
    oval.scale.set(circle.wide, circle.tall, 1); oval.position.set(circle.x, high - circle.y, 0);
  }

  const onOval = (turn, far = 1) => ({x: circle.x + Math.sin(turn) * circle.wide * far, y: circle.y + Math.cos(turn) * circle.tall * far});

  function straightLink(link, orb, box) {      // from the edge of the cheque, or the complaint, to an agent
    const dx = orb.x - box.x, dy = orb.y - box.y, far = Math.hypot(dx, dy), edge = Math.min((box.w / 2 + 3) / Math.abs(dx || .01), (box.h / 2 + 3) / Math.abs(dy || .01));
    const a = {x: box.x + dx * edge, y: box.y + dy * edge}, k = 1 - orb.r * 1.24 / far, c = k > edge ? {x: box.x + dx * k, y: box.y + dy * k} : a, u = link.uniforms;
    u.a.value.set(a.x, high - a.y); u.b.value.set((a.x + c.x) / 2, high - (a.y + c.y) / 2 + .01); u.c.value.set(c.x + .01, high - c.y); u.len.value = Math.hypot(c.x - a.x, c.y - a.y) + .1;
    link.at = t => ({x: a.x + (c.x - a.x) * t, y: a.y + (c.y - a.y) * t});
    return true;
  }

  function shapeLink(link) {      // neighbours get a gentle bow, others bend around the cheque in the middle
    const from = orbs.get(link.from), to = orbs.get(link.to); if (!from || !to) return false;
    if (link.cheque || link.complaint) return straightLink(link, to, link.cheque ? desk : letter);
    const gap = shortest(to.angle - from.angle - .02) + .02, half = Math.abs(gap) / 2, reach = Math.max(Math.cos(half) + .07, .67);
    const mid = onOval(from.angle + gap / 2, 2 * reach - Math.cos(half)), trim = (o, k) => {
      const dx = mid.x - o.x, dy = mid.y - o.y, n = Math.hypot(dx, dy) || 1; return {x: o.x + dx / n * o.r * k, y: o.y + dy / n * o.r * k};
    };
    const a = trim(from, 1.3), c = trim(to, 1.42), u = link.uniforms;
    link.at = k => ({x: (1 - k) ** 2 * a.x + 2 * k * (1 - k) * mid.x + k * k * c.x, y: (1 - k) ** 2 * a.y + 2 * k * (1 - k) * mid.y + k * k * c.y});
    let length = 0; for (let k = 0, old = a; k < 1; k += .1) { const p = link.at(k + .1); length += Math.hypot(p.x - old.x, p.y - old.y); old = p; }
    u.a.value.set(a.x, high - a.y); u.b.value.set(mid.x, high - mid.y); u.c.value.set(c.x, high - c.y); u.len.value = length;
    return true;
  }

  function labelSide(name, orb) {       // 1 = below, -1 = above: whichever keeps the links in the clear
    let below = Math.cos(orb.angle) > (room.width < 500 ? .1 : 0) ? -.2 : .2;      // the smaller number wins
    links.forEach(l => {
      if (!l.wanted || l.passing || (l.from !== name && l.to !== name)) return;
      const other = orbs.get(l.from === name ? l.to : l.from); if (!other) return;
      const dx = Math.abs(other.x - orb.x), dy = other.y - orb.y;
      below += Math.sign(dy) * Math.max(0, 1 - dx / (Math.abs(dy) * 1.7 + 1));
    });
    if (orb.want === undefined || Math.abs(below) > .14) orb.want = below > 0 ? -1 : 1;
    orb.side = orb.side ? toward(orb.side, orb.want, .18) : orb.want;
  }

  // ----------------------------------------------------------------- every frame
  let last = performance.now(), slow = 0, frames = 0;
  function frame(now) {
    const real = Math.min(.1, (now - last) / 1000), stopped = next?.stopped, dt = stopped ? 0 : real; last = now;
    if (!next || document.body.dataset.screen !== "live") return;
    if (++frames > 40) { slow = slow * .95 + (real > .04 ? .05 : 0); if (slow > .6 && sharpness > .8) { sharpness *= .8; slow = 0; frames = 0; resize(room); } }
    time += calm ? 0 : dt; shared.t.value = time;

    if (!held) { yaw += push; push *= .94; }
    if (homing) { yaw = toward(yaw, 0, dt * 2.5); homing = Math.abs(yaw) > .002; }
    if (!calm && !next.running && !held && !hovered && !pointed) yaw += dt * .06;
    starUniforms.turn.value = yaw; scene.environmentRotation.y = yaw * .5;

    orbs.forEach((orb, name) => {
      const m = orb.member, working = next.working.includes(name), quick = real * 6;
      orb.turn += shortest(m.turn - orb.turn) * Math.min(1, real * 4); orb.angle = orb.turn + yaw; orb.front = Math.cos(orb.angle);
      const hover = hovered === name || pointed?.from === name || pointed?.to === name;
      orb.size = toward(orb.size, (m.small ? .62 : 1) * (hover ? 1.09 : 1), quick);
      const p = onOval(orb.angle); orb.r = circle.orb * orb.size * (1 + orb.front * .07);
      orb.x = p.x; orb.y = p.y + (calm ? 0 : Math.sin(time * .9 + m.turn * 2) * 2);
      orb.group.position.set(orb.x, high - orb.y, 0); orb.group.scale.setScalar(orb.r);
      orb.parts.forEach((part, i) => { part.renderOrder = 200 + Math.round(orb.front * 40) * 4 + [0, 1, 3, 2][i]; });
      const tint = m.off ? "#b9b2c6" : m.bad ? "#d8386f" : m.tint; scratch.set(tint).convertLinearToSRGB();
      orb.aura.tint.value.lerp(scratch, .1); orb.glass.tint.value.lerp(scratch, .1); orb.aura.px.value = 1.2 / orb.r / sharpness;
      orb.inside.off.value = toward(orb.inside.off.value, m.off ? 1 : 0, quick);
      orb.aura.trust.value = toward(orb.aura.trust.value, m.trust / 100, real * 3);
      orb.aura.work.value = toward(orb.aura.work.value, working ? 1 : 0, quick); orb.aura.hover.value = toward(orb.aura.hover.value, hover ? 1 : 0, quick);
      orb.aura.bad.value = toward(orb.aura.bad.value, working && next.trouble && name !== next.innocent ? 1 : 0, quick);
      orb.glass.lit.value = Math.max(orb.aura.work.value, orb.aura.hover.value);
    });
    links.forEach((link, key) => {
      const u = link.uniforms, touched = link === pointed || (hovered && !link.passing && (link.from === hovered || link.to === hovered));
      u.show.value = toward(u.show.value, link.wanted ? 1 : 0, real * 6); u.lit.value = toward(u.lit.value, (link.lit && link.wanted) || touched ? 1 : 0, real * 6);
      u.grown.value = Math.min(1, u.grown.value + real * 1.6); u.cut.value = link.cut ? 1 : 0; u.bad.value = link.wrong ? 1 : 0;
      if (!shapeLink(link) || (!link.wanted && u.show.value < .02)) { scene.remove(link.mesh); link.mesh.material.dispose(); links.delete(key); return; }
    });
    orbs.forEach((orb, name) => labelSide(name, orb));
    renderer.render(scene, camera);

    const spots = {};
    orbs.forEach((orb, name) => { spots[name] = {x: orb.x, y: orb.y, r: orb.r * 1.3, side: orb.side, out: orb.x >= circle.x ? 1 : -1, front: (orb.front + 1) / 2}; });
    place(spots);
    tell(pointed);
  }
  const scratch = new THREE.Color();
  renderer.setAnimationLoop(frame);
  return {update, resize, hover: name => { hovered = name; }};
}
