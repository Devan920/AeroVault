import React, { useState } from "react";
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronUp,
  Loader2,
  X,
} from "lucide-react";
import { formatEta, formatSpeed } from "../utils/format";
import { formatErrorMessage } from "../api/client";

export default function UploadQueue({ items, onCancel, onDismiss, onClearFinished }) {
  const [collapsed, setCollapsed] = useState(false);

  if (!items || items.length === 0) return null;

  const activeCount = items.filter((i) => i.status === "uploading").length;
  const hasFinished = items.some((i) => i.status !== "uploading");

  const headerText =
    activeCount > 0
      ? `Uploading ${activeCount} ${activeCount === 1 ? "file" : "files"}...`
      : "Synced";

  return (
    <div className="fixed bottom-[calc(64px+env(safe-area-inset-bottom))] lg:bottom-4 left-3 right-3 sm:left-auto sm:right-4 sm:w-[352px] z-40 bg-surfaceModal border border-hairline rounded-xl overflow-hidden shadow-2xl">
      <div className="px-3.5 h-11 border-b border-hairline flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium text-ink min-w-0">
          {activeCount > 0 ? (
            <Loader2 className="w-3.5 h-3.5 text-accent animate-spin shrink-0" strokeWidth={1.75} />
          ) : (
            <Check className="w-3.5 h-3.5 text-[#34C759] shrink-0" strokeWidth={1.75} />
          )}
          <span className="truncate">{headerText}</span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {hasFinished && (
            <button
              type="button"
              onClick={onClearFinished}
              className="text-xs text-inkMuted hover:text-ink px-2 h-8 rounded-md hover:bg-surfaceHover transition-colors duration-150"
            >
              Clear
            </button>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand upload drawer" : "Collapse upload drawer"}
            className="w-8 h-8 flex items-center justify-center text-inkMuted hover:text-ink rounded-md hover:bg-surfaceHover transition-colors duration-150"
          >
            {collapsed ? (
              <ChevronUp className="w-4 h-4" strokeWidth={1.5} />
            ) : (
              <ChevronDown className="w-4 h-4" strokeWidth={1.5} />
            )}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="max-h-60 overflow-y-auto divide-y divide-hairline">
          {items.map((item) => {
            const statusLabel =
              item.status === "uploading"
                ? "Uploading..."
                : item.status === "done"
                  ? "Synced"
                  : item.status === "cancelled"
                    ? "Cancelled"
                    : formatErrorMessage(item.error, "Upload failed");
            const speedText =
              item.status === "uploading" ? formatSpeed(item.speedBytesPerSec) : "";
            const etaText =
              item.status === "uploading" ? formatEta(item.etaSeconds) : "";

            return (
              <div key={item.id} className="px-3.5 py-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2 min-w-0">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-medium text-ink truncate">
                      {item.filename}
                    </div>
                    <div
                      className={`flex items-center gap-1.5 text-[11px] mt-0.5 ${
                        item.status === "error" ? "" : "truncate"
                      }`}
                    >
                      <span
                        title={item.status === "error" ? statusLabel : undefined}
                        className={
                          item.status === "done"
                            ? "text-[#34C759]"
                            : item.status === "error"
                              ? "text-[#F28B82] whitespace-normal break-words leading-snug"
                              : "text-inkMuted"
                        }
                      >
                        {statusLabel}
                      </span>
                      {item.status === "uploading" && (
                        <>
                          <span className="text-inkMuted font-mono shrink-0">
                            {item.percent}%
                          </span>
                          {speedText && (
                            <span className="text-inkSubtle font-mono shrink-0">
                              · {speedText}
                            </span>
                          )}
                          {etaText && (
                            <span className="text-inkSubtle shrink-0">
                              · {etaText}
                            </span>
                          )}
                        </>
                      )}
                    </div>
                  </div>

                  {item.status === "uploading" ? (
                    <button
                      type="button"
                      onClick={() => onCancel(item.id)}
                      aria-label={`Cancel ${item.filename}`}
                      className="w-9 h-9 flex items-center justify-center rounded-md text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors duration-150 shrink-0"
                    >
                      <X className="w-3.5 h-3.5" strokeWidth={1.5} />
                    </button>
                  ) : item.status === "done" ? (
                    <div className="w-9 h-9 flex items-center justify-center shrink-0">
                      <Check className="w-4 h-4 text-[#34C759]" strokeWidth={1.75} />
                    </div>
                  ) : item.status === "error" ? (
                    <button
                      type="button"
                      onClick={() => onDismiss(item.id)}
                      aria-label="Dismiss error"
                      className="w-9 h-9 flex items-center justify-center rounded-md text-[#F28B82] hover:bg-surfaceHover transition-colors duration-150 shrink-0"
                    >
                      <AlertCircle className="w-4 h-4" strokeWidth={1.5} />
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onDismiss(item.id)}
                      aria-label="Dismiss"
                      className="w-9 h-9 flex items-center justify-center rounded-md text-inkMuted hover:text-ink transition-colors duration-150 shrink-0"
                    >
                      <X className="w-3.5 h-3.5" strokeWidth={1.5} />
                    </button>
                  )}
                </div>

                {item.status === "uploading" && (
                  <div className="h-1 w-full rounded-full bg-hairline overflow-hidden">
                    <div
                      style={{ width: `${item.percent}%` }}
                      className="h-full bg-accent transition-all duration-150"
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
