import { pgTable, serial, text } from "drizzle-orm/pg-core";

// The project's own table, in its own (default) schema and migration folder.
export const notes = pgTable("notes", {
  id: serial("id").primaryKey(),
  body: text("body").notNull(),
});
