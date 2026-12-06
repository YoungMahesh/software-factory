import { createHash, createPrivateKey, generateKeyPairSync, randomUUID, sign } from "node:crypto";
import { pathToFileURL } from "node:url";

const RELAY = "https://relay.t3.codes";
const REDIRECTS = "manual";
const SCOPE = "providers:manage orchestration:read";
const SAFE_CODES = new Set(["approval_required", "offline", "unauthorized", "unsupported", "protocol"]);

class TransportError extends Error {
  constructor(code, message, approval_code) {
    super(message); this.code = SAFE_CODES.has(code) ? code : "protocol";
    if (approval_code) this.approval_code = approval_code;
  }
}

const b64 = (value) => Buffer.from(value).toString("base64url");
const json = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
const hash = (value) => createHash("sha256").update(value).digest("base64url");

function identity() {
  const { publicKey, privateKey } = generateKeyPairSync("ec", { namedCurve: "prime256v1" });
  const pub = publicKey.export({ format: "jwk" });
  const priv = privateKey.export({ format: "jwk" });
  const jwk = { kty: "EC", crv: "P-256", x: pub.x, y: pub.y, d: priv.d };
  return { privateJwk: jwk };
}

function signer(identityValue) {
  const key = identityValue?.privateJwk;
  if (!key || key.kty !== "EC" || key.crv !== "P-256" || !key.d || !key.x || !key.y)
    throw new TransportError("protocol", "Device proof identity is invalid.");
  const pub = { kty: "EC", crv: "P-256", x: key.x, y: key.y };
  const thumbprint = hash(JSON.stringify({ crv: "P-256", kty: "EC", x: key.x, y: key.y }));
  const privateKey = createPrivateKey({ key, format: "jwk" });
  return {
    thumbprint,
    proof(method, url, token, nonce) {
      const target = new URL(url);
      target.search = ""; target.hash = "";
      const header = json({ typ: "dpop+jwt", alg: "ES256", jwk: pub });
      const body = { jti: randomUUID(), htm: method.toUpperCase(), htu: target.toString(), iat: Math.floor(Date.now() / 1000) };
      if (token) body.ath = hash(token);
      if (nonce) body.nonce = nonce;
      const unsigned = `${header}.${json(body)}`;
      const signature = sign("sha256", Buffer.from(unsigned), { key: privateKey, dsaEncoding: "ieee-p1363" });
      return `${unsigned}.${b64(signature)}`;
    },
  };
}

function safeError(status, body, thumbprint) {
  const code = typeof body?.code === "string" ? body.code.toLowerCase() : "";
  if (code.includes("approval_pending") || code.includes("approval_required") || code.includes("connect_approval")) {
    return new TransportError("approval_required", "Approve this device in the T3 host's Sharing & access settings.", verificationCode(thumbprint));
  }
  if ([401, 403].includes(status)) return new TransportError("unauthorized", "T3 authorization expired or was rejected.");
  if ([404, 410].includes(status)) return new TransportError("unsupported", "The T3 host does not support this managed device operation.");
  if ([502, 503, 504].includes(status)) return new TransportError("offline", "The T3 host is offline or unreachable.");
  return new TransportError("protocol", "T3 returned an unexpected response.");
}

const ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
const B64URL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
const verificationCode = (thumb) => [...thumb.slice(0, 8)].map((c) => ALPHABET[B64URL.indexOf(c) % ALPHABET.length]).join("").replace(/^(.{4})/, "$1-");

function trustedUrl(value, protocols, origin, allowQuery = false) {
  let url;
  try { url = new URL(value); } catch { throw new TransportError("protocol", "T3 returned an invalid endpoint."); }
  if (!protocols.includes(url.protocol) || url.username || url.password || (!allowQuery && url.search) || url.hash || (origin && url.origin !== origin))
    throw new TransportError("protocol", "T3 returned an untrusted endpoint.");
  return url;
}

async function responseBody(response, thumb) {
  if (response.status >= 300 && response.status < 400) throw new TransportError("protocol", "T3 endpoint redirects are not accepted.");
  let data = {};
  try { data = await response.json(); } catch { if (response.ok) throw new TransportError("protocol", "T3 returned malformed data."); }
  if (!response.ok) throw safeError(response.status, data, thumb);
  return data;
}

async function request(url, init, makeProof, nonceRetry = true) {
  let proofNonce;
  for (let attempt = 0; attempt < (nonceRetry ? 2 : 1); attempt++) {
    const headers = new Headers(init.headers || {});
    if (makeProof) headers.set("dpop", makeProof(proofNonce));
    let response;
    try { response = await fetch(url, { ...init, headers, redirect: REDIRECTS, signal: AbortSignal.timeout(12000) }); }
    catch { throw new TransportError("offline", "T3 endpoint could not be reached."); }
    const nonce = response.headers.get("dpop-nonce");
    if (attempt === 0 && response.status === 401 && nonce && makeProof && nonceRetry) { proofNonce = nonce; continue; }
    return response;
  }
  throw new TransportError("unauthorized", "T3 authorization was rejected.");
}

async function jsonRequest(url, init, proof) {
  const response = await request(url, init, proof);
  return responseBody(response, proof?.thumbprint);
}

async function readEnvironments(token) {
  if (!token) throw new TransportError("unauthorized", "Connect account authorization is required.");
  const response = await request(`${RELAY}/v1/environments`, { headers: { authorization: `Bearer ${token}` } });
  const body = await responseBody(response);
  if (!Array.isArray(body.environments)) throw new TransportError("protocol", "T3 relay returned malformed host data.");
  return body.environments.map((item) => {
    if (typeof item.environmentId !== "string" || typeof item.label !== "string" || !item.endpoint || !["manual", "cloudflare_tunnel", "t3_relay"].includes(item.endpoint.providerKind)) throw new TransportError("protocol", "T3 relay returned malformed host data.");
    const http = trustedUrl(item.endpoint.httpBaseUrl, ["https:"]);
    const ws = trustedUrl(item.endpoint.wsBaseUrl, ["wss:"]);
    if (http.hostname !== ws.hostname) throw new TransportError("protocol", "T3 relay returned inconsistent host endpoints.");
    return { environmentId: item.environmentId, label: item.label, httpBaseUrl: http.origin, wsBaseUrl: ws.toString() };
  });
}

async function discover(token) {
  return (await readEnvironments(token)).map(({ environmentId, label }) => ({ environment_id: environmentId, name: label }));
}

async function relayBootstrap(accountToken, environmentId, proofKey) {
  const enrolled = (await readEnvironments(accountToken)).find((host) => host.environmentId === environmentId);
  if (!enrolled) throw new TransportError("unauthorized", "The selected T3 host is no longer linked to this Connect account.");
  const tokenUrl = `${RELAY}/oauth/token`;
  const form = new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:token-exchange", subject_token: accountToken, subject_token_type: "urn:ietf:params:oauth:token-type:jwt", requested_token_type: "urn:ietf:params:oauth:token-type:access_token", resource: RELAY, scope: "environment:connect", client_id: "t3-web" });
  const tokenResponse = await request(tokenUrl, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: form }, (nonce) => proofKey.proof("POST", tokenUrl, null, nonce));
  const relayToken = await responseBody(tokenResponse, proofKey.thumbprint);
  if (relayToken.scope !== "environment:connect") throw new TransportError("unauthorized", "T3 relay granted unexpected access.");
  const connectUrl = `${RELAY}/v1/environments/${encodeURIComponent(environmentId)}/connect`;
  const connect = await jsonRequest(connectUrl, {
    method: "POST", headers: { authorization: `DPoP ${relayToken.access_token}`, "content-type": "application/json" },
    body: JSON.stringify({ clientKeyThumbprint: proofKey.thumbprint }),
  }, (nonce) => proofKey.proof("POST", connectUrl, relayToken.access_token, nonce));
  if (connect.environmentId !== environmentId || typeof connect.credential !== "string" || !connect.endpoint) throw new TransportError("protocol", "T3 relay returned a mismatched host identity.");
  const http = trustedUrl(connect.endpoint.httpBaseUrl, ["https:"]);
  const ws = trustedUrl(connect.endpoint.wsBaseUrl, ["wss:"]);
  if (http.hostname !== ws.hostname) throw new TransportError("protocol", "T3 host endpoints are inconsistent.");
  const discoveredHttp = trustedUrl(enrolled.httpBaseUrl, ["https:"]);
  const discoveredWs = trustedUrl(enrolled.wsBaseUrl, ["wss:"]);
  if (http.origin !== discoveredHttp.origin || ws.origin !== discoveredWs.origin) throw new TransportError("protocol", "T3 relay bootstrap endpoint does not match account discovery.");
  return { httpBaseUrl: http.origin, wsBaseUrl: ws.toString(), credential: connect.credential };
}

async function descriptor(httpBaseUrl, environmentId) {
  const url = new URL("/.well-known/t3/environment", httpBaseUrl);
  const response = await request(url, {});
  const body = await responseBody(response);
  if (body.environmentId !== environmentId) throw new TransportError("protocol", "T3 host identity does not match the selected environment.");
  return body;
}

async function exchange(httpBaseUrl, credential, credentialType, proofKey, scopes = SCOPE) {
  const url = new URL("/oauth/token", httpBaseUrl).toString();
  const form = new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:token-exchange", subject_token: credential, subject_token_type: credentialType, requested_token_type: "urn:ietf:params:oauth:token-type:access_token", scope: scopes, client_label: "Software Factory", client_device_type: "bot", client_os: "linux" });
  const response = await request(url, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: form }, (nonce) => proofKey.proof("POST", url, null, nonce));
  const access = await responseBody(response, proofKey.thumbprint);
  if (access.token_type !== "DPoP" || access.scope !== scopes || typeof access.access_token !== "string") throw new TransportError("unauthorized", "T3 host did not grant the requested limited access.");
  return access;
}

async function sessionFor(input, proofKey) {
  const saved = input.session;
  if (saved && saved.environmentId === input.environmentId && saved.accessToken && saved.expiresAt > Date.now() + 30000) {
    return { session: saved, token: saved.accessToken };
  }
  if (saved?.environmentId === input.environmentId && saved.accessToken) {
    try {
      await descriptor(saved.httpBaseUrl, input.environmentId);
      const renewed = await exchange(saved.httpBaseUrl, saved.accessToken, "urn:ietf:params:oauth:token-type:access_token", proofKey);
      const next = { ...saved, accessToken: renewed.access_token, expiresAt: Date.now() + renewed.expires_in * 1000 };
      return { session: next, token: renewed.access_token };
    } catch (error) { if (!(error instanceof TransportError) || error.code !== "unauthorized") throw error; }
  }
  const bootstrap = await relayBootstrap(input.accessToken, input.environmentId, proofKey);
  await descriptor(bootstrap.httpBaseUrl, input.environmentId);
  const access = await exchange(bootstrap.httpBaseUrl, bootstrap.credential, "urn:ietf:params:oauth:token-type:access_token", proofKey);
  const next = { environmentId: input.environmentId, httpBaseUrl: bootstrap.httpBaseUrl, wsBaseUrl: bootstrap.wsBaseUrl, accessToken: access.access_token, expiresAt: Date.now() + access.expires_in * 1000 };
  return { session: next, token: access.access_token };
}

async function ticketAndSocket(session, token, proofKey) {
  const ticketPath = "/api/auth/websocket-ticket/rpc";
  const ticketUrl = new URL(ticketPath, session.httpBaseUrl).toString();
  let response = await request(ticketUrl, { method: "POST", headers: { authorization: `DPoP ${token}` } }, (nonce) => proofKey.proof("POST", ticketUrl, token, nonce));
  if (response.status === 404) {
    const fallbackUrl = new URL("/api/auth/websocket-ticket", session.httpBaseUrl).toString();
    response = await request(fallbackUrl, { method: "POST", headers: { authorization: `DPoP ${token}` } }, (nonce) => proofKey.proof("POST", fallbackUrl, token, nonce));
  }
  const ticket = await responseBody(response, proofKey.thumbprint);
  if (typeof ticket.ticket !== "string") throw new TransportError("protocol", "T3 host returned an invalid WebSocket ticket.");
  const ws = trustedUrl(session.wsBaseUrl, ["wss:"]);
  if (!ws.pathname || ws.pathname === "/") ws.pathname = "/ws";
  const upgradeUrl = `https://${ws.host}${ws.pathname}`;
  ws.searchParams.set("wsTicket", ticket.ticket);
  ws.searchParams.set("dpop", proofKey.proof("GET", upgradeUrl, ticket.ticket));
  return ws.toString();
}

async function rpcSession(socketUrl) {
  const ws = new WebSocket(socketUrl);
  const pending = new Map(); let nextId = 1;
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new TransportError("offline", "T3 provider connection timed out.")), 12000);
    ws.addEventListener("open", () => { clearTimeout(timer); resolve(); }, { once: true });
    ws.addEventListener("error", () => { clearTimeout(timer); reject(new TransportError("offline", "T3 provider connection failed.")); }, { once: true });
  });
  ws.addEventListener("message", (event) => {
    let frame;
    try { frame = JSON.parse(String(event.data)); }
    catch {
      for (const item of pending.values()) item.reject(new TransportError("protocol", "T3 returned malformed RPC data."));
      pending.clear();
      return;
    }
    const item = pending.get(frame.requestId); if (!item) return;
    if (frame._tag === "Exit") {
      pending.delete(frame.requestId);
      if (frame.exit?._tag === "Success") item.resolve(frame.exit.value);
      else {
        const tags = [];
        const visit = (value, depth = 0) => {
          if (!value || typeof value !== "object" || depth > 5) return;
          for (const [key, child] of Object.entries(value)) {
            if (["_tag", "code", "reason"].includes(key) && typeof child === "string") tags.push(child);
            else if (child && typeof child === "object") visit(child, depth + 1);
          }
        };
        visit(frame.exit);
        const text = tags.join(" ").toLowerCase();
        const code = /authorization|unauthorized|forbidden|scope/.test(text) ? "unauthorized" : /unknown.?method|method.?not.?found/.test(text) ? "unsupported" : "protocol";
        item.reject(new TransportError(code, code === "unauthorized" ? "T3 authorization does not allow this provider operation." : code === "unsupported" ? "The T3 host does not support this provider operation." : "T3 provider operation was rejected."));
      }
    } else if (frame._tag === "Chunk" && Array.isArray(frame.values) && frame.values.length && item.streaming) {
      pending.delete(frame.requestId); item.resolve(frame.values[0]);
    }
  });
  ws.addEventListener("close", () => {
    for (const item of pending.values()) item.reject(new TransportError("offline", "T3 provider connection closed."));
    pending.clear();
  });
  return {
    call(tag, payload, streaming = false) {
      const id = nextId++;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => { pending.delete(id); reject(new TransportError("offline", "T3 provider operation timed out.")); }, streaming ? 9000 : 20000);
        pending.set(id, { streaming, resolve: (value) => { clearTimeout(timer); resolve(value); }, reject: (error) => { clearTimeout(timer); reject(error); } });
        ws.send(JSON.stringify({ _tag: "Request", id, tag, payload }));
      });
    },
    close() { ws.close(); },
  };
}

const RPC = { inspect: "server.getConfig", start: "provider.auth.start", poll: "provider.auth.subscribe", complete: "provider.auth.complete", cancel: "provider.auth.cancel", logout: "provider.auth.logout" };

function instanceList(config) {
  const settings = config?.settings?.providerInstances || {};
  const statuses = Array.isArray(config?.providers) ? config.providers : [];
  return Object.entries(settings).map(([instanceId, setting]) => {
    const status = statuses.find((item) => item.instanceId === instanceId);
    // `setupMode` is the declared Codex provider setting in the pinned server config schema.
    const managed = status?.driver === "codex" && status?.setup?.canAuthenticate === true && setting?.config?.setupMode === "managed";
    return { instanceId, name: setting?.displayName || instanceId, managed, signedIn: status?.auth?.status === "authenticated", account: status?.auth?.email || null };
  });
}

function safeAuth(value, expectedFlowId) {
  if (!value || typeof value !== "object" || typeof value.instanceId !== "string" || !["idle", "starting", "waiting", "verifying", "succeeded", "failed", "cancelled"].includes(value.phase))
    throw new TransportError("protocol", "T3 returned malformed provider state.");
  let authorizationUrl = null;
  if (value.phase === "waiting" && (!expectedFlowId || value.flowId === expectedFlowId) && typeof value.authorizationUrl === "string") {
    const url = trustedUrl(value.authorizationUrl, ["https:"], undefined, true);
    if (!(url.hostname === "openai.com" || url.hostname.endsWith(".openai.com") || url.hostname === "chatgpt.com" || url.hostname.endsWith(".chatgpt.com")))
      throw new TransportError("protocol", "T3 returned an untrusted ChatGPT sign-in URL.");
    for (const key of [...url.searchParams.keys()]) {
      if (/token|secret|password|credential|api.?key/i.test(key)) url.searchParams.delete(key);
    }
    authorizationUrl = url.toString();
  }
  const flowId = typeof value.flowId === "string" && value.flowId.length <= 128 ? value.flowId : null;
  const expiresAt = typeof value.expiresAt === "string" && value.expiresAt.length <= 64 ? value.expiresAt : null;
  const phaseMessage = { waiting: "Sign-in is waiting for the operator.", starting: "Sign-in is starting.", verifying: "T3 is verifying sign-in.", succeeded: "Sign-in completed.", failed: "Sign-in failed.", cancelled: "Sign-in was cancelled.", idle: null }[value.phase];
  return { instanceId: value.instanceId, phase: value.phase, flowId, authorizationUrl, expiresAt, message: phaseMessage };
}

async function operate(input) {
  const proofKey = signer(input.identity);
  if (!input.environmentId || !input.accessToken) throw new TransportError("unauthorized", "T3 Connect authorization is required.");
  const target = input.session;
  if (target?.environmentId && target.environmentId !== input.environmentId) throw new TransportError("protocol", "Saved session belongs to a different T3 host.");
  if (target?.httpBaseUrl) trustedUrl(target.httpBaseUrl, ["https:"]);
  if (target?.wsBaseUrl) trustedUrl(target.wsBaseUrl, ["wss:"]);
  if (target?.httpBaseUrl && target?.wsBaseUrl && new URL(target.httpBaseUrl).hostname !== new URL(target.wsBaseUrl).hostname)
    throw new TransportError("protocol", "Saved T3 endpoint identity is inconsistent.");
  const { session, token } = await sessionFor(input, proofKey);
  const socketUrl = await ticketAndSocket(session, token, proofKey);
  const client = await rpcSession(socketUrl);
  try {
  const payload = input.payload || {};
  if (input.action !== "inspect" && (typeof payload.instanceId !== "string" || !/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(payload.instanceId)))
    throw new TransportError("protocol", "A valid provider instance is required.");
  if (["complete", "cancel"].includes(input.action) && (typeof payload.flowId !== "string" || payload.flowId.length < 1 || payload.flowId.length > 128))
    throw new TransportError("protocol", "A valid provider flow is required.");
  if (input.action === "complete" && (typeof payload.callbackUrl !== "string" || payload.callbackUrl.length < 1 || payload.callbackUrl.length > 16384))
    throw new TransportError("protocol", "A valid provider callback is required.");
  if (input.action === "start" && payload.methodId !== undefined && (typeof payload.methodId !== "string" || payload.methodId.length < 1 || payload.methodId.length > 128))
    throw new TransportError("protocol", "A valid sign-in method is required.");
  if (input.action !== "inspect") {
    const currentConfig = await client.call("server.getConfig", {});
    const instances = instanceList(currentConfig);
    if (!instances.some((item) => item.instanceId === payload.instanceId && item.managed))
      throw new TransportError("unsupported", "This instance does not report managed ChatGPT sign-in support; its configuration is left unchanged.");
  }
  let requestPayload = {};
  if (input.action === "inspect") requestPayload = {};
  else if (input.action === "start") requestPayload = { instanceId: payload.instanceId, ...(payload.methodId ? { methodId: payload.methodId } : {}), callbackMode: "client" };
  else if (input.action === "poll" || input.action === "logout") requestPayload = { instanceId: payload.instanceId };
  else if (["complete", "cancel"].includes(input.action)) requestPayload = { instanceId: payload.instanceId, flowId: payload.flowId, ...(input.action === "complete" ? { callbackUrl: payload.callbackUrl } : {}) };
  else throw new TransportError("unsupported", "T3 device operation is unsupported.");
    const value = input.action === "inspect" ? await client.call(RPC.inspect, {}) : await client.call(RPC[input.action], requestPayload, input.action === "poll");
    if (input.action === "inspect") {
      const instances = instanceList(value);
      const result = { instances };
      if (payload.instanceId && instances.some((item) => item.instanceId === payload.instanceId))
      result.auth = safeAuth(await client.call("provider.auth.subscribe", { instanceId: payload.instanceId }, true), payload.flowId);
      return { ...result, session };
    }
    return { auth: safeAuth(value, ["poll", "complete", "cancel"].includes(input.action) ? payload.flowId : undefined), session };
  } finally { client.close(); }
}

async function main(input) {
  if (input.operation === "new_identity") return identity();
  if (input.operation === "discover") return { hosts: await discover(input.accessToken) };
  if (input.operation === "operate") return await operate(input);
  throw new TransportError("unsupported", "T3 device operation is unsupported.");
}

export { discover, identity, main, operate, request, responseBody, rpcSession, safeAuth, signer };

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  let output;
  try { const input = JSON.parse(await new Promise((resolve, reject) => { let data = ""; process.stdin.setEncoding("utf8"); process.stdin.on("data", (chunk) => { data += chunk; }); process.stdin.on("end", () => resolve(data)); process.stdin.on("error", reject); })); output = { result: await main(input) }; }
  catch (error) { output = { error: { code: error instanceof TransportError ? error.code : "protocol", message: error instanceof TransportError ? error.message : "T3 device transport failed safely.", ...(error?.approval_code ? { approval_code: error.approval_code } : {}) } }; }
  process.stdout.write(JSON.stringify(output));
}
