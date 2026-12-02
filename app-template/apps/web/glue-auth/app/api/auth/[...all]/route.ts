import { toNextJsHandler } from "@repo/auth";
import { auth } from "../../../../lib/auth";

export const dynamic = "force-dynamic";

export const { GET, POST } = toNextJsHandler(auth);
