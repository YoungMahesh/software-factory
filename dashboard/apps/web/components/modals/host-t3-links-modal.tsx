"use client";

import { useEffect, useState } from "react";
import {
  HostT3LinksResponseSchema,
  T3PairingLinkEntrySchema,
  type T3PairingLinkEntry,
} from "@dashboard/types";
import { Link2, Loader2, Plus, X } from "lucide-react";
import { extractApiError } from "@/lib/format";
import { appendGeneratedT3Link, buildHostT3LinksPath } from "@/lib/t3-links";
import { T3PairingLinksList } from "@/components/t3-pairing-links-list";

export interface HostT3LinksModalProps {
  open: boolean;
  onClose: () => void;
  onToast: (message: string, type?: "info" | "error" | "success") => void;
}

/** Lists and mints Pairing URLs for the Factory Host's own T3 Code Server. */
export function HostT3LinksModal({ open, onClose, onToast }: HostT3LinksModalProps) {
  const [links, setLinks] = useState<T3PairingLinkEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [available, setAvailable] = useState(true);
  const [unavailableReason, setUnavailableReason] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let cancelled = false;

    async function loadLinks() {
      setLoading(true);
      try {
        const res = await fetch(buildHostT3LinksPath(), {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok) {
          const err = await extractApiError(res, "Failed loading Factory Host pairing links");
          throw new Error(err.message);
        }
        const parsed = HostT3LinksResponseSchema.parse(await res.json());
        if (cancelled) return;
        setAvailable(parsed.available);
        setUnavailableReason(parsed.reason ?? null);
        setLinks(parsed.links);
        setLoadError(null);
      } catch (err) {
        if (cancelled || (err instanceof Error && err.name === "AbortError")) return;
        setLoadError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void loadLinks();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [open]);

  async function handleGenerate() {
    if (generating || loading || !available) return;
    setGenerating(true);
    try {
      const res = await fetch(buildHostT3LinksPath(), { method: "POST" });
      if (!res.ok) {
        const err = await extractApiError(res, "Failed generating Factory Host pairing link");
        throw new Error(err.message);
      }
      const created = T3PairingLinkEntrySchema.parse(await res.json());
      setLinks((prev) => appendGeneratedT3Link(prev, created));
      onToast("New Factory Host pairing link generated", "success");
    } catch (err) {
      onToast(
        `Could not generate Factory Host pairing link: ${
          err instanceof Error ? err.message : String(err)
        }`,
        "error",
      );
    } finally {
      setGenerating(false);
    }
  }

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Factory Host T3Code Pairing Links"
      className="fixed inset-0 z-50 overflow-y-auto bg-ink/50 backdrop-blur-xs flex items-end sm:items-center justify-center p-2 sm:p-4"
      onClick={() => {
        if (!generating) onClose();
      }}
    >
      <div
        className="bg-canvas border border-hairline rounded-2xl max-w-lg w-full p-4 sm:p-6 shadow-2xl flex flex-col max-h-[90dvh] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-hairline pb-3 sm:pb-4 flex-shrink-0">
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-ink flex items-center gap-2">
              <Link2 className="w-4 h-4 text-primary flex-shrink-0" />
              <span>Factory Host T3Code Links</span>
            </h3>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted font-mono">
              <span className="truncate max-w-xs">Factory Host</span>
              {loading && (
                <span className="inline-flex items-center gap-1 font-sans text-[11px] text-muted">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Syncing
                </span>
              )}
            </div>
          </div>

          <button
            type="button"
            disabled={generating}
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 -mr-1 text-muted hover:text-ink disabled:opacity-40"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto py-4 space-y-2.5">
          <T3PairingLinksList
            links={links}
            loading={loading}
            available={available}
            unavailableReason={unavailableReason}
            loadError={loadError}
            onToast={onToast}
            emptyMessage="No Factory Host pairing links recorded yet. Click Generate to create one."
          />
        </div>

        <div className="flex flex-col-reverse sm:flex-row sm:items-center justify-end gap-2 sm:gap-3 pt-3 sm:pt-4 border-t border-hairline flex-shrink-0">
          <button
            type="button"
            disabled={generating}
            onClick={onClose}
            className="w-full sm:w-auto px-4 py-2.5 sm:py-2 rounded-lg bg-surface-soft hover:bg-surface-card border border-hairline text-sm text-ink disabled:opacity-50"
          >
            Close
          </button>
          <button
            type="button"
            disabled={loading || generating || !available || Boolean(loadError)}
            onClick={() => void handleGenerate()}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2.5 sm:py-2 rounded-lg bg-primary hover:bg-primary-active text-sm font-medium text-on-primary shadow-sm disabled:opacity-50"
          >
            {generating ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Plus className="w-4 h-4" />
            )}
            <span>{generating ? "Generating..." : "Generate"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
