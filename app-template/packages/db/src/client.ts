import { defineRelations, sql } from "drizzle-orm";
import { drizzle } from "drizzle-orm/node-postgres";
import { Pool, type PoolConfig } from "pg";
import { resolveDatabaseConfig, type DatabaseConfig } from "./config.js";

const CONNECTION_TIMEOUT_MS = 5000;

export interface CreateDbOptions {
  /** Connection settings. Defaults to `resolveDatabaseConfig()`. */
  config?: DatabaseConfig;
  /** Extra node-postgres pool settings, for example `max`. */
  pool?: Omit<PoolConfig, "connectionString" | "ssl">;
}

/**
 * Creates the Drizzle client on node-postgres for the project's schema module.
 *
 * The pool connects lazily, so importing this module during a build does not
 * need a database. A dropped connection is logged rather than thrown: an idle
 * client error that nobody handles would otherwise crash the process, and a
 * temporary Resource Plane outage must show up as a `degraded` health check.
 */
export function createDb<TSchema extends Record<string, unknown>>(
  schema: TSchema,
  options: CreateDbOptions = {},
) {
  const { connectionString, ssl } = options.config ?? resolveDatabaseConfig();
  const pool = new Pool({
    connectionTimeoutMillis: CONNECTION_TIMEOUT_MS,
    ...options.pool,
    connectionString,
    ...(ssl ? { ssl } : {}),
  });
  pool.on("error", (error) => {
    console.error(`[db] idle client error: ${error.message}`);
  });
  return drizzle({ client: pool, relations: defineRelations(schema) });
}

/** The smallest surface `databaseCheck` needs, satisfied by `createDb`'s result. */
export interface Queryable {
  execute(query: ReturnType<typeof sql>): PromiseLike<unknown>;
}

/**
 * The `checks.database` probe for the health handler: a trivial query.
 *
 * @example
 * export const GET = createHealthHandler({ database: databaseCheck(db) });
 */
export function databaseCheck(db: Queryable): () => Promise<"ok" | "unavailable"> {
  return async () => {
    try {
      await db.execute(sql`select 1`);
      return "ok";
    } catch {
      return "unavailable";
    }
  };
}
