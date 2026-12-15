import React, { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Music,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import * as pdfjsLib from "pdfjs-dist";
import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { api, formatErrorMessage } from "../api/client";
import FileIcon from "./FileIcon";
import { formatBytes, getReadableType } from "../utils/format";
import { triggerHaptic } from "../utils/haptics";

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

function PdfPageCanvas({ pdfDoc, pageNumber, zoomScale }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    let renderTask = null;

    async function drawPage() {
      const canvas = canvasRef.current;
      if (!canvas || !pdfDoc) return;
      const page = await pdfDoc.getPage(pageNumber);
      if (cancelled) return;

      const baseViewport = page.getViewport({ scale: 1 });
      const maxCssWidth = Math.min(860, Math.max(280, window.innerWidth - 48));
      const fitScale = (maxCssWidth / baseViewport.width) * zoomScale;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const viewport = page.getViewport({ scale: fitScale * dpr });

      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = `${Math.floor(viewport.width / dpr)}px`;
      canvas.style.height = `${Math.floor(viewport.height / dpr)}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      renderTask = page.render({ canvasContext: ctx, viewport });
      try {
        await renderTask.promise;
      } catch (err) {
        if (err?.name !== "RenderingCancelledException") {
          throw err;
        }
      }
    }

    drawPage().catch(() => {});

    return () => {
      cancelled = true;
      if (renderTask?.cancel) {
        try {
          renderTask.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [pdfDoc, pageNumber, zoomScale]);

  return (
    <div className="rounded-lg overflow-hidden border border-hairline bg-white shadow-lg mx-auto">
      <canvas ref={canvasRef} className="block" />
    </div>
  );
}

export default function PreviewModal({ file, files, onSelectFile, onClose, onDownload }) {
  const [zoomed, setZoomed] = useState(false);
  const [mediaError, setMediaError] = useState(false);
  const [textContent, setTextContent] = useState("");
  const [textLoading, setTextLoading] = useState(false);
  const [textError, setTextError] = useState("");
  const [pdfDoc, setPdfDoc] = useState(null);
  const [pdfPageCount, setPdfPageCount] = useState(0);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState("");
  const [copied, setCopied] = useState(false);

  const currentIndex = file ? files.findIndex((f) => f.id === file.id) : -1;
  const hasPrev = currentIndex > 0;
  const hasNext = currentIndex >= 0 && currentIndex < files.length - 1;

  useEffect(() => {
    setZoomed(false);
    setMediaError(false);
    setTextContent("");
    setTextError("");
    setPdfDoc(null);
    setPdfPageCount(0);
    setPdfError("");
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
          if (active) setTextError(formatErrorMessage(err, "Could not load file preview"));
        })
        .finally(() => {
          if (active) setTextLoading(false);
        });
      return () => {
        active = false;
      };
    }

    if (file.preview_kind === "pdf") {
      let active = true;
      let loadedDoc = null;
      setPdfLoading(true);
      api
        .fetchPdfBytes(file.id)
        .then(async (bytes) => {
          const loadingTask = pdfjsLib.getDocument({ data: bytes });
          loadedDoc = await loadingTask.promise;
          if (!active) {
            await loadedDoc.destroy();
            return;
          }
          setPdfDoc(loadedDoc);
          setPdfPageCount(loadedDoc.numPages || 0);
        })
        .catch((err) => {
          if (active) setPdfError(formatErrorMessage(err, "Could not load document preview"));
        })
        .finally(() => {
          if (active) setPdfLoading(false);
        });
      return () => {
        active = false;
        if (loadedDoc?.destroy) {
          loadedDoc.destroy().catch(() => {});
        }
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
      className="av-backdrop-enter fixed inset-0 z-50 bg-canvas flex flex-col pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]"
      onClick={onClose}
    >
      {/* Top Bar */}
      <div
        onClick={(e) => e.stopPropagation()}
        className="h-14 px-3 sm:px-5 border-b border-hairline bg-surface flex items-center justify-between gap-2 shrink-0"
      >
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <FileIcon previewKind={file.preview_kind} filename={file.name} size="sm" />
          <div className="min-w-0 flex-1">
            <div className="text-sm font-medium text-ink truncate">{file.name}</div>
            <div className="text-xs text-inkMuted truncate">
              {getReadableType(file.preview_kind, file.name)} · {formatBytes(file.size)}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {(file.preview_kind === "image" || file.preview_kind === "pdf") && (
            <button
              type="button"
              onClick={() => setZoomed((z) => !z)}
              aria-label={zoomed ? "Fit to screen" : "Zoom in"}
              className="w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover transition-colors"
            >
              {zoomed ? (
                <ZoomOut className="w-4 h-4" strokeWidth={1.5} />
              ) : (
                <ZoomIn className="w-4 h-4" strokeWidth={1.5} />
              )}
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              triggerHaptic("medium");
              onDownload(file);
            }}
            aria-label="Download file"
            className="av-pressable w-10 h-10 sm:w-auto sm:px-3.5 flex items-center justify-center gap-1.5 rounded-lg bg-accent hover:bg-accentHover text-white text-xs font-medium"
          >
            <Download className="w-4 h-4 shrink-0" strokeWidth={1.5} />
            <span className="hidden sm:inline">Download</span>
          </button>
          <button
            type="button"
            onClick={() => {
              triggerHaptic("light");
              onClose();
            }}
            aria-label="Close preview"
            className="av-pressable w-10 h-10 flex items-center justify-center rounded-lg text-inkMuted hover:text-ink hover:bg-surfaceHover"
          >
            <X className="w-5 h-5" strokeWidth={1.5} />
          </button>
        </div>
      </div>

      {/* Main Content Stage */}
      <div className="flex-1 relative flex items-center justify-center p-3 sm:p-6 overflow-hidden min-h-0">
        {hasPrev && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onSelectFile(files[currentIndex - 1]);
            }}
            aria-label="Previous file"
            className="hidden sm:flex absolute left-4 z-10 w-10 h-10 items-center justify-center rounded-lg bg-surface border border-hairline text-ink hover:bg-surfaceHover transition-colors"
          >
            <ChevronLeft className="w-5 h-5" strokeWidth={1.5} />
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
            className="hidden sm:flex absolute right-4 z-10 w-10 h-10 items-center justify-center rounded-lg bg-surface border border-hairline text-ink hover:bg-surfaceHover transition-colors"
          >
            <ChevronRight className="w-5 h-5" strokeWidth={1.5} />
          </button>
        )}

        <div
          key={file.id}
          onClick={(e) => e.stopPropagation()}
          className="av-modal-enter w-full h-full flex items-center justify-center min-w-0 min-h-0"
        >
          {file.preview_kind === "image" && (
            mediaError ? (
              <div className="bg-surface border border-hairline rounded-xl p-6 max-w-sm w-full text-center flex flex-col items-center">
                <FileIcon previewKind={file.preview_kind} filename={file.name} size="lg" />
                <div className="text-sm font-medium text-ink mt-4 break-words max-w-full">
                  {file.name}
                </div>
                <p className="text-xs text-inkMuted mt-2 mb-4">
                  Unable to render this image format inline on your device.
                </p>
                <button
                  type="button"
                  onClick={() => onDownload(file)}
                  className="av-pressable h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg flex items-center gap-2"
                >
                  <Download className="w-4 h-4" strokeWidth={1.5} />
                  <span>Download image</span>
                </button>
              </div>
            ) : (
              <div className="overflow-auto max-w-full max-h-full flex items-center justify-center">
                <img
                  src={streamUrl}
                  alt={file.name}
                  draggable={false}
                  onClick={() => setZoomed((z) => !z)}
                  onError={() => setMediaError(true)}
                  className={`rounded-lg border border-hairline ${
                    zoomed
                      ? "max-w-none max-h-none cursor-zoom-out"
                      : "max-h-[78dvh] max-w-full object-contain cursor-zoom-in"
                  }`}
                />
              </div>
            )
          )}

          {file.preview_kind === "video" && (
            mediaError ? (
              <div className="bg-surface border border-hairline rounded-xl p-6 max-w-sm w-full text-center flex flex-col items-center">
                <FileIcon previewKind={file.preview_kind} filename={file.name} size="lg" />
                <div className="text-sm font-medium text-ink mt-4 break-words max-w-full">
                  {file.name}
                </div>
                <p className="text-xs text-inkMuted mt-2 mb-4">
                  This video codec isn&apos;t supported for direct inline playback here.
                </p>
                <button
                  type="button"
                  onClick={() => onDownload(file)}
                  className="av-pressable h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg flex items-center gap-2"
                >
                  <Download className="w-4 h-4" strokeWidth={1.5} />
                  <span>Download video</span>
                </button>
              </div>
            ) : (
              <video
                key={file.id}
                src={streamUrl}
                controls
                autoPlay
                playsInline
                preload="metadata"
                onError={() => setMediaError(true)}
                className="max-h-[78dvh] max-w-full rounded-lg border border-hairline bg-black"
              />
            )
          )}

          {file.preview_kind === "audio" && (
            <div className="w-full max-w-sm bg-surface border border-hairline rounded-xl p-6 flex flex-col items-center text-center">
              <div className="w-14 h-14 rounded-xl bg-surfaceHover border border-hairline flex items-center justify-center mb-4">
                <Music className="w-6 h-6 text-ink" strokeWidth={1.5} />
              </div>
              <div className="text-sm font-medium text-ink truncate max-w-full">
                {file.name}
              </div>
              <div className="text-xs text-inkMuted mt-1 mb-5">
                {formatBytes(file.size)}
              </div>
              {mediaError ? (
                <button
                  type="button"
                  onClick={() => onDownload(file)}
                  className="av-pressable h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg flex items-center gap-2"
                >
                  <Download className="w-4 h-4" strokeWidth={1.5} />
                  <span>Download audio</span>
                </button>
              ) : (
                <audio
                  key={file.id}
                  src={streamUrl}
                  controls
                  autoPlay
                  preload="metadata"
                  onError={() => setMediaError(true)}
                  className="w-full"
                />
              )}
            </div>
          )}

          {file.preview_kind === "pdf" && (
            pdfLoading ? (
              <div className="w-full max-w-3xl h-[65dvh] rounded-lg border border-hairline av-skeleton" />
            ) : pdfError ? (
              <div className="bg-surface border border-hairline rounded-xl p-6 max-w-sm w-full text-center flex flex-col items-center">
                <FileIcon previewKind={file.preview_kind} filename={file.name} size="lg" />
                <div className="text-xs text-[#F28B82] mt-3 mb-4">{pdfError}</div>
                <button
                  type="button"
                  onClick={() => onDownload(file)}
                  className="av-pressable h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg flex items-center gap-2"
                >
                  <Download className="w-4 h-4" strokeWidth={1.5} />
                  <span>Download PDF</span>
                </button>
              </div>
            ) : pdfDoc && pdfPageCount > 0 ? (
              <div className="w-full h-full max-h-[78dvh] overflow-auto px-1 py-2 space-y-3">
                <div className="text-center text-[11px] font-mono text-inkMuted">
                  {pdfPageCount} {pdfPageCount === 1 ? "page" : "pages"}
                </div>
                {Array.from({ length: pdfPageCount }, (_, idx) => (
                  <PdfPageCanvas
                    key={`${file.id}-p-${idx + 1}-${zoomed ? "z" : "fit"}`}
                    pdfDoc={pdfDoc}
                    pageNumber={idx + 1}
                    zoomScale={zoomed ? 1.45 : 1}
                  />
                ))}
              </div>
            ) : null
          )}

          {file.preview_kind === "text" && file.size <= 1024 * 1024 && (
            <div className="w-full max-w-4xl max-h-[78dvh] bg-surface border border-hairline rounded-xl flex flex-col overflow-hidden">
              <div className="px-3.5 h-10 border-b border-hairline flex items-center justify-between gap-2">
                <span className="text-xs text-inkMuted font-mono truncate">
                  {file.name}
                </span>
                <button
                  type="button"
                  onClick={handleCopyText}
                  className="flex items-center gap-1.5 text-xs text-inkMuted hover:text-ink px-2.5 h-8 rounded-md hover:bg-surfaceHover transition-colors shrink-0"
                >
                  <Copy className="w-3.5 h-3.5" strokeWidth={1.5} />
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>
              </div>
              <pre
                data-selectable="true"
                className="p-4 overflow-auto text-xs font-mono text-ink leading-relaxed whitespace-pre-wrap break-words m-0"
              >
                {textLoading
                  ? "Loading preview..."
                  : textError
                    ? textError
                    : textContent}
              </pre>
            </div>
          )}

          {(file.preview_kind === "none" ||
            (file.preview_kind === "text" && file.size > 1024 * 1024)) && (
            <div className="bg-surface border border-hairline rounded-xl p-6 max-w-sm w-full text-center flex flex-col items-center">
              <FileIcon previewKind={file.preview_kind} filename={file.name} size="lg" />
              <div className="text-sm font-medium text-ink mt-4 break-words max-w-full">
                {file.name}
              </div>
              <div className="text-xs text-inkMuted mt-1">
                {getReadableType(file.preview_kind, file.name)} · {formatBytes(file.size)}
              </div>
              <p className="text-xs text-inkMuted mt-3 mb-5">
                Preview is not available for this file type.
              </p>
              <button
                type="button"
                onClick={() => onDownload(file)}
                className="h-10 px-4 bg-accent hover:bg-accentHover text-white text-xs font-medium rounded-lg flex items-center gap-2 transition-colors"
              >
                <Download className="w-4 h-4" strokeWidth={1.5} />
                <span>Download file</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Mobile Prev/Next Footer */}
      {(hasPrev || hasNext) && (
        <div
          onClick={(e) => e.stopPropagation()}
          className="sm:hidden h-12 px-4 border-t border-hairline bg-surface flex items-center justify-between"
        >
          <button
            type="button"
            disabled={!hasPrev}
            onClick={() => {
              if (hasPrev) {
                triggerHaptic("light");
                onSelectFile(files[currentIndex - 1]);
              }
            }}
            className="av-pressable min-w-[40px] h-10 px-2 flex items-center gap-1 text-xs font-medium text-ink disabled:opacity-35"
          >
            <ChevronLeft className="w-4 h-4" strokeWidth={1.5} />
            <span>Prev</span>
          </button>
          <span className="text-xs text-inkMuted font-mono">
            {currentIndex + 1} / {files.length}
          </span>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => {
              if (hasNext) {
                triggerHaptic("light");
                onSelectFile(files[currentIndex + 1]);
              }
            }}
            className="av-pressable min-w-[40px] h-10 px-2 flex items-center gap-1 text-xs font-medium text-ink disabled:opacity-35"
          >
            <span>Next</span>
            <ChevronRight className="w-4 h-4" strokeWidth={1.5} />
          </button>
        </div>
      )}
    </div>
  );
}
