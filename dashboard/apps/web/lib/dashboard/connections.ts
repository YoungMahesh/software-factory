import {
  StoredModalProfilesViewSchema,
  type HostConfigItem,
  type StoredModalProfile,
} from "@dashboard/types";
import { extractApiError } from "@/lib/format";
import type { Confirm, Notify } from "./feedback";
import type { HostConfigState } from "./host-config";
import { createStore, type Observable } from "./store";

const API = "/api/host-config/modal-profiles";

export interface ModalProfilesState {
  profiles: StoredModalProfile[];
  /** The name of the default profile, or null when there are none. */
  defaultName: string | null;
  /**
   * `idle` before the first load, `ready` once the backend answered, `unavailable` when it did not.
   * The Setup Checklist treats anything but `ready` as unknown, never as missing.
   */
  status: "idle" | "ready" | "unavailable";
}

export type ConnectionOutcome = { ok: true } | { ok: false; error: string };

/** What an operator types to add a profile or replace its token. The secret is sent once and never kept. */
export interface ModalCredentials {
  tokenId: string;
  tokenSecret: string;
}

/**
 * The Modal Profiles of the Connections section (ADR 0130, decisions 14 and 15). The backend verifies
 * credentials against Modal before storing, so a rejected save changes nothing here either. After every
 * change the Modal Profile selector reloads, because it lists the same profiles.
 */
export interface Connections extends Observable<ModalProfilesState> {
  /** Load the stored profiles. A failure is logged and marks the module unavailable; it never throws. */
  load(): Promise<void>;
  add(name: string, credentials: ModalCredentials, environment: string): Promise<ConnectionOutcome>;
  replaceToken(name: string, credentials: ModalCredentials): Promise<ConnectionOutcome>;
  setDefault(name: string): Promise<ConnectionOutcome>;
  /** Ask first, then remove. The backend refuses while something uses the profile and says what. */
  remove(name: string): Promise<ConnectionOutcome>;
}

export interface ConnectionsDeps {
  notify: Notify;
  confirm: Confirm;
  /** Called after a change so the Modal Profile selector shows the same profiles. */
  reloadSelector: () => Promise<void>;
}

const message = (err: unknown) => (err instanceof Error ? err.message : String(err));
const json = (body: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export function createConnections(
  { notify, confirm, reloadSelector }: ConnectionsDeps,
  initial: Partial<ModalProfilesState> = {},
): Connections {
  const store = createStore<ModalProfilesState>({ profiles: [], defaultName: null, status: "idle", ...initial });

  async function load() {
    try {
      const res = await fetch(API, { cache: "no-store" });
      if (!res.ok) throw new Error((await extractApiError(res)).message);
      const view = StoredModalProfilesViewSchema.parse(await res.json());
      store.set({ profiles: view.profiles, defaultName: view.default, status: "ready" });
    } catch (err) {
      console.error("Failed loading Modal Profiles:", err);
      store.set({ status: "unavailable" });
    }
  }

  /** One request: adopt the returned list, refresh the selector, and toast the result. Failures are an outcome. */
  async function change(
    path: string,
    init: RequestInit,
    success: string,
    failure: string,
  ): Promise<ConnectionOutcome> {
    try {
      const res = await fetch(`${API}${path}`, { cache: "no-store", ...init });
      if (!res.ok) throw new Error((await extractApiError(res)).message);
      const view = StoredModalProfilesViewSchema.parse(await res.json());
      store.set({ profiles: view.profiles, defaultName: view.default, status: "ready" });
      notify(success, "success");
      await reloadSelector();
      return { ok: true };
    } catch (err) {
      const error = message(err);
      notify(`${failure}: ${error}`, "error");
      return { ok: false, error };
    }
  }

  const secret = ({ tokenId, tokenSecret }: ModalCredentials) => ({
    token_id: tokenId.trim(),
    token_secret: tokenSecret.trim(),
  });
  const named = (name: string) => encodeURIComponent(name);

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    load,
    add: (name, credentials, environment) =>
      change(
        "",
        { method: "POST", ...json({ name: name.trim(), ...secret(credentials), environment: environment.trim() || null }) },
        `Modal Profile “${name.trim()}” added.`,
        "Adding the Modal Profile failed",
      ),
    replaceToken: (name, credentials) =>
      change(
        `/${named(name)}/token`,
        { method: "PUT", ...json(secret(credentials)) },
        `Token for “${name}” replaced.`,
        `Replacing the token for “${name}” failed`,
      ),
    setDefault: (name) =>
      change(`/${named(name)}/default`, { method: "PUT" }, `“${name}” is now the default.`, `Setting “${name}” as default failed`),
    async remove(name) {
      const accepted = await confirm({
        title: `Remove Modal Profile “${name}”?`,
        message: "Its token is deleted from this Factory Backend. Sandboxes already running keep working.",
        confirmLabel: "Remove",
        destructive: true,
      });
      if (!accepted) return { ok: false, error: "Cancelled." };
      return change(`/${named(name)}`, { method: "DELETE" }, `Modal Profile “${name}” removed.`, `Removing “${name}” failed`);
    },
  };
}

/** The GitHub access card's facts, read from Host Configuration: the token Connection and the organization setting. */
export interface GitHubAccess {
  token: HostConfigItem | undefined;
  organization: HostConfigItem | undefined;
  /**
   * Both are saved. `null` while Host Configuration has not loaded or does not list them, so nothing is
   * reported missing before it is known.
   */
  connected: boolean | null;
}

export function githubAccess(hostConfig: Pick<HostConfigState, "settings" | "credentials" | "status">): GitHubAccess {
  const token = hostConfig.credentials.find((item) => item.key === "gh_token");
  const organization = hostConfig.settings.find((item) => item.key === "gh_org_name");
  const known = hostConfig.status === "ready" && !!token && !!organization;
  const connected = known ? !!token.configured && !!organization.configured : null;
  return { token, organization, connected };
}

/** Keys the Connections section owns, which General's host defaults must not list a second time. */
export const CONNECTION_SETTING_KEYS: readonly string[] = ["gh_org_name", "tunnel_domain", "resource_plane_domain"];
