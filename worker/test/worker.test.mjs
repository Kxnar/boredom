import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import { build } from "esbuild";
import { Miniflare, convertV4MiniflareOptions } from "miniflare";

const origin = "https://scores.example";
const day = "2026-01-01";
const midnight = Date.parse(day);
const hour = 3_600_000;
const games = ["binary", "crowns", "circuit", "patches", "sudoku", "fusion", "five"];
const headers = { authorization: "Bearer test-only", "content-type": "application/json" };
const session = { day, player_id: "a".repeat(64) };
const other = { day, player_id: "b".repeat(64) };
const start = (game = "binary") => ({
  ...session, game, puzzle_version: 1, attempt_id: randomUUID(),
});
const win = { status: "won", elapsed_ms: 1000, guesses: null };
const migrationFiles = readdirSync("migrations").filter(f => f.endsWith(".sql")).sort();
const loadMigrations = files => files
  .flatMap(f => readFileSync("migrations/" + f, "utf8").split(";")).filter(s => s.trim());
const sql = loadMigrations(migrationFiles);
const bundle = await build({
  // Generate the 1 MiB fixture in the isolate. Sending it over Miniflare's
  // HTTP bridge can race the early 413 and fail the upload with EPIPE.
  stdin: {
    resolveDir: process.cwd(),
    contents: `
      import worker from "./src/index.ts";
      export default {
        async fetch(request, env, ctx) {
          if (request.headers.has("x-test-large-body")) {
            request = new Request(request, { body: "{}".padEnd(1024 * 1024) });
          }
          if (request.headers.has("x-test-counting-stream")) {
            let pulled = 0;
            let cancelled = false;
            const body = new ReadableStream({
              pull(controller) {
                if (pulled >= 256 * 1024) {
                  controller.close();
                  return;
                }
                const chunk = new Uint8Array(4096).fill(0x20);
                pulled += chunk.byteLength;
                controller.enqueue(chunk);
              },
              cancel() {
                cancelled = true;
              },
            });
            const req = new Request(request.url, {
              method: request.method,
              headers: request.headers,
              body,
            });
            const res = await worker.fetch(req, env, ctx);
            const out = new Response(res.body, res);
            out.headers.set("x-test-pulled-bytes", String(pulled));
            out.headers.set("x-test-cancelled", String(cancelled));
            return out;
          }
          return worker.fetch(request, env, ctx);
        },
      };`,
  },
  bundle: true, format: "esm", write: false,
  define: { "Date.now": "testClock" },
});

async function setup(t, { now = midnight + hour, secret = "test-only", discordSecret, host = "localhost", port = "", migrations = sql } = {}) {
  const mf = new Miniflare(convertV4MiniflareOptions({
    compatibilityDate: "2026-12-01", cf: false, modules: true, d1Databases: ["DB"],
    script: `const testClock = () => ${now};\n` + bundle.outputFiles[0].text,
    bindings: { API_SECRET: secret, ...(discordSecret && { DISCORD_API_SECRET: discordSecret }), SSH_HOST: host, SSH_PORT: port },
  }));
  t.after(() => mf.dispose());
  const db = await mf.getD1Database("DB");
  await db.batch(migrations.map(s => db.prepare(s)));
  const get = path => mf.dispatchFetch(origin + path);
  async function post(route, body, expected = 200) {
    const response = await mf.dispatchFetch(origin + "/v1/" + route, {
      method: "POST", headers, body: JSON.stringify(body),
    });
    const json = await response.json();
    assert.equal(response.status, expected, `${route} returned ${JSON.stringify(json)}`);
    assert.equal(response.headers.get("cache-control"), "private, no-store");
    assert.equal(response.headers.get("x-content-type-options"), "nosniff");
    return json;
  }
  return { db, get, mf, post };
}

test("private routes require HTTPS, a configured secret, POST and JSON", async t => {
  const { mf, post } = await setup(t);
  const path = origin + "/v1/session";
  const request = { method: "POST", headers, body: JSON.stringify(session) };
  for (const authorization of ["", "Bearer wrong-key", "Basic test-only"]) {
    const res = await mf.dispatchFetch(path, { ...request, headers: { ...headers, authorization } });
    assert.equal(res.status, 401);
    assert.match(res.headers.get("cache-control"), /no-store/);
  }
  assert.equal((await mf.dispatchFetch(path.replace("https:", "http:"), request)).status, 403);
  assert.equal((await mf.dispatchFetch(path, { headers })).status, 405);
  assert.equal((await mf.dispatchFetch(path, { ...request, body: "{" })).status, 400);
  assert.equal((await mf.dispatchFetch(path, { ...request, headers: { ...headers, "content-type": "text/plain" } })).status, 415);
  await post("session", { ...session, player_id: "A".repeat(64) }, 400);
  await post("session", { ...session, player_id: "short" }, 400);
  await post("session", { ...session, day: "2026-01-02" }, 400);
  await post("session", { ...session, day: "2025-12-31" }, 400);
  const disabled = await setup(t, { secret: "" });
  await disabled.post("session", session, 401);
});

test("yesterday is accepted through the first UTC hour, including across New Year", async t => {
  const { post } = await setup(t, { now: midnight + hour - 1 });
  const previous = { ...session, day: "2025-12-31" };
  const attempt = { ...start(), ...previous };
  await post("session", previous);
  await post("attempts/start", attempt);
  const result = await post("attempts/finish", { ...attempt, ...win });
  assert.equal(result.day, previous.day);
  assert.equal(result.stats.streak, 1);
  const today = await post("session", session);
  assert.deepEqual(today.attempts, {});
  assert.equal(today.stats.streak, 1);
  assert.equal(today.boards.overall.me, null);
  await post("session", { ...session, day: "2025-12-30" }, 400);
});

test("sessions have safe stable aliases, including after a collision", async t => {
  const { db, post } = await setup(t);
  const first = await post("session", session);
  assert.match(first.alias, /^[a-z]+-[0-9a-f]{4}$/);
  assert.equal(first.as_of_ms, midnight + hour);
  assert.deepEqual(first.attempts, {});
  assert.deepEqual(first.stats, { played: 0, won: 0, streak: 0, longest_streak: 0, sweeps: 0, games: {} });
  for (const category of ["overall", ...games]) {
    assert.deepEqual(first.boards[category], { top: [], me: null });
  }
  await db.prepare("UPDATE players SET id = ?").bind(other.player_id).run();
  const second = await post("session", session);
  assert.match(second.alias, new RegExp("^" + first.alias + "[a-f0-9]{2}$"));
  assert.equal((await post("session", session)).alias, second.alias);
  assert.equal((await post("session", other)).alias, first.alias);
});

test("racing starts and finishes have one winner, identical retries are safe", async t => {
  const { post, mf } = await setup(t);
  await post("session", session);
  await post("session", other);
  async function race(path, bodies) {
    const replies = await Promise.all(bodies.map(body => mf.dispatchFetch(origin + "/v1/attempts/" + path,
      { method: "POST", headers, body: JSON.stringify(body) })));
    assert.deepEqual(replies.map(r => r.status).sort(), [200, 409]);
    return bodies[replies.findIndex(r => r.ok)];
  }
  const attempt = await race("start", [start(), start()]);
  assert.deepEqual(await post("attempts/start", attempt), { attempt_id: attempt.attempt_id });
  await post("attempts/start", { ...attempt, game: "crowns" }, 409);
  await post("attempts/start", { ...attempt, ...other }, 409);
  await post("attempts/finish", { ...attempt, ...win, ...other }, 409);
  await post("attempts/finish", { ...attempt, ...win, game: "crowns" }, 409);
  const result = await race("finish", [{ ...attempt, ...win }, { ...attempt, ...win, elapsed_ms: 1200 }]);
  const saved = await post("attempts/finish", result);
  assert.deepEqual(saved.attempts.binary, { ...win, elapsed_ms: result.elapsed_ms });
  assert.equal(saved.stats.played, 1);
  assert.equal(saved.stats.won, 1);
  await post("attempts/start", attempt, 409);
  await post("attempts/finish", { ...result, status: "abandoned", elapsed_ms: null }, 409);
});

test("only Five can be lost, on guess six, and invalid payloads do not consume a start", async t => {
  const { post } = await setup(t);
  const binary = start(), five = start("five");
  await post("session", session);
  for (const invalid of [{ game: "overall" }, { game: "constructor" }, { game: "trails" },
    { attempt_id: "bad" }, { puzzle_version: 2 }]) {
    await post("attempts/start", { ...binary, ...invalid }, 400);
  }
  await post("attempts/start", binary);
  for (const invalid of [{ status: "lost" }, { status: "lost", guesses: 6 }, { status: "started" },
    { status: "abandoned" }, { guesses: 2 }, { elapsed_ms: null }, { elapsed_ms: 0 },
    { elapsed_ms: 1.1 }, { elapsed_ms: hour }, { elapsed_ms: hour + 1 }]) {
    await post("attempts/finish", { ...binary, ...win, ...invalid }, 400);
  }
  await post("attempts/finish", { ...binary, status: "abandoned", elapsed_ms: null, guesses: null });
  await post("attempts/start", five);
  for (const guesses of [null, 0, 7, 3.5, "3"]) {
    await post("attempts/finish", { ...five, ...win, guesses }, 400);
  }
  const loss = { ...five, ...win, status: "lost", guesses: 6 };
  await post("attempts/finish", { ...loss, guesses: 5 }, 400);
  const saved = await post("attempts/finish", loss);
  assert.equal(saved.attempts.five.status, "lost");
  assert.equal(saved.stats.played, 2);
  assert.equal(saved.stats.won, 0);
  assert.deepEqual(saved.stats.games, {});
  assert.deepEqual(saved.boards.five, { top: [], me: null });
});

test("an hour-old start counts as abandoned without rewriting history", async t => {
  const { post, db } = await setup(t);
  const attempt = start("circuit");
  await post("session", session);
  await post("attempts/start", attempt);
  const active = await post("session", session);
  assert.equal(active.stats.played, 0);
  assert.equal(active.attempts.circuit.status, "started");
  await db.prepare("UPDATE attempts SET started_at = ?").bind(midnight).run();
  const stale = await post("session", session);
  assert.equal(stale.stats.played, 1);
  assert.equal(stale.attempts.circuit.status, "abandoned");
  await post("attempts/start", attempt, 409);
  await post("attempts/finish", { ...attempt, ...win }, 409);
  assert.equal(await db.prepare("SELECT status FROM attempts").first("status"), "started");
});

test("Discord compares today's wins only, including spoiler-free Five patterns", async t => {
  const { post, get, mf } = await setup(t, { host: "play.example", port: "2222" });
  const one = await post("session", session);
  const two = await post("session", other);
  assert.equal(one.ssh_command, "ssh -p 2222 play.example");
  assert.match(await (await get("/")).text(), /ssh -p 2222 play.example/);
  const pair = {first: one.alias, second: two.alias};
  assert.equal((await mf.dispatchFetch(origin + "/v1/compare", {method: "POST"})).status, 401);
  await post("compare", { ...pair, first: "@everyone" }, 400);
  const five = start("five");
  const result = { ...five, ...win, guesses: 2, feedback: "0012022222" };
  await post("attempts/start", five);
  for (const feedback of ["SLANTCRANE", "22222", "1111111111", ["22222"]]) {
    await post("attempts/finish", { ...result, feedback }, 400);
  }
  await post("attempts/finish", result);
  await post("attempts/finish", { ...result, feedback: "1111122222" }, 409);
  const lost = { ...start("five"), ...other };
  await post("attempts/start", lost);
  await post("attempts/finish", { ...lost, ...win, guesses: 6, status: "lost" });
  const board = { ...start("binary"), ...other };
  await post("attempts/start", board);
  assert.deepEqual(await post("compare", pair), {
    day, wins: [{alias: one.alias, game: "five", elapsed_ms: 1000, guesses: 2, feedback: result.feedback}],
  });
  await post("attempts/finish", { ...board, ...win });
  assert.equal((await post("compare", pair)).wins.length, 2);
  assert.ok(!(await (await get("/?game=five")).text()).includes(result.feedback));
});

function victory(db, id, date, game, ms, guesses = null) {
  const at = Date.parse(date);
  return db.prepare(`
    INSERT INTO attempts (id, player_id, day, game, puzzle_version, status, started_at, finished_at, elapsed_ms, guesses)
    VALUES (?, ?, ?, ?, 1, 'won', ?, ?, ?, ?)
  `).bind(randomUUID(), id, date, game, at, at + ms, ms, guesses);
}

test("overall ranks by solves, then total time, then ID, with personal ranks beyond ten", async t => {
  const { post, db } = await setup(t);
  const { alias } = await post("session", session);
  const id = n => n.toString(16).padStart(64, "0");
  const writes = [];
  for (let n = 1; n <= 11; n++) {
    writes.push(db.prepare("INSERT INTO players (id, alias, created_at) VALUES (?, ?, ?)").bind(id(n), "player-" + n, midnight));
    writes.push(victory(db, id(n), day, "binary", 100 * n));
  }
  writes.push(victory(db, id(2), day, "five", 900, 1),
    victory(db, id(3), day, "five", 800, 6),
    victory(db, id(4), day, "five", 500, 3),
    victory(db, session.player_id, day, "binary", 5000));
  await db.batch(writes);
  const snapshot = await post("session", session);
  const { overall, binary, five } = snapshot.boards;
  assert.equal(overall.top.length, 10);
  assert.deepEqual(overall.top.slice(0, 4).map(row => row.alias), ["player-4", "player-2", "player-3", "player-1"]);
  assert.deepEqual(overall.top[0], { rank: 1, alias: "player-4", solved: 2, elapsed_ms: 900, guesses: null });
  assert.deepEqual(overall.me, { rank: 12, alias, solved: 1, elapsed_ms: 5000, guesses: null });
  assert.equal(binary.top.length, 10);
  assert.equal(binary.top[0].alias, "player-1");
  assert.deepEqual(binary.me, overall.me);
  assert.deepEqual(five.top.map(row => row.guesses), [3, 6, 1]);
  assert.equal(five.me, null);
  assert.ok(!JSON.stringify(snapshot).includes(session.player_id));
});

test("stats include sweeps, rounded win times, and active and historical streaks", async t => {
  const { post, db } = await setup(t);
  const id = session.player_id;
  await post("session", session);
  await db.batch([
    ...games.map(game => victory(db, id, "2025-12-21", game, 2000, game === "five" ? 4 : null)),
    ...[22, 23, 24].map(d => victory(db, id, "2025-12-" + d, "crowns", 1000)),
  ]);
  const old = await post("session", session);
  assert.equal(old.stats.streak, 0);
  assert.equal(old.stats.longest_streak, 4);
  assert.equal(old.stats.sweeps, 1);
  await db.batch([victory(db, id, "2025-12-30", "circuit", 500), victory(db, id, "2025-12-31", "binary", 1001)]);
  const pending = await post("session", session);
  assert.equal(pending.stats.streak, 2);
  assert.deepEqual(pending.stats.games.binary, { best_ms: 1001, avg_ms: 1501 });
  const today = start("binary");
  await post("attempts/start", today);
  const { stats } = await post("attempts/finish", { ...today, ...win });
  assert.equal(stats.streak, 3);
  assert.equal(stats.longest_streak, 4);
  assert.equal(stats.won, 13);
  assert.equal(stats.played, 13);
  assert.equal(stats.sweeps, 1);
  assert.deepEqual(stats.games.binary, { best_ms: 1000, avg_ms: 1334 });
});

test("public HTML caches by date and category while private boards refresh immediately", async t => {
  const { get, post, mf } = await setup(t);
  const home = await get("/");
  assert.equal(home.status, 200);
  assert.equal(home.headers.get("cache-control"), "public, max-age=60");
  const empty = await home.text();
  assert.match(empty, /No solves yet/);
  assert.doesNotMatch(empty, /localhost/);
  const local = await mf.dispatchFetch("http://localhost:8787/");
  assert.match(await local.text(), /ssh -p 2222 localhost/);
  assert.match(empty, /2026-01-01 UTC/);
  assert.match(empty, /github.com\/Kxnar\/boredom/);
  for (const game of games) assert.ok(empty.includes(`href="/?game=${game}"`));
  const { alias } = await post("session", session);
  const five = start("five");
  await post("attempts/start", five);
  const result = await post("attempts/finish", { ...five, ...win, guesses: 5, elapsed_ms: 61005 });
  assert.equal(result.boards.overall.me.alias, alias);
  const cache = (await mf.getCaches()).default;
  const key = origin + "/scores/" + day + "/overall";
  assert.equal(await (await cache.match(key)).text(), empty);
  assert.equal(await (await get("/?utm_source=example")).text(), empty);
  const page = await (await get("/?game=five")).text();
  assert.ok(page.includes(alias));
  assert.match(page, /aria-current="page">Five/);
  assert.match(page, /5\/6<\/td><td>80<\/td><td>01:01\.005/);
  for (const value of [session.player_id, five.attempt_id, "test-only", "stats", "attempts"]) {
    assert.ok(!page.includes(value));
  }
  await cache.delete(key);
  const overall = await (await get("/")).text();
  assert.ok(overall.includes(alias));
  assert.match(overall, /1\/7<\/td><td>01:01\.005/);
  assert.equal((await get("/?game=toString")).status, 404);
  assert.equal((await get("/scores/2026-01-01/overall")).status, 404);
});

test("public page respects configured SSH host and does not cache past midnight", async t => {
  const { get } = await setup(t, { now: midnight + 24 * hour - 9000, host: "play.example" });
  const response = await get("/?game=binary");
  assert.equal(response.headers.get("cache-control"), "public, max-age=9");
  const html = await response.text();
  assert.match(html, /ssh play\.example/);
  assert.match(html, /aria-current="page">Binairo\+/);
});

test("Discord resets at Pacific midnight while SSH uses UTC", async t => {
  for (const [stamp, pt] of [["2026-01-01T07:59Z", "2025-12-31"], ["2026-01-01T08:00Z", day],
    ["2026-07-01T06:59Z", "2026-06-30"], ["2026-07-01T07:00Z", "2026-07-01"]]) {
    const { post } = await setup(t, { now: Date.parse(stamp) });
    const scope = "discord:" + "1".repeat(64);
    await post("session", { ...other, day: stamp.slice(0,10) });
    await post("session", { ...session, scope, username: "alice", day: pt });
    await post("session", { ...session, scope, username: "alice", day: "2026-01-03" }, 400);
    assert.equal((await post("compare", { scope, first: "alice", second: "bob" })).day, pt);
    assert.equal((await post("recap", {scope})).day, new Date(Date.parse(pt)-24*hour).toISOString().slice(0,10));
  }
});

test("Activity dailies are server-only, Wordle is archive-only, and SSH never sees names", async t => {
  const { post, get } = await setup(t, { now: midnight + 12 * hour });
  const scope = "discord:" + "1".repeat(64);
  const discord = { ...session, scope, username: "alice" };
  const otherGuild = { ...other, username: "bob", scope: "discord:" + "2".repeat(64) };
  const ssh = { ...session, player_id: "f".repeat(64) };
  await post("session", ssh);
  await post("session", discord);
  await post("attempts/start", { ...start("five"), ...discord }, 400);
  for (const game of ["trails","ladder","link"]) {
    await post("attempts/start", { ...start(game), ...ssh }, 400);
    const attempt = { ...start(game), ...discord };
    await post("attempts/start", attempt);
    await post("attempts/finish", { ...attempt, ...win });
  }
  const snap = await post("session", { ...discord, username: "renamed" });
  assert.equal(snap.boards.overall.me.solved, 3);
  assert.equal(snap.boards.ladder.me.alias, "renamed");
  assert.deepEqual((await post("session", otherGuild)).boards.overall.top, []);
  await post("session", { ...discord, scope: otherGuild.scope }, 403);
  await post("session", session, 403);
  const pair = { first: "renamed", second: "dee" };
  assert.equal((await post("compare", { ...pair, scope })).wins.length, 3);
  assert.equal((await post("compare", { ...pair, scope: otherGuild.scope })).wins.length, 0);
  assert.deepEqual((await post("session", ssh)).boards.overall.top, []);
  assert.doesNotMatch(await (await get("/")).text(), /renamed/);
  assert.equal((await get("/?game=trails")).status,404);
});

test("recap is yesterday only, isolated by server, with shared ranks and an unbroken group streak", async t => {
  const { db, post } = await setup(t, { now: midnight + 12 * hour });
  const scope = "discord:" + "1".repeat(64);
  const users = ["alice", "bob", "elsewhere"].map((username, i) =>
    ({ day, username, player_id: String(i).repeat(64), scope: i === 2 ? "discord:"+"2".repeat(64) : scope }));
  for (const user of users) await post("session", user);
  await db.batch([
    victory(db, users[0].player_id, "2025-12-31", "binary", 12500),
    victory(db, users[1].player_id, "2025-12-31", "binary", 12500),
    victory(db, users[2].player_id, "2025-12-31", "binary", 500),
    victory(db, users[1].player_id, "2025-12-30", "crowns", 5000),
    victory(db, users[0].player_id, "2025-12-28", "crowns", 5000),
    victory(db, users[0].player_id, day, "patches", 700),
  ]);
  await post("recap", {}, 400);
  const result = await post("recap", {scope, day});
  assert.equal(result.streak, 2);
  assert.equal(result.day, "2025-12-31");
  assert.deepEqual(result.wins.map(w => [w.username, w.rank]), [["alice", 1], ["bob", 1]]);
  assert.equal((await post("recap", {scope: users[2].scope})).streak, 1);
});

test("authorization rejects near misses of every length and accepts only the exact header", async t => {
  const { mf } = await setup(t);
  const status = async authorization => (await mf.dispatchFetch(origin + "/v1/session", {
    method: "POST", headers: { ...headers, authorization }, body: JSON.stringify(session),
  })).status;
  for (const wrong of ["Bearer", "Bearer t", "Bearer test-onl", "Bearer test-onlx", "Bearer test-onlyy",
    "Bearer test-only test-only", "bearer test-only", "test-only", "Bearer " + "x".repeat(4000)]) {
    assert.equal(await status(wrong), 401, wrong.slice(0, 40));
  }
  assert.equal(await status("Bearer test-only"), 200);
});

test("bodies over 16 KiB are refused before parsing, with or without a length", async t => {
  const { db, mf, post } = await setup(t);
  const limit = 16 * 1024;
  const padded = size => {
    const body = JSON.stringify(session);
    return body + " ".repeat(size - body.length);
  };
  const send = (body, extra = {}) => mf.dispatchFetch(origin + "/v1/session", { method: "POST", headers, body, ...extra });
  assert.equal((await send(padded(limit))).status, 200);
  for (const response of [
    await send(padded(limit + 1)),
    await send("{".repeat(limit + 1)),
    await send("{}", { headers: { ...headers, "x-test-large-body": "1" } }),
  ]) {
    assert.equal(response.status, 413);
    assert.deepEqual(await response.json(), { error: "Request too large" });
    assert.equal(response.headers.get("x-content-type-options"), "nosniff");
  }
  // A chunked request carries no Content-Length to check.
  const stream = size => new ReadableStream({
    start(controller) {
      const bytes = new TextEncoder().encode(padded(size));
      for (let i = 0; i < bytes.length; i += 4096) controller.enqueue(bytes.slice(i, i + 4096));
      controller.close();
    },
  });
  assert.equal((await send(stream(limit), { duplex: "half" })).status, 200);
  assert.equal((await send(stream(limit + 1), { duplex: "half" })).status, 413);
  // Oversized streams are cancelled once the limit is crossed instead of buffered in full.
  const counted = await mf.dispatchFetch(origin + "/v1/session", {
    method: "POST",
    headers: { ...headers, "x-test-counting-stream": "1" },
  });
  assert.equal(counted.status, 413);
  const pulled = Number(counted.headers.get("x-test-pulled-bytes"));
  assert.ok(pulled > limit && pulled <= limit + 8192, `expected early cutoff, pulled ${pulled} bytes`);
  assert.equal(counted.headers.get("x-test-cancelled"), "true");
  // The limit counts bytes, not characters.
  await post("session", { ...session, note: "é".repeat(limit / 2) }, 413);
  // Without the secret, the body is never read.
  assert.equal((await send(padded(limit + 1), { headers: { ...headers, authorization: "" } })).status, 401);
  assert.equal(await db.prepare("SELECT COUNT(*) AS n FROM players").first("n"), 1);
});

test("every private route requires a JSON object", async t => {
  const { mf } = await setup(t);
  for (const route of ["session", "recap", "compare", "attempts/start", "attempts/finish"]) {
    for (const body of ["null", "[]", "[{}]", "1", "true", '"text"', "", "{", "{} {}", Buffer.from([0x7b, 0xff, 0x7d])]) {
      const response = await mf.dispatchFetch(`${origin}/v1/${route}`, { method: "POST", headers, body });
      assert.equal(response.status, 400, `${route} accepted ${body}`);
      assert.deepEqual(await response.json(), { error: "JSON object required" });
    }
  }
});

test("impossible and malformed dates are never accepted, even just after they would occur", async t => {
  // Date.parse rolls 2026-02-30 over to 2 March, which must not make it valid.
  const { post } = await setup(t, { now: Date.parse("2026-03-02T00:30Z") });
  const scope = "discord:" + "1".repeat(64);
  await post("session", { ...session, day: "2026-03-01" });
  await post("session", { ...session, day: "2026-03-02" });
  for (const bad of ["2026-02-30", "2026-02-29", "2026-13-01", "2026-3-2", "2026-03-02 ", "2026-03-02T00:00Z", "", null, 20260302]) {
    await post("session", { ...session, day: bad }, 400);
    await post("session", { ...session, scope, username: "alice", day: bad }, 400);
    await post("attempts/start", { ...start(), day: bad }, 400);
    await post("attempts/finish", { ...start(), ...win, day: bad }, 400);
  }
});

test("error responses cannot be sniffed as another type", async t => {
  const { get, mf } = await setup(t);
  const replies = [await get("/missing"), await get("/?game=toString"), await get("/v1/missing"), await get("/"),
    await mf.dispatchFetch(origin + "/", { method: "POST" }), await mf.dispatchFetch(origin + "/v1/session", { headers })];
  assert.deepEqual(replies.map(r => r.status), [404, 404, 401, 200, 405, 405]);
  for (const reply of replies) assert.equal(reply.headers.get("x-content-type-options"), "nosniff");
});

test("queries return identical results on a database without migration 0005", async t => {
  const pre0005 = loadMigrations(migrationFiles.filter(f => f < "0005"));
  assert.ok(pre0005.length < sql.length, "expected migration 0005 to exist");
  const now = midnight + 12 * hour;
  const oldDb = await setup(t, { now, migrations: pre0005 });
  const newDb = await setup(t, { now, migrations: sql });
  const scope = "discord:" + "1".repeat(64);
  const alice = { day, player_id: "1".repeat(64), scope, username: "alice" };
  const bob = { day, player_id: "2".repeat(64), scope, username: "bob" };
  const sshA = { day, player_id: "a".repeat(64) };
  const sshB = { day, player_id: "b".repeat(64) };
  const attemptId = randomUUID();

  async function exercise({ db, get, post }) {
    const a1 = await post("session", sshA);
    const a2 = await post("session", sshB);
    await post("session", alice);
    await post("session", bob);
    await db.batch([
      victory(db, sshA.player_id, "2025-12-31", "binary", 2500),
      victory(db, sshB.player_id, day, "binary", 1200),
      victory(db, alice.player_id, "2025-12-31", "binary", 1500),
      victory(db, bob.player_id, "2025-12-31", "binary", 1500),
      victory(db, alice.player_id, "2025-12-30", "crowns", 3000),
      victory(db, alice.player_id, day, "ladder", 2000),
      victory(db, bob.player_id, day, "ladder", 2000),
    ]);
    await post("attempts/start", { ...sshA, game: "binary", puzzle_version: 1, attempt_id: attemptId });
    const finished = await post("attempts/finish", {
      ...sshA, game: "binary", puzzle_version: 1, attempt_id: attemptId, status: "won", elapsed_ms: 1500, guesses: null,
    });
    const sortCompare = res => ({
      ...res,
      wins: [...res.wins].sort((a, b) => (a.alias + a.game).localeCompare(b.alias + b.game)),
    });
    return {
      finished,
      discordSession: await post("session", alice),
      sshCompare: sortCompare(await post("compare", { first: a1.alias, second: a2.alias })),
      discordCompare: sortCompare(await post("compare", { scope, first: "alice", second: "bob" })),
      recap: await post("recap", { scope }),
      homeHtml: await (await get("/")).text(),
      binaryHtml: await (await get("/?game=binary")).text(),
    };
  }

  const before = await exercise(oldDb);
  // Pin expected values too: two equally wrong implementations must not pass.
  assert.equal(before.finished.stats.streak, 2);
  assert.equal(before.finished.stats.longest_streak, 2);
  assert.equal(before.finished.boards.binary.me.rank, 2);
  assert.equal(before.finished.attempts.binary.elapsed_ms, 1500);
  assert.equal(before.discordSession.stats.streak, 3);
  assert.deepEqual(before.discordSession.boards.ladder.top.map(row => row.rank), [1, 1]);
  assert.equal(before.recap.streak, 2);
  assert.deepEqual(before.recap.wins.map(w => [w.username, w.rank]), [["alice", 1], ["bob", 1]]);
  assert.deepEqual(before.sshCompare.wins.map(w => w.elapsed_ms).sort((a,b) => a-b), [1200, 1500]);
  assert.deepEqual(before.discordCompare.wins.map(w => w.alias), ["alice", "bob"]);
  assert.ok(before.homeHtml.includes(before.finished.alias));
  assert.ok(before.binaryHtml.includes(before.finished.alias));
  assert.deepStrictEqual(before, await exercise(newDb));
});

test("separate service credentials bind each caller to its own scope", async t => {
  const { mf } = await setup(t, { now: midnight + 18 * hour, discordSecret: "bot-only" });
  const discord = { day, player_id: other.player_id, username: "ada", scope: "discord:" + "1".repeat(64) };
  const call = async (key, body, route = "session") => {
    const res = await mf.dispatchFetch(origin + "/v1/" + route, {
      method: "POST", headers: { ...headers, authorization: "Bearer " + key }, body: JSON.stringify(body),
    });
    await res.text();
    return res.status;
  };
  assert.equal(await call("test-only", discord), 403);
  assert.equal(await call("bot-only", session), 403);
  assert.equal(await call("test-only", discord, "recap"), 403);
  assert.equal(await call("bot-only", {}, "compare"), 403);
  assert.equal(await call("bot-only", discord), 200);
  assert.equal(await call("test-only", session), 200);
  assert.equal(await call("unknown", discord), 401);
});
