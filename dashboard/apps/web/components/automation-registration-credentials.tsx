"use client";

import { useState } from "react";
import { useAutomations } from "@/hooks/use-dashboard";

type Repo = { full_name: string };

export default function AutomationRegistrationCredentials({ repos }: { repos: Repo[] }) {
  const auto = useAutomations();
  const [selected, setSelected] = useState<string[]>([]);

  return <section className="space-y-3 rounded-xl border border-hairline bg-surface-soft p-4">
    <h3 className="font-semibold">Sandbox registration credential</h3>
    <p className="text-sm text-muted">Choose catalog repositories, then use the credential in your development sandbox to register and check tasks. It cannot enable schedules or manage Provider sign-ins.</p>
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      {repos.map((repo) => (
        <label key={repo.full_name} className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={selected.includes(repo.full_name)}
            onChange={(event) => setSelected((current) => event.target.checked ? [...current, repo.full_name] : current.filter((value) => value !== repo.full_name))}
          />
          {repo.full_name}
        </label>
      ))}
    </div>
    <button type="button" disabled={auto.busy || !selected.length} onClick={() => void auto.issueCredential(selected)} className="rounded-lg border border-hairline px-3 py-2 text-sm disabled:opacity-40">Issue credential</button>
    {auto.issuedCredential && <div role="status" className="space-y-2 rounded-lg border border-warning/40 p-3 text-sm">
      <p>This secret is shown once. Save it in your sandbox environment, then revoke it here when it is no longer needed.</p>
      <pre className="overflow-auto whitespace-pre-wrap text-xs">{`FACTORY_AUTOMATIONS_URL=https://<factory-host>/api/automations\nFACTORY_AUTOMATION_CREDENTIAL_ID=${auto.issuedCredential.id}\nFACTORY_AUTOMATION_CREDENTIAL=${auto.issuedCredential.credential}`}</pre>
      <button type="button" disabled={auto.busy} onClick={() => void auto.revokeCredential(auto.issuedCredential!.id)} className="rounded-lg border border-hairline px-3 py-2 text-sm disabled:opacity-40">Revoke this credential</button>
    </div>}
    <ul className="space-y-2">
      {auto.credentials.filter((item) => !item.revoked).map((item) => (
        <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="min-w-0 break-all"><code>{item.id}</code> · {item.repositories.join(", ")}</span>
          <button type="button" disabled={auto.busy} onClick={() => void auto.revokeCredential(item.id)} className="rounded-lg border border-hairline px-3 py-2 disabled:opacity-40">Revoke</button>
        </li>
      ))}
    </ul>
    {auto.credentialMessage && <p role="status" className="text-sm">{auto.credentialMessage}</p>}
  </section>;
}
