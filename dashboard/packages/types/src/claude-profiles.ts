import type {
  ProviderLoginAttemptBase,
  ProviderLoginStatus,
  ProviderProfilePool,
  ProviderProfileView,
} from "./provider-profiles";

export type ClaudeLoginStatus = ProviderLoginStatus;

export interface ClaudeLoginAttempt extends ProviderLoginAttemptBase {
  authorization_url: string | null;
}

export type ClaudeProfileView = ProviderProfileView<ClaudeLoginAttempt>;
export type ClaudeProfilePool = ProviderProfilePool<ClaudeLoginAttempt>;
