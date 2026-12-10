# Web health glue template — Feature Version 1.0.0

Checked against the `@software-factory/web` export and the integration consumer fixture. Merge resource checks from the database and object-storage templates as those features are adopted.

```ts
// apps/web/app/api/health/route.ts
import { createHealthHandler } from "@repo/web";

export const dynamic = "force-dynamic";
export const GET = createHealthHandler({});
```

The handler returns HTTP 200 with a health response. Resource checks belong in its options; verification requires every provisioned service check to report `ok`.
