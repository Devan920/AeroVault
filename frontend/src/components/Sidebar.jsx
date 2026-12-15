import React, { useEffect, useRef, useState } from "react";
import {
  Clock,
  FolderPlus,
  HardDrive,
  Image as ImageIcon,
  Plus,
  Upload,
} from "lucide-react";
import { formatBytes } from "../utils/format";
import { triggerHaptic } from "../utils/haptics";
import AeroVaultLogo from "./AeroVaultLogo";

export default function Sidebar({
  activeView,
  onSelectView,
  onNewFolder,
  onTriggerUpload,
  onOpenAbout,
  stats,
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
    { id: "media", label: "Media", icon: ImageIcon },
  ];

  const totalBytes = stats?.total_bytes || 0;

  return (
    <aside className="hidden lg:flex lg:flex-col lg:justify-between w-64 shrink-0 border-r border-hairline bg-[#0F1115] p-3.5">
      <div>
        <button
          type="button"
          onClick={() => {
            triggerHaptic("light");
            onSelectView("browse");
          }}
          className="av-pressable w-full flex items-center gap-2.5 px-2 py-2 mb-5 text-left rounded-lg hover:bg-surfaceHover"
        >
          <div className="w-8 h-8 rounded-lg bg-surface border border-hairline flex items-center justify-center shrink-0">
            <AeroVaultLogo className="w-4 h-4 text-ink" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-semibold text-ink truncate">AeroVault</div>
            <div className="text-[11px] text-inkMuted truncate">Cloud Storage</div>
          </div>
        </button>

        <div className="relative mb-5" ref={menuRef}>
          <button
            type="button"
            onClick={() => {
              triggerHaptic("light");
              setMenuOpen((prev) => !prev);
            }}
            className="av-pressable w-full h-10 bg-accent hover:bg-accentHover text-white font-medium text-sm px-3.5 rounded-lg flex items-center justify-center gap-2"
          >
            <Plus className="w-4 h-4" strokeWidth={1.75} />
            <span>New</span>
          </button>

          {menuOpen && (
            <div className="av-modal-enter absolute left-0 right-0 mt-1.5 bg-surfaceModal border border-hairline rounded-lg p-1 shadow-xl z-30">
              <button
                type="button"
                onClick={() => {
                  triggerHaptic("medium");
                  setMenuOpen(false);
                  onTriggerUpload();
                }}
                className="av-pressable w-full min-h-[40px] flex items-center gap-2.5 px-3 py-2 text-sm text-ink hover:bg-surfaceHover rounded-md text-left"
              >
                <Upload className="w-4 h-4 text-inkMuted" strokeWidth={1.5} />
                <span>Upload files</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  triggerHaptic("light");
                  setMenuOpen(false);
                  onNewFolder();
                }}
                className="av-pressable w-full min-h-[40px] flex items-center gap-2.5 px-3 py-2 text-sm text-ink hover:bg-surfaceHover rounded-md text-left"
              >
                <FolderPlus className="w-4 h-4 text-inkMuted" strokeWidth={1.5} />
                <span>New folder</span>
              </button>
            </div>
          )}
        </div>

        <nav className="space-y-1">
          {navItems.map(({ id, label, icon: Icon }) => {
            const active = activeView === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  triggerHaptic("light");
                  onSelectView(id);
                }}
                className={`av-pressable w-full min-h-[40px] flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium ${
                  active
                    ? "bg-accent/15 text-ink border border-accent/30"
                    : "text-inkMuted hover:bg-surfaceHover hover:text-ink border border-transparent"
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${active ? "text-accent" : "text-inkMuted"}`}
                  strokeWidth={1.5}
                />
                <span className="truncate">{label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="space-y-2.5 mt-4">
        <button
          type="button"
          onClick={() => {
            triggerHaptic("light");
            onOpenAbout();
          }}
          className="av-pressable w-full text-left bg-surface hover:bg-surfaceHover border border-hairline rounded-lg p-3.5"
        >
          <div className="flex items-center justify-between gap-2 mb-2">
            <span className="text-xs font-medium text-ink">Cloud Storage</span>
            <span className="inline-flex items-center gap-1.5 text-[11px] text-inkMuted">
              <span className="w-1.5 h-1.5 rounded-full bg-[#34C759]" />
              Active
            </span>
          </div>

          <div className="text-sm font-semibold text-ink mb-2">{formatBytes(totalBytes)}</div>

          <div className="h-1.5 rounded-full bg-hairline overflow-hidden mb-2.5">
            <div
              style={{ width: totalBytes > 0 ? "100%" : "0%" }}
              className="h-full bg-accent rounded-full transition-all duration-300"
            />
          </div>

          <div className="flex items-center justify-between text-[11px] text-inkMuted">
            <span>{stats?.total_files || 0} files</span>
            <span>{stats?.total_folders || 0} folders</span>
          </div>
        </button>

        <div className="px-1.5 flex items-center justify-between gap-2 text-[11px] text-inkSubtle">
          <span className="whitespace-nowrap">AeroVault • Built by Devanarayanan</span>
          <span className="font-mono shrink-0">v2.0.0</span>
        </div>
      </div>
    </aside>
  );
}
