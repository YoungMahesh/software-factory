import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TailscaleDeviceSchema, TailscaleScanSchema, TailscaleStatusSchema } from "@dashboard/types";
import { tailscaleApi } from "@/lib/tailscale-api";
import { TailscaleCard } from "@/components/settings/tailscale-card";
import type { TailscaleState } from "@/hooks/use-tailscale";

const host = {
  installed: true, connected: true, id: "n-host", hostname: "factory", dns_name: "factory.tail.ts.net",
  addresses: ["100.64.0.5"], version: "1.80.0", tailnet: "tail.ts.net", error: null,
  checked_at: "2026-12-12T10:00:00Z",
};

const status = {
  configured: true, client_id: "kClientId123", tailnet: "tail.ts.net", client_secret_set: true,
  client_secret_hint: "…alue", verified_at: "2026-12-12T10:00:00Z", scanned_at: "2026-12-12T10:00:00Z", host,
};

const device = {
  id: "n123", node_id: "n123", name: "studio", hostname: "studio", dns_name: "studio.tail.ts.net",
  os: "linux", addresses: ["100.64.0.9"], tags: ["tag:laptop"], user: "owner@example.com",
  authorized: true, last_seen: "2026-12-12T10:00:00Z", client_version: "1.80.0", online: true,
  reachable: true, route: "direct", relay: null, is_factory_host: false, trusted_device_id: null, status: "ready",
};

function state(overrides: Partial<TailscaleState> = {}): TailscaleState {
  return {
    status: TailscaleStatusSchema.parse(status),
    scanResult: null,
    loading: false,
    busy: null,
    error: null,
    save: vi.fn(),
    remove: vi.fn(),
    checkHost: vi.fn(),
    installHost: vi.fn(),
    joinHost: vi.fn(),
    scan: vi.fn(),
    ...overrides,
  };
}

function render(value: TailscaleState, devices: Parameters<typeof TailscaleCard>[0]["devices"] = []) {
  return renderToStaticMarkup(createElement(TailscaleCard, {
    state: value,
    devices,
    probing: false,
    onProbe: vi.fn(async () => true),
  } as Parameters<typeof TailscaleCard>[0]));
}

afterEach(() => vi.unstubAllGlobals());

describe("Tailscale API contract", () => {
  it("accepts the status and scan shapes and rejects a returned secret", () => {
    expect(TailscaleStatusSchema.parse(status).host.connected).toBe(true);
    expect(() => TailscaleStatusSchema.parse({ ...status, client_secret: "must-not-appear" })).toThrow();
    const scan = TailscaleScanSchema.parse({ host, devices: [device], scanned_at: status.scanned_at });
    expect(scan.devices[0].status).toBe("ready");
    expect(() => TailscaleDeviceSchema.parse({ ...device, machine_key: "secret" })).toThrow();
  });

  it("sends only the operator's fields for save, join, and scan", async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(Response.json(status)));
    vi.stubGlobal("fetch", fetchMock);
    await tailscaleApi.save("kClientId123", "tskey-client-secret", "tail.ts.net");
    expect(fetchMock).toHaveBeenCalledWith("/api/trusted-devices/tailscale", expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ client_id: "kClientId123", client_secret: "tskey-client-secret", tailnet: "tail.ts.net" }),
    }));

    fetchMock.mockImplementation(() => Promise.resolve(Response.json(status)));
    await tailscaleApi.joinHost("tskey-auth-one", "factory-node");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toEqual({
      auth_key: "tskey-auth-one", hostname: "factory-node",
    });

    fetchMock.mockImplementation(() => Promise.resolve(Response.json({ host, devices: [device], scanned_at: status.scanned_at })));
    await tailscaleApi.scan();
    expect(fetchMock.mock.calls[2][0]).toBe("/api/trusted-devices/tailscale/scan");
  });
});

describe("Tailscale setup card", () => {
  it("shows the guided host and scoped-scan steps before any connection", () => {
    const html = render(state({ status: TailscaleStatusSchema.parse({ ...status, configured: false, client_id: "", client_secret_set: false, client_secret_hint: null, host: { ...host, installed: false, connected: false, addresses: [] } }) }));
    expect(html).toContain("Tailscale network");
    expect(html).toContain("Join the Factory Host");
    expect(html).toContain("Install Tailscale on Factory Host");
    expect(html).toContain("Allow device scanning");
    expect(html).toContain("devices:core:read");
  });

  it("renders scanned devices with Connect only for a ready, unconnected device", () => {
    const connected = { ...device, id: "n456", node_id: "n456", name: "desk", hostname: "desk", addresses: ["100.64.0.10"], trusted_device_id: "record-1", status: "connected" };
    const factory = { ...device, id: "n-host", node_id: "n-host", name: "factory", hostname: "factory", is_factory_host: true, status: "connected" };
    const html = render(
      state({ scanResult: TailscaleScanSchema.parse({ host, devices: [device, connected, factory], scanned_at: status.scanned_at }) }),
      [{ id: "record-1", name: "desk", tailscale: { device_id: "n456", name: "desk", addresses: ["100.64.0.10"] } } as Parameters<typeof TailscaleCard>[0]["devices"][number]],
    );
    expect(html).toContain("Factory Host is on your tailnet");
    expect(html).toContain("studio");
    expect(html).toContain("Ready to connect");
    expect(html).toContain('id="settings-tailscale-connect-n123"');
    expect(html).not.toContain('id="settings-tailscale-connect-n456"');
    expect(html).not.toContain('id="settings-tailscale-connect-n-host"');
    expect(html).toContain("This Factory Host");
  });

  it("keeps an error visible without hiding the scan results", () => {
    const html = render(state({
      scanResult: TailscaleScanSchema.parse({ host, devices: [device], scanned_at: status.scanned_at }),
      error: "The Pairing URL names 100.64.0.10, but Tailscale device studio is 100.64.0.9.",
    }));
    expect(html).toContain("The Pairing URL names");
    expect(html).toContain("studio");
  });
});
