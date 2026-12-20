const W = 7,
  H = 11,
  GOAL = 40;
class Workshop {
  constructor(seed, n = 1) {
    this.done = "";
    this.time = 0;
    this.pause = false;
    this.players = Array.from({ length: n }, () => ({
      seed,
      grid: Array(W * H).fill(0),
      total: 0,
      fall: 0,
      combo: 0,
      flash: [],
      lost: false,
    }));
    this.players.forEach((p) => this.spawn(p));
  }
  next(p) {
    p.seed = (1664525 * p.seed + 1013904223) >>> 0;
    return 1 + (p.seed >>> 30);
  }
  spawn(p) {
    p.x = 3;
    p.y = 0;
    p.r = 0;
    p.fall = 0;
    p.pair = p.next || [this.next(p), this.next(p)];
    p.next = [this.next(p), this.next(p)];
    if (!this.fits(p)) p.lost = true;
  }
  cells(p, x = p.x, y = p.y, r = p.r) {
    return [
      [x, y, p.pair[0]],
      [x + [1, 0, -1, 0][r], y + [0, 1, 0, -1][r], p.pair[1]],
    ];
  }
  fits(p, x, y, r) {
    return this.cells(p, x, y, r).every(
      ([a, b]) => a >= 0 && a < W && b >= 0 && b < H && !p.grid[b * W + a],
    );
  }
  settle(p) {
    p.combo = 0;
    for (;;) {
      for (let x = 0; x < W; x++) {
        let i = H - 1;
        for (let y = H - 1; y >= 0; y--)
          if (p.grid[y * W + x]) {
            const c = p.grid[y * W + x];
            p.grid[y * W + x] = 0;
            p.grid[i-- * W + x] = c;
          }
      }
      const seen = new Set(),
        clear = [];
      p.grid.forEach((c, i) => {
        if (!c || seen.has(i)) return;
        let q = [i];
        seen.add(i);
        for (const j of q)
          for (const k of [j - W, j + W, j - 1, j + 1]) {
            if (
              Math.abs((j % W) - (k % W)) > 1 ||
              p.grid[k] !== c ||
              seen.has(k)
            )
              continue;
            seen.add(k);
            q.push(k);
          }
        if (q.length >= 4) clear.push(...q);
      });
      if (!clear.length) return;
      p.combo++;
      p.total += clear.length;
      p.flash = clear;
      p.burst = this.time;
      clear.forEach((i) => (p.grid[i] = 0));
    }
  }
  move(i, key) {
    const p = this.players[i];
    if (!p || p.lost || this.pause || this.done) return;
    if (key === "left" || key === "right") {
      const x = p.x + (key === "left" ? -1 : 1);
      if (this.fits(p, x)) p.x = x;
    } else if (key === "turn") {
      const r = (p.r + 1) % 4;
      for (const [x, y] of [
        [0, 0],
        [-1, 0],
        [1, 0],
        [0, 1],
        [0, -1],
      ]) {
        if (this.fits(p, p.x + x, p.y + y, r)) {
          p.r = r;
          p.x += x;
          p.y += y;
          break;
        }
      }
    } else if (key === "drop" || key === "down") {
      if (key === "drop") while (this.fits(p, p.x, p.y + 1)) p.y++;
      if (this.fits(p, p.x, p.y + 1)) {
        p.y++;
        p.fall = 0;
        return;
      }
      for (const [x, y, c] of this.cells(p)) p.grid[y * W + x] = c;
      this.settle(p);
      this.spawn(p);
      const win = p.total >= GOAL;
      if (win || p.lost)
        this.done =
          this.players.length === 1
            ? win
              ? "Sleden er full!"
              : "Verkstedet er fullt!"
            : "Spiller " + (win ? i + 1 : 2 - i) + " vant!";
    }
  }
  tick(ms) {
    if (this.pause || this.done) return;
    this.time += ms;
    this.players.forEach((p, i) => {
      p.fall += ms;
      if (p.fall >= Math.max(320, 1050 - this.time / 240)) this.move(i, "down");
    });
  }
}
if (typeof module !== "undefined") module.exports = Workshop;
