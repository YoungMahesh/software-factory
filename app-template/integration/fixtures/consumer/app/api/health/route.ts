import { databaseCheck } from "@repo/db";
import { createHealthHandler } from "@repo/web";
import { db } from "../../../db";

export const dynamic = "force-dynamic";

export const GET = createHealthHandler({ database: databaseCheck(db) });
