import assert from "node:assert/strict";
import test from "node:test";

test("DiscordSDK performs handshake, ignores untrusted origins, and resolves authorize/authenticate", async () => {
  const sent = [];
  const listeners = new Map();
  globalThis.window = {
    location: {
      origin: "https://12345.discordsays.com",
      search: "?frame_id=frame-1&instance_id=inst-1&platform=desktop",
    },
    parent: {
      postMessage(msg, target) {
        sent.push({ msg, target });
      },
    },
    addEventListener(type, fn) {
      listeners.set(type, fn);
    },
  };
  globalThis.document = { referrer: "https://discord.com" };

  const { DiscordSDK } = await import("./sdk.js");
  const sdk = new DiscordSDK("app-99");
  assert.equal(sdk.instanceId, "inst-1");
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0], {
    msg: [0, { v: 1, encoding: "json", client_id: "app-99", frame_id: "frame-1", sdk_version: "2.5.0" }],
    target: "https://discord.com",
  });

  const onMessage = listeners.get("message");
  let isReady = false;
  const readyPromise = sdk.ready().then(() => {
    isReady = true;
  });
  // Untrusted origin is ignored.
  onMessage({ origin: "https://evil.example", data: [1, { cmd: "DISPATCH", evt: "READY" }] });
  await Promise.resolve();
  assert.equal(isReady, false);

  onMessage({ origin: "https://discord.com", data: [1, { cmd: "DISPATCH", evt: "READY" }] });
  await readyPromise;
  assert.equal(isReady, true);

  const authPromise = sdk.commands.authorize({ client_id: "app-99", scope: ["identify"] });
  assert.equal(sent.length, 2);
  const [op, frame] = sent[1].msg;
  assert.equal(op, 1);
  assert.equal(frame.cmd, "AUTHORIZE");
  onMessage({ origin: "https://discord.com", data: [1, { cmd: "AUTHORIZE", nonce: frame.nonce, data: { code: "c-123" } }] });
  assert.deepEqual(await authPromise, { code: "c-123" });

  const invite = sdk.commands.openInviteDialog();
  const request = sent.at(-1).msg[1];
  assert.equal(request.cmd, "OPEN_INVITE_DIALOG");
  onMessage({ origin: "https://discord.com", data: [1, { ...request, data: {} }] });
  assert.deepEqual(await invite, {});

  const url = "https://www.nytimes.com/2026/12/15/crosswords/wordle-review-2006.html";
  const link = sdk.commands.openExternalLink({ url });
  const external = sent.at(-1).msg[1];
  assert.equal(external.cmd, "OPEN_EXTERNAL_LINK");
  assert.deepEqual(external.args, { url });
  onMessage({ origin: "https://discord.com", data: [1, { ...external, data: { opened: true } }] });
  assert.deepEqual(await link, { opened: true });

  const failPromise = sdk.commands.authenticate({ access_token: "bad" });
  const failNonce = sent.at(-1).msg[1].nonce;
  onMessage({
    origin: "https://discord.com",
    data: [1, { cmd: "AUTHENTICATE", evt: "ERROR", nonce: failNonce, data: { message: "Denied" } }],
  });
  await assert.rejects(failPromise, /Denied/);
});
