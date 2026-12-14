import React from "react";
import { ChevronRight, FolderPlus, Upload } from "lucide-react";

export default function Breadcrumbs({
  breadcrumbs,
  activeView,
  isSearching,
  searchQuery,
  onNavigateFolder,
  onNewFolder,
  onTriggerUpload,
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
      <div className="flex items-center flex-wrap gap-1 text-sm">
        {isSearching ? (
          <div className="flex items-center gap-2">
            <span className="text-lg font-semibold text-white">Search results</span>
            {searchQuery.trim() && (
              <span className="text-xs px-2.5 py-1 rounded-full bg-sky-500/15 border border-sky-400/25 text-sky-200">
                “{searchQuery.trim()}”
              </span>
            )}
          </div>
        ) : (
          breadcrumbs.map((crumb, idx) => {
            const isLast = idx === breadcrumbs.length - 1;
            return (
              <React.Fragment key={crumb.id ?? `root-${idx}`}>
                {idx > 0 && <ChevronRight className="w-4 h-4 text-slate-500 shrink-0" />}
                <button
                  type="button"
                  disabled={isLast && activeView === "browse"}
                  onClick={() => onNavigateFolder(crumb.id)}
                  className={`px-2.5 py-1 rounded-xl transition ${
                    isLast
                      ? "text-white font-semibold bg-white/[0.06]"
                      : "text-slate-400 hover:text-white hover:bg-white/[0.05]"
                  }`}
                >
                  {crumb.name}
                </button>
              </React.Fragment>
            );
          })
        )}
      </div>

      {activeView === "browse" && !isSearching && (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onNewFolder}
            className="flex items-center gap-1.5 text-xs font-medium px-3 py-2 rounded-xl aero-surface text-slate-200 hover:bg-white/10 transition"
          >
            <FolderPlus className="w-3.5 h-3.5 text-teal-300" />
            <span>New folder</span>
          </button>
          <button
            type="button"
            onClick={onTriggerUpload}
            className="flex items-center gap-1.5 text-xs font-medium px-3.5 py-2 rounded-xl aero-pill-btn text-white"
          >
            <Upload className="w-3.5 h-3.5" />
            <span>Upload</span>
          </button>
        </div>
      )}
    </div>
  );
}
