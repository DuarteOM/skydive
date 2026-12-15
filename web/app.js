"use strict";
/*
 * Skydive — cliente do jogo.
 * A física replica skydive/physics.py (a referência testada): mesmas
 * constantes e equações, integração a 120 Hz com subpassos.
 * Sob velame acima dos 120 m o tempo acelera ×3 (ritmo de jogo; a
 * física por segundo simulado é a mesma) e volta a ×1 para a aterragem.
 */

// --- constantes (espelho de physics.py) ----------------------------------
const G = 9.81, RHO0 = 1.225, SCALE_HEIGHT = 8500, MASS = 85;
const DEPLOY_SECONDS = 3, CANOPY_SINK = 5, CANOPY_FORWARD = 10.5;
const AAD_ALT = 225, AAD_SPEED = 35;
const POSITIONS = {
  belly:    { cdArea: 0.55, label: "barriga" },
  headDown: { cdArea: 0.22, label: "cabeça para baixo" },
  tracking: { cdArea: 0.75, label: "tracking" },
};
const EXIT_ALT = 2500, TARGET_X = 250;

const canvas = document.getElementById("canvas");
const ctx = canvas.getContext("2d");
const $ = (id) => document.getElementById(id);

// --- estado ---------------------------------------------------------------
let s;              // estado do salto
let keys = {};      // teclas premidas
let paused = false;
let radioFlags = {}; // mensagens do instrutor já ditas neste salto

function newJump() {
  const wind = Math.round((Math.random() * 8 - 4) * 10) / 10; // -4..+4 m/s
  s = {
    phase: "ready", // ready | flying | landed
    altitude: EXIT_ALT, x: 0, vy: 0, vx: 0, time: 0,
    position: "belly", heading: 1, wind,
    deployAlt: null, inflation: 0, aadFired: false,
    maxSpeed: 0, maxOpeningG: 0, landingVy: null,
  };
  radioFlags = {};
  paused = false;
  $("debrief").hidden = true;
  $("btn-jump").disabled = false;
  $("btn-deploy").disabled = true;
  say(`Vento ${wind >= 0 ? "+" : ""}${wind.toFixed(1)} m/s. Alvo a ${TARGET_X} m. Pronto para saltar.`);
  draw();
  updateHud();
}

function say(text) { $("radio").textContent = "📻 Instrutor: " + text; }
function sayOnce(flag, text) { if (!radioFlags[flag]) { radioFlags[flag] = true; say(text); } }

// --- física (espelho de physics.py) ---------------------------------------
function deploy() {
  if (s.phase !== "flying" || s.deployAlt !== null || s.altitude <= 0) return;
  s.deployAlt = s.altitude;
  $("btn-deploy").disabled = true;
  if (s.altitude > 2000) say("Abriste muito cedo — vais ficar à deriva no vento.");
  else if (s.altitude < 600) say("Abertura tardia! Isto foi por pouco.");
  else say("Velame aberto. Voa para o alvo e prepara a aproximação.");
}

function step(dt, control) {
  if (control.deploy) deploy();
  if (s.deployAlt === null && s.altitude <= AAD_ALT && s.vy > AAD_SPEED) {
    s.aadFired = true;
    deploy();
    say("O AAD abriu o reserva por ti! Da próxima, abre o principal a tempo.");
  }
  if (control.steer !== 0) s.heading = control.steer > 0 ? 1 : -1;

  if (s.deployAlt !== null && s.inflation < 1) {
    s.inflation = Math.min(1, s.inflation + dt / DEPLOY_SECONDS);
  }
  const f = s.inflation * s.inflation * (3 - 2 * s.inflation); // smoothstep
  const rho = RHO0 * Math.exp(-Math.max(0, s.altitude) / SCALE_HEIGHT);
  const dragAccel = 0.5 * rho * POSITIONS[s.position].cdArea * s.vy * Math.abs(s.vy) / MASS;
  const freefallAccel = G - dragAccel;
  const sinkTarget = CANOPY_SINK - 2.6 * control.brake;
  const canopyAccel = (sinkTarget - s.vy) / 0.9;
  const accel = (1 - f) * freefallAccel + f * canopyAccel;
  if (s.deployAlt !== null && s.inflation < 1) {
    s.maxOpeningG = Math.max(s.maxOpeningG, Math.max(0, -accel) / G);
  }
  s.vy = Math.max(0, s.vy + accel * dt);

  if (s.deployAlt !== null) {
    const forward = CANOPY_FORWARD - 5.5 * control.brake;
    const vxTarget = s.heading * forward * f + s.wind;
    s.vx += (vxTarget - s.vx) * Math.min(1, dt / 1.2);
  } else {
    const trackingPush = s.position === "tracking" ? 12 : 0;
    const vxTarget = s.wind + control.steer * 8 + trackingPush * s.heading;
    s.vx += (vxTarget - s.vx) * Math.min(1, dt / 2.5);
  }

  s.altitude -= s.vy * dt;
  s.x += s.vx * dt;
  s.time += dt;
  s.maxSpeed = Math.max(s.maxSpeed, s.vy);

  if (s.altitude <= 0) {
    s.altitude = 0;
    s.landingVy = s.vy;
    s.phase = "landed";
    onLanded();
  }
}

function currentControl() {
  const steer = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
  return { steer, brake: keys.brake ? 1 : 0, deploy: false };
}

// --- resultado / debriefing ------------------------------------------------
function outcome() {
  const v = s.landingVy ?? 0;
  if (s.deployAlt === null || v > 12) return "impacto fatal";
  if (v > 8) return "aterragem dura — lesões prováveis";
  if (v > 6) return "aterragem pesada";
  if (Math.abs(s.x - TARGET_X) <= 10) return "aterragem perfeita no alvo";
  return "aterragem segura";
}

function score() {
  if (outcome() === "impacto fatal") return 0;
  let points = 1000;
  points -= Math.min(500, Math.abs(s.x - TARGET_X) * 2);
  points -= Math.max(0, (s.landingVy ?? 0) - 2.5) * 60;
  if (s.deployAlt !== null) {
    if (s.deployAlt < 700) points -= (700 - s.deployAlt) * 0.4;
    else if (s.deployAlt > 1100) points -= (s.deployAlt - 1100) * 0.15;
  }
  if (s.aadFired) points -= 300;
  return Math.max(0, Math.round(points));
}

function stats() {
  return {
    exit_altitude_m: EXIT_ALT,
    deploy_altitude_m: s.deployAlt === null ? null : Math.round(s.deployAlt),
    max_speed_kmh: Math.round(s.maxSpeed * 3.6),
    opening_g: Math.round(s.maxOpeningG * 10) / 10,
    landing_vertical_ms: s.landingVy === null ? null : Math.round(s.landingVy * 10) / 10,
    distance_to_target_m: Math.round(Math.abs(s.x - TARGET_X)),
    aad_fired: s.aadFired,
    deployed_early: s.deployAlt !== null && s.deployAlt > 2000,
    deployed_late: s.deployAlt !== null && s.deployAlt < 600,
    duration_s: Math.round(s.time),
    outcome: outcome(),
    score: score(),
  };
}


function localDebrief(st) {
  const parts = [];
  if (st.aad_fired) {
    parts.push("O AAD teve de abrir o reserva por ti — isso é o último recurso, não um plano. Abre o principal bem acima dos 700 m.");
  } else if (st.deploy_altitude_m === null) {
    parts.push("Nunca abriste o paraquedas. Sem velame, não há segunda oportunidade.");
  } else if (st.deployed_late) {
    parts.push(`Abriste aos ${st.deploy_altitude_m} m, perigosamente tarde. Aponta para abrir entre os 700 e os 1100 m.`);
  } else if (st.deployed_early) {
    parts.push(`Abriste aos ${st.deploy_altitude_m} m, muito cedo: ficaste à deriva no vento. Espera até perto dos 900 m.`);
  } else {
    parts.push(`Boa altitude de abertura: ${st.deploy_altitude_m} m, dentro da janela ideal.`);
  }
  const v = st.landing_vertical_ms;
  if (v !== null && v <= 3.5) parts.push(`Aterragem suave a ${v.toFixed(1)} m/s — o flare foi bem cronometrado.`);
  else if (v !== null && v <= 6) parts.push(`Aterraste a ${v.toFixed(1)} m/s. Faz o flare (travar) mesmo antes do toque.`);
  else if (v !== null) parts.push(`Impacto a ${v.toFixed(1)} m/s — demasiado rápido. Trava antes de tocar.`);
  const d = st.distance_to_target_m;
  if (d <= 10) parts.push(`E caíste a ${d} m do alvo. Excelente precisão!`);
  else if (d <= 60) parts.push(`Ficaste a ${d} m do alvo; ajusta o rumo mais cedo sob velame.`);
  else parts.push(`Ficaste a ${d} m do alvo. Sob velame, voa para o alvo desde a abertura e corrige o vento.`);
  parts.push(`Pontuação: ${st.score}/1000. Bora para o próximo salto?`);
  return parts.join(" ");
}

async function onLanded() {
  $("btn-deploy").disabled = true;
  say(`${outcome()} — ${score()}/1000. A pedir o debriefing…`);
  const box = $("debrief");
  box.hidden = false;
  $("debrief-text").textContent = "A falar com o instrutor…";
  $("debrief-meta").textContent = "";
  try {
    const response = await fetch("/api/debrief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(stats()),
    });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const data = await response.json();
    // textContent (nunca innerHTML): a resposta da IA é texto, não HTML.
    $("debrief-text").textContent = data.text;
    $("debrief-meta").textContent =
      data.source === "openai"
        ? "Debriefing gerado pela OpenAI (1 chamada por salto)."
        : "Instrutor local" + (data.warning ? ` (${data.warning})` : "") + ".";
  } catch (error) {
    // Sem servidor (ex.: GitHub Pages): instrutor local no próprio browser.
    $("debrief-text").textContent = localDebrief(stats());
    $("debrief-meta").textContent =
      "Instrutor local (versão sem servidor). O debriefing por IA precisa do servidor local com OPENAI_API_KEY.";
  }
}

// --- desenho ----------------------------------------------------------------
function draw() {
  const W = canvas.width, H = canvas.height;
  const altFrac = Math.min(1, s.altitude / EXIT_ALT);
  const sky = ctx.createLinearGradient(0, 0, 0, H);
  sky.addColorStop(0, altFrac > 0.5 ? "#3d7dc4" : "#6db3e8");
  sky.addColorStop(1, "#dff3ff");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, W, H);

  // Escala: aproxima perto do chão para a aterragem ser legível.
  const scale = 0.55 + 1.9 * Math.pow(1 - altFrac, 2); // px por metro
  const camX = W / 2, camY = H * 0.42;
  const toX = (worldX) => camX + (worldX - s.x) * scale;
  const toY = (worldAlt) => camY + (s.altitude - worldAlt) * scale;

  // Nuvens pseudo-aleatórias mas estáveis (semente pela altitude).
  ctx.fillStyle = "rgba(255,255,255,0.85)";
  for (let band = 0; band <= EXIT_ALT; band += 220) {
    const seed = Math.sin(band * 12.9898) * 43758.5453;
    const cloudX = ((seed - Math.floor(seed)) * 900 - 450);
    const y = toY(band + 90);
    if (y < -60 || y > H + 60) continue;
    const x = toX(cloudX);
    for (const [dx, r] of [[-38, 26], [0, 34], [40, 24]]) {
      ctx.beginPath(); ctx.ellipse(x + dx, y, r * 1.7, r, 0, 0, Math.PI * 2); ctx.fill();
    }
  }

  // Chão e alvo.
  const groundY = toY(0);
  if (groundY < H + 40) {
    ctx.fillStyle = "#58a05c";
    ctx.fillRect(0, groundY, W, H - groundY);
    const tx = toX(TARGET_X);
    for (const [r, color] of [[34, "#ffffff"], [24, "#e53e3e"], [14, "#ffffff"], [6, "#e53e3e"]]) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.ellipse(tx, groundY + 6, r * Math.max(0.6, scale), r * 0.32, 0, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = "#1a365d";
    ctx.font = "bold 14px system-ui";
    ctx.fillText("ALVO", tx - 18, groundY + 34);
  } else {
    // Seta para o alvo quando o chão ainda não se vê.
    const dir = TARGET_X >= s.x ? 1 : -1;
    ctx.fillStyle = "#1a365d";
    ctx.font = "bold 15px system-ui";
    ctx.fillText(dir > 0 ? "alvo ▶" : "◀ alvo", dir > 0 ? W - 76 : 12, H - 16);
  }

  // Paraquedista (+ velame se aberto).
  const px = camX, py = camY;
  if (s.deployAlt !== null) {
    const open = 14 + 52 * s.inflation;
    ctx.strokeStyle = "#2d3748"; ctx.lineWidth = 1.6;
    for (const side of [-1, 1]) {
      ctx.beginPath(); ctx.moveTo(px, py - 6); ctx.lineTo(px + side * open, py - 44); ctx.stroke();
    }
    ctx.fillStyle = s.aadFired ? "#dd6b20" : "#e53e3e";
    ctx.beginPath();
    ctx.ellipse(px, py - 46, open, 15 * s.inflation + 3, 0, Math.PI, 0);
    ctx.fill();
  }
  ctx.strokeStyle = "#1a202c"; ctx.lineWidth = 4; ctx.lineCap = "round";
  const tilt = s.deployAlt !== null ? 0 : (s.position === "headDown" ? 1.25 : s.position === "tracking" ? 0.5 : 0.12);
  const bx = Math.sin(tilt) * 16 * s.heading, by = Math.cos(tilt) * 16;
  ctx.beginPath(); ctx.moveTo(px - bx, py - by); ctx.lineTo(px + bx, py + by); ctx.stroke(); // tronco
  ctx.beginPath(); ctx.arc(px - bx * 1.35, py - by * 1.35, 6, 0, Math.PI * 2); ctx.stroke(); // cabeça
  for (const side of [-1, 1]) { // braços e pernas
    ctx.beginPath(); ctx.moveTo(px - bx * 0.4, py - by * 0.4);
    ctx.lineTo(px - bx * 0.4 + side * 15, py - by * 0.4 + (s.deployAlt !== null ? -13 : 7)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(px + bx, py + by);
    ctx.lineTo(px + bx + side * 11, py + by + 13); ctx.stroke();
  }

  if (s.phase === "ready") {
    ctx.fillStyle = "rgba(10,25,47,0.75)";
    ctx.fillRect(0, H / 2 - 44, W, 88);
    ctx.fillStyle = "#ffffff"; ctx.font = "bold 26px system-ui"; ctx.textAlign = "center";
    ctx.fillText("Pronto para saltar dos 2500 m?", W / 2, H / 2 - 4);
    ctx.font = "16px system-ui";
    ctx.fillText("Abre o velame entre os 700 e os 1100 m e aterra no alvo.", W / 2, H / 2 + 24);
    ctx.textAlign = "left";
  }
  if (paused && s.phase === "flying") {
    ctx.fillStyle = "rgba(10,25,47,0.6)"; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#fff"; ctx.font = "bold 30px system-ui"; ctx.textAlign = "center";
    ctx.fillText("Pausa", W / 2, H / 2); ctx.textAlign = "left";
  }
}

function updateHud() {
  $("hud-alt").textContent = `${Math.round(s.altitude)} m`;
  $("hud-speed").textContent = `${Math.round(s.vy * 3.6)} km/h`;
  $("hud-pos").textContent = s.deployAlt !== null ? "sob velame" : POSITIONS[s.position].label;
  $("hud-wind").textContent = `${s.wind >= 0 ? "+" : ""}${s.wind.toFixed(1)} m/s`;
  $("hud-target").textContent = `${Math.round(Math.abs(s.x - TARGET_X))} m`;
  $("hud-alt").style.color = s.deployAlt === null && s.altitude < 900 && s.phase === "flying" ? "#fc8181" : "";
}

// --- ciclo principal: física fixa a 120 Hz, desenho por frame --------------
let lastTimestamp = null, accumulator = 0;
function frame(timestamp) {
  requestAnimationFrame(frame);
  if (lastTimestamp === null) lastTimestamp = timestamp;
  let elapsed = Math.min(0.1, (timestamp - lastTimestamp) / 1000);
  lastTimestamp = timestamp;
  if (s.phase === "flying" && !paused) {
    // Ritmo de jogo sob velame (longe do chão) para não esperar 3 minutos.
    const warp = s.deployAlt !== null && s.altitude > 120 ? 3 : 1;
    accumulator += elapsed * warp;
    const control = currentControl();
    const h = 1 / 120;
    while (accumulator >= h && s.phase === "flying") {
      step(h, control);
      accumulator -= h;
    }
    if (s.deployAlt === null) {
      if (s.altitude < 1600) sayOnce("alt1600", "1600 m. Prepara a abertura.");
      if (s.altitude < 1000) sayOnce("alt1000", "1000 m — abre o velame!");
      if (s.altitude < 700) sayOnce("alt700", "700 m! ABRE AGORA!");
    } else if (s.altitude < 60 && s.altitude > 0) {
      sayOnce("flare", "Prepara o flare: trava mesmo antes do toque.");
    }
  }
  draw();
  updateHud();
}

// --- controlos ---------------------------------------------------------------
function startJump() {
  if (s.phase !== "ready") return;
  s.phase = "flying";
  $("btn-jump").disabled = true;
  $("btn-deploy").disabled = false;
  say("Saltaste! Estabiliza de barriga e controla a altitude.");
}
$("btn-jump").addEventListener("click", startJump);
$("btn-deploy").addEventListener("click", deploy);
$("btn-restart").addEventListener("click", newJump);
$("btn-position").addEventListener("click", () => {
  const order = ["belly", "headDown", "tracking"];
  s.position = order[(order.indexOf(s.position) + 1) % order.length];
});

const KEYMAP = {
  ArrowLeft: "left", KeyA: "left", ArrowRight: "right", KeyD: "right",
  ArrowDown: "brake", KeyS: "brake",
};
window.addEventListener("keydown", (event) => {
  if (event.code === "Space") { event.preventDefault(); if (s.phase === "ready") startJump(); else deploy(); }
  else if (event.code === "Digit1") s.position = "belly";
  else if (event.code === "Digit2") s.position = "headDown";
  else if (event.code === "Digit3") s.position = "tracking";
  else if (event.code === "KeyR") newJump();
  else if (event.code === "KeyP") paused = !paused;
  else if (KEYMAP[event.code]) { keys[KEYMAP[event.code]] = true; event.preventDefault(); }
});
window.addEventListener("keyup", (event) => {
  if (KEYMAP[event.code]) keys[KEYMAP[event.code]] = false;
});
for (const button of document.querySelectorAll("[data-hold]")) {
  const name = button.dataset.hold;
  const on = (e) => { e.preventDefault(); keys[name] = true; };
  const off = () => { keys[name] = false; };
  button.addEventListener("pointerdown", on);
  button.addEventListener("pointerup", off);
  button.addEventListener("pointerleave", off);
  button.addEventListener("pointercancel", off);
}

window.addEventListener("blur", () => { keys = {}; }); // teclas não ficam presas

function fitCanvas() { // nitidez em ecrãs retina, mantendo 16:9
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const width = Math.round(canvas.clientWidth * ratio);
  if (width > 0 && canvas.width !== width) {
    canvas.width = width;
    canvas.height = Math.round(width * 9 / 16);
  }
}
window.addEventListener("resize", fitCanvas);
fitCanvas();
newJump();
requestAnimationFrame(frame);
