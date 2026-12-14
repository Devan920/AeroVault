import React, { useEffect, useState } from "react";
import {
  Download,
  Eye,
  FolderInput,
  FolderOpen,
  MoreVertical,
  Pencil,
  Trash2,
  UploadCloud,
} from "lucide-react";
import FileIcon, { FolderBadge } from "./FileIcon";
import { formatBytes, formatDate, getReadableType } from "../utils/format";

function ItemContextMenu({ menu, onClose, actions }) {
  useEffect(() => {
    const close = () => onClose();
    window.addEventListener("click", close);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [onClose]);

  if (!menu) return null;
  const { item, kind, x, y } = menu;
  const clampedX = Math.min(x, window.innerWidth - 210);
  const clampedY = Math.min(y, window.innerHeight - 230);

  return (
    <div
      style={{ top: clampedY, left: clampedX }}
      onClick={(e) => e.stopPropagation()}
      className="fixed z-50 w-48 aero-glass rounded-2xl p-1.5 shadow-2xl"
    >
      {kind === "folder" ? (
        <button
          type="button"
          onClick={() => {
            actions.onOpenFolder(item.id);
            onClose();
          }}
          className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
        >
          <FolderOpen className="w-4 h-4 text-sky-300" />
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
            className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
          >
            <Eye className="w-4 h-4 text-sky-300" />
            <span>Preview</span>
          </button>
          <button
            type="button"
            onClick={() => {
              actions.onDownloadFile(item);
              onClose();
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
          >
            <Download className="w-4 h-4 text-teal-300" />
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
        className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
      >
        <Pencil className="w-4 h-4 text-slate-300" />
        <span>Rename</span>
      </button>

      <button
        type="button"
        onClick={() => {
          actions.onMove(kind, item);
          onClose();
        }}
        className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-white/10 rounded-xl transition text-left"
      >
        <FolderInput className="w-4 h-4 text-slate-300" />
        <span>Move to...</span>
      </button>

      <div className="my-1 border-t border-white/10" />

      <button
        type="button"
        onClick={() => {
          actions.onDelete(kind, item);
          onClose();
        }}
        className="w-full flex items-center gap-2.5 px-3 py-2 text-xs font-medium text-rose-300 hover:bg-rose-500/15 rounded-xl transition text-left"
      >
        <Trash2 className="w-4 h-4" />
        <span>Delete</span>
      </button>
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
}) {
  const [contextMenu, setContextMenu] = useState(null);

  const openMenuAt = (e, kind, item) => {
    e.preventDefault();
    e.stopPropagation();
    setContextMenu({
      kind,
      item,
      x: e.clientX,
      y: e.clientY,
    });
  };

  const openMenuFromButton = (e, kind, item) => {
    e.stopPropagation();
    const rect = e.currentTarget.getBoundingClientRect();
    setContextMenu({
      kind,
      item,
      x: rect.right - 180,
      y: rect.bottom + 6,
    });
  };

  if (loading) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5">
        {Array.from({ length: 8 }).map((_, i) => (
          <div
            key={i}
            className="h-24 rounded-2xl aero-surface animate-pulse bg-slate-800/35"
          />
        ))}
      </div>
    );
  }

  if (folders.length === 0 && files.length === 0) {
    return (
      <div className="aero-surface rounded-3xl p-12 text-center flex flex-col items-center justify-center min-h-[340px]">
        <div className="w-16 h-16 rounded-2xl bg-sky-500/10 border border-sky-400/20 flex items-center justify-center mb-4">
          <UploadCloud className="w-8 h-8 text-sky-300" />
        </div>
        <h3 className="text-base font-semibold text-white">
          {isSearching ? "No matching files or folders" : `${currentFolderName || "My Drive"} is empty`}
        </h3>
        <p className="text-sm text-slate-400 max-w-sm mt-1.5">
          {isSearching
            ? "Try a different search term or clear your category filter."
            : "Drag and drop files anywhere onto this window, or use the Upload button to get started."}
        </p>
        {!isSearching && (
          <button
            type="button"
            onClick={onTriggerUpload}
            className="mt-5 aero-pill-btn text-white text-xs font-medium px-4 py-2.5 rounded-xl"
          >
            Select files to upload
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
        <div className="aero-surface rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-white/[0.06] text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="py-3 px-4 font-medium">Name</th>
                  <th className="py-3 px-4 font-medium hidden md:table-cell">Type</th>
                  <th className="py-3 px-4 font-medium hidden sm:table-cell">Size</th>
                  <th className="py-3 px-4 font-medium hidden lg:table-cell">Modified</th>
                  <th className="py-3 px-4 font-medium text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.04] text-sm">
                {folders.map((folder) => (
                  <tr
                    key={folder.id}
                    onClick={() => onOpenFolder(folder.id)}
                    onContextMenu={(e) => openMenuAt(e, "folder", folder)}
                    className="group hover:bg-white/[0.04] cursor-pointer transition"
                  >
                    <td className="py-2.5 px-4">
                      <div className="flex items-center gap-3 min-w-0">
                        <FolderBadge size="sm" />
                        <div className="min-w-0">
                          <div className="font-medium text-slate-100 truncate">
                            {folder.name}
                          </div>
                          {folder.folder_path && (
                            <div className="text-[11px] text-slate-500 truncate">
                              {folder.folder_path}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="py-2.5 px-4 text-xs text-slate-400 hidden md:table-cell">
                      Folder ({folder.item_count} {folder.item_count === 1 ? "item" : "items"})
                    </td>
                    <td className="py-2.5 px-4 text-xs text-slate-400 hidden sm:table-cell">—</td>
                    <td className="py-2.5 px-4 text-xs text-slate-400 hidden lg:table-cell">
                      {formatDate(folder.updated_at)}
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        type="button"
                        onClick={(e) => openMenuFromButton(e, "folder", folder)}
                        aria-label={`Actions for ${folder.name}`}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
                      >
                        <MoreVertical className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}

                {files.map((file) => (
                  <tr
                    key={file.id}
                    onClick={() => onPreviewFile(file)}
                    onContextMenu={(e) => openMenuAt(e, "file", file)}
                    className="group hover:bg-white/[0.04] cursor-pointer transition"
                  >
                    <td className="py-2.5 px-4">
                      <div className="flex items-center gap-3 min-w-0">
                        <FileIcon
                          previewKind={file.preview_kind}
                          filename={file.name}
                          size="sm"
                        />
                        <div className="min-w-0">
                          <div className="font-medium text-slate-100 truncate">
                            {file.name}
                          </div>
                          {file.folder_path && (
                            <div className="text-[11px] text-slate-500 truncate">
                              {file.folder_path}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="py-2.5 px-4 text-xs text-slate-400 hidden md:table-cell">
                      {getReadableType(file.preview_kind, file.name)}
                    </td>
                    <td className="py-2.5 px-4 text-xs text-slate-300 hidden sm:table-cell font-mono">
                      {formatBytes(file.size)}
                    </td>
                    <td className="py-2.5 px-4 text-xs text-slate-400 hidden lg:table-cell">
                      {formatDate(file.updated_at)}
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDownloadFile(file);
                          }}
                          title="Download"
                          className="p-1.5 rounded-lg text-slate-400 hover:text-sky-300 hover:bg-white/10 opacity-0 group-hover:opacity-100 transition"
                        >
                          <Download className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => openMenuFromButton(e, "file", file)}
                          aria-label={`Actions for ${file.name}`}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
                        >
                          <MoreVertical className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <ItemContextMenu
          menu={contextMenu}
          onClose={() => setContextMenu(null)}
          actions={actions}
        />
      </>
    );
  }

  return (
    <>
      <div className="space-y-7">
        {folders.length > 0 && (
          <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3 px-1">
              Folders
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5">
              {folders.map((folder) => (
                <div
                  key={folder.id}
                  onClick={() => onOpenFolder(folder.id)}
                  onContextMenu={(e) => openMenuAt(e, "folder", folder)}
                  className="group aero-surface hover:bg-slate-800/75 hover:border-sky-400/25 rounded-2xl p-3.5 flex items-center justify-between gap-3 cursor-pointer transition"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <FolderBadge />
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-100 truncate">
                        {folder.name}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate mt-0.5">
                        {folder.folder_path ||
                          `${folder.item_count} ${folder.item_count === 1 ? "item" : "items"}`}
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={(e) => openMenuFromButton(e, "folder", folder)}
                    aria-label={`Actions for ${folder.name}`}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 opacity-80 group-hover:opacity-100 transition shrink-0"
                  >
                    <MoreVertical className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {files.length > 0 && (
          <section>
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3 px-1">
              Files
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5">
              {files.map((file) => (
                <div
                  key={file.id}
                  onClick={() => onPreviewFile(file)}
                  onContextMenu={(e) => openMenuAt(e, "file", file)}
                  className="group aero-surface hover:bg-slate-800/75 hover:border-sky-400/25 rounded-2xl p-4 flex flex-col justify-between gap-4 cursor-pointer transition"
                >
                  <div className="flex items-start justify-between gap-2">
                    <FileIcon previewKind={file.preview_kind} filename={file.name} />
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDownloadFile(file);
                        }}
                        title="Download"
                        className="p-1.5 rounded-lg text-slate-400 hover:text-sky-300 hover:bg-white/10 opacity-0 group-hover:opacity-100 transition"
                      >
                        <Download className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => openMenuFromButton(e, "file", file)}
                        aria-label={`Actions for ${file.name}`}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
                      >
                        <MoreVertical className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  <div className="min-w-0">
                    <div className="text-sm font-medium text-slate-100 truncate" title={file.name}>
                      {file.name}
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 mt-1">
                      <span>{formatBytes(file.size)}</span>
                      <span>{formatDate(file.updated_at)}</span>
                    </div>
                    {file.folder_path && (
                      <div className="text-[11px] text-slate-500 truncate mt-1">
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

      <ItemContextMenu
        menu={contextMenu}
        onClose={() => setContextMenu(null)}
        actions={actions}
      />
    </>
  );
}
