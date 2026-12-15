import React from "react";
import { ChevronRight, FolderPlus, Upload } from "lucide-react";
import { triggerHaptic } from "../utils/haptics";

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
    <div className="flex items-center justify-between gap-2 mb-4 min-w-0 w-full">
      <div className="flex items-center gap-1 min-w-0 flex-1 overflow-x-auto whitespace-nowrap py-0.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {isSearching ? (
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-sm font-semibold text-ink">Search results</span>
            {searchQuery.trim() && (
              <span className="text-xs px-2 py-0.5 rounded-md bg-surface border border-hairline text-inkMuted truncate max-w-[160px]">
                {searchQuery.trim()}
              </span>
            )}
          </div>
        ) : (
          breadcrumbs.map((crumb, idx) => {
            const isLast = idx === breadcrumbs.length - 1;
            return (
              <React.Fragment key={crumb.id ?? `root-${idx}`}>
                {idx > 0 && (
                  <ChevronRight className="w-3.5 h-3.5 text-inkSubtle shrink-0" strokeWidth={1.5} />
                )}
                <button
                  type="button"
                  disabled={isLast && activeView === "browse"}
                  onClick={() => {
                    triggerHaptic("light");
                    onNavigateFolder(crumb.id);
                  }}
                  className={`av-pressable min-h-[36px] px-2 py-1 rounded-md text-sm truncate ${
                    isLast
                      ? "min-w-0 max-w-[140px] sm:max-w-[280px] text-ink font-semibold"
                      : "shrink-0 max-w-[110px] sm:max-w-[200px] text-inkMuted hover:text-ink hover:bg-surfaceHover"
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
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => {
              triggerHaptic("light");
              onNewFolder();
            }}
            aria-label="New folder"
            className="av-pressable min-w-[40px] h-10 px-2.5 sm:px-3 flex items-center justify-center gap-1.5 text-xs font-medium rounded-lg bg-surface border border-hairline text-ink hover:bg-surfaceHover"
          >
            <FolderPlus className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
            <span className="hidden sm:inline">New folder</span>
          </button>
          <button
            type="button"
            onClick={() => {
              triggerHaptic("medium");
              onTriggerUpload();
            }}
            aria-label="Upload files"
            className="av-pressable min-w-[40px] h-10 px-3 flex items-center justify-center gap-1.5 text-xs font-medium rounded-lg bg-accent hover:bg-accentHover text-white"
          >
            <Upload className="w-4 h-4 shrink-0" strokeWidth={1.5} />
            <span>Upload</span>
          </button>
        </div>
      )}
    </div>
  );
}
