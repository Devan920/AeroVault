import React, { useEffect, useRef, useState } from "react";
import {
  ArrowDownAZ,
  ArrowLeft,
  ArrowUpAZ,
  ArrowUpDown,
  LayoutGrid,
  List,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import AeroVaultLogo from "./AeroVaultLogo";
import { triggerHaptic } from "../utils/haptics";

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
  canGoBack,
  onGoBack,
  mobileTitle,
}) {
  const desktopInputRef = useRef(null);
  const mobileInputRef = useRef(null);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);

  useEffect(() => {
    if (searchQuery || searchCategory !== "all") {
      setMobileSearchOpen(true);
    }
  }, [searchQuery, searchCategory]);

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
        desktopInputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const cycleMobileSort = () => {
    const order = ["name", "updated_at", "size"];
    const nextIdx = (order.indexOf(sortBy) + 1) % order.length;
    if (nextIdx === 0) {
      onSortOrderToggle();
    }
    onSortByChange(order[nextIdx]);
  };

  return (
    <header className="sticky top-0 z-20 bg-canvas border-b border-hairline pt-[env(safe-area-inset-top)] w-full max-w-full">
      {/* Desktop Header */}
      <div className="hidden lg:flex items-center justify-between gap-4 h-14 px-6">
        <div className="relative flex-1 max-w-lg min-w-0">
          <Search
            className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            strokeWidth={1.5}
          />
          <input
            ref={desktopInputRef}
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search files and folders"
            className="w-full h-10 bg-surface border border-hairline focus:border-accent rounded-lg pl-9 pr-28 text-sm text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
          />
          <div className="absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center gap-1">
            {searchQuery && (
              <button
                type="button"
                onClick={() => onSearchChange("")}
                aria-label="Clear search"
                className="w-8 h-8 flex items-center justify-center text-inkMuted hover:text-ink rounded-md hover:bg-surfaceHover transition-colors duration-150"
              >
                <X className="w-3.5 h-3.5" strokeWidth={1.5} />
              </button>
            )}
            <select
              value={searchCategory}
              onChange={(e) => onSearchCategoryChange(e.target.value)}
              aria-label="Filter by type"
              className="h-7 bg-canvas border border-hairline text-xs text-inkMuted rounded-md px-2 outline-none cursor-pointer"
            >
              <option value="all">All</option>
              <option value="image">Images</option>
              <option value="video">Video</option>
              <option value="audio">Audio</option>
              <option value="document">Docs</option>
            </select>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <div className="flex items-center bg-surface border border-hairline rounded-lg h-10 px-1 gap-0.5">
            <select
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value)}
              aria-label="Sort by"
              className="bg-transparent text-xs text-inkMuted px-2 h-8 outline-none cursor-pointer"
            >
              <option value="name" className="bg-surface">Name</option>
              <option value="updated_at" className="bg-surface">Modified</option>
              <option value="size" className="bg-surface">Size</option>
            </select>
            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                onSortOrderToggle();
              }}
              title={sortOrder === "asc" ? "Ascending" : "Descending"}
              className="av-pressable w-8 h-8 flex items-center justify-center rounded-md text-inkMuted hover:text-ink hover:bg-surfaceHover"
            >
              {sortOrder === "asc" ? (
                <ArrowUpAZ className="w-4 h-4" strokeWidth={1.5} />
              ) : (
                <ArrowDownAZ className="w-4 h-4" strokeWidth={1.5} />
              )}
            </button>
          </div>

          <div className="flex items-center bg-surface border border-hairline rounded-lg h-10 p-1">
            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                onViewModeChange("grid");
              }}
              title="Grid view"
              className={`av-pressable w-8 h-8 flex items-center justify-center rounded-md ${
                viewMode === "grid"
                  ? "bg-surfaceHover text-accent"
                  : "text-inkMuted hover:text-ink"
              }`}
            >
              <LayoutGrid className="w-4 h-4" strokeWidth={1.5} />
            </button>
            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                onViewModeChange("list");
              }}
              title="List view"
              className={`av-pressable w-8 h-8 flex items-center justify-center rounded-md ${
                viewMode === "list"
                  ? "bg-surfaceHover text-accent"
                  : "text-inkMuted hover:text-ink"
              }`}
            >
              <List className="w-4 h-4" strokeWidth={1.5} />
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              triggerHaptic("light");
              onRefresh();
            }}
            title="Refresh"
            aria-label="Refresh"
            className="av-pressable w-10 h-10 flex items-center justify-center rounded-lg bg-surface border border-hairline text-inkMuted hover:text-ink hover:bg-surfaceHover"
          >
            <RefreshCw
              className={`w-4 h-4 ${refreshing ? "animate-spin text-accent" : ""}`}
              strokeWidth={1.5}
            />
          </button>
        </div>
      </div>

      {/* Mobile Compact Header */}
      <div className="lg:hidden w-full max-w-full">
        <div className="flex items-center justify-between gap-2 h-14 px-3">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            {canGoBack ? (
              <button
                type="button"
                onClick={() => {
                  triggerHaptic("light");
                  onGoBack();
                }}
                aria-label="Go back"
                className="av-pressable w-10 h-10 flex items-center justify-center rounded-lg text-ink hover:bg-surfaceHover shrink-0"
              >
                <ArrowLeft className="w-5 h-5" strokeWidth={1.5} />
              </button>
            ) : (
              <div className="w-9 h-9 rounded-lg bg-surface border border-hairline flex items-center justify-center shrink-0">
                <AeroVaultLogo className="w-[18px] h-[18px] text-ink" />
              </div>
            )}
            <span className="text-[15px] font-semibold text-ink truncate">
              {mobileTitle || "AeroVault"}
            </span>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                setMobileSearchOpen((prev) => {
                  const next = !prev;
                  if (next) {
                    setTimeout(() => mobileInputRef.current?.focus(), 30);
                  } else {
                    onSearchChange("");
                    onSearchCategoryChange("all");
                  }
                  return next;
                });
              }}
              aria-label="Search"
              className={`av-pressable w-10 h-10 flex items-center justify-center rounded-lg ${
                mobileSearchOpen
                  ? "bg-surfaceHover text-accent"
                  : "text-inkMuted hover:text-ink hover:bg-surfaceHover"
              }`}
            >
              <Search className="w-[18px] h-[18px]" strokeWidth={1.5} />
            </button>

            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                cycleMobileSort();
              }}
              aria-label="Change sort"
              className="av-pressable w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover"
            >
              <ArrowUpDown className="w-[18px] h-[18px]" strokeWidth={1.5} />
            </button>

            <button
              type="button"
              onClick={() => {
                triggerHaptic("light");
                onViewModeChange(viewMode === "list" ? "grid" : "list");
              }}
              aria-label={viewMode === "list" ? "Switch to grid view" : "Switch to list view"}
              className="av-pressable w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover"
            >
              {viewMode === "list" ? (
                <LayoutGrid className="w-[18px] h-[18px]" strokeWidth={1.5} />
              ) : (
                <List className="w-[18px] h-[18px]" strokeWidth={1.5} />
              )}
            </button>
          </div>
        </div>

        {mobileSearchOpen && (
          <div className="av-view-enter px-3 pb-2.5 flex items-center gap-2 w-full">
            <div className="relative flex-1 min-w-0">
              <Search
                className="w-4 h-4 text-inkSubtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.5}
              />
              <input
                ref={mobileInputRef}
                type="text"
                value={searchQuery}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder="Search files..."
                className="w-full h-10 bg-surface border border-hairline focus:border-accent rounded-lg pl-9 pr-9 text-base text-ink placeholder:text-inkSubtle outline-none transition-colors duration-150"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => onSearchChange("")}
                  aria-label="Clear search"
                  className="absolute right-0 top-1/2 -translate-y-1/2 w-10 h-10 flex items-center justify-center text-inkMuted hover:text-ink"
                >
                  <X className="w-4 h-4" strokeWidth={1.5} />
                </button>
              )}
            </div>

            <select
              value={searchCategory}
              onChange={(e) => onSearchCategoryChange(e.target.value)}
              aria-label="Filter type"
              className="h-10 bg-surface border border-hairline text-xs text-ink rounded-lg px-2 outline-none shrink-0"
            >
              <option value="all">All</option>
              <option value="image">Images</option>
              <option value="video">Video</option>
              <option value="audio">Audio</option>
              <option value="document">Docs</option>
            </select>
          </div>
        )}
      </div>
    </header>
  );
}
