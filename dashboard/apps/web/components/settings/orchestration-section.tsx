"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { SettingsSection } from "./section-nav";
import { settingsSectionMeta } from "./sections";
import { useOptionalSettingsDrafts } from "./settings-drafts";

type JsonSchema = { type?: string; title?: string; description?: string; enum?: unknown[]; const?: unknown; minLength?: number; maxLength?: number; properties?: Record<string, JsonSchema>; additionalProperties?: JsonSchema; items?: JsonSchema; $ref?: string; $defs?: Record<string, JsonSchema>; anyOf?: JsonSchema[] };
type SectionSchema = { name: string; title: string; description: string; schema: JsonSchema };
type ValidationResult = { valid: boolean; errors: { section: string; path: string; message: string }[] };
type ConfigResponse = { yaml: string; sections: Record<string, { state: string; default_changed: boolean }>; document: Record<string, Record<string, unknown>>; default_yaml: string; default_document: Record<string, Record<string, unknown>>; section_yaml: Record<string, string>; default_section_yaml: Record<string, string> };
type ApplyResult = { sandbox: { id: string; name?: string; profile?: string }; ok: boolean; applied: string[]; needs_new_session: string[]; needs_relaunch: string[]; needs_new_sandbox: string[]; message?: string };

const button = "inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium disabled:opacity-50";
const field = "w-full rounded-lg border border-hairline bg-surface-card px-3 py-2 text-sm text-ink";
const labelOf = (key: string, schema: JsonSchema) => schema.title || key.replaceAll("_", " ").replace(/^./, (value) => value.toUpperCase());
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function setAtPath(root: unknown, path: (string | number)[], value: unknown): unknown {
  if (path.length === 0) return value;
  const [head, ...tail] = path;
  if (Array.isArray(root)) {
    const next = [...root];
    next[Number(head)] = setAtPath(next[Number(head)], tail, value);
    return next;
  }
  const next = { ...(root as Record<string, unknown>) };
  next[String(head)] = setAtPath(next[String(head)], tail, value);
  return next;
}

export function SchemaField({ name, schema, value, path, definitions = {}, onChange }: { name: string; schema: JsonSchema; value: unknown; path: (string | number)[]; definitions?: Record<string, JsonSchema>; onChange: (path: (string | number)[], value: unknown) => void }) {
  const referenced = schema.$ref ? definitions[schema.$ref.split("/").at(-1) ?? ""] : undefined;
  const fieldSchema = referenced ? { ...referenced, ...schema } : schema;
  const title = labelOf(name, fieldSchema);
  const objectAlternative = fieldSchema.anyOf?.find((candidate) => {
    const definition = candidate.$ref ? definitions[candidate.$ref.split("/").at(-1) ?? ""] : candidate;
    return definition?.type === "object";
  });
  if (objectAlternative && fieldSchema.anyOf?.some((candidate) => candidate.type === "null")) {
    const enabled = value !== null && value !== undefined;
    return <fieldset className="rounded-xl border border-hairline p-3 space-y-3"><label className="flex items-center gap-2 text-sm font-medium text-ink"><input type="checkbox" checked={enabled} onChange={(event) => onChange(path, event.target.checked ? {} : null)} />{title}{fieldSchema.description && <span className="text-xs font-normal text-muted">{fieldSchema.description}</span>}</label>{enabled && <SchemaField name={name} schema={objectAlternative} value={value} path={path} definitions={definitions} onChange={onChange} />}</fieldset>;
  }
  if (fieldSchema.type === "object" || fieldSchema.properties || fieldSchema.additionalProperties) {
    const object = value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
    const properties = fieldSchema.properties ?? {};
    const dynamic = !Object.keys(properties).length && fieldSchema.additionalProperties;
    return <fieldset className="rounded-xl border border-hairline p-3 space-y-3"><legend className="px-1 text-sm font-semibold text-ink">{title}</legend>{fieldSchema.description && <p className="text-xs text-muted">{fieldSchema.description}</p>}{Object.entries(properties).map(([key, child]) => <SchemaField key={key} name={key} schema={child} value={object[key]} path={[...path, key]} definitions={definitions} onChange={onChange} />)}{dynamic && <DynamicMap name={name} schema={fieldSchema.additionalProperties!} values={object} path={path} definitions={definitions} onChange={onChange} />}</fieldset>;
  }
  if (fieldSchema.type === "array") {
    const values = Array.isArray(value) ? value : [];
    const itemType = fieldSchema.items?.$ref ? definitions[fieldSchema.items.$ref.split("/").at(-1) ?? ""]?.type : fieldSchema.items?.type;
    return <fieldset className="space-y-2"><legend className="text-sm font-medium text-ink">{title}</legend>{fieldSchema.description && <p className="text-xs text-muted">{fieldSchema.description}</p>}{values.map((item, index) => <div key={index} className="flex gap-2 items-start"><div className="min-w-0 flex-1"><SchemaField name={`${title} ${index + 1}`} schema={fieldSchema.items ?? { type: "string" }} value={item} path={[...path, index]} definitions={definitions} onChange={onChange} /></div><button type="button" className="text-xs text-error" onClick={() => onChange(path, values.filter((_, at) => at !== index))}>Remove</button></div>)}<button type="button" className="text-sm text-primary" onClick={() => onChange(path, [...values, itemType === "object" ? {} : ""])}>Add {title.toLowerCase()}</button></fieldset>;
  }
  if (fieldSchema.type === "boolean") return <label className="flex items-center gap-2 text-sm text-ink"><input type="checkbox" checked={value === true} onChange={(event) => onChange(path, event.target.checked)} />{title}{fieldSchema.description && <span className="text-xs text-muted">{fieldSchema.description}</span>}</label>;
  if (!fieldSchema.type && value && typeof value === "object") return <label className="block space-y-1 text-sm font-medium text-ink">{title}<textarea className={`${field} min-h-24 font-mono text-xs`} value={JSON.stringify(value, null, 2)} onChange={(event) => { try { onChange(path, JSON.parse(event.target.value) as unknown); } catch { /* Keep invalid JSON visible without mutating the spec. */ } }} /></label>;
  const choices = fieldSchema.enum ?? fieldSchema.anyOf?.flatMap((item) => item.enum ?? ("const" in item ? [item.const] : []));
  const hasOffSwitch = choices?.includes("off");
  return <label className="block space-y-1 text-sm font-medium text-ink">{title}{fieldSchema.description && <span className="block text-xs font-normal text-muted">{fieldSchema.description}</span>}{hasOffSwitch ? <div className="space-y-2"><select className={field} value={value === "off" ? "off" : "model"} onChange={(event) => onChange(path, event.target.value === "off" ? "off" : "") }><option value="model">Choose a model</option><option value="off">Off</option></select>{value !== "off" && <input className={field} aria-label={`${title} model`} value={typeof value === "string" ? value : ""} onChange={(event) => onChange(path, event.target.value)} />}</div> : choices?.length ? <select className={field} value={String(value ?? "")} onChange={(event) => onChange(path, event.target.value)}>{!choices.includes(value) && value != null && <option value={String(value)}>{String(value)}</option>}{choices.map((option) => <option key={String(option)} value={String(option)}>{String(option)}</option>)}</select> : (fieldSchema.maxLength ?? 0) > 200 ? <textarea className={`${field} min-h-40`} value={typeof value === "string" ? value : ""} onChange={(event) => onChange(path, event.target.value)} /> : <input className={field} value={typeof value === "string" || typeof value === "number" ? String(value) : ""} onChange={(event) => onChange(path, event.target.value)} />}</label>;
}

function DynamicMap({ name, schema, values, path, definitions, onChange }: { name: string; schema: JsonSchema; values: Record<string, unknown>; path: (string | number)[]; definitions: Record<string, JsonSchema>; onChange: (path: (string | number)[], value: unknown) => void }) {
  const [newName, setNewName] = useState("");
  return <div className="space-y-3">{Object.entries(values).map(([key, value]) => <div className="rounded-lg bg-canvas p-3 space-y-2" key={key}><div className="flex items-center justify-between"><strong className="text-sm">{key}</strong><button className="text-xs text-error" type="button" onClick={() => { const next = { ...values }; delete next[key]; onChange(path, next); }}>Remove role</button></div><SchemaField name={key} schema={schema} value={value} path={[...path, key]} definitions={definitions} onChange={onChange} /></div>)}<div className="flex gap-2"><input className={field} aria-label={`New ${name} name`} placeholder="Role name" value={newName} onChange={(event) => setNewName(event.target.value)} /><button type="button" className="text-sm text-primary" onClick={() => { if (newName.trim() && !(newName in values)) { onChange(path, { ...values, [newName.trim()]: {} }); setNewName(""); } }}>Add role</button></div></div>;
}

export function diff(left: string, right: string): string {
  const a = left.split("\n"); const b = right.split("\n");
  const lines = [`--- saved/default`, `+++ comparison`, ...a.filter((line) => !b.includes(line)).map((line) => `- ${line}`), ...b.filter((line) => !a.includes(line)).map((line) => `+ ${line}`)];
  return lines.join("\n");
}

export function DriftNotice({ savedYaml, defaultYaml }: { savedYaml: string; defaultYaml: string }) {
  return <div className="rounded-lg border border-warning/40 bg-warning/10 p-3"><strong className="text-sm">Built-in Default changed</strong><p className="text-xs text-muted">Review the change and choose to keep this Customized Section or reset it.</p><pre className="mt-2 max-h-52 overflow-auto whitespace-pre-wrap text-xs">{diff(savedYaml, defaultYaml)}</pre></div>;
}

export function ApplyResultsList({ results }: { results: ApplyResult[] }) {
  return <ul className="space-y-3">{results.map((result) => <li key={result.sandbox.id} className="rounded-lg border border-hairline p-3 text-sm"><strong>{result.sandbox.name || result.sandbox.id}</strong> · {result.ok ? "Applied" : "Failed"}{result.message && <p>{result.message}</p>}<p>Applied: {result.applied.join(", ") || "none"}</p><p>Needs new session: {result.needs_new_session.join(", ") || "none"}</p><p>Needs relaunch: {result.needs_relaunch.join(", ") || "none"}</p><p>Needs new sandbox: {result.needs_new_sandbox.join(", ") || "none"}</p></li>)}</ul>;
}

export function RawYamlEditor({ raw, storedYaml, defaultYaml, validation, saving, onChange, onValidate, onSave }: {
  raw: string;
  storedYaml: string;
  defaultYaml: string;
  validation: ValidationResult | null;
  saving: boolean;
  onChange: (value: string) => void;
  onValidate: () => void;
  onSave: () => void;
}) {
  return <section id="settings-orchestration-yaml" className="space-y-3 border-t border-hairline pt-5"><h3 className="text-lg font-semibold">Raw YAML editor</h3><p className="text-sm text-muted">This edits the same spec as the structured controls.</p><textarea className={`${field} min-h-80 font-mono text-xs`} aria-label="Orchestration Spec YAML" value={raw} onChange={(event) => onChange(event.target.value)} /><div className="flex flex-wrap gap-2"><button className={`${button} border border-hairline bg-surface-card`} type="button" onClick={onValidate}>Validate YAML</button><button className={`${button} bg-primary text-on-primary`} type="button" onClick={onSave} disabled={saving}>{saving ? "Saving…" : "Save YAML"}</button><button className={`${button} border border-hairline bg-surface-card`} type="button" onClick={() => { const blob = new Blob([raw], { type: "text/yaml" }); const url = URL.createObjectURL(blob); const anchor = window.document.createElement("a"); anchor.href = url; anchor.download = "agent-config.yaml"; anchor.click(); URL.revokeObjectURL(url); }}>Download</button><label className={`${button} border border-hairline bg-surface-card`}>Upload<input type="file" accept=".yaml,.yml,text/yaml" className="sr-only" onChange={(event) => { const file = event.target.files?.[0]; if (file) void file.text().then(onChange); }} /></label></div>
    {validation && <div role="status" className="rounded-lg border border-hairline p-3 text-sm">{validation.valid ? "YAML is valid." : <ul className="space-y-1 text-error">{validation.errors.map((item, index) => <li key={`${item.path}-${index}`}><strong>{item.section}</strong> · {item.path}: {item.message}</li>)}</ul>}</div>}
    <details><summary className="cursor-pointer text-sm">Diff against stored spec</summary><pre className="max-h-48 overflow-auto whitespace-pre-wrap text-xs">{diff(storedYaml, raw)}</pre></details><details><summary className="cursor-pointer text-sm">Diff against Built-in Default</summary><pre className="max-h-48 overflow-auto whitespace-pre-wrap text-xs">{diff(defaultYaml, raw)}</pre></details>
  </section>;
}

export function OrchestrationSection() {
  const drafts = useOptionalSettingsDrafts();
  const [schemas, setSchemas] = useState<SectionSchema[]>([]);
  const [config, setConfig] = useState<ConfigResponse | null>(null);
  const [active, setActive] = useState("");
  const [raw, setRaw] = useState("");
  const [validation, setValidation] = useState<ValidationResult | null>(null);
  const [applyResults, setApplyResults] = useState<ApplyResult[] | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const meta = settingsSectionMeta("orchestration");
  const document = drafts?.orchestration ?? config?.document ?? null;

  async function load() {
    const [schemaResponse, configResponse] = await Promise.all([fetch("/api/agent-config/schema", { cache: "no-store" }), fetch("/api/agent-config", { cache: "no-store" })]);
    if (!schemaResponse.ok || !configResponse.ok) throw new Error("Unable to load Orchestration Spec.");
    const schemaBody = await schemaResponse.json() as { sections: SectionSchema[] };
    const configBody = await configResponse.json() as ConfigResponse;
    setSchemas(schemaBody.sections);
    setConfig(configBody);
    if (drafts?.orchestrationYamlDirty && drafts.orchestrationYaml !== null) setRaw(drafts.orchestrationYaml);
    else {
      setRaw(configBody.yaml);
      drafts?.setOrchestrationYaml(configBody.yaml, false);
    }
    setActive((current) => current || schemaBody.sections[0]?.name || "");
    if (!drafts?.orchestrationDirty) drafts?.setOrchestration(clone(configBody.document), false);
  }

  // The panel remounts on section switches; reload the spec then to pick up legacy adapter saves.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load().catch((reason: unknown) => setError(reason instanceof Error ? reason.message : String(reason)));
    }, 0);
    return () => window.clearTimeout(timer);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function change(path: (string | number)[], value: unknown) {
    if (!document || !drafts) return;
    drafts.setOrchestration(setAtPath(document, path, value) as Record<string, unknown>);
  }

  async function saveSection() {
    if (!document || !active) return;
    setSaving(true); setError("");
    try {
      const response = await fetch("/api/agent-config", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sections: { [active]: document[active] } }) });
      if (!response.ok) throw new Error("Unable to save Orchestration Spec section.");
      const next = await response.json() as ConfigResponse;
      setConfig(next); drafts?.setOrchestration(clone(next.document), false); setRaw(next.yaml); drafts?.setOrchestrationYaml(next.yaml, false);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setSaving(false); }
  }

  async function validateRaw() {
    setError("");
    const response = await fetch("/api/agent-config/validate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ yaml: raw }) });
    setValidation(await response.json() as typeof validation);
  }

  async function saveRaw() {
    setSaving(true); setError("");
    try {
      const response = await fetch("/api/agent-config", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ yaml: raw }) });
      const body = await response.json() as ConfigResponse;
      if (!response.ok) throw new Error("The Orchestration Spec could not be saved. Validate it and review the errors.");
      setConfig(body); drafts?.setOrchestration(clone(body.document), false); setRaw(body.yaml); drafts?.setOrchestrationYaml(body.yaml, false); setValidation({ valid: true, errors: [] });
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setSaving(false); }
  }

  async function resetSection(name: string) {
    if (!window.confirm(`Reset ${name} to the Built-in Default? This removes the customized copy.`)) return;
    const response = await fetch(`/api/agent-config/sections/${encodeURIComponent(name)}/reset`, { method: "POST" });
    if (!response.ok) { setError(`Could not reset ${name}.`); return; }
    const next = await response.json() as ConfigResponse;
    setConfig(next); drafts?.setOrchestration(clone(next.document), false); setRaw(next.yaml); drafts?.setOrchestrationYaml(next.yaml, false);
  }

  async function apply() {
    const response = await fetch("/api/agent-config/apply", { method: "POST" });
    const body = await response.json() as { results: ApplyResult[] };
    if (!response.ok) setError("Apply to running sandboxes failed."); else setApplyResults(body.results);
  }

  const activeSchema = schemas.find((section) => section.name === active);
  const currentYaml = config?.section_yaml?.[active] ?? "";
  const defaultYaml = config?.default_section_yaml?.[active] ?? "";
  const drift = config?.sections[active]?.default_changed;

  return <SettingsSection id="settings-orchestration-structured" title={meta.label} groupLabel="Workspace" description={meta.description}>
    {error && <div role="alert" className="rounded-lg border border-error/30 bg-error/10 p-3 text-sm text-error">{error}</div>}
    {!config || !document ? <p className="py-8 text-sm text-muted">Loading Orchestration Spec…</p> : <div className="space-y-6">
      <div className="flex flex-wrap gap-2 border-b border-hairline pb-2">{schemas.map((section) => <button id={`settings-orchestration-schema-${section.name}`} key={section.name} type="button" className={`rounded-lg px-3 py-2 text-sm ${active === section.name ? "bg-primary text-on-primary" : "bg-surface-soft text-ink"}`} onClick={() => setActive(section.name)}>{section.title}</button>)}</div>
      {activeSchema && <section className="space-y-4"><div><h3 className="text-lg font-semibold">{activeSchema.title}</h3><p className="text-sm text-muted">{activeSchema.description}</p></div>
        {drift && <DriftNotice savedYaml={currentYaml} defaultYaml={defaultYaml} />}
        <SchemaField name={activeSchema.name} schema={activeSchema.schema} value={document[active]} path={[active]} definitions={activeSchema.schema.$defs ?? {}} onChange={change} />
        <div className="flex flex-wrap gap-2"><button type="button" className={`${button} bg-primary text-on-primary`} disabled={saving || !drafts?.orchestrationDirty} onClick={() => void saveSection()}>{saving && <Loader2 className="h-4 w-4 animate-spin" />}Save section</button><button type="button" className={`${button} border border-hairline bg-surface-card`} onClick={() => void resetSection(active)}>Reset to default</button></div>
      </section>}
      <RawYamlEditor raw={raw} storedYaml={config.yaml} defaultYaml={config.default_yaml} validation={validation} saving={saving} onChange={(value) => { setRaw(value); drafts?.setOrchestrationYaml(value); }} onValidate={() => void validateRaw()} onSave={() => void saveRaw()} />
      <section id="settings-orchestration-apply" className="space-y-3 border-t border-hairline pt-5"><h3 className="text-lg font-semibold">Apply to running sandboxes</h3><p className="text-sm text-muted">Saving affects new sandboxes. Apply explicitly updates eligible running sandboxes.</p><button type="button" className={`${button} bg-primary text-on-primary`} onClick={() => void apply()}>Apply to running sandboxes</button>{applyResults && <ApplyResultsList results={applyResults} />}</section>
    </div>}
  </SettingsSection>;
}
