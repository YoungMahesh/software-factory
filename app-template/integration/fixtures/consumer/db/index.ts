import { createDb } from "@repo/db";
import * as schema from "./schema";

export const db = createDb(schema);
