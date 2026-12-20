const http = require("node:http"),
  fs = require("node:fs"),
  crypto = require("node:crypto");
const { WebSocketServer } = require("ws"),
  Workshop = require("./engine");
const files = {
  "/": "index.html",
  "/engine.js": "engine.js",
  "/client.js": "client.js",
};
const server = http.createServer((req, res) => {
  const file = Object.hasOwn(files, req.url) && files[req.url];
  if (!file) {
    res.writeHead(404);
    return res.end();
  }
  res.setHeader(
    "Content-Type",
    file.endsWith(".js") ? "text/javascript" : "text/html; charset=utf-8",
  );
  fs.createReadStream(__dirname + "/" + file).pipe(res);
});
const rooms = new Map(),
  wss = new WebSocketServer({
    server,
    maxPayload: 512,
    verifyClient: ({ origin, req }) =>
      origin === "http://" + req.headers.host ||
      origin === "https://" + req.headers.host,
  });
function send(s, v) {
  if (s.readyState === 1 && s.bufferedAmount < 60000) s.send(JSON.stringify(v));
}
function start(r) {
  r.g = new Workshop(crypto.randomInt(2 ** 32), 2);
  r.ready.clear();
}
wss.on("connection", (s) => {
  if (wss.clients.size > 100) return s.close();
  let room,
    rate = 0,
    stamp = Date.now();
  s.alive = true;
  s.on("pong", () => (s.alive = true));
  const timer = setTimeout(() => {
    if (!room) s.close();
  }, 15000);
  s.on("message", (raw) => {
    if (Date.now() - stamp > 1000) {
      stamp = Date.now();
      rate = 0;
    }
    if (++rate > 45) return s.close();
    const k = raw.toString();
    if (!room) {
      if (k === "new") {
        let code;
        do {
          code = crypto.randomBytes(3).toString("hex").toUpperCase();
        } while (rooms.has(code));
        room = { code, sockets: [s], ready: new Set(), created: Date.now() };
        rooms.set(code, room);
      } else {
        const r = rooms.get(k);
        if (!r || r.sockets.length !== 1) {
          send(s, { error: "Ukjent eller fullt rom" });
          return s.close();
        }
        room = r;
        room.sockets.push(s);
        start(room);
      }
      send(s, { code: room.code, index: room.sockets.indexOf(s) });
      return;
    }
    if (!room.g) return;
    if (k === "again" && room.g.done) {
      room.ready.add(s);
      if (room.ready.size === 2) start(room);
    } else room.g.move(room.sockets.indexOf(s), k);
  });
  s.on("close", () => {
    clearTimeout(timer);
    if (!room || !rooms.delete(room.code)) return;
    for (const peer of room.sockets)
      if (peer !== s) {
        send(peer, { error: "Den andre spilleren gikk ut" });
        peer.close();
      }
  });
});
setInterval(() => {
  for (const s of wss.clients) {
    if (!s.alive) s.terminate();
    else {
      s.alive = false;
      s.ping();
    }
  }
}, 20000);
setInterval(() => {
  for (const r of rooms.values()) {
    if (Date.now() - r.created > 3600000) {
      r.sockets.forEach((s) => s.close());
      continue;
    }
    if (r.g) {
      r.g.tick(50);
      r.sockets.forEach((s) => send(s, { state: r.g }));
    }
  }
}, 50);
server.listen(
  Number(process.env.PORT || 4173),
  process.env.HOST || "127.0.0.1",
  () => console.log("Juleverkstedet lytter på", server.address()),
);
