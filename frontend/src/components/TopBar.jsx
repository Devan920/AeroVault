import React, { useEffect, useRef } from "react";
import {
  ArrowDownAZ,
  ArrowUpAZ,
  LayoutGrid,
  List,
  LogOut,
  Menu,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

export default function TopBar({
  searchQuery,
  onSearchChange,
  searchCategory,
  onSearchCategoryChange,
  viewMode,
  onViewModeChange,
  sortBy,
  onSortByChange,
  sortOrder,
  onSortOrderToggle,
  onRefresh,
  refreshing,
  onLogout,
  onOpenMobileSidebar,
}) {
  const inputRef = useRef(null);

  useEffect(() => {
    function handleKeyDown(e) {
      if (
        e.key === "/" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <header className="sticky top-0 z-20 border-b border-white/[0.06] bg-obsidian-950/70 backdrop-blur-xl px-4 lg:px-6 py-3">
      <div className="flex flex-wrap items-center gap-3 justify-between">
        <div className="flex items-center gap-2.5 flex-1 min-w-[220px] max-w-2xl">
          <button
            type="button"
            onClick={onOpenMobileSidebar}
            aria-label="Open menu"
            className="lg:hidden p-2 rounded-xl bg-white/5 hover:bg-white/10 text-slate-300 border border-white/10"
          >
            <Menu className="w-5 h-5" />
          </button>

          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              ref={inputRef}
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search files and folders... (press /)"
              className="w-full bg-slate-900/75 border border-white/10 focus:border-sky-400/50 focus:ring-2 focus:ring-sky-400/15 rounded-2xl pl-10 pr-28 py-2.5 text-sm text-white placeholder:text-slate-500 outline-none transition"
            />
            <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center gap-1">
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => onSearchChange("")}
                  aria-label="Clear search"
                  className="p-1 text-slate-400 hover:text-white rounded-lg hover:bg-white/10"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
              <select
                value={searchCategory}
                onChange={(e) => onSearchCategoryChange(e.target.value)}
                aria-label="Filter by type"
                className="bg-slate-800/85 border border-white/10 text-[11px] text-slate-300 rounded-lg px-2 py-1 outline-none cursor-pointer"
              >
                <option value="all">All</option>
                <option value="image">Images</option>
                <option value="video">Video</option>
                <option value="audio">Audio</option>
                <option value="document">Docs</option>
              </select>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {/* Sort controls */}
          <div className="hidden sm:flex items-center aero-surface rounded-xl p-1 gap-1">
            <select
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value)}
              aria-label="Sort by"
              className="bg-transparent text-xs text-slate-300 px-2 py-1 outline-none cursor-pointer"
            >
              <option value="name" className="bg-slate-900">Name</option>
              <option value="updated_at" className="bg-slate-900">Modified</option>
              <option value="size" className="bg-slate-900">Size</option>
            </select>
            <button
              type="button"
              onClick={onSortOrderToggle}
              title={sortOrder === "asc" ? "Ascending" : "Descending"}
              className="p-1.5 rounded-lg text-slate-300 hover:bg-white/10 transition"
            >
              {sortOrder === "asc" ? (
                <ArrowUpAZ className="w-4 h-4" />
              ) : (
                <ArrowDownAZ className="w-4 h-4" />
              )}
            </button>
          </div>

          {/* Grid / List View Switch */}
          <div className="flex items-center aero-surface rounded-xl p-1">
            <button
              type="button"
              onClick={() => onViewModeChange("grid")}
              title="Grid view"
              className={`p-1.5 rounded-lg transition ${
                viewMode === "grid"
                  ? "bg-sky-500/20 text-sky-300"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => onViewModeChange("list")}
              title="List view"
              className={`p-1.5 rounded-lg transition ${
                viewMode === "list"
                  ? "bg-sky-500/20 text-sky-300"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={onRefresh}
            title="Refresh"
            className="p-2 rounded-xl aero-surface text-slate-300 hover:text-white hover:bg-white/10 transition"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin text-sky-300" : ""}`} />
          </button>

          <button
            type="button"
            onClick={onLogout}
            title="Lock & Sign out"
            className="p-2 rounded-xl aero-surface text-slate-300 hover:text-rose-300 hover:border-rose-400/30 transition"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </header>
  );
}
