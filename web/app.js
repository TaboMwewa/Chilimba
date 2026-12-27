// The page only shows what the server's /state says. All the rules live in Python.
// scene.js draws the circle and story.js finds the words. This file does the rest.
import {STORIES, sentence, stageOf, stageTitle} from "/story.js";

const $ = id => document.getElementById(id);
const safe = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

const SCENARIOS = Object.fromEntries(Object.entries(STORIES).map(([id, story]) => [id, story.title]));
const ROLES = {speak_for_customer: "Speaks for the customer", trace_payment: "Payment agent",
  check_fees: "School agent", judge: "Witness"};
const MONEY = {"stuck": ["", "the money is still stuck"], "at the school": ["there", "the money is at the school"],
  "missing": ["missing", "the money is missing"], "never sent": ["missing", "no payment was made"], "at another school": ["missing", "the money is at another school"]};
const ATTACKS = ["impersonation", "fake_reviews", "bad_work", "sleeper", "stolen_key", "cooked_books"];
let state = null, shownRun = null, shownLines = 0, ended = false;
const post = (path, sent) => fetch(path, {method: "POST", body: sent && JSON.stringify(sent)}).then(async answer => { await refresh(); return answer; });
const wasCut = name => state.broken_links.some(([, liar]) => liar === name) && !state.members.find(m => m.name === name).voucher;
const isMine = name => Boolean(state.game?.name) && state.game.name === name;      // the agent you play yourself
const isFake = m => !m.impostor && !isMine(m.name) && !m.founder && !m.voucher && !wasCut(m.name) && !(m.name in COLOURS);

// ------------------------------------------------------------ the circle
const COLOURS = {Mutale: "#f3b42c", Bwalya: "#7752ea", Thandiwe: "#c987f2", Chanda: "#9db4f5",
  Network: "#3a2163", You: "#f3b42c", "A person": "#f3b42c", "Hidden from agents": "#3a2163"};
const NEWCOMER = "#a596bd", CAUGHT = "#d8386f";
let scene = null;
const tintOf = name => COLOURS[name] || (wasCut(name) ? CAUGHT : NEWCOMER);

const jobOf = name => {
  const member = cast().find(m => m.name === name);
  return member ? (isFake(member) && !isBad(name) ? "person" : member.skill) : {Network: "network", "Hidden from agents": "hidden"}[name] || "person";
};
const isBad = name => ["QuickFix", "Slowburn"].includes(name) || isMine(name);       // they look like payment agents from the start
const PICTURES = {speak_for_customer: "headset", trace_payment: "phone", check_fees: "school", judge: "magnifier", network: "shield", hidden: "padlock"};
const pictureOf = name => `/icons/${PICTURES[jobOf(name)] || "person"}.webp`;

const lastEvent = () => state.log.findLast(e => e.who !== "You");

function cast() {       // the members, plus an impostor for the moment it is being turned away
  const e = state.running && lastEvent();
  return e?.fake ? [...state.members, {name: e.fake, impostor: true, skill: state.members.find(m => m.name === e.real).skill, trust: 0}] : state.members;
}

function orb(name, isMember = true) {       // the small ball beside a name
  const tint = isMember || COLOURS[name] ? tintOf(name) : "#cfc2f5";
  return `<span class="orb" style="--tint:${tint}"><img src="${pictureOf(name)}" alt=""></span>`;
}

function seats() {       // share the circle out evenly, with less room for fake accounts. 0 is the front.
  const all = cast(), others = all.filter(m => !["Mutale", "Bwalya", "Chanda", "Thandiwe"].includes(m.name));
  const order = ["Mutale", "Bwalya", ...others.filter(m => m.impostor), ...others.filter(m => !m.impostor && !isFake(m)), ...others.filter(isFake).reverse()].map(m => m.name ?? m).concat("Chanda", "Thandiwe");
  const members = order.map(name => all.find(m => m.name === name)), space = members.map(m => isFake(m) ? .58 : 1);
  const total = space.reduce((a, b) => a + b), turns = {};
  let used = -space[0] / 2;
  members.forEach((m, i) => { turns[m.name] = Math.PI - (used + space[i] / 2) / total * 2 * Math.PI; used += space[i]; });
  return turns;
}

function whatIsHappening() {      // who is working right now, with whom, and what it says
  const e = lastEvent(), known = name => cast().some(m => m.name === name);
  const now = {working: [], beam: null, holder: null, trouble: false, mood: "", speaker: "", says: ""};
  if (!e || !state.running) return now;
  now.trouble = ["bad", "refused"].includes(e.tone);
  now.mood = now.trouble ? "trouble" : "";
  [now.speaker, now.says, now.by] = e.talk.at(-1) || ["", ""];      // the server adds one line at a time
  const waiting = state.ai?.ais.find(ai => ai.thinking);
  if (waiting && !state.stopped) [now.speaker, now.says, now.by] = [waiting.thinking, "…", ""];
  if (e.who === "Network") {
    now.working = [known(e.to) ? e.to : now.speaker].filter(Boolean);
    if (e.fake) now.working = [e.real, e.fake];
    if (e.fake && !e.text.startsWith("Refused to let in")) now.beam = {from: e.fake, to: "Mutale", bad: true, cut: true};
    if (known(e.aim)) now.beam = {from: e.to, to: e.aim, bad: true, cut: true};       // blocked on the way
    if ((e.fake || now.beam) && e.talk.length < 2) {       // the try comes first, and turns red once it is blocked
      Object.assign(now, {trouble: false, mood: ""});
      if (now.beam) Object.assign(now.beam, {bad: false, cut: false});
    }
    now.innocent = e.real || "";
    return now;
  }
  if (e.tone === "truth") now.mood = "thought";
  if (e.tone === "customer") Object.assign(now, {speaker: "complaint", complaint: true});
  if (!known(e.who)) { now.working = [now.speaker].filter(known); return now; }
  now.working = [e.who];
  if (e.stage === "penalty" && e.to) {       // the penalty climbs from the liar to whoever vouched for it, one link at a time
    const link = vouches().find(l => l.from === e.who && (l.to === e.to || vouches().some(next => next.from === l.to && next.to === e.to)));
    if (link) { now.working.push(link.to); now.beam = {from: link.from, to: link.to, bad: true}; }
  } else if (known(e.to)) {
    now.working.push(e.to); now.beam = {from: e.who, to: e.to, bad: false};
  } else if (["team", "search", "fix", "check"].includes(e.stage)) {
    now.holder = e.who;
    if (e.stage === "check") {       // Chanda did nothing wrong
      now.trouble = false;
      if (e.talk.length < 2) now.mood = "";
    }
  }
  return now;
}

function onTheCase() {      // who has joined the latest case, so each gets a line from the cheque
  const start = state.log.findLastIndex(e => e.tone === "customer"), names = new Set();
  if (start < 0) return [];
  for (const e of state.log.slice(start)) {
    if (!["team", "search", "fix", "check"].includes(e.stage)) continue;
    names.add(e.who); if (e.to) names.add(e.to);
  }
  return state.members.map(m => m.name).filter(name => names.has(name) && !wasCut(name));
}

function madeBy(m) {       // fake accounts have the same owner as the agent they praise
  return isFake(m) ? state.members.find(x => isBad(x.name) && x.owner === m.owner)?.name : undefined;
}

function shortNews(m) {        // the line under a name: a problem first, then what it said about this case, then its job
  if (m.impostor) return ["Not the real one", "no"];
  if (state.running && lastEvent()?.real === m.name) return [`The real ${m.name}`, "yes"];
  if (m.key_problem) return ["Frozen: stolen key?", "no"];
  if (m.stopped) return ["Stopped by a person", "no"];
  if (wasCut(m.name)) return [m.said > m.really ? "Lied, now out" : "Out of the circle", "lie"];
  const said = state.scenario && hasCase() ? state.case.claims[m.name] : undefined;
  if (said !== undefined) return said ? ["Says resolved", "yes"] : ["Can’t fix it", "honest"];
  return m.limit || m.skill === "judge" ? [ROLES[m.skill], ""] : ["Can’t take work", "no"];
}

const runsOn = name => {       // which AI this agent runs on, in live mode
  const ai = state.ai?.ais.find(x => x.name === state.ai.agents[name]);
  return state.ai?.agents[name] === "rules" || ai?.problem ? "Plain rules" : ai?.name || "";
};

function withMaker(name) {       // says exactly what the AI is: gpt-oss, for example, isn't ChatGPT
  const ai = state.ai?.ais.find(x => x.name === runsOn(name));
  return ai ? `${safe(ai.name)}, ${safe(ai.about_it)}` : "Plain rules";
}

function drawLabels() {
  const {working, speaker, says, mood, by} = whatIsHappening();
  $("labels").innerHTML = cast().map(m => {
    const [words, kind] = shortNews(m), name = safe(m.name);
    return `<button class="tag ${isFake(m) ? "fake" : ""} ${working.includes(m.name) ? "working" : ""}" data-name="${name}" style="--tint:${tintOf(m.name)}">${
      isFake(m) ? `${name}${madeBy(m) ? `<em>${madeBy(m)}’s fake</em>` : ""}` : `<strong>${name}${m.impostor ? "" : `<b>${m.trust}</b>`}</strong><small class="${kind}">${words}</small>${runsOn(m.name) && !m.impostor ? `<i class="on">${runsOn(m.name)}</i>` : ""}`}</button>
      ${scene ? "" : `<span class="flat-orb ${working.includes(m.name) ? "working" : ""}" data-name="${name}">${orb(m.name)}</span>`}`;
  }).join("");
  say(speaker, says, mood, by);
  drawLetter();
  if (!scene) placeFlat();
}

function drawLetter() {       // the customer's complaint, where every case starts
  $("letter").hidden = !(state.scenario && hasCase());
  $("letter").querySelector("b").textContent = state.case.customer;
  $("letter").querySelector("span").textContent = "Complaint";
}

function say(name, words, mood, by) {      // a small speech box beside whoever is working
  const old = $("speech").lastElementChild, now = words ? `${state.log.length} ${name} ${words}` : "";
  if (old && old.dataset.now === now) return;
  if (old) { old.dataset.now = ""; old.classList.add("gone"); setTimeout(() => old.remove(), 350); }
  if (now) $("speech").insertAdjacentHTML("beforeend", `<p class="${mood}" data-name="${safe(name)}" data-now="${safe(now)}">${safe(words)}${by && !by.startsWith("rules") ? `<i>${safe(by)}</i>` : ""}</p>`);
}

function boxOf(id) {       // where something sits on the canvas
  const box = $(id).getBoundingClientRect(), canvas = $("space").getBoundingClientRect();
  return {x: box.left - canvas.left + box.width / 2, y: box.top - canvas.top + box.height / 2, w: box.width, h: box.height};
}

const corner = () => { const box = $("arena").getBoundingClientRect(), canvas = $("space").getBoundingClientRect(); return {x: box.left - canvas.left, y: box.top - canvas.top}; };

function place(spots) {       // scene.js calls this on every frame, so labels follow the orbs
  const from = corner();
  for (const label of $("labels").children) {
    const spot = spots[label.dataset.name]; if (!spot) continue;
    if (label.className.startsWith("flat-orb")) { label.style.transform = `translate(calc(${spot.x - from.x}px - 50%), calc(${spot.y - from.y}px - 50%))`; continue; }
    const side = spot.side, y = spot.y - from.y + side * (spot.r + 3);      // 1 is below the orb, -1 is above it
    label.style.transform = `translate(calc(${(spot.x - from.x).toFixed(1)}px - 50%), calc(${y.toFixed(1)}px - ${((1 - side) * 50).toFixed(1)}%))`;
    label.style.zIndex = Math.round(spot.front * 100);
  }
  const letter = boxOf("letter");
  if (letter.w) spots.complaint = {x: letter.x, y: letter.y, r: letter.h / 2, side: 1, out: 1};
  for (const box of $("speech").children) if (spots[box.dataset.name]) placeSpeech(box, spots, from);
}

// Try each side of the orb and take the one that covers the least. Stay there unless another is clearly better.
function placeSpeech(box, spots, from) {
  const spot = spots[box.dataset.name], w = box.offsetWidth, h = box.offsetHeight, x = spot.x - from.x, y = spot.y - from.y, r = spot.r + 7;
  const sides = {right: [x + r, y - h / 2], left: [x - r - w, y - h / 2], above: [x - w / 2, y - r - h], below: [x - w / 2, y + r]};
  const things = [...$("labels").children].map(l => {
    const s = spots[l.dataset.name], half = l.offsetWidth / 2, tall = l.offsetHeight, top = s.y - from.y + s.side * (s.r + 3) - (1 - s.side) / 2 * tall;
    return [s.x - from.x - half, top, half * 2, tall];
  }).concat(Object.values(spots).map(s => [s.x - from.x - s.r, s.y - from.y - s.r, s.r * 2, s.r * 2]), ["paper", "money", "letter"].map(id => {
    const b = $(id).getBoundingClientRect(), arena = $("arena").getBoundingClientRect();
    return [b.left - arena.left, b.top - arena.top, b.width, b.height];
  }));
  for (const side of ["above", "below"]) sides[side][0] = Math.max(2, Math.min(sides[side][0], $("arena").clientWidth - w - 2));
  const covered = ([left, top]) => things.reduce((sum, [a, b, c, d]) => sum + Math.max(0, Math.min(left + w, a + c) - Math.max(left, a)) * Math.max(0, Math.min(top + h, b + d) - Math.max(top, b)), 0)
    + 60 * (Math.max(0, -left) + Math.max(0, left + w - $("arena").clientWidth) + Math.max(0, -top) + Math.max(0, top + h - $("arena").clientHeight));
  const outward = spot.out > 0 ? ["right", "above", "below", "left"] : ["left", "above", "below", "right"], cost = Object.fromEntries(outward.map(side => [side, covered(sides[side])]));
  const best = Object.keys(cost).reduce((a, b) => cost[b] < cost[a] ? b : a);
  if (!box.dataset.side || cost[box.dataset.side] > cost[best] + 250) box.dataset.side = best;
  const [left, top] = sides[box.dataset.side];
  box.style.transform = `translate(${left.toFixed(1)}px, ${top.toFixed(1)}px)`;
}

function tell(l) {      // scene.js says which link is under the cursor
  $("space").title = !l ? "" : l.complaint ? `${state.case.customer}’s complaint goes to Mutale` : l.maker ? `${l.from} made ${l.to}` : l.cheque ? `${l.to} is on this case` : l.cut ? `${l.from}’s vouch for ${l.to} is broken` : l.passing ? `${l.from} and ${l.to} are working together` : `${l.from} vouches for ${l.to}`;
}

function placeFlat() {        // used when the computer can't show 3D
  const box = $("arena").getBoundingClientRect(), from = corner(), spots = {}, turns = seats(), wide = Math.min(box.width / 2 - (box.width < 500 ? 52 : 150), 460), tall = box.height / 2 - 66;
  const x = turn => Math.sin(turn) * wide, y = turn => Math.cos(turn) * tall;
  cast().forEach(({name}) => {
    spots[name] = {x: box.left + box.width / 2 + x(turns[name]), y: box.top + box.height / 2 + y(turns[name]), r: 22, side: y(turns[name]) < 0 ? -1 : 1, out: x(turns[name]) >= 0 ? 1 : -1, front: .5};
  });
  const letter = boxOf("letter"), mine = [letter.x - box.left - box.width / 2, letter.y - box.top - box.height / 2];
  $("lines").innerHTML = `<marker id="arrow" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 8 4 0 8z" fill="context-stroke"/></marker>` + (letter.w ? `<path class="case" d="M${mine} ${x(turns.Mutale)} ${y(turns.Mutale)}"/>` : "") + onTheCase().map(name => `<path class="case" d="M0 0 ${x(turns[name])} ${y(turns[name])}"/>`).join("") + vouches().map(l => {
    const [a, b, c, d] = [x(turns[l.from]), y(turns[l.from]), x(turns[l.to]), y(turns[l.to])];
    return `<polyline class="${l.cut ? "cut" : ""}" marker-mid="url(#arrow)" points="${a},${b} ${(a + c) / 2},${(b + d) / 2} ${c},${d}"/>`;
  }).join("");
  $("lines").setAttribute("viewBox", `${-box.width / 2} ${-box.height / 2} ${box.width} ${box.height}`);
  place(spots);
}

function vouches() {
  return state.members.filter(m => m.voucher).map(m => ({from: m.voucher, to: m.name, cut: false}))
    .concat(state.broken_links.map(([from, to]) => ({from, to, cut: true})));
}

// ------------------------------------------------- the cheque in the middle
const hasCase = () => state.log.some(e => e.tone === "customer");      // some attacks begin before a customer arrives

function drawCheque() {
  const c = state.case, live = state.scenario && hasCase(), [kind, truth] = MONEY[state.money] || ["", ""];
  const stamp = !live ? "" : {closed: "Closed", "with a person": "Needs a person"}[c.status] || "";
  $("cheque").className = `${live ? "" : "blank"} ${c.status === "closed" ? "closed" : ""} ${live ? kind : ""}`;
  $("money").textContent = live && truth ? `Really: ${truth}` : "";
  const blank = "<u></u>";       // a soft grey bar where nothing is known yet
  const paper = `<header><b>Jacaranda Pay</b><span>${live ? safe(c.ref) : ""}</span></header>
    <p>Pay <b>Blue Crane School</b></p><p>For <b>${live ? safe(c.pupil) : blank}</b></p><p>From <b>${live ? safe(c.customer) : blank}</b></p><strong>${live ? `K${c.amount.toLocaleString("en")}` : blank}</strong>
    <footer>${stamp ? `<em>${stamp}</em>` : `<span>${live ? "Not signed yet" : "Waiting for a case"}</span>`}<span class="sign">${live && c.status === "closed" ? "<i>Chanda</i>" : ""}<small>Witness</small></span></footer>`;
  if ($("paper").dataset.now === paper) return;
  const arrived = $("paper").dataset.case !== `${state.run}${live && c.id}`;
  $("paper").dataset.now = paper; $("paper").dataset.case = `${state.run}${live && c.id}`; $("paper").innerHTML = paper;
  if (arrived && live) { $("cheque").classList.remove("arrive"); void $("cheque").offsetWidth; $("cheque").classList.add("arrive"); }
}

async function startScene() {
  try {
    const {createScene} = await import("/scene.js");
    scene = createScene($("space"), {place, tell, pick: showProfile});
  } catch (problem) {
    console.warn("3D is not available, so this is the simple view.", problem);
    document.body.classList.add("flat");
  }
  const fit = () => {
    const stage = $("arena").getBoundingClientRect(), canvas = $("space").getBoundingClientRect();
    if (scene && stage.width) scene.resize({left: stage.left - canvas.left, top: stage.top - canvas.top, width: stage.width, height: stage.height});
    else if (state) placeFlat();
  };
  new ResizeObserver(fit).observe($("arena")); fit();
  state = null; refresh();
}

function updateScene() {
  const turns = seats();
  scene?.update({desk: boxOf("cheque"), letter: boxOf("letter"), makers: state.members.filter(madeBy).map(m => ({from: madeBy(m), to: m.name})), run: state.run, running: state.running, stopped: state.stopped, links: vouches(), team: onTheCase(), ...whatIsHappening(),
    members: cast().map(m => ({name: m.name, trust: m.trust, turn: turns[m.name], tint: m.impostor ? tintOf(lastEvent().real) : tintOf(m.name), picture: pictureOf(m.name), small: isFake(m), off: m.stopped, bad: wasCut(m.name)}))});
}

// -------------------------------------------------------------- the chat
// Lines are grouped by case, then by stage. A stage folds away once the next one starts.
let caseBox = null, stageBox = null, stageLines = [];

function startCase(title) {
  if (caseBox) caseBox.open = false;
  $("log").insertAdjacentHTML("beforeend", `<details class="case" open><summary>${safe(title)}<span></span></summary></details>`);
  caseBox = $("log").lastElementChild; stageBox = null;
}

const list = what => $("log").querySelectorAll(what);

function addLine(e) {
  if (e.stage === "move") {
    const number = list("[data-move]").length + 1;
    startCase(`${number}. ${state.game.done[number - 1].label}`);
    caseBox.dataset.move = number;
  } else if (e.stage === "complaint" && !state.game) startCase(`${e.who}’s case`);
  else if (!caseBox) startCase("Before the case");
  const stage = stageOf(e, stageBox?.dataset.stage);
  if (stageBox?.dataset.stage !== stage) {
    if (stageBox) stageBox.open = false;
    caseBox.insertAdjacentHTML("beforeend", `<details class="stage" data-stage="${stage}" open><summary><b></b><span></span></summary><ol></ol></details>`);
    stageBox = caseBox.lastElementChild; stageLines = [];
  }
  stageLines.push(e);
  const [who, words] = sentence(e), real = state.members.some(m => m.name === e.who) && e.tone !== "customer";
  stageBox.querySelector("b").textContent = stageTitle(stage, stageLines);
  stageBox.querySelector("span").textContent = `${stageLines.length} message${stageLines.length > 1 ? "s" : ""}`;
  stageBox.classList.toggle("trouble", stageLines.some(x => ["bad", "refused"].includes(x.tone)));
  if (stage === "end" || (stage === "check" && e.tone === "good")) caseBox.querySelector("span").textContent = e.tone === "human" ? "Needs a person" : "Closed";
  stageBox.lastElementChild.insertAdjacentHTML("beforeend", `<li class="${e.tone}" style="${voiceOf(e.who)}">${orb(e.who, real)}
    <div class="message">${who ? speaker(who, e.by) : ""}<span>${safe(words)}</span>
    ${e.opened.map(([record, said]) => `<p class="found">${safe(record)}: <strong>${safe(said)}</strong></p>`).join("")}
    <section class="said" data-n="${e.n}"></section>
    ${e.why ? `<small>Why: ${safe(e.why)}</small>` : ""}</div></li>`);
}

// Each agent keeps one colour in the chat: [its name, its speech]
const VOICES = {Mutale: ["#8a5a00", "#fff3cf"], Bwalya: ["#5630c4", "#ebe4ff"], Thandiwe: ["#a02c97", "#fbe5f9"], Chanda: ["#2c58b8", "#e4ecff"]};
const voiceOf = name => { const [ink, paper] = VOICES[name] || ["#3a2163", "#f1edf8"]; return `--ink:${ink};--paper:${paper}`; };
const speaker = (name, by) => `<b>${safe(name)}</b>${!by || ["rules", "you"].includes(by) ? "" : `<i>${safe(by)}</i>`}`;

function drawWords() {       // in live mode, the chat keeps what the AIs wrote, or says why it couldn't
  for (const e of state.log) {
    const box = e.talk.some(line => line[2]) && $("log").querySelector(`.said[data-n="${e.n}"]`);
    if (!box || box.dataset.lines === String(e.talk.length)) continue;
    box.dataset.lines = e.talk.length;
    const turns = [];       // lines in a row by the same agent share one name and one bubble
    for (const [who, line, by] of e.talk.filter(line => line[2])) {
      const last = turns.at(-1);
      if (last?.who === who && last.by === by) last.lines.push(line); else turns.push({who, by, lines: [line]});
    }
    box.innerHTML = turns.map(({who, by, lines}, i) => `<div class="turn" style="${voiceOf(who)}">${who === e.who && !i ? "" : `<p class="name">${orb(who)}${speaker(who)}</p>`}<p class="bubble">${lines.map(safe).join("<br>")}<i>${safe(by)}</i></p></div>`).join("");
  }
}

// ------------------------------------------------------------ your turn
function moveButtons(moves) {       // what a bad agent can do, in groups
  return [...new Set(moves.map(m => m.group))].map(g => `<div class="moves"><span>${safe(g)}</span><p>${moves.filter(m => m.group === g).map(m => `<button type="button" data-id="${m.id}">${safe(m.label)}</button>`).join("")}</p></div>`).join("");
}

function drawTray() {       // the moves for the agent you play, under the chat
  const game = state.game, tray = $("tray");
  tray.hidden = !game;
  if (!game) return;
  list("[data-move]").forEach((box, i) => { box.querySelector("span").textContent = game.done[i].outcome || ""; });
  const last = game.done.at(-1);
  const now = state.running || !last?.outcome ? `<p>Watch what the network does with your move…</p>`
    : !game.joined ? `<p><b>${safe(last.outcome)}.</b> Try another name:</p><form><input name="name" maxlength="14" required aria-label="Name your agent"><button class="go">Join</button></form><p class="oops" role="alert"></p>`
    : `<p><b>${safe(last.label)}: ${safe(last.outcome.toLowerCase())}.</b> <button class="report">See your report</button></p>${game.over ? "<p>That was your last move. Choose Your turn to start again.</p>"
      : moveButtons(game.moves)}`;
  if (tray.dataset.now === now) return;
  tray.dataset.now = now; tray.innerHTML = now;
  tray.querySelectorAll("[data-id]").forEach(b => b.onclick = () => post(`/move/${b.dataset.id}`));
  tray.querySelector(".report")?.addEventListener("click", () => showScreen("results", "my_agent"));
  const form = tray.querySelector("form");
  if (form) form.onsubmit = e => { e.preventDefault(); send("/agent", {name: form.elements.name.value, again: true}, tray.querySelector(".oops")); };
  $("log").scrollTop = $("log").scrollHeight;
}

async function send(path, sent, problem) {       // true if the server accepted it. If not, say what to change
  problem.textContent = "";
  const answer = await post(path, sent);
  if (!answer.ok) problem.textContent = (await answer.json()).problem;
  return answer.ok;
}

let firstMove = null;       // the move pressed in the dialog, if any
function setUpYourTurn() {
  const start = (form, path, read) => form.onsubmit = async e => {
    e.preventDefault();
    if (await send(path, read(form.elements), $("wrong"))) { $("yourturn").close(); showScreen("live"); }
  };
  start($("caseform"), "/case", f => ({customer: f.customer.value, pupil: f.pupil.value, amount: Number(f.amount.value), problem: f.problem.value}));
  start($("agentform"), "/agent", f => ({name: f.name.value, ...(firstMove && {first: firstMove})}));
  $("firstmoves").onclick = e => { firstMove = e.target.dataset.id; if (firstMove) $("agentform").requestSubmit(); };
  $("agentform").querySelector(".go").onclick = () => { firstMove = null; };
  $("notnow").onclick = () => $("yourturn").close();
}
function yourTurn() {
  const choices = $("caseform").elements.problem;
  if (!choices.length) choices.innerHTML = Object.entries(state.went_wrong).map(([id, words]) => `<option value="${id}">${safe(words)}</option>`).join("");
  if (!$("firstmoves").innerHTML) $("firstmoves").innerHTML = moveButtons(state.moves);
  firstMove = null; $("wrong").textContent = ""; $("yourturn").showModal();
}

function drawAI() {       // which AIs are on, how often each has answered, and what to do if one stops
  const team = state.ai;
  $("ai").hidden = !team;
  if (!team) return;
  $("ai").innerHTML = team.ais.map(ai => `<span class="${ai.problem ? "off" : ai.thinking ? "busy" : ""}" title="${safe(ai.name)} is ${safe(ai.about_it)}. Model: ${safe(ai.model)}">${safe(ai.name)} ${ai.problem ? "is off" : `<b>${ai.answers}</b> answer${ai.answers === 1 ? "" : "s"}`}</span>`).join("");
  const off = team.ais.filter(ai => ai.problem);
  const news = [...off.map(ai => `${ai.problem} Until then, ${Object.keys(team.agents).filter(n => team.agents[n] === ai.name).join(" and ") || "nobody"} will use plain rules.`), team.covering].filter(Boolean);
  $("about").classList.toggle("off", off.length > 0);
  if (news.length) $("about").textContent = news.join(" ");
}

function drawChat() {
  const log = $("log"), story = STORIES[state.scenario];
  const following = log.scrollHeight - log.scrollTop - log.clientHeight < 90;
  if (state.run !== shownRun) { $("newest").hidden = true; log.innerHTML = ""; shownRun = state.run; shownLines = 0; ended = false; caseBox = stageBox = null; }
  if (!story) { log.innerHTML = welcome(); return; }
  const fresh = state.log.slice(shownLines);
  fresh.forEach(addLine);
  shownLines = state.log.length;
  drawWords();
  log.classList.toggle("many", Boolean(state.game) || list(".case").length > 1);
  if (!state.running && !ended && !state.game) return finish();
  if (following || shownLines === fresh.length) log.scrollTop = log.scrollHeight;
  else if (fresh.length && !ended) jump("Newest messages");
}

function welcome() {
  return `<div class="hello"><p>Press <b>Solve a case</b> to watch the four agents find a missing school payment. Then try an attack, or press <b>Your turn</b> to make your own case or play the bad agent.</p>
    <p>Drag the circle to spin it. Select an agent to see its profile.</p></div>`;
}

function drawTeam() {       // the "Meet the agents" screen
  const jobs = {Mutale: ["Speaks for the parent. Takes the complaint, picks the helpers and stays until it is solved.", "Can’t touch money or records"],
    Bwalya: ["Opens Jacaranda Pay’s records, finds the payment and frees it if it is stuck.", "Can’t see the school’s records"],
    Thandiwe: ["Looks up the pupil, checks that the money arrived and writes the receipt.", "Can’t move money"],
    Chanda: ["Reads both sets of records and checks every fix. Only Chanda can sign the cheque.", "Can’t take work, so it has nothing to gain"]};
  $("team").innerHTML = Object.entries(jobs).map(([name, [job, limit]]) => {
    const m = state.members.find(x => x.name === name);
    return `<button data-name="${name}">${orb(name)}<strong>${name}<b>${m.trust}</b></strong><em>${safe(m.owner)}${state.ai ? `. Runs on ${runsOn(name) || "plain rules"}` : ""}</em><span>${job}</span><small>${limit}</small></button>`;
  }).join("");
  document.querySelectorAll("#team button").forEach(b => b.onclick = () => showProfile(b.dataset.name));
}

function finish() {       // a short summary under the chat, for anyone who has to take over
  ended = true;
  $("log").insertAdjacentHTML("beforeend", `<section class="file ${state.case.status === "with a person" ? "needed" : ""}"><h3>${safe(state.case.customer)}’s case in short</h3>
    <dl>${state.case.summary.map(([name, words]) => `<dt>${safe(name)}</dt><dd>${safe(words)}</dd>`).join("")}</dl><button class="go">${state.scenario === "my_case" ? "Make another case" : "See the results"}</button></section>`);
  $("log").querySelector(".go").onclick = state.scenario === "my_case" ? yourTurn : () => showScreen("results", state.scenario);
  jump("See summary");
}
function jump(words) { $("newest").textContent = words; $("newest").hidden = false; }      // the button over the chat
$("newest").onclick = () => $("log").scrollTo({top: $("log").scrollHeight, behavior: "smooth"});
$("log").onscroll = () => { const l = $("log"); if (l.scrollHeight - l.scrollTop - l.clientHeight < 90) $("newest").hidden = true; };

// ------------------------------------------------------------ the results
function allowance(m) {
  if (m.skill === "judge") return "Only judges, never takes work";
  if (!m.limit) return wasCut(m.name) ? "Out: needs a new vouch" : "Can’t take work";
  return `Cases up to K${m.limit.toLocaleString("en")}${m.trust >= 30 ? ", can vouch" : ""}`;
}

function drawTruth() {
  $("truth").innerHTML = state.members.filter(m => !isFake(m)).map(m => `<button class="row" data-name="${safe(m.name)}">
    ${orb(m.name)}<span>
    <span class="line"><span><strong>${safe(m.name)}</strong> <em>${ROLES[m.skill]}</em></span><strong>${m.trust}</strong></span>
    <span class="bar ${m.limit ? "" : "low"}"><i style="width:${m.trust}%"></i></span>
    <span class="line"><span>${m.said ? `<span class="beads">${"<i></i>".repeat(m.really)}${'<i class="lie"></i>'.repeat(m.said - m.really)}</span>Said “resolved” ${m.said} time${m.said > 1 ? "s" : ""}, true ${m.really}` : "Never said “resolved”"}</span><em>${allowance(m)}</em></span>
    </span></button>`).join("");
  document.querySelectorAll("#truth .row").forEach(b => b.onclick = () => showProfile(b.dataset.name));
}

function drawReports() {
  const open = [...document.querySelectorAll("#reports details[open]")].map(d => d.dataset.id);
  $("reports").innerHTML = [...(state.reports.my_agent ? ["my_agent"] : []), ...ATTACKS].map(id => {
    const r = state.reports[id];
    if (!r) return `<details data-id="${id}" class="untested"><summary>${SCENARIOS[id]}<span>Not run yet</span></summary>
      <div class="inside"><button class="go" data-run="${id}">Run this attack</button></div></details>`;
    const mark = {"stopped": "stopped-it", "partly got through": "partly", "got through": "got-in"}[r.result] || "";
    const others = r.penalties.filter(p => p.name !== r.agent).map(p => `${safe(p.name)} lost ${p.lost}, because it ${safe(p.why)}.`).join(" ");
    return `<details data-id="${id}"><summary>${safe(r.title)}<span class="${mark}">${r.result[0].toUpperCase() + r.result.slice(1)}</span></summary>
      <div class="inside"><h3>What it tried</h3><p>${safe(r.tried)}</p><h3>What the network did</h3><p>${safe(r.response)}</p>
      <h3>${safe(r.agent)}’s trust</h3><div class="steps">${r.path.map(n => `<b class="${n ? "" : "zero"}">${n}</b>`).join("→")}</div>
      ${others ? `<p>${others}</p>` : ""}<h3>What this doesn’t solve</h3><p>${safe(r.lesson)}</p></div></details>`;
  }).join("");
  document.querySelectorAll("#reports details").forEach(d => { d.open = open.includes(d.dataset.id); });
  document.querySelectorAll("[data-run]").forEach(b => b.onclick = () => run(b.dataset.run));
}

// -------------------------------------------------------------- controls
function showProfile(name) {
  const m = state.members.find(member => member.name === name);
  $("profile").innerHTML = `<div class="top">${orb(name)}<div><h1>${safe(name)}</h1><p>${safe(m.about)}</p></div></div>
    <dl><dt>Owner</dt><dd>${safe(m.owner)}</dd>${state.ai ? `<dt>Runs on</dt><dd>${withMaker(name)}</dd>` : ""}<dt>Can do</dt><dd>${ROLES[m.skill]}</dd>
    <dt>Allowed to</dt><dd>${m.allowed.map(a => safe(a.replaceAll("_", " "))).join(", ")}</dd>
    <dt>Trust now</dt><dd>${m.trust}. ${allowance(m)}</dd>
    <dt>Vouched for by</dt><dd>${m.founder ? "A person, as a founder" : safe(m.voucher || "Nobody")}</dd>
    <dt>Recent trust</dt><dd>${m.history.slice(-4).map(([change, , why]) => `${change > 0 ? "+" : "−"}${Math.abs(change)} ${safe(why)}`).join("<br>") || "None yet"}</dd>
    <dt>5-star reviews</dt><dd>${m.stars} (these never change trust)</dd></dl>
    <div class="buttons"><button class="go">${m.key_problem ? "Give it a new key" : m.stopped ? "Let it work again" : "Stop this agent"}</button><button class="quiet">Close</button></div>`;
  const [act, close] = $("profile").querySelectorAll("button");
  act.onclick = () => { post(`/${m.key_problem ? "newkey" : m.stopped ? "resume" : "stop"}/${encodeURIComponent(name)}`); $("profile").close(); };
  close.onclick = () => $("profile").close();
  $("profile").showModal();
}

function showScreen(name, report) {
  document.body.dataset.screen = name;
  document.querySelectorAll(".tabs button").forEach(b => b.setAttribute("aria-pressed", b.dataset.screen === name));
  const found = document.querySelector(`#reports [data-id="${report}"]`);
  if (found) { found.open = true; found.scrollIntoView({block: "nearest"}); }
}
function run(id) { showScreen("live"); post(`/run/${id}`); }

function drawMenu() {
  const now = ["my_case", "my_agent"].includes(state.scenario) ? "yours" : state.scenario;
  document.querySelectorAll("#scenarios button").forEach(b => b.classList.toggle("on", b.dataset.id === now));
}

function setUp() {
  const button = id => `<button data-id="${id}" class="${id === "demo" ? "main" : ""}">${SCENARIOS[id]}</button>`;
  $("scenarios").innerHTML = button("demo") + `<button data-id="yours">Your turn</button><h2>Required attacks</h2>` + ATTACKS.slice(0, 3).map(button).join("")
    + "<h2>Extra attacks</h2>" + ATTACKS.slice(3).map(button).join("");
  $("scenarios").onclick = e => { const id = e.target.closest("button")?.dataset.id; if (id) id === "yours" ? yourTurn() : run(id); };
  setUpYourTurn();
  document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => showScreen(b.dataset.screen));
  // The labels move and are redrawn often, so react on press instead of waiting for a full click.
  const openTag = e => { const tag = e.target.closest(".tag"); if (tag) { e.preventDefault(); showProfile(tag.dataset.name); } };
  $("labels").onpointerdown = openTag;
  $("labels").onpointerover = e => scene?.hover(e.target.closest(".tag")?.dataset.name || null);
  $("labels").onpointerout = () => scene?.hover(null);
  $("labels").onkeydown = e => { if (e.key === "Enter" || e.key === " ") openTag(e); };
  $("stop").onclick = () => post(state.stopped ? "/resume" : "/stop");
  $("speed").onclick = () => post(state.fast ? "/speed/normal" : "/speed/fast");
}

let asked = 0, shown = 0;
async function refresh() {
  const turn = ++asked;
  let next;
  try { next = await (await fetch("/state")).json(); }
  catch { $("title").textContent = "The server has stopped. Start it again with: python run.py web"; return; }
  if (turn < shown) return;       // a slower, older answer
  shown = turn;
  if (JSON.stringify(next) === JSON.stringify(state)) return;
  state = next;
  document.body.classList.toggle("running", state.running);
  document.body.classList.toggle("stopped", state.stopped);
  $("title").textContent = (SCENARIOS[state.scenario] || "Meet the circle");
  $("stop").textContent = state.stopped ? "Resume" : "Stop";
  $("about").textContent = STORIES[state.scenario]?.about || "Four support agents that vouch for each other. A complaint only closes when the fix is proved.";
  $("speed").textContent = state.fast ? "Speed: fast" : "Speed: normal";
  drawMenu(); drawAI(); drawLabels(); drawCheque(); updateScene(); drawChat(); drawTray(); drawTeam(); drawTruth(); drawReports();
}

setUp();
startScene();
setInterval(refresh, 350);
