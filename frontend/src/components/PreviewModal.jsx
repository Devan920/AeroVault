import React, { useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Music2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api } from "../api/client";
import FileIcon from "./FileIcon";
import { formatBytes, getReadableType } from "../utils/format";

export default function PreviewModal({ file, files, onSelectFile, onClose, onDownload }) {
  const [zoomed, setZoomed] = useState(false);
  const [textContent, setTextContent] = useState("");
  const [textLoading, setTextLoading] = useState(false);
  const [textError, setTextError] = useState("");
  const [copied, setCopied] = useState(false);

  const currentIndex = file ? files.findIndex((f) => f.id === file.id) : -1;
  const hasPrev = currentIndex > 0;
  const hasNext = currentIndex >= 0 && currentIndex < files.length - 1;

  useEffect(() => {
    setZoomed(false);
    setTextContent("");
    setTextError("");
    setCopied(false);

    if (!file) return;
    if (file.preview_kind === "text" && file.size <= 1024 * 1024) {
      let active = true;
      setTextLoading(true);
      api
        .fetchTextPreview(file.id)
        .then((content) => {
          if (active) setTextContent(content);
        })
        .catch((err) => {
          if (active) setTextError(err.message || "Could not load text preview");
        })
        .finally(() => {
          if (active) setTextLoading(false);
        });
      return () => {
        active = false;
      };
    }
  }, [file]);

  useEffect(() => {
    if (!file) return;
    function handleKey(e) {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft" && hasPrev) onSelectFile(files[currentIndex - 1]);
      if (e.key === "ArrowRight" && hasNext) onSelectFile(files[currentIndex + 1]);
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [file, hasPrev, hasNext, currentIndex, files, onSelectFile, onClose]);

  if (!file) return null;

  const streamUrl = api.getContentUrl(file.id, false);

  const handleCopyText = async () => {
    try {
      await navigator.clipboard.writeText(textContent);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-obsidian-950/90 backdrop-blur-xl flex flex-col"
      onClick={onClose}
    >
      {/* Top Bar */}
      <div
        onClick={(e) => e.stopPropagation()}
        className="px-4 lg:px-6 py-3.5 border-b border-white/10 bg-slate-950/60 flex items-center justify-between gap-4"
      >
        <div className="flex items-center gap-3 min-w-0">
          <FileIcon previewKind={file.preview_kind} filename={file.name} size="sm" />
          <div className="min-w-0">
            <div className="text-sm font-semibold text-white truncate">{file.name}</div>
            <div className="text-xs text-slate-400">
              {getReadableType(file.preview_kind, file.name)} • {formatBytes(file.size)}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {file.preview_kind === "image" && (
            <button
              type="button"
              onClick={() => setZoomed((z) => !z)}
              className="p-2 rounded-xl aero-surface text-slate-300 hover:text-white transition"
              title={zoomed ? "Fit to screen" : "Zoom"}
            >
              {zoomed ? <ZoomOut className="w-4 h-4" /> : <ZoomIn className="w-4 h-4" />}
            </button>
          )}
          <button
            type="button"
            onClick={() => onDownload(file)}
            className="flex items-center gap-1.5 text-xs font-medium px-3.5 py-2 rounded-xl aero-pill-btn text-white"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close preview"
            className="p-2 rounded-xl aero-surface text-slate-300 hover:text-white transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Main Content Stage */}
      <div className="flex-1 relative flex items-center justify-center p-4 lg:p-8 overflow-hidden">
        {hasPrev && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onSelectFile(files[currentIndex - 1]);
            }}
            aria-label="Previous file"
            className="absolute left-4 z-10 p-3 rounded-full aero-glass text-slate-200 hover:text-white hover:scale-105 transition"
          >
            <ChevronLeft className="w-5 h-5" />
          </button>
        )}

        {hasNext && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onSelectFile(files[currentIndex + 1]);
            }}
            aria-label="Next file"
            className="absolute right-4 z-10 p-3 rounded-full aero-glass text-slate-200 hover:text-white hover:scale-105 transition"
          >
            <ChevronRight className="w-5 h-5" />
          </button>
        )}

        <div
          onClick={(e) => e.stopPropagation()}
          className="max-w-full max-h-full flex items-center justify-center w-full h-full"
        >
          {file.preview_kind === "image" && (
            <div className="overflow-auto max-w-full max-h-full flex items-center justify-center rounded-2xl">
              <img
                src={streamUrl}
                alt={file.name}
                onClick={() => setZoomed((z) => !z)}
                className={`rounded-2xl shadow-2xl border border-white/10 transition-transform duration-200 cursor-zoom-in ${
                  zoomed
                    ? "max-w-none max-h-none cursor-zoom-out"
                    : "max-h-[82vh] max-w-[90vw] object-contain"
                }`}
              />
            </div>
          )}

          {file.preview_kind === "video" && (
            <video
              key={file.id}
              src={streamUrl}
              controls
              autoPlay
              playsInline
              className="max-h-[82vh] max-w-[90vw] rounded-2xl shadow-2xl border border-white/10 bg-black"
            />
          )}

          {file.preview_kind === "audio" && (
            <div className="w-full max-w-md aero-glass rounded-3xl p-8 flex flex-col items-center text-center">
              <div className="w-24 h-24 rounded-3xl bg-gradient-to-br from-amber-400/25 via-sky-400/15 to-teal-400/20 border border-white/15 flex items-center justify-center mb-5 shadow-glass relative">
                <Music2 className="w-10 h-10 text-amber-300" />
              </div>
              <div className="text-base font-semibold text-white truncate max-w-full">
                {file.name}
              </div>
              <div className="text-xs text-slate-400 mt-1 mb-6">
                {formatBytes(file.size)}
              </div>
              <div className="flex items-end gap-1.5 h-6 mb-5">
                {[0, 0.2, 0.4, 0.1, 0.35, 0.15, 0.45].map((delay, i) => (
                  <span
                    key={i}
                    style={{ animationDelay: `${delay}s` }}
                    className="w-1.5 h-full rounded-full bg-gradient-to-t from-sky-400 to-teal-300 eq-bar"
                  />
                ))}
              </div>
              <audio
                key={file.id}
                src={streamUrl}
                controls
                autoPlay
                className="w-full"
              />
            </div>
          )}

          {file.preview_kind === "pdf" && (
            <iframe
              key={file.id}
              src={streamUrl}
              title={file.name}
              className="w-[88vw] h-[82vh] rounded-2xl border border-white/10 bg-white"
            />
          )}

          {file.preview_kind === "text" && file.size <= 1024 * 1024 && (
            <div className="w-full max-w-4xl max-h-[82vh] aero-glass rounded-2xl flex flex-col overflow-hidden">
              <div className="px-4 py-2.5 border-b border-white/10 flex items-center justify-between bg-slate-900/60">
                <span className="text-xs text-slate-400 font-mono">{file.name}</span>
                <button
                  type="button"
                  onClick={handleCopyText}
                  className="flex items-center gap-1.5 text-xs text-slate-300 hover:text-white px-2.5 py-1 rounded-lg hover:bg-white/10 transition"
                >
                  <Copy className="w-3.5 h-3.5" />
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
              </div>
              <div className="p-5 overflow-auto text-xs font-mono text-slate-200 leading-relaxed whitespace-pre-wrap">
                {textLoading
                  ? "Loading file contents..."
                  : textError
                    ? textError
                    : textContent}
              </div>
            </div>
          )}

          {(file.preview_kind === "none" ||
            (file.preview_kind === "text" && file.size > 1024 * 1024)) && (
            <div className="aero-glass rounded-3xl p-8 max-w-md w-full text-center flex flex-col items-center">
              <FileIcon previewKind={file.preview_kind} filename={file.name} size="lg" />
              <div className="text-base font-semibold text-white mt-4 break-all">
                {file.name}
              </div>
              <div className="text-xs text-slate-400 mt-1">
                {getReadableType(file.preview_kind, file.name)} • {formatBytes(file.size)}
              </div>
              <p className="text-xs text-slate-400 mt-4 mb-6">
                Inline preview is not available for this file format.
              </p>
              <button
                type="button"
                onClick={() => onDownload(file)}
                className="aero-pill-btn text-white text-sm font-medium px-5 py-2.5 rounded-xl flex items-center gap-2"
              >
                <Download className="w-4 h-4" />
                <span>Download File</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
