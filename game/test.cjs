const { chromium } = require("playwright"),
  assert = require("node:assert/strict"),
  Workshop = require("./engine"),
  { spawn } = require("node:child_process");
const g = new Workshop(7, 2),
  p = g.players[0];
assert.deepEqual(p.pair, g.players[1].pair);
p.grid.fill(1, 70, 74);
g.settle(p);
assert.equal(p.total, 4);
p.grid[70] = 1;
p.grid[71] = 1;
p.grid[72] = 1;
p.grid[73] = 2;
p.grid[66] = 2;
p.grid[59] = 2;
p.grid[52] = 2;
p.grid[45] = 1;
g.settle(p);
assert.equal(p.combo, 2);
assert.equal(p.total, 12);
p.total = 38;
p.grid[70] = 1;
p.grid[71] = 1;
p.grid[72] = 1;
p.pair = [1, 2];
g.move(0, "drop");
assert.equal(g.done, "Spiller 1 vant!");
(async () => {
  const proc = spawn(process.execPath, ["server.cjs"], {
    env: { ...process.env, PORT: "0", HOST: "127.0.0.1" },
  });
  let browser;
  try {
    const out = await new Promise((resolve) =>
      proc.stdout.once("data", (v) => resolve(v.toString())),
    );
    const url =
      process.env.GAME_URL || "http://127.0.0.1:" + out.match(/port: (\d+)/)[1];
    browser = await chromium.launch({ channel: "chrome" });
    const errors = [];
    const make = async () => {
      let b = await browser.newPage({ viewport: { width: 1080, height: 760 } });
      b.on("pageerror", (e) => errors.push(e.message));
      b.setDefaultTimeout(13000);
      await b.goto(url);
      return b;
    };
    let a = await make(),
      b = await make();
    if (process.env.SHOT) await a.screenshot({ path: process.env.SHOT });
    await a.route("**/pulse", (route) =>
      route.fulfill({
        status: 200,
        headers: { "access-control-allow-origin": "*" },
        json: { ok: true },
      }),
    );
    await a.click("#home .rate");
    await a.selectOption("#answer", "stuck");
    await a.selectOption("#hurdle", "rules");
    await a.click("#submitAnswer");
    await a.getByText("Takk! Svaret er mottatt.").waitFor();
    await a.click("#dismiss");
    await a.click("#solo");
    await a.keyboard.press("ArrowUp");
    await a.keyboard.press("Space");
    assert.equal(
      await a.evaluate(() => game.players[0].grid.filter(Boolean).length),
      2,
    );
    await a.click("#pause");
    await a.click("#again");
    await a.click(".bar button");
    await a.click("#duel");
    await a.keyboard.press("KeyF");
    await a.keyboard.press("Space");
    assert.deepEqual(
      await a.evaluate(() =>
        game.players.map((p) => p.grid.filter(Boolean).length),
      ),
      [2, 2],
    );
    await a.click(".bar button");
    await a.click("#online");
    await a.click("#create");
    await a.waitForFunction(() =>
      document.querySelector("#status").textContent.includes("Romkode"),
    );
    const code = (await a.textContent("#status")).split(" ")[1];
    await b.click("#online");
    await b.fill("#code", code);
    await b.click("#join");
    await Promise.all([a, b].map((x) => x.waitForSelector(".board")));
    assert.equal(await b.evaluate(() => me), 1);
    for (let i = 0; i < 24; i++) await a.keyboard.press("Space");
    await Promise.all([a, b].map((x) => x.waitForSelector("#result")));
    assert.equal(
      await a.textContent("#winner"),
      await b.textContent("#winner"),
    );
    await a.click("#again");
    await b.click("#again");
    await b.waitForSelector("#result", { state: "hidden" });
    await b.close();
    await a.waitForSelector("#lobby");
    await a.click("#lobby button:last-child");
    await a.setViewportSize({ width: 375, height: 667 });
    await a.click("#solo");
    await a.click("[aria-label=Slipp]");
    assert.equal(
      await a.evaluate(() => document.body.scrollWidth <= innerWidth),
      true,
    );
    assert.deepEqual(errors, []);
    console.log(
      "OK: chain, race, solo, local, room, rematch, disconnect, mobile",
    );
  } finally {
    if (browser) await browser.close();
    proc.kill();
  }
})();
