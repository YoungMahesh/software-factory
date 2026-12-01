"use client";

import { ConnectionCard, SecretField, SettingField } from "./connection-fields";

/** Cloudflare tunnel (ADR 0130, decision 3): the token sandboxes start their tunnel with, and the domain of desktop links. */
export function CloudflareTunnelCard() {
  return (
    <ConnectionCard
      id="settings-cloudflare-tunnel"
      title="Cloudflare tunnel"
      description="Optional. With a tunnel token, new sandboxes start a Cloudflare Tunnel, and desktop (XFCE) links use your tunnel domain. The token is checked for shape only and is never shown again."
    >
      <SecretField
        itemKey="tunnel_token"
        label="Tunnel token"
        help="The token from your Cloudflare tunnel's install command (the long string after --token)."
        placeholder="eyJhIjoi…"
      />
      <SettingField
        itemKey="tunnel_domain"
        label="Tunnel domain"
        help="The domain your tunnel serves, used for desktop (XFCE) links. Optional with http:// or https://. Add it once a token is saved."
        placeholder="sandboxes.example.com"
      />
    </ConnectionCard>
  );
}
