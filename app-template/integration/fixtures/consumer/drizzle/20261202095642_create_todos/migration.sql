CREATE TABLE "todos" (
	"id" serial PRIMARY KEY,
	"owner_id" text NOT NULL,
	"title" text NOT NULL
);
--> statement-breakpoint
ALTER TABLE "todos" ADD CONSTRAINT "todos_owner_id_user_id_fkey" FOREIGN KEY ("owner_id") REFERENCES "factory"."user"("id") ON DELETE CASCADE;