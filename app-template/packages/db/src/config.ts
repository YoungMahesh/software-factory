import fs from "node:fs";

export interface DatabaseConfig {
  /** The connection string with TLS parameters removed; TLS is carried by `ssl`. */
  connectionString: string;
  /** Present when the connection requires TLS. */
  ssl?: {
    rejectUnauthorized: boolean;
    ca?: string;
  };
}

/** The Local Environment database, matching the local Postgres definition. */
export const DEFAULT_LOCAL_DATABASE_URL =
  "postgres://postgres:postgres@localhost:5432/app";

const VERIFYING_MODES = new Set(["verify-ca", "verify-full"]);
const TLS_MODES = new Set(["require", ...VERIFYING_MODES]);

/**
 * Resolves the PostgreSQL connection settings from the environment.
 *
 * - `DATABASE_URL` is the connection string. When it is unset, the Local
 *   Environment database is used.
 * - TLS is used when the URL carries `sslmode=require`, `verify-ca` or
 *   `verify-full`, or an `sslrootcert` parameter. `sslmode=require` does not
 *   verify the server certificate, as in libpq; the verifying modes do.
 * - `RESOURCE_PLANE_CA_CERT` is the path of the certificate authority that the
 *   server certificate is verified against. It is read only when TLS is used,
 *   and a path that cannot be read is an error rather than a silent fallback.
 *
 * `sslmode` and `sslrootcert` are removed from the returned string because
 * node-postgres lets URL parameters override the `ssl` option, which would
 * discard the CA.
 */
export function resolveDatabaseConfig(
  env: NodeJS.ProcessEnv = process.env,
): DatabaseConfig {
  const rawUrl = env.DATABASE_URL?.trim() || DEFAULT_LOCAL_DATABASE_URL;

  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    // Not a URL (for example a key/value string); pass it through untouched.
    return { connectionString: rawUrl };
  }

  const sslMode = parsed.searchParams.get("sslmode");
  const urlCertPath = parsed.searchParams.get("sslrootcert");
  parsed.searchParams.delete("sslmode");
  parsed.searchParams.delete("sslrootcert");
  const connectionString = parsed.toString();

  const useTls =
    urlCertPath !== null || (sslMode !== null && TLS_MODES.has(sslMode));
  if (!useTls) return { connectionString };

  const caPath = env.RESOURCE_PLANE_CA_CERT?.trim() || urlCertPath || undefined;
  let ca: string | undefined;
  if (caPath) {
    try {
      ca = fs.readFileSync(caPath, "utf-8");
    } catch (error) {
      throw new Error(
        `Cannot read the database CA certificate at ${caPath} ` +
          `(RESOURCE_PLANE_CA_CERT): ${(error as Error).message}`,
      );
    }
  }

  const verify = ca !== undefined || (sslMode !== null && VERIFYING_MODES.has(sslMode));
  return {
    connectionString,
    ssl: { rejectUnauthorized: verify, ...(ca ? { ca } : {}) },
  };
}
