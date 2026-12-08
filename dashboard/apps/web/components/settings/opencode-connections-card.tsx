"use client";

import { OpenCodeSignInPage } from "@/components/opencode-sign-in-page";
import { OPENCODE_CONSOLE_URL } from "@/lib/opencode-sign-in";
import { ConnectionCard, SecretField, quietButton } from "./connection-fields";
import { Context7Connect } from "./context7-connect";

const EXA_KEYS_URL = "https://dashboard.exa.ai/api-keys";
const CONTEXT7_KEYS_URL = "https://context7.com/dashboard";

/**
 * The OpenCode credentials in one place (ADR 0126 amendment): the existing host-wide Go Sign-in plus the Exa web-search
 * and Context7 keys Host Configuration stores. Every value reaches a fresh launch and a snapshot restore.
 */
export function OpenCodeConnectionsCard() {
  return (
    <ConnectionCard
      id="settings-opencode"
      title="OpenCode, Exa, and Context7"
      description="One host-wide credential for each service. New sandboxes and snapshot restores receive the current value; removing one clears a captured copy."
    >
      <div id="settings-opencode-go" className="space-y-2 scroll-mt-4">
        <OpenCodeSignInPage />
      </div>
      <div id="settings-exa" className="space-y-2 scroll-mt-4">
        <SecretField
          itemKey="exa_api_key"
          label="Exa API key"
          help="OpenCode's native web search uses this key. Create one in the Exa dashboard, then paste it here."
          placeholder="Paste the Exa API key"
        />
        <a className={quietButton} href={EXA_KEYS_URL} target="_blank" rel="noreferrer">
          Open Exa API keys
        </a>
      </div>
      <div id="settings-context7" className="space-y-2 scroll-mt-4">
        <Context7Connect />
        <SecretField
          itemKey="context7_api_key"
          label="Context7 API key"
          help="The Context7 MCP server uses this key for documentation lookups. Connect with the device flow above, or paste a key created in the Context7 dashboard."
          placeholder="Paste the Context7 API key"
        />
        <a className={quietButton} href={CONTEXT7_KEYS_URL} target="_blank" rel="noreferrer">
          Open Context7 dashboard
        </a>
      </div>
      <p className="text-xs text-muted">
        The OpenCode Go key is verified with OpenCode before it is saved.{" "}
        <a className="text-primary hover:underline" href={OPENCODE_CONSOLE_URL} target="_blank" rel="noreferrer">
          Open the OpenCode console
        </a>
        .
      </p>
    </ConnectionCard>
  );
}
