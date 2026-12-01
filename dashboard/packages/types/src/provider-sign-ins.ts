export type ProviderLoginStatus =
  | "starting"
  | "pending"
  | "saving"
  | "succeeded"
  | "cancelled"
  | "expired"
  | "failed"
  | "unknown";

export interface ProviderLoginAttemptBase {
  id: string;
  status: ProviderLoginStatus;
  started_at: string;
  expires_at: string;
  finished_at: string | null;
  error: string | null;
}

/** One saved provider login (Sign-in A, B or C). `profile` is the wire name for the slot letter. */
export interface ProviderSignInView<TAttempt extends ProviderLoginAttemptBase = ProviderLoginAttemptBase> {
  profile: "A" | "B" | "C";
  role: string;
  saved_login: boolean;
  state: string;
  owner: string | null;
  /** Set while a launch's reservation is protected from a refresh; the claim can be cleared after this time. */
  clearable_at?: string | null;
  account: string | null;
  last_login_at: string | null;
  attempt: TAttempt | null;
}

/** The A/B/C Sign-in Pool of one provider in one Modal Profile. `profiles` is the wire name for its Sign-ins. */
export interface ProviderSignInPool<TAttempt extends ProviderLoginAttemptBase = ProviderLoginAttemptBase> {
  modal_profile: string | null;
  environment: string;
  volume_prefix: string;
  /** True in a Local Factory, where in-sandbox pool status has no public HTTPS endpoint to call. */
  local_factory?: boolean;
  profiles: ProviderSignInView<TAttempt>[];
}
