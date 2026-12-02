import { pgSchema } from "drizzle-orm/pg-core";

/**
 * The Postgres schema that holds the factory's own tables, kept apart from the
 * project's tables so each side migrates independently. Feature packages add
 * their tables here (for example authentication) and ship the migration.
 */
export const factory = pgSchema("factory");
