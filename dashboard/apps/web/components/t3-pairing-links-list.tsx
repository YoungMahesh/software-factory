"use client";

import { useEffect, useRef, useState } from "react";
import type { T3PairingLinkEntry } from "@dashboard/types";
import { AlertCircle, Check, Copy, Loader2 } from "lucide-react";
import { copyToClipboard } from "@/lib/format";

export interface T3PairingLinksListProps {
  links: T3PairingLinkEntry[];
  loading: boolean;
  available: boolean;
  unavailableReason: string | null;
  loadError: string | null;
  onToast: (message: string, type?: "info" | "error" | "success") => void;
  emptyMessage: string;
}

/** Renders Pairing URLs with copy for active links and status labels for the rest. */
export function T3PairingLinksList({
  links,
  loading,
  available,
  unavailableReason,
  loadError,
  onToast,
  emptyMessage,
}: T3PairingLinksListProps) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    };
  }, []);

  async function handleCopy(entry: T3PairingLinkEntry, key: string) {
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    const copied = await copyToClipboard(entry.url);
    if (!copied) {
      onToast("Could not copy pairing link to clipboard.", "error");
      return;
    }
    setCopiedKey(key);
    copyTimerRef.current = setTimeout(() => {
      setCopiedKey((cur) => (cur === key ? null : cur));
    }, 1500);
    onToast("Pairing link copied!");
  }

  return (
    <>
      {loadError && (
        <div className="flex items-start gap-2 rounded-lg border border-error/30 bg-error/10 px-3 py-2.5 text-xs text-error">
          <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <span>{loadError}</span>
        </div>
      )}

      {loading && links.length === 0 ? (
        <div className="py-8 flex flex-col items-center justify-center gap-2 text-xs text-muted">
          <Loader2 className="w-5 h-5 animate-spin text-primary" />
          <span>Loading pairing links...</span>
        </div>
      ) : !loading && !available ? (
        <div className="flex items-start gap-2 rounded-lg border border-hairline bg-surface-soft px-3 py-3 text-xs text-muted">
          <AlertCircle className="w-4 h-4 text-warning flex-shrink-0 mt-0.5" />
          <span>
            {unavailableReason ||
              "T3 Code Server is not running or tunnel unavailable."}
          </span>
        </div>
      ) : links.length === 0 ? (
        <div className="rounded-lg border border-dashed border-hairline bg-surface-soft px-4 py-6 text-center text-xs text-muted">
          {emptyMessage}
        </div>
      ) : (
        <div className="space-y-2">
          {links.map((entry, idx) => {
            const key = entry.id || `${entry.url}-${idx}`;
            const isCopied = copiedKey === key;
            const isActive = entry.status === "active";

            return (
              <div
                key={key}
                className={`flex items-center justify-between gap-2.5 rounded-lg border px-3 py-2.5 text-xs ${
                  isActive
                    ? "bg-surface-soft border-hairline"
                    : "bg-surface-card/40 border-hairline-soft"
                }`}
              >
                <code
                  className={`min-w-0 flex-1 font-mono break-all ${
                    isActive ? "text-ink select-all" : "text-muted"
                  }`}
                >
                  {entry.url}
                </code>

                <div className="flex-shrink-0">
                  {entry.status === "active" ? (
                    <button
                      type="button"
                      onClick={() => void handleCopy(entry, key)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-canvas hover:bg-surface-card text-ink border border-hairline font-medium transition-colors"
                      title="Copy pairing link"
                    >
                      {isCopied ? (
                        <>
                          <Check className="w-3.5 h-3.5 text-success" />
                          <span>Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3.5 h-3.5" />
                          <span>Copy</span>
                        </>
                      )}
                    </button>
                  ) : entry.status === "used" ? (
                    <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-surface-card text-muted border border-hairline text-[11px] font-medium">
                      Used
                    </span>
                  ) : (
                    <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-warning/10 text-body border border-warning/30 text-[11px] font-medium">
                      Expired
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
