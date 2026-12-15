import React, { useEffect, useState } from "react";
import {
  Cloud,
  Download,
  Folder,
  FolderPlus,
  HardDrive,
  Pencil,
  Trash2,
  X,
} from "lucide-react";
import { api, formatErrorMessage } from "../api/client";
import { formatBytes } from "../utils/format";
import { triggerHaptic } from "../utils/haptics";

function ModalFrame({ title, icon: Icon, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      onClick={onClose}
      className="av-backdrop-enter fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="av-modal-enter w-full max-w-md bg-surfaceModal border border-hairline rounded-xl p-5 shadow-2xl"
      >
        <div className="flex items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2.5 min-w-0">
            {Icon && (
              <div className="w-8 h-8 rounded-lg bg-surfaceHover border border-hairline flex items-center justify-center shrink-0">
                <Icon className="w-4 h-4 text-inkMuted" strokeWidth={1.5} />
              </div>
            )}
            <h3 className="text-sm font-semibold text-ink truncate">{title}</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="w-10 h-10 -mr-1.5 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors duration-150 shrink-0"
          >
            <X className="w-4 h-4" strokeWidth={1.5} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function NewFolderModal({ open, onClose, onCreate }) {
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setName("");
      setError("");
    }
  }, [open]);

  if (!open) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    if (!name.trim() || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await onCreate(name.trim());
      onClose();
    } catch (err) {
      setError(formatErrorMessage(err, "Could not create folder"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalFrame title="New folder" icon={FolderPlus} onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-4">
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Folder name"
          autoFocus
          className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg px-3.5 text-base sm:text-sm text-ink placeholder:text-inkSubtle outline-none"
        />
        {error && <div className="text-xs text-[#F28B82]">{error}</div>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[40px] px-4 text-xs font-medium rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={!name.trim() || submitting}
            onClick={() => triggerHaptic("medium")}
            className="av-pressable min-h-[40px] px-4 text-xs font-medium rounded-lg bg-accent hover:bg-accentHover text-white disabled:opacity-50"
          >
            {submitting ? "Creating..." : "Create"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}

export function RenameModal({ target, onClose, onRename }) {
  const [name, setName] = useState(target?.item?.name || "");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (target) {
      setName(target.item.name);
      setError("");
    }
  }, [target]);

  if (!target) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    if (!name.trim() || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await onRename(target.kind, target.item.id, name.trim());
      onClose();
    } catch (err) {
      setError(formatErrorMessage(err, "Could not rename item"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalFrame
      title={`Rename ${target.kind === "folder" ? "folder" : "file"}`}
      icon={Pencil}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoFocus
          className="w-full h-11 bg-canvas border border-hairline focus:border-accent rounded-lg px-3.5 text-base sm:text-sm text-ink outline-none"
        />
        {error && <div className="text-xs text-[#F28B82]">{error}</div>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[40px] px-4 text-xs font-medium rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={!name.trim() || submitting}
            className="min-h-[40px] px-4 text-xs font-medium rounded-lg bg-accent hover:bg-accentHover text-white transition-colors disabled:opacity-50"
          >
            {submitting ? "Saving..." : "Save"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}

export function MoveModal({ target, onClose, onMove }) {
  const [browseId, setBrowseId] = useState(null);
  const [breadcrumbs, setBreadcrumbs] = useState([{ id: null, name: "My Drive" }]);
  const [folders, setFolders] = useState([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!target) return;
    setBrowseId(null);
    setError("");
  }, [target]);

  useEffect(() => {
    if (!target) return;
    let active = true;
    setLoading(true);
    api
      .listDrive({ folderId: browseId, view: "browse" })
      .then((res) => {
        if (!active) return;
        setBreadcrumbs(res.breadcrumbs);
        const filtered =
          target.kind === "folder"
            ? res.folders.filter((f) => f.id !== target.item.id)
            : res.folders;
        setFolders(filtered);
      })
      .catch((err) => {
        if (active) setError(formatErrorMessage(err, "Failed to load folders"));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [target, browseId]);

  if (!target) return null;

  async function handleConfirmMove() {
    setSubmitting(true);
    setError("");
    try {
      await onMove(target.kind, target.item.id, browseId);
      onClose();
    } catch (err) {
      setError(formatErrorMessage(err, "Unable to move item"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalFrame title={`Move "${target.item.name}"`} icon={HardDrive} onClose={onClose}>
      <div className="space-y-3">
        <div className="flex items-center flex-wrap gap-1 text-xs text-inkMuted">
          {breadcrumbs.map((b, idx) => (
            <React.Fragment key={b.id ?? `mroot-${idx}`}>
              {idx > 0 && <span className="text-inkSubtle">/</span>}
              <button
                type="button"
                onClick={() => setBrowseId(b.id)}
                className={`px-1.5 py-1 rounded hover:bg-surfaceHover ${
                  idx === breadcrumbs.length - 1 ? "text-accent font-medium" : "text-inkMuted"
                }`}
              >
                {b.name}
              </button>
            </React.Fragment>
          ))}
        </div>

        <div className="h-52 overflow-y-auto rounded-lg bg-canvas border border-hairline p-1.5 space-y-0.5">
          {loading ? (
            <div className="text-xs text-inkMuted p-4 text-center">Loading folders...</div>
          ) : folders.length === 0 ? (
            <div className="text-xs text-inkMuted p-4 text-center">
              No subfolders here. Select Move here to place in{" "}
              <span className="text-ink">
                {breadcrumbs[breadcrumbs.length - 1]?.name || "My Drive"}
              </span>
              .
            </div>
          ) : (
            folders.map((folder) => (
              <button
                key={folder.id}
                type="button"
                onClick={() => setBrowseId(folder.id)}
                className="w-full min-h-[40px] flex items-center gap-2.5 px-3 py-2 rounded-md text-left text-xs text-ink hover:bg-surfaceHover transition-colors"
              >
                <Folder className="w-4 h-4 text-accent shrink-0" strokeWidth={1.65} />
                <span className="truncate">{folder.name}</span>
              </button>
            ))
          )}
        </div>

        {error && <div className="text-xs text-[#F28B82]">{error}</div>}

        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[40px] px-4 text-xs font-medium rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleConfirmMove}
            disabled={submitting}
            className="min-h-[40px] px-4 text-xs font-medium rounded-lg bg-accent hover:bg-accentHover text-white transition-colors disabled:opacity-50"
          >
            {submitting ? "Moving..." : "Move here"}
          </button>
        </div>
      </div>
    </ModalFrame>
  );
}

export function DeleteConfirmModal({ target, onClose, onDelete }) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (target) setError("");
  }, [target]);

  if (!target) return null;

  async function handleConfirm() {
    setSubmitting(true);
    setError("");
    try {
      await onDelete(target.kind, target.item.id);
      onClose();
    } catch (err) {
      setError(formatErrorMessage(err, "Could not delete item"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalFrame
      title={`Delete ${target.kind === "folder" ? "folder" : "file"}?`}
      icon={Trash2}
      onClose={onClose}
    >
      <p className="text-sm text-inkMuted leading-relaxed">
        Permanently delete <span className="font-medium text-ink">“{target.item.name}”</span>?
        {target.kind === "folder" && " All files and folders inside it will also be deleted."}
      </p>
      {error && <div className="text-xs text-[#F28B82] mt-3">{error}</div>}

      <div className="flex justify-end gap-2 mt-5">
        <button
          type="button"
          onClick={onClose}
          className="min-h-[40px] px-4 text-xs font-medium rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => {
            triggerHaptic("heavy");
            handleConfirm();
          }}
          disabled={submitting}
          className="av-pressable min-h-[40px] px-4 text-xs font-medium rounded-lg bg-[#E5534B] hover:bg-[#D14840] text-white disabled:opacity-50"
        >
          {submitting ? "Deleting..." : "Delete"}
        </button>
      </div>
    </ModalFrame>
  );
}

export function StorageModal({ open, stats, onClose, onRefresh }) {
  if (!open) return null;
  const totalBytes = stats?.total_bytes || 0;

  return (
    <ModalFrame title="Cloud Storage" icon={Cloud} onClose={onClose}>
      <div className="space-y-4">
        <div className="bg-canvas border border-hairline rounded-lg p-3.5">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-inkMuted">Used space</span>
            <span className="inline-flex items-center gap-1.5 text-xs text-inkMuted">
              <span className="w-1.5 h-1.5 rounded-full bg-[#34C759]" />
              Active
            </span>
          </div>
          <div className="text-lg font-semibold text-ink mb-2.5">
            {formatBytes(totalBytes)}
          </div>
          <div className="h-1.5 rounded-full bg-hairline overflow-hidden mb-2.5">
            <div
              style={{ width: totalBytes > 0 ? "100%" : "0%" }}
              className="h-full bg-accent rounded-full"
            />
          </div>
          <div className="flex items-center justify-between text-xs text-inkMuted">
            <span>{stats?.total_files || 0} files</span>
            <span>{stats?.total_folders || 0} folders</span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            triggerHaptic("light");
            onRefresh();
            onClose();
          }}
          className="av-pressable w-full min-h-[42px] px-3 text-xs font-medium rounded-lg bg-surface hover:bg-surfaceHover border border-hairline text-ink"
        >
          Refresh drive
        </button>

        <div className="pt-2 border-t border-hairline flex items-center justify-between text-[11px] text-inkSubtle">
          <span>AeroVault • Built by Devanarayanan</span>
          <span className="font-mono">v2.0.0</span>
        </div>
      </div>
    </ModalFrame>
  );
}

export function ApkUpdateModal({ updateInfo, onClose }) {
  if (!updateInfo) return null;

  return (
    <ModalFrame title="Update available" icon={Download} onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-inkMuted leading-relaxed">
          A newer version of the AeroVault Android app is available for download.
        </p>

        <div className="bg-canvas border border-hairline rounded-lg px-3.5 py-2.5 flex items-center justify-between text-xs">
          <span className="text-inkMuted">
            Installed{" "}
            <span className="font-mono text-ink">v{updateInfo.currentVersion}</span>
          </span>
          <span className="text-inkMuted">
            Latest{" "}
            <span className="font-mono text-accent">v{updateInfo.latestVersion}</span>
          </span>
        </div>

        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              triggerHaptic("light");
              onClose();
            }}
            className="av-pressable min-h-[40px] px-4 text-xs font-medium rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover"
          >
            Later
          </button>
          <a
            href={updateInfo.downloadUrl}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => {
              triggerHaptic("medium");
              onClose();
            }}
            className="av-pressable min-h-[40px] px-4 text-xs font-medium rounded-lg bg-accent hover:bg-accentHover text-white inline-flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" strokeWidth={1.5} />
            <span>Download APK</span>
          </a>
        </div>
      </div>
    </ModalFrame>
  );
}
