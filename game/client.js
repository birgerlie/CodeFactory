const $ = (id) => document.getElementById(id),
  tau = Math.PI * 2;
const palette = ["", "#dc4054", "#168d7d", "#ed9731", "#8464c4"];
function box(c, x, y, w, h, r, color) {
  c.fillStyle = color;
  c.beginPath();
  c.roundRect(x, y, w, h, r);
  c.fill();
}
function dot(c, x, y, r, color) {
  c.fillStyle = color;
  c.beginPath();
  c.arc(x, y, r, 0, tau);
  c.fill();
}
function gift(c, x, y, v) {
  c.save();
  c.translate(x, y);
  box(c, 2, 8, 44, 39, 7, "#07172a");
  box(c, 3, 7, 42, 37, 6, palette[v]);
  box(c, 1, 6, 46, 11, 4, palette[v]);
  box(c, 2, 6, 44, 4, 3, "#fff8");
  box(c, 3, 16, 42, 3, 1, "#30253c44");
  box(c, 20, 6, 8, 38, 1, "#ffe6a4");
  for (let i of [-1, 1]) {
    c.strokeStyle = "#ffdb82";
    c.lineWidth = 3;
    c.beginPath();
    c.ellipse(24 + i * 6, 5, 6, 3, i * -0.5, 0, tau);
    c.stroke();
  }
  dot(c, 24, 29, 11, palette[v]);
  c.fillStyle = "#fff7db";
  c.font = "bold 19px Arial";
  c.textAlign = "center";
  c.fillText(["", "♥", "★", "☾", "◆"][v], 24, 36);
  c.restore();
}
const sample = $("sample").getContext("2d");
sample.scale(1.8, 1.8);
for (let i = 0; i < 4; i++) gift(sample, i * 51, 7, i + 1);
function landscape() {
  const el = $("sky"),
    w = innerWidth,
    h = innerHeight,
    d = Math.min(devicePixelRatio, 2);
  el.width = w * d;
  el.height = h * d;
  const c = el.getContext("2d");
  c.scale(d, d);
  let seed = 27;
  function rnd() {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  }
  function poly(fill, ...pts) {
    c.beginPath();
    for (let i = 0; i < pts.length; i += 2) c.lineTo(pts[i], pts[i + 1]);
    c.closePath();
    c.fillStyle = fill;
    c.fill();
  }
  let grad = c.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, "#071630");
  grad.addColorStop(0.62, "#18475e");
  grad.addColorStop(1, "#86b5b2");
  c.fillStyle = grad;
  c.fillRect(0, 0, w, h);
  for (let i = 0; i < 170; i++) {
    let x = rnd() * w,
      y = rnd() * h * 0.8;
    dot(c, x, y, 0.4 + rnd() * 1.3, "#fff7da99");
    if (i % 12 === 0)
      poly(
        "#ffe7a4",
        x - 4,
        y,
        x - 1,
        y - 1,
        x,
        y - 7,
        x + 1,
        y - 1,
        x + 4,
        y,
        x + 1,
        y + 1,
        x,
        y + 7,
        x - 1,
        y + 1,
      );
  }
  c.shadowColor = "#ffe5a5";
  c.shadowBlur = 45;
  dot(c, w * 0.865, h * 0.22, Math.min(w * 0.047, 48), "#fff0ba");
  c.shadowBlur = 0;
  function pine(x, y, l, base, snow) {
    for (let j = 0; j < 4; j++) {
      const b = y - l * 0.48 + j * l * 0.16,
        r = l * (0.12 + j * 0.043),
        t = b - l * 0.42;
      poly(base, x - r, b, x, t, x + r, b, x, b + r * 0.24);
      poly(
        snow,
        x - r * 0.82,
        b - l * 0.07,
        x,
        t,
        x + r * 0.82,
        b - l * 0.07,
        x + r * 0.28,
        b - l * 0.124,
        x,
        b - l * 0.08,
        x - r * 0.44,
        b - l * 0.145,
      );
    }
  }
  for (let i = 0; i < 70; i++)
    pine(
      (i * w) / 67,
      h * 0.93,
      h * (0.16 + rnd() * 0.18),
      "#235165",
      "#7093a0",
    );
  dot(c, w * 0.5, h * 3.87, h * 3.02, "#b7d5df");
  c.save();
  c.translate(w * 0.15, h * 0.87);
  let z = Math.min(w / 1200, h / 820);
  c.scale(z, z);
  box(c, 45, -179, 28, 70, 2, "#85483c");
  box(c, 41, -184, 36, 11, 5, "#fff7ec");
  box(c, -98, -80, 196, 86, 4, "#903f34");
  for (let i = 0; i < 7; i++) box(c, -99, -75 + i * 13, 198, 3, 1, "#582a2b70");
  poly("#cc6940", -103, -76, 0, -167, 103, -76);
  poly("#542639", -125, -66, 0, -180, 125, -66, 104, -60, 0, -148, -104, -60);
  poly("#fff6e8", -130, -75, 0, -193, 130, -75, 110, -70, 0, -166, -110, -70);
  for (let x of [-68, 68]) {
    c.shadowBlur = 18;
    c.shadowColor = "#ffbc48";
    box(c, x - 16, -60, 32, 40, 3, "#ffdc7d");
    c.shadowBlur = 0;
    box(c, x - 2, -60, 4, 40, 1, "#844031");
    box(c, x - 16, -42, 32, 4, 1, "#844031");
  }
  box(c, -22, -63, 44, 69, 5, "#21454a");
  dot(c, 0, -103, 17, "#ffcf69");
  dot(c, 0, -36, 14, "#308062");
  dot(c, 0, -36, 7, "#21454a");
  dot(c, 0, -23, 5, "#d43a37");
  c.restore();
  for (let side of [-1, 1])
    for (let i = 0; i < 4; i++) {
      let x = side === 1 ? w * (0.99 - 0.055 * i) : w * (0.003 + 0.029 * i);
      if (side === -1 && i > 1) continue;
      let l = h * (0.58 - i * 0.08) * Math.min(1, w / 850);
      pine(x, h * 0.95, l, "#0b3940", "#d8e9ec");
      if (side === 1)
        for (let j = 0; j < 15; j++)
          dot(
            c,
            x + (rnd() - 0.5) * l * 0.23,
            h * 0.95 - l * (0.07 + rnd() * 0.48),
            2.3,
            j % 2 ? "#ffd579" : "#ff7368",
          );
    }
  c.fillStyle = "#e5f1f6";
  c.beginPath();
  c.ellipse(w * 0.52, h * 1.14, w * 0.78, h * 0.22, -0.04, 0, tau);
  c.fill();
  for (let i = 0; i < 68; i++)
    dot(c, rnd() * w, rnd() * h, 0.5 + 2 * rnd(), "#ffffff77");
  for (let i = 0; i <= 40; i++) {
    let x = (i * w) / 40,
      y = 8 + Math.abs(Math.sin((i * Math.PI) / 20)) * Math.min(h * 0.065, 50);
    if (i) {
      c.strokeStyle = "#041d28";
      c.lineWidth = 3;
      c.lineTo(x, y);
      c.stroke();
    }
    if (!(i % 2)) {
      let col = ["#ffce69", "#eb6655", "#6cd5ba"][(i / 2) % 3];
      c.shadowBlur = 14;
      c.shadowColor = col;
      dot(c, x, y + 6, Math.min(6, w / 100), col);
      c.shadowBlur = 0;
    }
    c.beginPath();
    c.moveTo(x, y);
  }
}
onresize = landscape;
landscape();
let game,
  socket,
  me = 0,
  last = 0,
  waiting = false;
function page(id) {
  for (const k of ["home", "lobby", "play", "result"]) $(k).hidden = k !== id;
}
function menu() {
  if (socket) {
    socket.onclose = socket.onmessage = null;
    socket.close();
    socket = null;
  }
  game = null;
  waiting = false;
  me = 0;
  page("home");
}
function show() {
  page("play");
  $("row").replaceChildren();
  $("pause").hidden = !!socket;
  $("help").textContent =
    (!socket && game.players.length === 2
      ? "P1 · A/D flytt · W snu · S ned · F slipp    /    P2 · "
      : "") + "← → flytt · ↑ snu · ↓ ned · Mellomrom slipp";
  game.players.forEach((p, i) => {
    const b = document.createElement("div");
    b.className = "board";
    b.innerHTML =
      '<div class="label"><span></span><span></span></div><canvas width="672" height="1056"></canvas><div class="ctrl"></div>';
    if (!socket || me === i)
      for (const [key, label, name] of [
        ["left", "←", "Venstre"],
        ["turn", "↻", "Snu"],
        ["right", "→", "Høyre"],
        ["down", "↓", "Ned"],
        ["drop", "⤓", "Slipp"],
      ]) {
        let a = document.createElement("button");
        a.textContent = label;
        a.setAttribute("aria-label", name);
        a.onclick = () => move(i, key);
        b.lastChild.append(a);
      }
    $("row").append(b);
  });
  render();
}
function render() {
  if (!game) return;
  game.players.forEach((p, i) => {
    const b = $("row").children[i],
      c = b.children[1].getContext("2d");
    b.firstChild.children[0].textContent =
      (game.players.length === 1
        ? "Gaver"
        : (socket && me === i ? "Du · " : "") + "P" + (i + 1)) +
      "  " +
      p.total +
      "/40";
    b.firstChild.children[1].textContent =
      "Neste " + p.next.map((v) => ["", "♥", "★", "☾", "◆"][v]).join(" ");
    c.setTransform(2, 0, 0, 2, 0, 0);
    c.clearRect(0, 0, 336, 528);
    p.grid.forEach((v, j) => {
      let x = (j % W) * 48,
        y = Math.floor(j / W) * 48;
      box(c, x + 1, y + 1, 46, 46, 6, "#8ccef212");
      if (v) gift(c, x, y, v);
    });
    let y = p.y;
    while (game.fits(p, p.x, y + 1)) y++;
    c.globalAlpha = 0.27;
    for (let [x, a, v] of game.cells(p, p.x, y)) gift(c, x * 48, a * 48, v);
    c.globalAlpha = 1;
    for (let [x, a, v] of game.cells(p)) gift(c, x * 48, a * 48, v);
    if (game.time - p.burst < 350)
      for (let j of p.flash) {
        c.fillStyle = "#ffdc7c";
        c.font = "28px Georgia";
        c.textAlign = "center";
        c.fillText("✦", (j % W) * 48 + 24, Math.floor(j / W) * 48 + 32);
      }
  });
  if (game.done || game.pause) {
    $("result").hidden = false;
    $("winner").textContent = game.done || "Pause";
    $("score").textContent = waiting
      ? "Venter på motspilleren …"
      : game.players.map((p) => p.total + " gaver").join("  /  ");
    const againLabel = game.pause ? "Fortsett" : "Spill igjen";
    if ($("again").textContent !== againLabel)
      $("again").textContent = againLabel;
    $("again").disabled = waiting;
  } else {
    $("result").hidden = true;
    waiting = false;
  }
}
function local(n) {
  game = new Workshop(Date.now() >>> 0, n);
  show();
}
function move(i, k) {
  if (socket) {
    if (i === me && socket.readyState === 1) socket.send(k);
  } else if (game) {
    game.move(i, k);
    render();
  }
}
$("solo").onclick = () => local(1);
$("duel").onclick = () => local(2);
$("pause").onclick = () => {
  if (game && !socket && !game.done) {
    game.pause = !game.pause;
    render();
  }
};
$("again").onclick = () => {
  if (game.pause) $("pause").click();
  else if (socket) {
    socket.send("again");
    waiting = true;
    render();
  } else local(game.players.length);
};
$("online").onclick = () => {
  page("lobby");
  $("status").textContent = "Lag et rom eller skriv inn koden fra en venn.";
};
function connect(key) {
  if (socket) return;
  const s = (socket = new WebSocket(
    (location.protocol === "https:" ? "wss://" : "ws://") + location.host,
  ));
  $("status").textContent = "Kobler til …";
  s.onopen = () => s.send(key);
  let reason = "Forbindelsen ble brutt. Prøv igjen.";
  s.onmessage = (e) => {
    const d = JSON.parse(e.data);
    if (d.code) {
      me = d.index;
      $("status").textContent = "Romkode " + d.code + " · Venter på en venn …";
    }
    if (d.error) reason = d.error;
    if (d.state) {
      const first = !game;
      game = Object.assign(Object.create(Workshop.prototype), d.state);
      if (first) show();
      else render();
    }
  };
  s.onclose = () => {
    socket = null;
    game = null;
    waiting = false;
    page("lobby");
    $("status").textContent = reason;
  };
}
$("create").onclick = () => connect("new");
$("join").onclick = () => {
  let k = $("code").value.trim().toUpperCase();
  if (/^[A-F0-9]{6}$/.test(k)) connect(k);
  else $("status").textContent = "Skriv inn alle seks tegnene.";
};
$("online").hidden = location.protocol === "file:";
document.addEventListener("visibilitychange", () => {
  if (document.hidden && game && !socket && !game.pause && !game.done)
    $("pause").click();
});
onkeydown = (e) => {
  if ($("survey").open) return;
  if (!game) return;
  if (e.code === "Escape") {
    if (!socket) $("pause").click();
    return;
  }
  if (game.pause || game.done) return;
  const a = {
    KeyA: "left",
    KeyD: "right",
    KeyW: "turn",
    KeyS: "down",
    KeyF: "drop",
  }[e.code];
  const b = {
    ArrowLeft: "left",
    ArrowRight: "right",
    ArrowUp: "turn",
    ArrowDown: "down",
    Space: "drop",
  }[e.code];
  if (!a && !b) return;
  e.preventDefault();
  if (e.repeat && ["turn", "drop"].includes(a || b)) return;
  move(socket ? me : a ? 0 : game.players.length - 1, a || b);
};
function frame(t) {
  if (game && !socket && !game.pause && !game.done) {
    game.tick(Math.min(100, t - last));
    render();
  }
  last = t;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
let pulse;
for (const button of document.querySelectorAll(".rate")) {
  button.hidden = location.protocol === "file:";
  button.onclick = () => {
    pulse = {
      id: crypto.randomUUID(),
      mode: socket
        ? "room"
        : !game
          ? "menu"
          : game.players.length === 2
            ? "local"
            : "solo",
    };
    $("surveyForm").reset();
    $("receipt").textContent = "";
    $("submitAnswer").disabled = false;
    $("survey").showModal();
  };
}
$("dismiss").onclick = () => $("survey").close();
$("surveyForm").onsubmit = async (e) => {
  e.preventDefault();
  const request = pulse;
  $("submitAnswer").disabled = true;
  try {
    const res = await fetch(
      "https://codefactory-production-873ff543.up.railway.app/pulse",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "omit",
        referrerPolicy: "no-referrer",
        body: JSON.stringify({
          ...request,
          answer: $("answer").value,
          hurdle: $("hurdle").value,
        }),
      },
    );
    if (!res.ok) throw Error();
    if (request === pulse)
      $("receipt").textContent = "Takk! Svaret er mottatt.";
  } catch {
    if (request === pulse) {
      $("receipt").textContent = "Kunne ikke sende. Prøv igjen.";
      $("submitAnswer").disabled = false;
    }
  }
};
