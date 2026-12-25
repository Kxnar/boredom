import { names, publicBoards, type Category, type Row } from "./scores";

function escapeHTML(value: string) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

export function clock(ms: number) {
  const seconds = Math.floor(ms / 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}.${String(ms % 1000).padStart(3, "0")}`;
}

function table(category: Category, rows: Row[]) {
  const overall = category === "overall";
  const five = category === "five";
  const extra = overall ? "<th scope=col>Solved</th>" : five ? "<th scope=col>Tries</th><th scope=col>Pts</th>" : "";
  const results = rows.map(row => {
    const guesses = row.guesses ?? 0;
    const progress = overall ? `<td>${row.solved}/7</td>` : five
      ? `<td>${guesses}/6</td><td>${100 - 10 * Math.max(0, guesses - 3)}</td>` : "";
    return `<tr><td>${row.rank}</td><th scope=row>${escapeHTML(row.alias)}</th>${progress}<td>${clock(row.elapsed_ms ?? 0)}</td></tr>`;
  }).join("");
  return `<table>
    <caption>${names[category]} <span>/ Top 10</span></caption>
    <thead><tr><th scope=col aria-label="Rank">#</th><th scope=col>Player</th>${extra}<th scope=col>${overall ? "Total" : "Time"}</th></tr></thead>
    <tbody>${results || `<tr><td class="empty" colspan="${overall ? 4 : five ? 5 : 3}">No solves yet today. Be the first!</td></tr>`}</tbody>
  </table>`;
}

// The terminal's half-block logo on a 37 × 5 pixel grid.
const logo = `<svg viewBox="0 0 37 5" aria-hidden="true" fill="currentColor" shape-rendering="crispEdges">
  <path fill-rule="evenodd" d="M0 0h3v1H1v1h2v1H1v1h2v1H0z M3 1h1v1H3z M3 3h1v1H3z
    M6 0h3v1H6z M5 1h1v3H5z M9 1h1v3H9z M6 4h3v1H6z
    M11 0h3v1h-2v1h2v1h-2v2h-1z M14 1h1v1h-1z M14 3h1v2h-1z
    M16 0h4v1h-3v1h2v1h-2v1h3v1h-4z M21 0h3v1h-2v3h2v1h-3z M24 1h1v3h-1z
    M27 0h3v1h-3z M26 1h1v3h-1z M30 1h1v3h-1z M27 4h3v1h-3z
    M32 0h1v1h1v1h-1v3h-1z M34 2h1v1h-1z M36 0h1v5h-1V2h-1V1h1z"/>
</svg>`;

const styles = `
  :root{color-scheme:dark;background:#0c0e0c;color:#f8fbff;font:16px/1.5 ui-monospace,monospace}
  body{max-width:48rem;margin:auto;padding:clamp(1rem,5vw,4rem) 4vw 2rem}
  header,footer,.meta{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap}
  h1{margin:0;line-height:0}svg{width:min(70vw,16.2rem);color:#ffc45c}
  code{font:inherit;color:#83d691;overflow-wrap:anywhere;user-select:all}
  code::before{content:"$ ";color:#a4b0c1;user-select:none}
  .meta{margin:3rem 0 1.25rem}h2{font-size:1.2rem;margin:0}
  time,footer,thead,caption span{font-size:.875rem;color:#a4b0c1;font-weight:400}
  nav{display:grid;grid-template-columns:repeat(4,1fr);gap:2px;font-size:.9rem}
  a{color:inherit;text-underline-offset:.25em}
  nav a{background:#1a1e26;text-decoration:none;text-align:center;padding:.7rem .1rem}
  nav [aria-current]{box-shadow:inset 0 -2px #ffc45c;color:#ffc45c;background:#222832}
  a:hover{color:#ffc45c;text-decoration:underline}a:focus-visible{outline:2px solid #83d691;outline-offset:1px;z-index:1}
  table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
  caption{text-align:left;font-weight:700;margin:2rem 0 .6rem}
  th,td{text-align:right;padding:.65rem .5rem;border-bottom:1px solid #222832;font-weight:400}
  th:nth-child(2){text-align:left;overflow-wrap:anywhere}tbody tr:first-child th{color:#ffc45c}
  tr>:first-child{width:2ch;color:#a4b0c1}tr>:last-child{padding-right:0;white-space:nowrap}
  tr .empty{padding:2.6rem 0;text-align:center;white-space:normal}
  tbody tr:hover{background:#1a1e26}footer{margin-top:2rem}
  @media(max-width:36rem){
    header{flex-direction:column;margin-top:1rem}.meta{margin-top:2rem;gap:.4rem}
    h2{font-size:1rem}nav,table,time,thead,footer{font-size:clamp(.72rem,3.3vw,.86rem)}
    th,td{padding:.65rem .25rem}tr>:first-child{padding-left:0}
    nav{grid-template-columns:repeat(2,1fr)}
  }
`;

function html(day: string, updated: string, command: string, category: Category, rows: Row[]) {
  const nav = Object.entries(names).map(([key, label]) =>
    `<a href="${key === "overall" ? "/" : `/?game=${key}`}"${key === category ? ' aria-current="page"' : ""}>${label}</a>`
  ).join("");
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>${names[category]} · Daily leaderboard · boredom</title>
  <style>${styles}</style>
</head>
<body>
  <header><h1 aria-label="boredom">${logo}</h1>${command ? `<code>${escapeHTML(command)}</code>` : ""}</header>
  <main>
    <div class="meta"><h2>Daily leaderboard</h2><time datetime="${day}">${day} UTC</time></div>
    <nav aria-label="Leaderboards">${nav}</nav>
    ${table(category, rows)}
  </main>
  <footer><span>Updated ${updated} UTC · Resets at midnight</span><a href="https://github.com/Kxnar/boredom">GitHub ↗</a></footer>
</body>
</html>`;
}

export async function leaderboard(url: URL, db: D1Database, command: string, ctx: ExecutionContext) {
  const game = url.searchParams.get("game") ?? "overall";
  if (!Object.hasOwn(names, game)) {
    return new Response("Unknown game", { status: 404, headers: { "X-Content-Type-Options": "nosniff" } });
  }
  const category = game as Category;
  const now = new Date(Date.now());
  const iso = now.toISOString();
  const day = iso.slice(0, 10);
  // Canonical public keys never include arbitrary queries or request headers.
  const key = new Request(`${url.origin}/scores/${day}/${category}`);
  const cache = caches.default;
  const cached = await cache.match(key);
  if (cached) return cached;
  const boards = await publicBoards(db, day);
  const ttl = Math.min(60, 86400 - Math.floor(now.getTime() / 1000) % 86400);
  const response = new Response(html(day, iso.slice(11, 19), command, category, boards[category].top), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": `public, max-age=${ttl}`,
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
      "Referrer-Policy": "no-referrer",
      "X-Content-Type-Options": "nosniff",
    },
  });
  ctx.waitUntil(cache.put(key, response.clone()));
  return response;
}
