import type {
  ProviderLoginAttemptBase,
  ProviderLoginStatus,
  ProviderSignInPool,
  ProviderSignInView,
} from "./provider-sign-ins";

export type ClaudeLoginStatus = ProviderLoginStatus;

export interface ClaudeLoginAttempt extends ProviderLoginAttemptBase {
  authorization_url: string | null;
}

export type ClaudeSignInView = ProviderSignInView<ClaudeLoginAttempt>;
export type ClaudeSignInPool = ProviderSignInPool<ClaudeLoginAttempt>;
