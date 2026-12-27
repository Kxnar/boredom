import { discordDay, hour, names, snapshot, recap, activityGames } from "./scores";
import { leaderboard } from "./page";

interface Env {
  DB: D1Database;
  API_SECRET?: string;
  DISCORD_API_SECRET?: string;
  SSH_HOST?: string;
  SSH_PORT?: string;
}

function sshCommand({ SSH_HOST: host = "localhost", SSH_PORT: port }: Env) {
  port ||= host === "localhost" ? "2222" : "22";
  if (!/^[a-z0-9][a-z0-9.-]*$/i.test(host) || !/^[1-9]\d{0,4}$/.test(port) || Number(port) > 65535) {
    throw new Error("Invalid SSH_HOST or SSH_PORT");
  }
  return port === "22" ? `ssh ${host}` : `ssh -p ${port} ${host}`;
}

const encoder = new TextEncoder();
const prefixes = [
  "amber", "birch", "cedar", "dawn", "ember", "fern", "gale", "hazel",
  "iris", "jade", "kelp", "luna", "moss", "nova", "opal", "pixel",
];

// timingSafeEqual needs equal lengths. Compare digests so that a wrong length
// takes the same path as a wrong value instead of returning early.
async function caller(request: Request, env: Env) {
  if (!env.API_SECRET) return null;
  const separate = env.DISCORD_API_SECRET !== undefined;
  if (separate && !env.DISCORD_API_SECRET) return null;
  const [actual, ssh, discord] = await Promise.all([
    request.headers.get("authorization") ?? "",
    `Bearer ${env.API_SECRET}`,
    ...(separate ? [`Bearer ${env.DISCORD_API_SECRET}`] : []),
  ].map(value => crypto.subtle.digest("SHA-256", encoder.encode(value))));
  const isSSH = crypto.subtle.timingSafeEqual(actual, ssh);
  if (!separate) return isSSH ? "shared" : null;
  const isDiscord = crypto.subtle.timingSafeEqual(actual, discord);
  if (isSSH === isDiscord) return null;
  return isSSH ? "ssh" : "discord";
}

// Real requests are under 1 KiB.
const bodyLimit = 16 * 1024;

// Content-Length is optional, so count the bytes as they arrive too.
async function readBody(request: Request) {
  if (Number(request.headers.get("content-length")) > bodyLimit) return null;
  const chunks: Uint8Array[] = [];
  let size = 0;
  for await (const chunk of request.body ?? []) {
    size += chunk.byteLength;
    if (size > bodyLimit) return null; // Leaving the loop cancels the stream.
    chunks.push(chunk);
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

function parseObject(data: Uint8Array): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(data));
    return typeof value === "object" && value !== null && !Array.isArray(value)
      ? value as Record<string, unknown> : null;
  } catch {
    return null;
  }
}

function json(body: unknown, status = 200) {
  return Response.json(body, {
    status, headers: { "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" },
  });
}

async function register(db: D1Database, player: string, now: number, scope: string, username: string | null) {
  // Hash again so even a long suffix never exposes part of the private ID.
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(player)));
  const word = prefixes[hash[0] % prefixes.length];
  const suffix = Array.from(hash.subarray(1), n => n.toString(16).padStart(2, "0")).join("");
  for (let length = 4; length <= suffix.length; length += 2) {
    const [, , existing] = await db.batch([
      db.prepare("INSERT INTO players (id, alias, created_at, scope, username) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING")
        .bind(player, `${word}-${suffix.slice(0, length)}`, now, scope, username),
      db.prepare(`UPDATE players SET username = ?, scope = ? WHERE id = ?
        AND (scope = ? OR (scope = 'legacy' AND ? = 'ssh'))
        AND (username IS NOT ? OR scope != ?)`).bind(username, scope, player, scope, scope, username, scope),
      db.prepare("SELECT scope FROM players WHERE id = ?").bind(player),
    ]);
    if (existing.results.length) return (existing.results[0] as { scope: string }).scope === scope;
  }
  throw new Error("Alias unavailable");
}

// Comparing with real dates also rejects impossible ones such as 2026-02-30.
function validDay(day: string, now: number) {
  const today = new Date(now).toISOString().slice(0, 10);
  return day === today || (now % (24 * hour) < hour &&
    day === new Date(now - 24 * hour).toISOString().slice(0, 10));
}

function validResult(game: string, status: unknown, elapsed: unknown, guesses: unknown, discord: boolean) {
  if (status === "abandoned") return elapsed === null && guesses === null;
  if (status !== "won" && status !== "lost") return false;
  if (status === "lost" && !(discord && game === "link") && (game !== "five" || guesses !== 6)) return false;
  if (game === "five" && discord) {
    return elapsed === null && typeof guesses === "number" && Number.isInteger(guesses) && guesses >= 1 && guesses <= 6;
  }
  if (typeof elapsed !== "number" || !Number.isInteger(elapsed) || elapsed < 1 || elapsed >= (discord ? 24 : 1) * hour) {
    return false;
  }
  return game === "five"
    ? typeof guesses === "number" && Number.isInteger(guesses) && guesses >= 1 && guesses <= 6
    : guesses === null;
}

async function api(request: Request, url: URL, env: Env) {
  if (url.protocol !== "https:" && !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) {
    return json({ error: "HTTPS required" }, 403);
  }
  const service = await caller(request, env);
  if (!service) return json({ error: "Unauthorized" }, 401);
  const path = url.pathname;
  if (!["/v1/session", "/v1/recap", "/v1/compare", "/v1/attempts/start", "/v1/attempts/finish"].includes(path)) {
    return json({ error: "Unknown endpoint" }, 404);
  }
  if (request.method !== "POST") return json({ error: "POST required" }, 405);
  if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get("content-type") ?? "")) {
    return json({ error: "JSON required" }, 415);
  }

  const data = await readBody(request);
  if (!data) return json({ error: "Request too large" }, 413);
  const body = parseObject(data);
  if (!body) return json({ error: "JSON object required" }, 400);
  const { player_id: player, day, game, attempt_id: id, puzzle_version: version } = body;
  const now = Date.now();
  const scope = body.scope === undefined ? "ssh" : body.scope;
  if (typeof scope !== "string" || (scope !== "ssh" && !/^discord:[0-9a-f]{64}$/.test(scope))) {
    return json({ error: "Invalid scope" }, 400);
  }
  const discord = scope !== "ssh";
  if (service !== "shared" && (service === "discord") !== discord) {
    return json({ error: "Invalid service scope" }, 403);
  }
  const username = discord ? body.username : null;
  const cutoff = discord ? Date.parse(discordDay(now)) : now - hour;
  if (path === "/v1/recap") {
    if (!discord) return json({ error: "A Discord server is required" }, 400);
    return json(await recap(env.DB, scope, now));
  }
  if (path === "/v1/compare") {
    const { first, second } = body;
    if (typeof first !== "string" || typeof second !== "string" || first === second ||
        ![first, second].every(s => (discord ? /^[a-z0-9_.]{1,32}$/ : /^[a-z]+-[0-9a-f]{4,62}$/).test(s))) {
      return json({ error: "Two distinct aliases required" }, 400);
    }
    const today = discord ? discordDay(now) : new Date(now).toISOString().slice(0, 10);
    const { results } = await env.DB.prepare(`
      SELECT COALESCE(username, alias) AS alias, game, elapsed_ms, guesses, feedback
      FROM players CROSS JOIN attempts ON player_id = players.id
      WHERE day = ? AND scope = ? AND COALESCE(username, alias) IN (?, ?) AND status = 'won'
    `).bind(today, scope, first, second).all();
    return json({ day: today, wins: results });
  }
  if (typeof player !== "string" || !/^[a-f0-9]{64}$/.test(player) ||
      typeof day !== "string" || (discord ? day !== discordDay(now) : !validDay(day, now))) {
    return json({ error: "Invalid session" }, 400);
  }

  const db = env.DB;
  if (path === "/v1/session") {
    if (discord && (typeof username !== "string" || !/^[a-z0-9_.]{1,32}$/.test(username))) {
      return json({ error: "Discord username required" }, 400);
    }
    if (!await register(db, player, now, scope, typeof username === "string" ? username : null)) {
      return json({ error: "Invalid player scope" }, 403);
    }
    return json({ ...await snapshot(db, player, day, now, scope), ssh_command: sshCommand(env) });
  }
  if (typeof game !== "string" || game === "overall" ||
      (!Object.hasOwn(names, game) && !(discord && activityGames.some(k => k === game))) ||
      (discord && game === "five" && path === "/v1/attempts/start") ||
      version !== 1 || typeof id !== "string" ||
      !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)) {
    return json({ error: "Invalid attempt" }, 400);
  }

  const key = [id, player, day, game, version];
  const match = "id = ? AND player_id = ? AND day = ? AND game = ? AND puzzle_version = ?";
  const scoped = "EXISTS (SELECT 1 FROM players WHERE id = ? AND scope = ?)";
  if (path === "/v1/attempts/start") {
    // The unique constraints arbitrate races. Only an exact, still-active
    // reservation can be retried, even when an ID is reused for another game.
    const [, active] = await db.batch([
      db.prepare(`
        INSERT INTO attempts (id, player_id, day, game, puzzle_version, status, started_at)
        SELECT ?, ?, ?, ?, ?, 'started', ? WHERE ${scoped}
        ON CONFLICT DO NOTHING
      `).bind(...key, now, player, scope),
      db.prepare(`SELECT id FROM attempts WHERE ${match} AND status = 'started' AND started_at > ? AND ${scoped}`)
        .bind(...key, cutoff, player, scope),
    ]);
    return active.results.length
      ? json({ attempt_id: id })
      : json({ error: "Attempt unavailable" }, 409);
  }

  const { status, elapsed_ms: elapsed, guesses } = body;
  if (!validResult(game, status, elapsed, guesses, discord)) return json({ error: "Invalid result" }, 400);
  const feedback = body.feedback ?? null;
  if (feedback !== null && (game !== "five" || status !== "won" || typeof feedback !== "string" ||
      feedback.length !== Number(guesses) * 5 || !/^[012]*22222$/.test(feedback))) {
    return json({ error: "Invalid Five grid" }, 400);
  }

  // The second statement also accepts an identical retry after a lost reply.
  // IS compares nullable fields without treating NULL = NULL as unknown.
  const [, saved] = await db.batch([
    db.prepare(`
      UPDATE attempts SET status = ?, elapsed_ms = ?, guesses = ?, feedback = ?, finished_at = ?
      WHERE ${match} AND status = 'started' AND started_at > ? AND ${scoped}
    `).bind(status, elapsed, guesses, feedback, now, ...key, cutoff, player, scope),
    db.prepare(`
      SELECT id FROM attempts WHERE ${match} AND status = ? AND elapsed_ms IS ? AND guesses IS ? AND feedback IS ? AND ${scoped}
    `).bind(...key, status, elapsed, guesses, feedback, player, scope),
  ]);
  if (!saved.results.length) return json({ error: "Attempt unavailable" }, 409);
  return json(await snapshot(db, player, day, now, scope));
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    try {
      if (url.pathname.startsWith("/v1/")) return await api(request, url, env);
      if (url.pathname !== "/") return json({ error: "Not found" }, 404);
      if (request.method !== "GET") return json({ error: "GET required" }, 405);
      const local = !env.SSH_HOST || ["localhost", "127.0.0.1"].includes(env.SSH_HOST);
      const remote = !["localhost", "127.0.0.1"].includes(url.hostname);
      return await leaderboard(url, env.DB, local && remote ? "" : sshCommand(env), ctx);
    } catch {
      return json({ error: "Scores unavailable" }, 503);
    }
  },
} satisfies ExportedHandler<Env>;
