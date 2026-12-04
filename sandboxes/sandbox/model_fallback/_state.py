"""Factory policy persistence and atomic registration of an existing T3 conversation."""
from ._models import Policy


class FallbackStateMixin:
    def get_fallback_policy(self) -> Policy:
        effective, _ = self.get_agent_config()
        return Policy.model_validate(effective["fallback"])

    def save_fallback_policy(self, policy: Policy) -> Policy:
        self.save_agent_config({"fallback": policy.model_dump(mode="json")})
        return policy

    def register_existing_thread(self, app):
        # BEGIN IMMEDIATE serializes concurrent imports, including imports through different workers.
        from sandbox.apps._models import FactoryAppRecord, derive_app_slug
        with self._tx() as conn:
            rows = conn.execute("SELECT data_json FROM apps WHERE sandbox_id = ?", (app.sandbox_id,)).fetchall()
            for (raw,) in rows:
                current = FactoryAppRecord.model_validate_json(raw)
                if current.thread_id == app.thread_id:
                    return current, False
            slugs = {row[0] for row in conn.execute("SELECT slug FROM apps").fetchall()}
            app = app.model_copy(update={"slug": derive_app_slug(app.title, app.slug, existing_slugs=slugs)})
            self._db_put_app(conn, app)
            return app, True
