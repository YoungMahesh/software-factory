/** Local authenticated T3 RPC. Credentials remain inside the sandbox. */
import fs from 'node:fs';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';

const request = JSON.parse(fs.readFileSync(0, 'utf8'));
const baseDir = request.baseDir || '/root/.t3';
const runtime = JSON.parse(fs.readFileSync(`${baseDir}/userdata/server-runtime.json`, 'utf8'));
const origin = runtime.origin || `http://127.0.0.1:${runtime.port || 3775}`;
const bearer = execFileSync('t3', ['auth', 'session', 'issue', '--base-dir', baseDir,
  '--ttl', '2m', '--token-only'], { encoding: 'utf8', timeout: 15000 }).trim();

async function rpc(tag, payload = {}, stream = false) {
  const response = await fetch(new URL('/api/auth/websocket-ticket/rpc', origin), {
    method: 'POST', headers: { authorization: `Bearer ${bearer}` },
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error(`T3 authentication failed (${response.status})`);
  const { ticket } = await response.json();
  const url = new URL('/ws', origin);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  url.searchParams.set('wsTicket', ticket);
  url.searchParams.set('orchestrationProtocol', '2');
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(url);
    let settled = false;
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      ws.close();
      error ? reject(error) : resolve(value);
    };
    const timer = setTimeout(() => finish(new Error(`T3 ${tag} timed out`)), 20000);
    ws.addEventListener('open', () => ws.send(JSON.stringify({
      _tag: 'Request', id: '1', tag, payload, headers: [],
    })));
    ws.addEventListener('message', event => {
      let frames;
      try { frames = JSON.parse(String(event.data)); } catch { return; }
      for (const frame of Array.isArray(frames) ? frames : [frames]) {
        if (String(frame.requestId) !== '1') continue;
        if (stream && frame._tag === 'Chunk') finish(null, frame.values?.[0]);
        if (frame._tag === 'Exit') {
          if (frame.exit?._tag === 'Success') finish(null, frame.exit.value);
          else finish(new Error(`T3 ${tag} rejected the operation`));
        }
      }
    });
    ws.addEventListener('error', () => finish(new Error(`T3 ${tag} connection failed`)));
    ws.addEventListener('close', () => {
      if (!settled) finish(new Error(`T3 ${tag} closed before its result`));
    });
  });
}

let result;
if (request.action === 'inspect') {
  const [shell, config] = await Promise.all([
    rpc('orchestration.subscribeShell', {}, true), rpc('server.getConfig'),
  ]);
  const snapshot = shell?.snapshot;
  if (shell?.kind !== 'snapshot' || !snapshot?.threads || !snapshot?.projects) {
    throw new Error('Unsupported T3 shell snapshot');
  }
  const fields = ['id', 'projectId', 'title', 'providerInstanceId', 'modelSelection',
    'runtimeMode', 'interactionMode', 'branch', 'worktreePath', 'lineage', 'forkedFrom',
    'latestRunId', 'activeRunId', 'status', 'lastErrorClass', 'usageLimitResetAt',
    'pendingRuntimeRequest', 'pendingGuestMessageCount', 'blockedOnThreadWait',
    'latestRunStopRequested', 'pendingBackgroundTasks', 'hasActionableProposedPlan', 'archivedAt', 'deletedAt',
    'settledAt', 'settledOverride', 'snoozedUntil', 'limitRecovery', 'updatedAt'];
  result = {
    environment_id: config.environment?.environmentId,
    server_version: config.environment?.serverVersion,
    threads: snapshot.threads.map(thread => Object.fromEntries(fields.map(key => [key, thread[key]]))),
    projects: snapshot.projects.map(p => ({ id: p.id, title: p.title, workspaceRoot: p.workspaceRoot })),
    providers: (config.providers || []).map(p => ({
      instance_id: p.instanceId, provider: p.driver === 'claudeAgent' ? 'claude' : p.driver,
      label: p.displayName || p.instanceId, enabled: p.enabled, installed: p.installed,
      ready: p.status === 'ready' && p.auth?.status === 'authenticated',
      models: p.models, quota: p.usageLimits,
      quota_identity: createHash('sha256').update(`${p.driver}:${p.auth?.email || p.auth?.workspaceId || p.instanceId}`).digest('hex'),
    })),
  };
} else if (request.action === 'projection') {
  result = await rpc('orchestration.getThreadProjection', { threadId: request.thread_id });
} else if (request.action === 'dispatch') {
  result = await rpc('orchestration.dispatchCommand', request.command);
} else {
  throw new Error('Unsupported Factory T3 operation');
}
process.stdout.write(JSON.stringify(result));
