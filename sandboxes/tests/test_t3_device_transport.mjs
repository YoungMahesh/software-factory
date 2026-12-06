import assert from "node:assert/strict";
import test from "node:test";

import { identity, request, responseBody, rpcSession, safeAuth, signer } from "../sandbox/t3_device_client/transport.mjs";

const decodeJwt = (proof) => JSON.parse(Buffer.from(proof.split(".")[1], "base64url").toString());

test("DPoP nonce challenge creates a fresh proof with htu, htm and ath", async () => {
  const originalFetch = globalThis.fetch;
  const proofs = [];
  globalThis.fetch = async (_url, init) => {
    proofs.push(init.headers.get("dpop"));
    if (proofs.length === 1) return new Response("{}", { status: 401, headers: { "dpop-nonce": "nonce-1" } });
    return new Response('{"ok":true}', { status: 200 });
  };
  try {
    const key = signer(identity());
    const response = await request("https://example.test/oauth/token?discard=1", { method: "POST", headers: { authorization: "Bearer access" } }, (nonce) => key.proof("POST", "https://example.test/oauth/token", "access", nonce));
    assert.deepEqual(await responseBody(response), { ok: true });
    assert.equal(proofs.length, 2);
    assert.notEqual(proofs[0], proofs[1]);
    const claims = decodeJwt(proofs[1]);
    assert.equal(claims.nonce, "nonce-1");
    assert.equal(claims.htm, "POST");
    assert.equal(claims.htu, "https://example.test/oauth/token");
    assert.equal(typeof claims.ath, "string");
  } finally { globalThis.fetch = originalFetch; }
});

test("Effect RPC WebSocket uses native request and Exit frames", async () => {
  const original = globalThis.WebSocket;
  class ScriptedSocket {
    listeners = new Map();
    constructor(url) { this.url = url; queueMicrotask(() => this.emit("open", {})); }
    addEventListener(name, callback) { this.listeners.set(name, callback); }
    emit(name, event) { this.listeners.get(name)?.(event); }
    send(text) {
      const request = JSON.parse(text);
      assert.deepEqual(request, { _tag: "Request", id: 1, tag: "server.getConfig", payload: {} });
      queueMicrotask(() => this.emit("message", { data: JSON.stringify({ _tag: "Exit", requestId: request.id, exit: { _tag: "Success", value: { ok: true } } }) }));
    }
    close() { this.emit("close", {}); }
  }
  globalThis.WebSocket = ScriptedSocket;
  try {
    const client = await rpcSession("wss://host.test/ws?wsTicket=short-lived");
    assert.deepEqual(await client.call("server.getConfig", {}), { ok: true });
    client.close();
  } finally { globalThis.WebSocket = original; }
});

test("auth response sanitizer removes provider messages and secret URL parameters", () => {
  const auth = safeAuth({
    instanceId: "codex", phase: "waiting", flowId: "flow-1", expiresAt: "2030-01-01T00:00:00Z",
    authorizationUrl: "https://auth.openai.com/authorize?client_id=client&token=secret&state=opaque",
    message: "provider returned a raw credential: secret",
  });
  assert.equal(auth.message, "Sign-in is waiting for the operator.");
  assert.match(auth.authorizationUrl, /client_id=client/);
  assert.match(auth.authorizationUrl, /state=opaque/);
  assert.doesNotMatch(auth.authorizationUrl, /secret/);
});

test("malformed RPC auth state is rejected without echoing upstream content", () => {
  assert.throws(() => safeAuth({ phase: "unknown", secret: "upstream-token" }), (error) => {
    assert.equal(error.code, "protocol");
    assert.doesNotMatch(error.message, /upstream-token/);
    return true;
  });
});
