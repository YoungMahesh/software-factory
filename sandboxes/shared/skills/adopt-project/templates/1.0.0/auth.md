# Authentication glue template — Feature Version 1.0.0

Checked against `@software-factory/auth` exports and the integration consumer fixture.

```ts
// apps/web/lib/auth.ts
import { authSchema, createAuth } from "@repo/auth";
import { db } from "../db";

export const auth = createAuth({ db, schema: authSchema });
```

```ts
// apps/web/app/api/auth/[...all]/route.ts
import { toNextJsHandler } from "@repo/auth";
import { auth } from "../../../../lib/auth";

export const dynamic = "force-dynamic";
export const { GET, POST } = toNextJsHandler(auth);
```

In the database template's `apps/web/scripts/migrate.mjs`, import the auth migration folder and add it after `dbMigrations`:

```js
import { authMigrations } from "@repo/auth";
// Inside the existing runMigrations call:
// factoryMigrations: [dbMigrations, authMigrations],
```

Keep project-owned user-facing flows and domain behavior intact. The feature requires `web` and `database`; use `SIGNUP_OPEN`, `SIGNUP_ALLOWLIST`, `BETTER_AUTH_SECRET`, and `NEXT_PUBLIC_APP_URL` as named by the contract. `SIGNUP_OPEN=true` lets any email sign up; otherwise an empty sign-up allowlist closes new registrations. Existing user data is not migrated by installing the package; the operator approves a separate data migration plan.
