import type {
  ProviderLoginAttemptBase,
  ProviderLoginStatus,
  ProviderSignInPool,
  ProviderSignInView,
} from "./provider-sign-ins";

export type CodexLoginStatus = ProviderLoginStatus;

export interface CodexLoginAttempt extends ProviderLoginAttemptBase {
  verification_url: string | null;
  user_code: string | null;
}

export type CodexSignInView = ProviderSignInView<CodexLoginAttempt>;
export type CodexSignInPool = ProviderSignInPool<CodexLoginAttempt>;
