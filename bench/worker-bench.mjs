#!/usr/bin/env node
// Benchmark the scores Worker against a local Miniflare D1 database.
// There are no network calls outside loopback and no persistent state.
//
//   node bench/worker-bench.mjs [--runs 5] [--requests 60] [--scales 100,1000,3000] [--out FILE]

import { randomUUID } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const worker = fileURLToPath(new URL("../worker/", import.meta.url));
const require = createRequire(path.join(worker, "package.json"));
const { build } = require("esbuild");
const { Miniflare, convertV4MiniflareOptions } = require("miniflare");

const { values: args } = parseArgs({
  options: {
    runs: { type: "string", default: "5" },
    requests: { type: "string", default: "60" },
    scales: { type: "string", default: "100,1000,3000" },
    parallel: { type: "string", default: "4" },
    out: { type: "string" },
  },
});
const integer = (name, min) => {
  const n = Number(args[name]);
  if (!Number.isInteger(n) || n < min) throw new Error(`--${name} must be an integer of at least ${min}`);
  return n;
};
const runs = integer("runs", 1), requests = integer("requests", 4), parallel = integer("parallel", 1);
const scales = args.scales.split(",").map(Number);
if (!scales.every(n => Number.isInteger(n) && n >= 20)) throw new Error("--scales needs player counts of at least 20");

const day = "2026-01-30", hour = 3_600_000;
const now = Date.parse(day) + 18 * hour; // The same date in UTC and Pacific time.
const attemptsPerPlayer = 20, days = 30;
const games = ["binary", "crowns", "circuit", "patches", "sudoku", "fusion", "five"];
const activity = ["trails", "ladder", "link"];
const guilds = ["1", "2"].map(c => "discord:" + c.repeat(64));
const origin = "https://scores.example";
const headers = { authorization: "Bearer bench-only", "content-type": "application/json" };

// Miniflare keeps D1 in the system temp directory, which may be RAM.
const base = process.env.BOREDOM_BENCH_TMP ??
  path.join(process.env.XDG_CACHE_HOME ?? path.join(os.homedir(), ".cache"), "boredom");
mkdirSync(base, { recursive: true });
const temp = mkdtempSync(path.join(base, "tmp-loadtest-worker-"));
process.env.TMPDIR = temp;
let mf;
async function cleanup() {
  await mf?.dispose().catch(() => {});
  rmSync(temp, { recursive: true, force: true });
}
for (const [signal, code] of [["SIGINT", 130], ["SIGTERM", 143]]) {
  process.once(signal, () => cleanup().finally(() => process.exit(code)));
}

// Run the real Worker. Requests with x-bench-capture also report each SQL
// statement it issued, so the plans below never drift from the source.
const entry = `
import worker from "./src/index.ts";
function capture(DB, log) {
  const note = (s, { meta }) => log.push({ sql: s.sql, args: s.args, rows_read: meta.rows_read, rows_written: meta.rows_written });
  const wrap = (raw, sql, args) => ({
    raw, sql, args,
    bind: (...next) => wrap(raw.bind(...next), sql, next),
    async all() { const result = await raw.all(); note(this, result); return result; },
    async run() { const result = await raw.run(); note(this, result); return result; },
  });
  return {
    prepare: sql => wrap(DB.prepare(sql), sql, []),
    async batch(list) {
      const results = await DB.batch(list.map(s => s.raw));
      results.forEach((result, i) => note(list[i], result));
      return results;
    },
  };
}
export default {
  async fetch(request, env, ctx) {
    if (!request.headers.has("x-bench-capture")) return worker.fetch(request, env, ctx);
    const log = [];
    const response = await worker.fetch(request, { ...env, DB: capture(env.DB, log) }, ctx);
    return Response.json({ status: response.status, statements: log });
  },
};`;
const bundle = await build({
  stdin: { contents: entry, resolveDir: worker, loader: "ts" },
  bundle: true, format: "esm", write: false, define: { "Date.now": "benchClock" },
});

// A small fixed generator, so every run sees exactly the same data.
function random(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const hex = n => n.toString(16).padStart(64, "0");
const dayAt = back => new Date(Date.parse(day) - back * 24 * hour).toISOString().slice(0, 10);

function dataset(count) {
  const rand = random(count);
  const players = [], attempts = [];
  for (let i = 0; i < count; i++) {
    // Half play over SSH. The rest are split between two Discord servers.
    const scope = i % 2 ? guilds[(i >> 1) % 2] : "ssh";
    const discord = scope !== "ssh";
    const id = hex(i + 1);
    players.push([id, `moss-${id.slice(-8)}`, now - 40 * 24 * hour, scope, discord ? `user${i}` : null]);
    const pool = discord ? [...games, ...activity] : games;
    const taken = new Set();
    while (taken.size < attemptsPerPlayer) {
      const back = Math.floor(rand() * days), game = pool[Math.floor(rand() * pool.length)];
      if (taken.has(back + game)) continue;
      taken.add(back + game);
      const roll = rand();
      const lost = game === "five" && roll > 0.85;
      const status = lost ? "lost" : roll < 0.85 ? "won" : "abandoned";
      const finished = status !== "abandoned";
      const elapsed = finished && !(discord && game === "five") ? 15_000 + Math.floor(rand() * 600_000) : null;
      const guesses = finished && game === "five" ? (lost ? 6 : 2 + Math.floor(rand() * 5)) : null;
      const started = Date.parse(dayAt(back)) + 9 * hour;
      attempts.push([`${id.slice(-12)}-${back}-${game}`, id, dayAt(back), game, 1, status, started,
        started + (elapsed ?? 60_000), elapsed, guesses, null]);
    }
  }
  return { players, attempts };
}

// One JSON parameter per thousand rows avoids D1's bound-parameter limit.
async function insert(db, table, rows) {
  const columns = rows[0].map((_, i) => `value ->> ${i}`).join(", ");
  for (let i = 0; i < rows.length; i += 1000) {
    await db.prepare(`INSERT INTO ${table} SELECT ${columns} FROM json_each(?)`)
      .bind(JSON.stringify(rows.slice(i, i + 1000))).run();
  }
}

const round = n => Math.round(n * 100) / 100;
const quantile = (sorted, q) => sorted[Math.max(0, Math.ceil(q * sorted.length) - 1)];
const median = values => quantile([...values].sort((a, b) => a - b), 0.5);
function summarize(perRun, rates) {
  const v = perRun.flat().sort((a, b) => a - b);
  return {
    n: v.length, median_ms: round(quantile(v, 0.5)), p95_ms: round(quantile(v, 0.95)),
    p99_ms: round(quantile(v, 0.99)), iqr_ms: round(quantile(v, 0.75) - quantile(v, 0.25)),
    run_medians_ms: perRun.map(r => round(median(r))),
    requests_per_second: round(median(rates)), run_rates: rates.map(round),
  };
}

const migrations = readdirSync(path.join(worker, "migrations")).filter(f => f.endsWith(".sql")).sort()
  .flatMap(f => readFileSync(path.join(worker, "migrations", f), "utf8").split(";")).filter(s => s.trim());

function label(route, sql) {
  if (/PARTITION BY category/.test(sql) || (route === "session" && /CROSS JOIN/.test(sql))) return "rankings";
  if (/winning_days/.test(sql)) return "stats";
  if (/AVG\(elapsed_ms\)/.test(sql)) return "game times";
  if (route === "session" && /FROM attempts WHERE player_id = \?1 AND day <= \?2/.test(sql)) return "player history";
  if (route === "compare") return "/v1/compare";
  if (route === "recap") return /numbered/.test(sql) ? "/v1/recap streak" : "/v1/recap wins";
  return null; // Primary-key lookups and writes.
}

async function benchmark(count) {
  mf = new Miniflare(convertV4MiniflareOptions({
    compatibilityDate: "2026-12-01", modules: true, d1Databases: ["DB"],
    script: `const benchClock = () => ${now};\n` + bundle.outputFiles[0].text,
    bindings: { API_SECRET: "bench-only", SSH_HOST: "localhost" }, cf: false,
  }));
  const db = await mf.getD1Database("DB");
  await db.batch(migrations.map(s => db.prepare(s)));
  const { players, attempts } = dataset(count);
  // Separate SSH accounts make writes, so each run starts from the same rows.
  const writers = Array.from({ length: Math.ceil(requests / games.length) }, (_, i) =>
    [hex(0xbe7c_0000 + i), `opal-be7c${i.toString(16).padStart(4, "0")}`, now, "ssh", null]);
  await insert(db, "players", [...players, ...writers]);
  await insert(db, "attempts", attempts);
  const reset = () => db.prepare("DELETE FROM attempts WHERE player_id >= ? AND player_id <= ?")
    .bind(writers[0][0], writers.at(-1)[0]).run();

  async function send(route, body, extra = {}) {
    const response = await mf.dispatchFetch(`${origin}/v1/${route}`, {
      method: "POST", headers: { ...headers, ...extra }, body: JSON.stringify(body),
    });
    const text = await response.text();
    if (response.status !== 200) throw new Error(`${route}: ${response.status} ${text}`);
    return text;
  }
  const inScope = scope => players.filter(p => p[3] === scope);
  const ssh = inScope("ssh"), guild = inScope(guilds[0]);
  const session = i => {
    const p = i % 2 ? guild[i % guild.length] : ssh[i % ssh.length];
    return { player_id: p[0], day, ...(i % 2 && { scope: p[3], username: p[4] }) };
  };
  const compare = i => i % 2
    ? { scope: guilds[0], first: guild[i % guild.length][4], second: guild[(i + 1) % guild.length][4] }
    : { first: ssh[i % ssh.length][1], second: ssh[(i + 1) % ssh.length][1] };
  const starts = () => Array.from({ length: requests }, (_, i) => ({
    player_id: writers[Math.floor(i / games.length)][0], day, game: games[i % games.length],
    puzzle_version: 1, attempt_id: randomUUID(),
  }));
  const finish = a => ({ ...a, status: "won", elapsed_ms: 60_000, guesses: a.game === "five" ? 4 : null });

  const cache = (await mf.getCaches()).default;
  const cacheKey = `${origin}/scores/${day}/overall`;
  async function page() {
    const response = await mf.dispatchFetch(origin + "/");
    await response.text();
    if (response.status !== 200) throw new Error(`GET /: ${response.status}`);
  }

  // Each case prepares untimed state, then times one kind of request.
  const cases = {
    "POST /v1/session": { run: i => send("session", session(i)) },
    "POST /v1/attempts/start": { setup: starts, run: (i, s) => send("attempts/start", s[i]) },
    "POST /v1/attempts/finish": {
      async setup() {
        const list = starts();
        await insert(db, "attempts", list.map(a =>
          [a.attempt_id, a.player_id, day, a.game, 1, "started", now - 60_000, null, null, null, null]));
        return list.map(finish);
      },
      run: (i, s) => send("attempts/finish", s[i]),
    },
    "POST /v1/compare": { run: i => send("compare", compare(i)) },
    "POST /v1/recap": { run: i => send("recap", { scope: guilds[i % 2] }) },
    "GET / (cold)": { each: () => cache.delete(cacheKey), run: page, sequential: true },
    "GET / (cached)": { setup: page, run: page },
  };

  // Warm the isolate and SQLite's page cache before timing anything.
  for (const c of Object.values(cases)) {
    await reset();
    const state = await c.setup?.();
    for (let i = 0; i < 3; i++) { await c.each?.(); await c.run(i, state); }
  }
  const samples = {}, rates = {};
  for (let r = 0; r < runs; r++) {
    for (const [name, c] of Object.entries(cases)) {
      await reset();
      let state = await c.setup?.();
      const times = [];
      for (let i = 0; i < requests; i++) {
        await c.each?.();
        const began = performance.now();
        await c.run(i, state);
        times.push(performance.now() - began);
      }
      (samples[name] ??= []).push(times);
      if (c.sequential) {
        // Clearing the cache between requests rules out overlap.
        (rates[name] ??= []).push(1000 * requests / times.reduce((a, b) => a + b));
        continue;
      }
      await reset();
      state = await c.setup?.();
      let next = 0;
      const began = performance.now();
      await Promise.all(Array.from({ length: parallel }, async () => {
        while (next < requests) await c.run(next++, state);
      }));
      (rates[name] ??= []).push(1000 * requests / (performance.now() - began));
    }
  }

  await reset();
  const plans = {};
  async function explain(route, body) {
    const { statements, status } = JSON.parse(await send(route, body, { "x-bench-capture": "1" }));
    if (status !== 200) throw new Error(`${route}: ${status}`);
    for (const s of statements) {
      const name = label(route, s.sql);
      if (!name) continue;
      const { results } = await db.prepare("EXPLAIN QUERY PLAN " + s.sql).bind(...s.args).all();
      const depth = { 0: -1 };
      const plan = results.map(row => {
        depth[row.id] = depth[row.parent] + 1;
        return "  ".repeat(depth[row.id]) + row.detail;
      });
      (plans[name] ??= { rows_read: {}, plan }).rows_read[body.scope ? "discord" : "ssh"] = s.rows_read;
    }
  }
  for (const i of [0, 1]) {
    await explain("session", session(i));
    await explain("compare", compare(i));
  }
  await explain("recap", { scope: guilds[0] });
  const page_count = await db.prepare("SELECT COUNT(*) AS n FROM attempts WHERE day = ?").bind(day).first("n");
  await mf.dispose();
  mf = undefined;
  return {
    players: count, attempts: attempts.length, attempts_today: page_count,
    endpoints: Object.fromEntries(Object.keys(cases).map(name => [name, summarize(samples[name], rates[name])])),
    queries: plans,
  };
}

try {
  const results = [];
  for (const count of scales) {
    const result = await benchmark(count);
    results.push(result);
    console.log(`\n${count} players, ${result.attempts} attempts, ${result.attempts_today} today`);
    console.table(Object.fromEntries(Object.entries(result.endpoints).map(([name, e]) => [name, {
      n: e.n, median: e.median_ms, p95: e.p95_ms, p99: e.p99_ms, IQR: e.iqr_ms, "req/s": e.requests_per_second,
    }])));
    for (const [name, q] of Object.entries(result.queries)) console.log(`${name}: rows read ${JSON.stringify(q.rows_read)}`);
  }
  console.log("\nQuery plans at the largest scale");
  for (const [name, { plan }] of Object.entries(results.at(-1).queries)) console.log(`\n${name}\n  ${plan.join("\n  ")}`);
  if (args.out) {
    const versions = Object.fromEntries(["miniflare", "workerd"].map(name => [name, require(name + "/package.json").version]));
    writeFileSync(args.out, JSON.stringify({
      finished: new Date().toISOString(), runs, requests_per_run: requests, parallel,
      machine: { cpu: os.cpus()[0].model, threads: os.cpus().length, kernel: os.release(),
        node: process.version, ...versions, load_average_at_end: os.loadavg() },
      results,
    }, null, 2) + "\n");
  }
} finally {
  await cleanup();
}
