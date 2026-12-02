import { pgTable, serial, text } from "drizzle-orm/pg-core";
import { user } from "@repo/auth";

// The project's own table, in its own (default) schema and migration folder.
export const notes = pgTable("notes", {
  id: serial("id").primaryKey(),
  body: text("body").notNull(),
});

// A project table with a foreign key into `factory.user`. The factory's tables
// are imported, not exported, so `drizzle-kit generate` emits only the
// project's own tables and the factory's migration folders own the rest.
export const todos = pgTable("todos", {
  id: serial("id").primaryKey(),
  ownerId: text("owner_id")
    .notNull()
    .references(() => user.id, { onDelete: "cascade" }),
  title: text("title").notNull(),
});
