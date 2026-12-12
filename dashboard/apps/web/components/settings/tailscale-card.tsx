"use client";

import { useState } from "react";
import { Check, Loader2, Network, RefreshCw, ScanLine, ShieldCheck, TriangleAlert } from "lucide-react";
import type { TailscaleDevice, TrustedDevice } from "@dashboard/types";
import { formatDate } from "@/lib/format";
import type { TailscaleState } from "@/hooks/use-tailscale";
import { primaryButton, quietButton } from "./connection-fields";

const field =
  "w-full bg-canvas border border-hairline focus:border-primary rounded-lg px-3 py-2.5 sm:py-2 text-base sm:text-sm text-ink focus:outline-none";
const TAILSCALE_KEYS = "https://console.tailscale.com/admin/settings/keys";
const TAILSCALE_CREDENTIALS = "https://console.tailscale.com/admin/settings/trust-credentials";

const STATUS_LABEL: Record<TailscaleDevice["status"], string> = {
  connected: "Connected",
  ready: "Ready to connect",
  needs_approval: "Needs approval",
  unreachable: "Unreachable",
  offline: "Offline",
};

function StatusDot({ status }: { status: TailscaleDevice["status"] }) {
  const tone = status === "connected" || status === "ready" ? "bg-success" : status === "offline" ? "bg-muted-soft" : "bg-warning";
  return <span aria-hidden className={`inline-block h-2 w-2 rounded-full ${tone}`} />;
}

function Field({
  id,
  label,
  help,
  value,
  onChange,
  type = "text",
  placeholder,
}: {
  id: string;
  label: string;
  help?: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "password";
  placeholder?: string;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-semibold text-ink">{label}</label>
      {help && <p className="text-xs text-muted">{help}</p>}
      <input
        id={id}
        type={type}
        className={`${field} font-mono`}
        value={value}
        placeholder={placeholder}
        spellCheck={false}
        autoComplete={type === "password" ? "new-password" : "off"}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

function HostStep({ state }: { state: TailscaleState }) {
  const host = state.status?.host;
  const [authKey, setAuthKey] = useState("");
  const [hostname, setHostname] = useState("software-factory");
  const busy = state.busy;

  if (!host) return null;
  if (!host.checked_at) {
    return (
      <div className="space-y-2 rounded-lg border border-hairline bg-canvas p-3" data-tailscale-host="unchecked">
        <p className="text-sm font-semibold text-ink">Join the Factory Host</p>
        <p className="text-xs text-muted">
          Factory has not checked the Factory Host&apos;s Tailscale state yet. Check it before installing or joining.
        </p>
        <button type="button" id="settings-tailscale-check" className={primaryButton} disabled={busy !== null} onClick={() => void state.checkHost()}>
          {busy === "checking" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
          {busy === "checking" ? "Checking…" : "Check Factory Host"}
        </button>
      </div>
    );
  }
  if (host.connected) {
    return (
      <div className="rounded-lg border border-success/30 bg-success/5 p-3" data-tailscale-host="connected">
        <p className="flex items-center gap-2 text-sm font-semibold text-ink">
          <Check className="h-4 w-4 text-success" /> Factory Host is on your tailnet
        </p>
        <p className="mt-1 text-xs text-muted break-all">
          {host.hostname ?? "Factory Host"} · {host.addresses.join(", ") || "no address"}
          {host.tailnet ? ` · ${host.tailnet}` : ""}
          {host.version ? ` · Tailscale ${host.version}` : ""}
        </p>
      </div>
    );
  }
  return (
    <div className="space-y-3 rounded-lg border border-hairline bg-canvas p-3" data-tailscale-host={host.installed ? "joined-no" : "missing"}>
      <div>
        <h5 className="text-sm font-semibold text-ink">Join the Factory Host</h5>
        <p className="text-xs text-muted">
          {host.installed
            ? "Create a one-off auth key in Tailscale, then join the Factory Host to the same tailnet as your devices."
            : "Tailscale is not installed on the Factory Host yet. Install it with Tailscale's official install script."}
        </p>
      </div>
      {host.error && <p role="alert" className="text-xs text-warning break-words">{host.error}</p>}
      {!host.installed ? (
        <button type="button" id="settings-tailscale-install" className={primaryButton} disabled={busy !== null} onClick={() => void state.installHost()}>
          {busy === "installing" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Network className="h-4 w-4" />}
          {busy === "installing" ? "Installing…" : "Install Tailscale on Factory Host"}
        </button>
      ) : (
        <>
          <Field
            id="settings-tailscale-auth-key"
            label="Auth key"
            help={`Generate one at ${TAILSCALE_KEYS}. It is used once and never stored.`}
            type="password"
            value={authKey}
            placeholder="tskey-auth-…"
            onChange={setAuthKey}
          />
          <Field
            id="settings-tailscale-hostname"
            label="Tailnet hostname"
            help="The name the Factory Host uses on your tailnet."
            value={hostname}
            onChange={setHostname}
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              id="settings-tailscale-join"
              className={primaryButton}
              disabled={busy !== null || !authKey.trim()}
              onClick={async () => {
                const result = await state.joinHost(authKey, hostname);
                if (result) setAuthKey("");
              }}
            >
              {busy === "joining" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Network className="h-4 w-4" />}
              {busy === "joining" ? "Joining…" : "Join tailnet"}
            </button>
            <button type="button" className={quietButton} disabled={busy !== null} onClick={() => void state.checkHost()}>
              {busy === "checking" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Check host
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function ScanStep({ state }: { state: TailscaleState }) {
  if (!state.status?.configured) return null;
  return (
    <div className="space-y-2">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h5 className="text-sm font-semibold text-ink">Scan your tailnet</h5>
          <p className="text-xs text-muted">Factory reads device names, addresses, and last-seen times. Listing a device grants no access.</p>
        </div>
        <button type="button" id="settings-tailscale-scan" className={primaryButton} disabled={state.busy !== null} onClick={() => void state.scan()}>
          {state.busy === "scanning" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ScanLine className="h-4 w-4" />}
          {state.busy === "scanning" ? "Scanning…" : "Scan devices"}
        </button>
      </div>
    </div>
  );
}

function ConnectForm({
  device,
  probing,
  onProbe,
}: {
  device: TailscaleDevice;
  probing: boolean;
  onProbe: (url: string, deviceId: string) => Promise<boolean>;
}) {
  const [url, setUrl] = useState("");
  const connect = async () => {
    if (!url.trim()) return;
    const linked = await onProbe(url.trim(), device.id);
    if (linked) setUrl("");
  };
  return (
    <div className="mt-3 space-y-2 rounded-lg border border-primary/30 bg-canvas p-3">
      <label htmlFor={`settings-tailscale-pairing-${device.id}`} className="block text-xs font-semibold text-ink">
        Pairing URL from {device.name}
      </label>
      <p className="text-xs text-muted">
        In T3 Code on that device, copy its single-use Pairing URL. Factory checks that it names this Tailscale device
        before contacting it.
      </p>
      <input
        id={`settings-tailscale-pairing-${device.id}`}
        type="url"
        className={`${field} font-mono`}
        placeholder="https://t3.example.com/pair#token=…"
        value={url}
        spellCheck={false}
        autoComplete="off"
        onChange={(event) => setUrl(event.target.value)}
      />
      <button
        type="button"
        id={`settings-tailscale-authorize-${device.id}`}
        className={primaryButton}
        disabled={probing || !url.trim()}
        onClick={() => void connect()}
      >
        {probing && <Loader2 className="h-4 w-4 animate-spin" />}
        {probing ? "Authorizing…" : "Authorize device"}
      </button>
    </div>
  );
}

function ScanResults({
  state,
  devices,
  probing,
  onProbe,
}: {
  state: TailscaleState;
  devices: TrustedDevice[];
  probing: boolean;
  onProbe: (url: string, deviceId: string) => Promise<boolean>;
}) {
  const [open, setOpen] = useState<string | null>(null);
  if (!state.scanResult) return null;
  if (!state.scanResult.devices.length) return <p className="text-sm text-muted">No devices are registered in this tailnet yet.</p>;
  return (
    <ul className="space-y-2" aria-label="Tailscale devices">
      {state.scanResult.devices.map((device) => {
        const record = devices.find((item) =>
          item.id === device.trusted_device_id || item.tailscale?.device_id === device.id
        );
        const waiting = record && record.access_state !== "installed";
        const shown = record ? "connected" : device.status;
        return (
          <li
            key={device.id}
            id={`settings-tailscale-device-${device.id}`}
            className="rounded-lg border border-hairline bg-surface-soft p-3"
            data-tailscale-status={shown}
          >
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <StatusDot status={shown} />
                  <span className="break-words">{device.name}</span>
                  {device.is_factory_host && (
                    <span className="rounded-full bg-primary/12 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-primary-active">
                      This Factory Host
                    </span>
                  )}
                </p>
                <p className="text-xs text-muted break-all">
                  {device.os ?? "unknown OS"} · {device.addresses.join(", ") || "no address"}
                  {device.route === "direct" ? " · direct" : device.route === "relay" ? ` · relayed${device.relay ? ` via ${device.relay}` : ""}` : ""}
                </p>
                <p className="text-xs text-muted">
                  {record ? (waiting ? "Waiting for confirmation" : "Connected") : STATUS_LABEL[device.status]}
                  {device.last_seen ? ` · last seen ${formatDate(device.last_seen)}` : ""}
                  {waiting ? " · confirm it below" : ""}
                </p>
              </div>
              {!device.is_factory_host && !record && device.status === "ready" && (
                <button
                  type="button"
                  id={`settings-tailscale-connect-${device.id}`}
                  className={quietButton}
                  onClick={() => setOpen(open === device.id ? null : device.id)}
                >
                  Connect
                </button>
              )}
            </div>
            {open === device.id && (
              <ConnectForm device={device} probing={probing} onProbe={onProbe} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Factory Settings → Devices → Tailscale: join the Factory Host, scan devices, and start a scanned device's Connect. */
export function TailscaleCard({
  state,
  devices,
  probing,
  onProbe,
}: {
  state: TailscaleState;
  devices: TrustedDevice[];
  probing: boolean;
  onProbe: (url: string, deviceId: string) => Promise<boolean>;
}) {
  const current = state.status;
  const [editing, setEditing] = useState(false);
  const [clientId, setClientId] = useState<string | null>(null);
  const [clientSecret, setClientSecret] = useState("");
  const [tailnet, setTailnet] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const busy = state.busy;

  const clientIdValue = clientId ?? current?.client_id ?? "";
  const tailnetValue = tailnet ?? current?.tailnet ?? "-";

  const saveAndScan = async () => {
    const saved = await state.save(clientIdValue, clientSecret, tailnetValue);
    if (!saved) return;
    setClientSecret("");
    setClientId(null);
    setTailnet(null);
    setEditing(false);
    await state.scan();
  };

  return (
    <section id="settings-tailscale" className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5 space-y-4 scroll-mt-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h4 className="flex items-center gap-2 text-base font-semibold text-ink">
            <Network className="h-4 w-4 text-muted" /> Tailscale network
          </h4>
          <p className="text-xs sm:text-sm text-muted">
            Use your tailnet as the private path between the Factory Host and your devices. Factory still asks you to
            confirm the T3 authorization and installed access for each device.
          </p>
        </div>
        {current?.configured && !editing && (
          <span className={`inline-flex items-center gap-1.5 self-start rounded-full border px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide ${current.host.connected ? "border-success/30 bg-success/5 text-success" : "border-hairline bg-canvas text-muted"}`}>
            <ShieldCheck className="h-3.5 w-3.5" /> {current.host.connected ? "Connected" : "Credentials saved"}
          </span>
        )}
      </div>

      {state.loading && <p role="status" className="text-sm text-muted">Loading Tailscale…</p>}

      {!state.loading && (
        <>
          <HostStep state={state} />

          {(!current?.configured || editing) && (
            <div className="space-y-3 rounded-lg border border-hairline bg-canvas p-3">
              <div>
                <h5 className="text-sm font-semibold text-ink">Allow device scanning</h5>
                <p className="text-xs text-muted">
                  Create a Tailscale OAuth client with read-only <span className="font-mono">devices:core:read</span> at{" "}
                  <a className="text-primary hover:underline" href={TAILSCALE_CREDENTIALS} target="_blank" rel="noreferrer">Trust credentials</a>.
                  Factory uses it only to list devices and never asks it to change your tailnet.
                </p>
              </div>
              <Field id="settings-tailscale-client-id" label="OAuth client ID" value={clientIdValue} onChange={setClientId} placeholder="k…" />
              <Field
                id="settings-tailscale-client-secret"
                label="OAuth client secret"
                help={current?.client_secret_set ? `Saved ${current.client_secret_hint ?? "secret"}. Leave blank to keep it.` : undefined}
                type="password"
                value={clientSecret}
                onChange={setClientSecret}
                placeholder={current?.client_secret_set ? "Leave blank to keep the saved secret" : "tskey-client-…"}
              />
              <Field id="settings-tailscale-tailnet" label="Tailnet" help="Use - for the credential's own tailnet." value={tailnetValue} onChange={setTailnet} placeholder="-" />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  id="settings-tailscale-save"
                  className={primaryButton}
                  disabled={busy !== null || !clientIdValue.trim() || (!clientSecret.trim() && !current?.client_secret_set)}
                  onClick={() => void saveAndScan()}
                >
                  {busy === "saving" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ScanLine className="h-4 w-4" />}
                  {busy === "saving" ? "Verifying…" : "Save and scan"}
                </button>
                {editing && (
                  <button type="button" className={quietButton} disabled={busy !== null} onClick={() => { setEditing(false); setClientId(null); setTailnet(null); setClientSecret(""); }}>
                    Cancel
                  </button>
                )}
              </div>
            </div>
          )}

          {current?.configured && !editing && <ScanStep state={state} />}

          {current?.configured && !editing && (
            <div className="flex flex-wrap gap-2">
              <button type="button" id="settings-tailscale-check" className={quietButton} disabled={busy !== null} onClick={() => void state.checkHost()}>
                {busy === "checking" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                Check Factory Host
              </button>
              <button type="button" id="settings-tailscale-edit" className={quietButton} disabled={busy !== null} onClick={() => { setClientId(current.client_id); setTailnet(current.tailnet); setEditing(true); }}>
                Edit credentials
              </button>
              <button type="button" id="settings-tailscale-remove" className={quietButton} disabled={busy !== null} onClick={() => setConfirmRemove(true)}>
                Remove connection
              </button>
            </div>
          )}

          {confirmRemove && (
            <div role="alertdialog" aria-labelledby="tailscale-remove-title" className="rounded-lg border border-warning/40 bg-warning/5 p-3 space-y-2">
              <h5 id="tailscale-remove-title" className="font-medium text-ink">Remove the Tailscale connection?</h5>
              <p className="text-sm text-muted">
                Factory stops scanning your tailnet and forgets the OAuth client. The Factory Host stays joined and
                existing Trusted Devices keep their installed access.
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className={primaryButton}
                  disabled={busy !== null}
                  onClick={async () => {
                    setConfirmRemove(false);
                    await state.remove();
                  }}
                >
                  Confirm removal
                </button>
                <button type="button" className={quietButton} onClick={() => setConfirmRemove(false)}>Keep connection</button>
              </div>
            </div>
          )}

          {state.scanResult && current?.scanned_at && (
            <p className="text-xs text-muted">Last scan {formatDate(current.scanned_at)}</p>
          )}
          {current?.configured && (
            <ScanResults state={state} devices={devices} probing={probing} onProbe={onProbe} />
          )}
        </>
      )}

      {state.error && (
        <p role="alert" className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error break-words">
          <TriangleAlert className="mr-1 inline h-4 w-4" /> {state.error}
        </p>
      )}
    </section>
  );
}
