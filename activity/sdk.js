const ALLOWED_ORIGINS = new Set([
  typeof window !== "undefined" ? window.location.origin : "",
  "https://discord.com",
  "https://discordapp.com",
  "https://ptb.discord.com",
  "https://ptb.discordapp.com",
  "https://canary.discord.com",
  "https://canary.discordapp.com",
  "https://staging.discord.co",
  "http://localhost:3333",
  "https://pax.discord.com",
  "null",
]);

function nonce() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return Math.random().toString(36).slice(2) + Date.now().toString(36);
}

export class DiscordSDK {
  constructor(clientId) {
    const params = new URLSearchParams(window.location.search);
    const frameId = params.get("frame_id");
    const instanceId = params.get("instance_id");
    const platform = params.get("platform");
    if (!frameId || !instanceId || (platform !== "desktop" && platform !== "mobile")) {
      throw new Error("Discord launch parameters are missing.");
    }
    this.clientId = clientId;
    this.frameId = frameId;
    this.instanceId = instanceId;
    this.platform = platform;
    this.source = window.parent.opener ?? window.parent;
    this.sourceOrigin = document.referrer || "*";
    this._pending = new Map();
    this._ready = new Promise((resolve) => {
      this._resolveReady = resolve;
    });

    window.addEventListener("message", (event) => {
      if (!ALLOWED_ORIGINS.has(event.origin) || !Array.isArray(event.data)) return;
      const [opcode, data] = event.data;
      if (opcode !== 1 || !data || typeof data !== "object") return;
      if (data.cmd === "DISPATCH" && data.evt === "READY") {
        this._resolveReady();
        return;
      }
      if (data.nonce == null) return;
      const slot = this._pending.get(data.nonce);
      if (!slot) return;
      this._pending.delete(data.nonce);
      if (data.evt === "ERROR") slot.reject(new Error(data.data?.message || "Discord RPC error."));
      else slot.resolve(data.data);
    });

    const payload = { v: 1, encoding: "json", client_id: clientId, frame_id: frameId };
    const mobile = params.get("mobile_app_version");
    const major = mobile?.includes(".") ? parseInt(mobile.split(".")[0], 10) : -1;
    if (platform === "desktop" || major >= 250) payload.sdk_version = "2.5.0";
    this.source.postMessage([0, payload], this.sourceOrigin);

    const send = (cmd, args) =>
      new Promise((resolve, reject) => {
        const id = nonce();
        this._pending.set(id, { resolve, reject });
        this.source.postMessage([1, { cmd, args, nonce: id }], this.sourceOrigin);
      });
    this.commands = {
      authorize: (args) => send("AUTHORIZE", args),
      authenticate: (args) => send("AUTHENTICATE", args),
      openExternalLink: (args) => send("OPEN_EXTERNAL_LINK", args),
      openInviteDialog: () => send("OPEN_INVITE_DIALOG", {}),
    };
  }

  ready() {
    return this._ready;
  }
}
