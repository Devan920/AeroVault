import React, { useEffect, useState } from "react";
import { Folder, FolderPlus, HardDrive, Pencil, Trash2, X } from "lucide-react";
import { api } from "../api/client";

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
      className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md aero-glass rounded-3xl p-6 shadow-2xl"
      >
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-2.5">
            {Icon && (
              <div className="w-9 h-9 rounded-xl bg-sky-500/15 border border-sky-400/25 flex items-center justify-center">
                <Icon className="w-4 h-4 text-sky-300" />
              </div>
            )}
            <h3 className="text-base font-semibold text-white">{title}</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10"
          >
            <X className="w-4 h-4" />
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
      setError(err.message || "Could not create folder");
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
          placeholder="Untitled folder"
          autoFocus
          className="w-full bg-slate-950/65 border border-white/10 focus:border-sky-400/60 focus:ring-2 focus:ring-sky-400/20 rounded-xl px-3.5 py-2.5 text-sm text-white outline-none"
        />
        {error && <div className="text-xs text-rose-300">{error}</div>}
        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium rounded-xl text-slate-300 hover:bg-white/10 transition"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={!name.trim() || submitting}
            className="px-4 py-2 text-xs font-medium rounded-xl aero-pill-btn text-white disabled:opacity-50"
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
      setError(err.message || "Could not rename item");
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
          className="w-full bg-slate-950/65 border border-white/10 focus:border-sky-400/60 focus:ring-2 focus:ring-sky-400/20 rounded-xl px-3.5 py-2.5 text-sm text-white outline-none"
        />
        {error && <div className="text-xs text-rose-300">{error}</div>}
        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium rounded-xl text-slate-300 hover:bg-white/10 transition"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={!name.trim() || submitting}
            className="px-4 py-2 text-xs font-medium rounded-xl aero-pill-btn text-white disabled:opacity-50"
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
        if (active) setError(err.message || "Failed to load folders");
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
      setError(err.message || "Unable to move item");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalFrame title={`Move "${target.item.name}"`} icon={HardDrive} onClose={onClose}>
      <div className="space-y-3">
        <div className="flex items-center flex-wrap gap-1 text-xs text-slate-400">
          {breadcrumbs.map((b, idx) => (
            <React.Fragment key={b.id ?? `mroot-${idx}`}>
              {idx > 0 && <span>/</span>}
              <button
                type="button"
                onClick={() => setBrowseId(b.id)}
                className={`px-1.5 py-0.5 rounded hover:bg-white/10 ${
                  idx === breadcrumbs.length - 1 ? "text-sky-300 font-medium" : "text-slate-300"
                }`}
              >
                {b.name}
              </button>
            </React.Fragment>
          ))}
        </div>

        <div className="h-52 overflow-y-auto rounded-2xl bg-slate-950/60 border border-white/10 p-2 space-y-1">
          {loading ? (
            <div className="text-xs text-slate-400 p-4 text-center">Loading folders...</div>
          ) : folders.length === 0 ? (
            <div className="text-xs text-slate-500 p-4 text-center">
              No subfolders here. Click Move Here to place inside{" "}
              <span className="text-slate-300">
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
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-left text-xs text-slate-200 hover:bg-white/10 transition"
              >
                <Folder className="w-4 h-4 text-sky-300" />
                <span className="truncate">{folder.name}</span>
              </button>
            ))
          )}
        </div>

        {error && <div className="text-xs text-rose-300">{error}</div>}

        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium rounded-xl text-slate-300 hover:bg-white/10 transition"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleConfirmMove}
            disabled={submitting}
            className="px-4 py-2 text-xs font-medium rounded-xl aero-pill-btn text-white disabled:opacity-50"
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

  if (!target) return null;

  async function handleConfirm() {
    setSubmitting(true);
    try {
      await onDelete(target.kind, target.item.id);
      onClose();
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
      <p className="text-sm text-slate-300 leading-relaxed">
        Are you sure you want to permanently delete{" "}
        <span className="font-semibold text-white">“{target.item.name}”</span>?
        {target.kind === "folder" &&
          " All nested folders and files inside it will also be deleted."}
      </p>

      <div className="flex justify-end gap-2 mt-6">
        <button
          type="button"
          onClick={onClose}
          className="px-4 py-2 text-xs font-medium rounded-xl text-slate-300 hover:bg-white/10 transition"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={handleConfirm}
          disabled={submitting}
          className="px-4 py-2 text-xs font-medium rounded-xl bg-rose-500/85 hover:bg-rose-500 text-white transition disabled:opacity-50"
        >
          {submitting ? "Deleting..." : "Delete"}
        </button>
      </div>
    </ModalFrame>
  );
}
