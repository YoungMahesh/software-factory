"use client";

import { ConnectionCard, SecretField, SettingField } from "./connection-fields";

/** Resource Plane (ADR 0130, decision 3): the admin token for databases and storage, and an optional domain override. */
export function ResourcePlaneCard() {
  return (
    <ConnectionCard
      id="settings-resource-plane"
      title="Resource Plane"
      description="Lets new apps get a PostgreSQL database and S3 storage from your Resource Plane. The token is the Resource Plane server's ADMIN_TOKEN; it is checked for shape only and is never shown again."
    >
      <SecretField
        itemKey="resource_plane_admin_token"
        label="Admin token"
        help="The same value as ADMIN_TOKEN in the Resource Plane's own .env (the deploy-infra command prints and syncs it)."
        placeholder="Paste the admin token"
      />
      <SettingField
        itemKey="resource_plane_domain"
        label="Domain override"
        help="Optional. Leave empty to use resources.<APPS_BASE_DOMAIN>. Set it only if your Resource Plane lives elsewhere."
        placeholder="resources.example.com"
      />
    </ConnectionCard>
  );
}
