import React, { useEffect, useState } from "react";
import {
  Download,
  Eye,
  FolderInput,
  FolderOpen,
  MoreVertical,
  Pencil,
  Trash2,
  Upload,
} from "lucide-react";
import FileIcon, {
  FileGridPreview,
  FileThumbnailBadge,
  FolderBadge,
} from "./FileIcon";
import { formatBytes, formatDate, getReadableType } from "../utils/format";
import { triggerHaptic } from "../utils/haptics";

function ItemActionMenu({ menu, onClose, actions }) {
  useEffect(() => {
    if (!menu) return;
    const close = () => onClose();
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [menu, onClose]);

  if (!menu) return null;
  const { item, kind, x, y, mobile } = menu;

  const menuBody = (
    <>
      {kind === "folder" ? (
        <button
          type="button"
          onClick={() => {
            actions.onOpenFolder(item.id);
            onClose();
          }}
          className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-ink hover:bg-surfaceHover rounded-lg transition-colors text-left"
        >
          <FolderOpen className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
          <span>Open</span>
        </button>
      ) : (
        <>
          <button
            type="button"
            onClick={() => {
              actions.onPreviewFile(item);
              onClose();
            }}
            className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-ink hover:bg-surfaceHover rounded-lg transition-colors text-left"
          >
            <Eye className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
            <span>Preview</span>
          </button>
          <button
            type="button"
            onClick={() => {
              actions.onDownloadFile(item);
              onClose();
            }}
            className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-ink hover:bg-surfaceHover rounded-lg transition-colors text-left"
          >
            <Download className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
            <span>Download</span>
          </button>
        </>
      )}

      <button
        type="button"
        onClick={() => {
          actions.onRename(kind, item);
          onClose();
        }}
        className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-ink hover:bg-surfaceHover rounded-lg transition-colors text-left"
      >
        <Pencil className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
        <span>Rename</span>
      </button>

      <button
        type="button"
        onClick={() => {
          actions.onMove(kind, item);
          onClose();
        }}
        className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-ink hover:bg-surfaceHover rounded-lg transition-colors text-left"
      >
        <FolderInput className="w-4 h-4 text-inkMuted shrink-0" strokeWidth={1.5} />
        <span>Move</span>
      </button>

      <div className="my-1 border-t border-hairline" />

      <button
        type="button"
        onClick={() => {
          actions.onDelete(kind, item);
          onClose();
        }}
        className="w-full min-h-[44px] flex items-center gap-3 px-3.5 py-2.5 text-sm text-[#F28B82] hover:bg-[#E5534B]/10 rounded-lg transition-colors text-left"
      >
        <Trash2 className="w-4 h-4 shrink-0" strokeWidth={1.5} />
        <span>Delete</span>
      </button>
    </>
  );

  if (mobile) {
    return (
      <div
        onClick={onClose}
        className="av-backdrop-enter fixed inset-0 z-50 bg-black/75 flex items-end justify-center"
      >
        <div
          onClick={(e) => e.stopPropagation()}
          className="av-sheet-enter w-full bg-surface border-t border-hairline rounded-t-2xl p-3 pb-[calc(14px+env(safe-area-inset-bottom))]"
        >
          <div className="px-3 py-2 mb-1 border-b border-hairline flex items-center gap-2.5 min-w-0">
            {kind === "folder" ? (
              <FolderBadge size="sm" />
            ) : (
              <FileIcon previewKind={item.preview_kind} filename={item.name} size="sm" />
            )}
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium text-ink truncate">{item.name}</div>
              <div className="text-xs text-inkMuted truncate">
                {kind === "folder"
                  ? `${item.item_count} ${item.item_count === 1 ? "item" : "items"}`
                  : formatBytes(item.size)}
              </div>
            </div>
          </div>

          <div className="space-y-0.5">{menuBody}</div>
        </div>
      </div>
    );
  }

  const clampedX = Math.max(8, Math.min(x, window.innerWidth - 208));
  const clampedY = Math.max(8, Math.min(y, window.innerHeight - 250));

  return (
    <div
      style={{ top: clampedY, left: clampedX }}
      onClick={(e) => e.stopPropagation()}
      className="av-modal-enter fixed z-50 w-48 bg-surfaceModal border border-hairline rounded-lg p-1 shadow-2xl"
    >
      {menuBody}
    </div>
  );
}

export default function FileBrowser({
  folders,
  files,
  viewMode,
  loading,
  isSearching,
  currentFolderName,
  onOpenFolder,
  onPreviewFile,
  onDownloadFile,
  onRename,
  onMove,
  onDelete,
  onTriggerUpload,
  closeMenuSignal = 0,
  onActionMenuOpenChange,
}) {
  const [actionMenu, setActionMenu] = useState(null);

  useEffect(() => {
    onActionMenuOpenChange?.(Boolean(actionMenu));
  }, [actionMenu, onActionMenuOpenChange]);

  useEffect(() => {
    if (closeMenuSignal > 0) {
      setActionMenu(null);
    }
  }, [closeMenuSignal]);

  const openMenuAt = (e, kind, item) => {
    e.preventDefault();
    e.stopPropagation();
    triggerHaptic("light");
    const isMobile = window.innerWidth < 768;
    setActionMenu({
      kind,
      item,
      x: e.clientX,
      y: e.clientY,
      mobile: isMobile,
    });
  };

  const openMenuFromButton = (e, kind, item) => {
    e.stopPropagation();
    triggerHaptic("light");
    const rect = e.currentTarget.getBoundingClientRect();
    const isMobile = window.innerWidth < 768;
    setActionMenu({
      kind,
      item,
      x: rect.right - 192,
      y: rect.bottom + 4,
      mobile: isMobile,
    });
  };

  if (loading) {
    if (viewMode === "grid") {
      return (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5">
          {Array.from({ length: 8 }).map((_, i) => (
            <div
              key={i}
              className="rounded-lg border border-hairline bg-surface p-3 space-y-3"
            >
              <div className="flex items-center justify-between">
                <div className="w-8 h-8 rounded-lg av-skeleton" />
                <div className="w-5 h-5 rounded av-skeleton" />
              </div>
              <div className="space-y-1.5">
                <div className="h-3.5 w-3/4 rounded av-skeleton" />
                <div className="h-3 w-1/2 rounded av-skeleton" />
              </div>
            </div>
          ))}
        </div>
      );
    }

    return (
      <div className="bg-surface border border-hairline rounded-lg overflow-hidden divide-y divide-hairline">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="px-3 md:px-3.5 py-2.5 min-h-[56px] flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg av-skeleton shrink-0" />
            <div className="flex-1 min-w-0 space-y-2">
              <div className="h-3.5 w-2/5 max-w-[180px] rounded av-skeleton" />
              <div className="h-3 w-1/4 max-w-[110px] rounded av-skeleton" />
            </div>
            <div className="w-6 h-6 rounded av-skeleton shrink-0" />
          </div>
        ))}
      </div>
    );
  }

  if (folders.length === 0 && files.length === 0) {
    return (
      <div className="bg-surface border border-hairline rounded-xl px-6 py-12 text-center flex flex-col items-center justify-center min-h-[280px]">
        <div className="w-11 h-11 rounded-lg bg-surfaceHover border border-hairline flex items-center justify-center mb-3.5">
          <Upload className="w-5 h-5 text-inkMuted" strokeWidth={1.5} />
        </div>
        <h3 className="text-sm font-semibold text-ink w-full max-w-full break-words [overflow-wrap:anywhere]">
          {isSearching
            ? "No matching files or folders"
            : `${currentFolderName || "My Drive"} is empty`}
        </h3>
        <p className="text-xs text-inkMuted max-w-xs mt-1.5 leading-relaxed">
          {isSearching
            ? "Try another search term or change the file filter."
            : "Upload files or create a folder to organize your storage."}
        </p>
        {!isSearching && (
          <button
            type="button"
            onClick={() => {
              triggerHaptic("medium");
              onTriggerUpload();
            }}
            className="av-pressable mt-4 h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg"
          >
            Upload files
          </button>
        )}
      </div>
    );
  }

  const actions = {
    onOpenFolder,
    onPreviewFile,
    onDownloadFile,
    onRename,
    onMove,
    onDelete,
  };

  if (viewMode === "list") {
    return (
      <>
        <div className="bg-surface border border-hairline rounded-lg overflow-hidden w-full max-w-full">
          {/* Desktop column headers */}
          <div className="hidden md:grid md:grid-cols-[minmax(0,1fr)_140px_100px_110px_88px] items-center px-3.5 h-9 border-b border-hairline text-[11px] font-medium uppercase tracking-wider text-inkSubtle">
            <span>Name</span>
            <span>Type</span>
            <span>Size</span>
            <span>Modified</span>
            <span className="text-right">Actions</span>
          </div>

          <div className="divide-y divide-hairline">
            {folders.map((folder) => (
              <div
                key={folder.id}
                role="button"
                tabIndex={0}
                onClick={() => {
                  triggerHaptic("light");
                  onOpenFolder(folder.id);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") onOpenFolder(folder.id);
                }}
                onContextMenu={(e) => openMenuAt(e, "folder", folder)}
                className="av-pressable flex md:grid md:grid-cols-[minmax(0,1fr)_140px_100px_110px_88px] items-center justify-between gap-2.5 px-3 md:px-3.5 py-2 min-h-[56px] hover:bg-surfaceHover cursor-pointer w-full max-w-full"
              >
                <div className="flex items-center gap-3 min-w-0 flex-1">
                  <FolderBadge size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-ink truncate">
                      {folder.name}
                    </div>
                    <div className="text-xs text-inkMuted truncate md:hidden">
                      {folder.folder_path ||
                        `${folder.item_count} ${folder.item_count === 1 ? "item" : "items"}`}
                    </div>
                  </div>
                </div>

                <span className="hidden md:block text-xs text-inkMuted truncate">
                  Folder ({folder.item_count})
                </span>
                <span className="hidden md:block text-xs text-inkSubtle">—</span>
                <span className="hidden md:block text-xs text-inkMuted truncate">
                  {formatDate(folder.updated_at)}
                </span>

                <div className="flex items-center justify-end shrink-0">
                  <button
                    type="button"
                    onClick={(e) => openMenuFromButton(e, "folder", folder)}
                    aria-label={`Actions for ${folder.name}`}
                    className="w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-canvas/60 transition-colors shrink-0"
                  >
                    <MoreVertical className="w-4 h-4" strokeWidth={1.5} />
                  </button>
                </div>
              </div>
            ))}

            {files.map((file) => (
              <div
                key={file.id}
                role="button"
                tabIndex={0}
                onClick={() => {
                  triggerHaptic("light");
                  onPreviewFile(file);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") onPreviewFile(file);
                }}
                onContextMenu={(e) => openMenuAt(e, "file", file)}
                className="av-pressable group flex md:grid md:grid-cols-[minmax(0,1fr)_140px_100px_110px_88px] items-center justify-between gap-2.5 px-3 md:px-3.5 py-2 min-h-[56px] hover:bg-surfaceHover cursor-pointer w-full max-w-full"
              >
                <div className="flex items-center gap-3 min-w-0 flex-1">
                  <FileThumbnailBadge file={file} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-ink truncate">
                      {file.name}
                    </div>
                    <div className="text-xs text-inkMuted truncate md:hidden">
                      {formatBytes(file.size)} · {formatDate(file.updated_at)}
                    </div>
                  </div>
                </div>

                <span className="hidden md:block text-xs text-inkMuted truncate">
                  {getReadableType(file.preview_kind, file.name)}
                </span>
                <span className="hidden md:block text-xs text-inkMuted font-mono truncate">
                  {formatBytes(file.size)}
                </span>
                <span className="hidden md:block text-xs text-inkMuted truncate">
                  {formatDate(file.updated_at)}
                </span>

                <div className="flex items-center justify-end gap-0.5 shrink-0">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDownloadFile(file);
                    }}
                    title="Download"
                    aria-label={`Download ${file.name}`}
                    className="hidden md:flex w-9 h-9 items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-canvas/60 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
                  >
                    <Download className="w-4 h-4" strokeWidth={1.5} />
                  </button>
                  <button
                    type="button"
                    onClick={(e) => openMenuFromButton(e, "file", file)}
                    aria-label={`Actions for ${file.name}`}
                    className="w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-canvas/60 transition-colors shrink-0"
                  >
                    <MoreVertical className="w-4 h-4" strokeWidth={1.5} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <ItemActionMenu
          menu={actionMenu}
          onClose={() => setActionMenu(null)}
          actions={actions}
        />
      </>
    );
  }

  return (
    <>
      <div className="space-y-6 w-full max-w-full">
        {folders.length > 0 && (
          <section>
            <h2 className="text-xs font-medium uppercase tracking-wider text-inkSubtle mb-2.5 px-0.5">
              Folders
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5">
              {folders.map((folder) => (
                <div
                  key={folder.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    triggerHaptic("light");
                    onOpenFolder(folder.id);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") onOpenFolder(folder.id);
                  }}
                  onContextMenu={(e) => openMenuAt(e, "folder", folder)}
                  className="av-pressable bg-surface hover:bg-surfaceHover border border-hairline rounded-lg p-2.5 pl-3 flex items-center justify-between gap-2 cursor-pointer min-w-0"
                >
                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                    <FolderBadge size="sm" />
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium text-ink truncate">
                        {folder.name}
                      </div>
                      <div className="text-xs text-inkMuted truncate">
                        {folder.folder_path ||
                          `${folder.item_count} ${folder.item_count === 1 ? "item" : "items"}`}
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={(e) => openMenuFromButton(e, "folder", folder)}
                    aria-label={`Actions for ${folder.name}`}
                    className="w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-canvas/60 transition-colors shrink-0"
                  >
                    <MoreVertical className="w-4 h-4" strokeWidth={1.5} />
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {files.length > 0 && (
          <section>
            <h2 className="text-xs font-medium uppercase tracking-wider text-inkSubtle mb-2.5 px-0.5">
              Files
            </h2>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5">
              {files.map((file) => (
                <div
                  key={file.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    triggerHaptic("light");
                    onPreviewFile(file);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") onPreviewFile(file);
                  }}
                  onContextMenu={(e) => openMenuAt(e, "file", file)}
                  className="av-pressable group bg-surface hover:bg-surfaceHover border border-hairline rounded-lg p-3 flex flex-col justify-between gap-3 cursor-pointer min-w-0"
                >
                  <div className="flex items-start justify-between gap-1 min-w-0">
                    <FileThumbnailBadge file={file} size="sm" />
                    <button
                      type="button"
                      onClick={(e) => openMenuFromButton(e, "file", file)}
                      aria-label={`Actions for ${file.name}`}
                      className="w-10 h-10 -mt-1 -mr-1.5 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-canvas/60 transition-colors shrink-0"
                    >
                      <MoreVertical className="w-4 h-4" strokeWidth={1.5} />
                    </button>
                  </div>

                  <FileGridPreview file={file} />

                  <div className="min-w-0">
                    <div className="text-sm font-medium text-ink truncate" title={file.name}>
                      {file.name}
                    </div>
                    <div className="text-xs text-inkMuted truncate mt-0.5">
                      {formatBytes(file.size)} · {formatDate(file.updated_at)}
                    </div>
                    {file.folder_path && (
                      <div className="text-[11px] text-inkSubtle truncate mt-0.5">
                        {file.folder_path}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>

      <ItemActionMenu
        menu={actionMenu}
        onClose={() => setActionMenu(null)}
        actions={actions}
      />
    </>
  );
}
