export interface QuotaWindow {
  remaining_pct: number;
  reset_at: string | null;
}

/** Quota observation of one provider Sign-in. `profile` is the wire name for its slot letter or name. */
export interface QuotaSignIn {
  provider: "antigravity" | "codex" | "claude";
  profile: string;
  display_name?: string | null;
  checked_at: string | null;
  quota: { five_hour: QuotaWindow; weekly: QuotaWindow } | null;
  last_ping_at: string | null;
  reset_pending?: boolean;
  action: string;
  error: string | null;
}

export interface QuotaRun {
  id: string;
  source: "cron" | "manual" | "check";
  started_at: string;
  finished_at: string | null;
  status: string;
  profiles: QuotaSignIn[];
  error: string | null;
}

export interface QuotaState {
  enabled: boolean;
  active_run: QuotaRun | null;
  last_run: QuotaRun | null;
  profiles: QuotaSignIn[];
  history: QuotaRun[];
  history_page: number;
  history_page_size: number;
  history_total: number;
  settings_history: { changed_at: string; enabled: boolean }[];
}
