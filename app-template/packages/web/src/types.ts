export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: {
    code: string;
    message: string;
  };
}

export interface User {
  id: string;
  name: string;
  email: string;
  image?: string | null;
  createdAt: Date;
  updatedAt: Date;
}

export interface Session {
  id: string;
  userId: string;
  token: string;
  expiresAt: Date;
}

/** Result of one dependency check. `unavailable` never changes the HTTP status. */
export type CheckStatus = "ok" | "unavailable";

/** Health response body. The route answers HTTP 200 for both statuses. */
export interface HealthCheckResponse {
  status: "ok" | "degraded";
  uptime: number;
  timestamp: string;
  environment: string;
  /** Keyed by service, for example `database` or `storage`. */
  checks: Record<string, CheckStatus>;
}
