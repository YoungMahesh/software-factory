# @software-factory/web

The `web` Factory Feature of Software Factory: the health handler and the shared types. The package is prebuilt: compiled JavaScript and type declarations only.

```ts
import { createHealthHandler } from "@repo/web"; // alias for @software-factory/web

export const GET = createHealthHandler({ database: async () => "ok" });
```

`GET /api/health` always answers HTTP 200. `status` is `degraded` when any check is `unavailable`. See [`app-template/README.md`](../../README.md) and ADR 0139.
