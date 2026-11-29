import type {
  ProviderLoginAttemptBase,
  ProviderLoginStatus,
  ProviderProfilePool,
  ProviderProfileView,
} from "./provider-profiles";

export type CodexLoginStatus = ProviderLoginStatus;

export interface CodexLoginAttempt extends ProviderLoginAttemptBase {
  verification_url: string | null;
  user_code: string | null;
}

export type CodexProfileView = ProviderProfileView<CodexLoginAttempt>;
export type CodexProfilePool = ProviderProfilePool<CodexLoginAttempt>;
