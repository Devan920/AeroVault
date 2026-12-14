import React, { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  X,
} from "lucide-react";
import { formatBytes, formatSpeed } from "../utils/format";

export default function UploadQueue({ items, onCancel, onDismiss, onClearFinished }) {
  const [collapsed, setCollapsed] = useState(false);

  if (!items || items.length === 0) return null;

  const activeCount = items.filter((i) => i.status === "uploading").length;
  const completedCount = items.filter((i) => i.status === "done").length;
  const hasFinished = items.some((i) => i.status !== "uploading");

  const headerText =
    activeCount > 0
      ? `Uploading ${activeCount} ${activeCount === 1 ? "file" : "files"}...`
      : `${completedCount} ${completedCount === 1 ? "upload" : "uploads"} finished`;

  return (
    <div className="fixed bottom-4 right-4 z-40 w-[360px] max-w-[calc(100vw-2rem)] aero-glass rounded-2xl overflow-hidden shadow-2xl">
      <div className="px-4 py-3 border-b border-white/10 flex items-center justify-between bg-slate-900/50">
        <div className="flex items-center gap-2 text-xs font-semibold text-white">
          {activeCount > 0 ? (
            <Loader2 className="w-4 h-4 text-sky-300 animate-spin" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          )}
          <span>{headerText}</span>
        </div>

        <div className="flex items-center gap-1">
          {hasFinished && (
            <button
              type="button"
              onClick={onClearFinished}
              className="text-[11px] text-slate-400 hover:text-white px-2 py-1 rounded-lg hover:bg-white/10 transition"
            >
              Clear
            </button>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand uploads" : "Collapse uploads"}
            className="p-1 text-slate-400 hover:text-white rounded-lg hover:bg-white/10 transition"
          >
            {collapsed ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="max-h-72 overflow-y-auto divide-y divide-white/[0.06]">
          {items.map((item) => {
            const speed = formatSpeed(item.speedBytesPerSec);
            return (
              <div key={item.id} className="px-4 py-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-medium text-slate-100 truncate">
                      {item.filename}
                    </div>
                    <div className="text-[11px] text-slate-400 flex items-center gap-1.5 mt-0.5">
                      <span>{formatBytes(item.totalBytes)}</span>
                      {item.status === "uploading" && (
                        <>
                          <span>•</span>
                          <span className="text-sky-300">
                            {item.totalChunks > 0
                              ? `Chunk ${item.activeChunk || 1} of ${item.totalChunks}`
                              : "Finalizing"}
                          </span>
                          {speed && (
                            <>
                              <span>•</span>
                              <span>{speed}</span>
                            </>
                          )}
                        </>
                      )}
                      {item.status === "done" && (
                        <>
                          <span>•</span>
                          <span className="text-emerald-400">
                            {item.totalChunks > 1
                              ? `Uploaded (${item.totalChunks} chunks)`
                              : "Uploaded"}
                          </span>
                        </>
                      )}
                      {item.status === "error" && (
                        <>
                          <span>•</span>
                          <span className="text-rose-300 truncate">{item.error || "Failed"}</span>
                        </>
                      )}
                      {item.status === "cancelled" && (
                        <>
                          <span>•</span>
                          <span className="text-slate-400">Cancelled</span>
                        </>
                      )}
                    </div>
                  </div>

                  {item.status === "uploading" ? (
                    <button
                      type="button"
                      onClick={() => onCancel(item.id)}
                      title="Cancel upload"
                      className="p-1 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-white/10 transition shrink-0"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  ) : item.status === "done" ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  ) : item.status === "error" ? (
                    <button
                      type="button"
                      onClick={() => onDismiss(item.id)}
                      title="Dismiss"
                      className="p-1 rounded-lg text-rose-300 hover:bg-white/10 transition shrink-0"
                    >
                      <AlertCircle className="w-4 h-4" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onDismiss(item.id)}
                      className="p-1 rounded-lg text-slate-400 hover:text-white transition shrink-0"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {item.status === "uploading" && (
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1.5 rounded-full bg-slate-900 overflow-hidden border border-white/5">
                      <div
                        style={{ width: `${item.percent}%` }}
                        className="h-full rounded-full bg-gradient-to-r from-sky-400 via-cyan-300 to-teal-300 transition-all duration-150"
                      />
                    </div>
                    <span className="text-[11px] font-mono text-sky-200 w-9 text-right">
                      {item.percent}%
                    </span>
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
