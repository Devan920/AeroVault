import React, { useEffect, useRef, useState } from "react";
import {
  Clock,
  Cloud,
  Film,
  FolderPlus,
  HardDrive,
  Plus,
  Upload,
  X,
} from "lucide-react";
import { formatBytes } from "../utils/format";

export default function Sidebar({
  activeView,
  onSelectView,
  onNewFolder,
  onTriggerUpload,
  stats,
  mobileOpen,
  onCloseMobile,
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    function handleOutside(e) {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  const navItems = [
    { id: "browse", label: "My Drive", icon: HardDrive },
    { id: "recent", label: "Recent", icon: Clock },
    { id: "media", label: "Media", icon: Film },
  ];

  const totalBytes = stats?.total_bytes || 0;
  const breakdown = stats?.category_breakdown || {};
  const segments = [
    { key: "image", label: "Images", color: "bg-emerald-400", bytes: breakdown.image || 0 },
    { key: "video", label: "Videos", color: "bg-violet-400", bytes: breakdown.video || 0 },
    { key: "audio", label: "Audio", color: "bg-amber-400", bytes: breakdown.audio || 0 },
    { key: "document", label: "Docs", color: "bg-sky-400", bytes: breakdown.document || 0 },
    { key: "other", label: "Other", color: "bg-slate-400", bytes: breakdown.other || 0 },
  ];

  const sidebarBody = (
    <div className="h-full flex flex-col justify-between p-4 select-none">
      <div>
        <div className="flex items-center justify-between px-2 mb-6">
          <button
            type="button"
            onClick={() => {
              onSelectView("browse");
              onCloseMobile?.();
            }}
            className="flex items-center gap-3 text-left group"
          >
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-sky-400/30 via-cyan-400/20 to-teal-400/25 border border-sky-300/35 shadow-aero-glow flex items-center justify-center transition group-hover:scale-105">
              <Cloud className="w-5 h-5 text-sky-300" />
            </div>
            <div>
              <div className="text-base font-semibold tracking-tight text-white">AeroDrive</div>
              <div className="text-[11px] text-slate-400">Personal Cloud</div>
            </div>
          </button>

          {mobileOpen && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close sidebar"
              className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* + New Action Dropdown */}
        <div className="relative mb-5" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((prev) => !prev)}
            className="w-full aero-pill-btn text-white font-medium text-sm py-2.5 px-4 rounded-2xl flex items-center justify-center gap-2"
          >
            <Plus className="w-4 h-4 stroke-[2.5]" />
            <span>New</span>
          </button>

          {menuOpen && (
            <div className="absolute left-0 right-0 mt-2 aero-glass rounded-2xl p-1.5 z-30 animate-in fade-in">
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onTriggerUpload();
                  onCloseMobile?.();
                }}
                className="w-full flex items-center gap-3 px-3 py-2.5 text-sm text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
              >
                <Upload className="w-4 h-4 text-sky-300" />
                <span>Upload files</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onNewFolder();
                  onCloseMobile?.();
                }}
                className="w-full flex items-center gap-3 px-3 py-2.5 text-sm text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
              >
                <FolderPlus className="w-4 h-4 text-teal-300" />
                <span>New folder</span>
              </button>
            </div>
          )}
        </div>

        {/* Primary Nav */}
        <nav className="space-y-1">
          {navItems.map(({ id, label, icon: Icon }) => {
            const active = activeView === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  onSelectView(id);
                  onCloseMobile?.();
                }}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition ${
                  active
                    ? "bg-sky-500/15 text-sky-200 border border-sky-400/25 shadow-inner"
                    : "text-slate-300 hover:bg-white/5 hover:text-white border border-transparent"
                }`}
              >
                <Icon className={`w-4 h-4 ${active ? "text-sky-300" : "text-slate-400"}`} />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Storage Summary Card */}
      <div className="aero-surface rounded-2xl p-4 mt-6">
        <div className="flex items-center justify-between text-xs mb-2">
          <span className="font-medium text-slate-300">Vault Storage</span>
          <span className="text-sky-300 font-medium">{formatBytes(totalBytes)}</span>
        </div>

        <div className="h-2 rounded-full bg-slate-900/90 border border-white/5 overflow-hidden flex">
          {totalBytes > 0 ? (
            segments.map(
              (seg) =>
                seg.bytes > 0 && (
                  <div
                    key={seg.key}
                    style={{ width: `${Math.max(3, (seg.bytes / totalBytes) * 100)}%` }}
                    className={`${seg.color} h-full`}
                    title={`${seg.label}: ${formatBytes(seg.bytes)}`}
                  />
                )
            )
          ) : (
            <div className="w-full h-full bg-slate-800/60" />
          )}
        </div>

        <div className="mt-3 flex items-center justify-between text-[11px] text-slate-400">
          <span>{stats?.total_files || 0} files</span>
          <span>{stats?.total_folders || 0} folders</span>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden lg:block w-64 shrink-0 border-r border-white/[0.06] bg-obsidian-900/55 backdrop-blur-xl">
        {sidebarBody}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={onCloseMobile}
          />
          <aside className="relative w-72 max-w-[85vw] h-full aero-glass z-10">
            {sidebarBody}
          </aside>
        </div>
      )}
    </>
  );
}
