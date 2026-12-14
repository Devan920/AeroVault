import React from "react";
import {
  File,
  FileArchive,
  FileAudio,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileVideo,
  Folder,
} from "lucide-react";
import { getFileExtension } from "../utils/format";

export function FolderBadge({ size = "md" }) {
  const dims = size === "sm" ? "w-8 h-8 rounded-lg" : "w-10 h-10 rounded-xl";
  const iconDims = size === "sm" ? "w-4 h-4" : "w-5 h-5";
  return (
    <div
      className={`${dims} bg-gradient-to-br from-sky-400/20 to-cyan-500/10 border border-sky-300/25 flex items-center justify-center shrink-0 shadow-inner`}
    >
      <Folder className={`${iconDims} text-sky-300 fill-sky-400/25`} />
    </div>
  );
}

export default function FileIcon({ previewKind, filename, size = "md" }) {
  const ext = getFileExtension(filename);
  const dims =
    size === "lg"
      ? "w-12 h-12 rounded-2xl"
      : size === "sm"
        ? "w-8 h-8 rounded-lg"
        : "w-10 h-10 rounded-xl";
  const iconDims = size === "lg" ? "w-6 h-6" : size === "sm" ? "w-4 h-4" : "w-5 h-5";

  if (previewKind === "image") {
    return (
      <div className={`${dims} bg-emerald-500/15 border border-emerald-400/25 flex items-center justify-center shrink-0`}>
        <FileImage className={`${iconDims} text-emerald-300`} />
      </div>
    );
  }
  if (previewKind === "video") {
    return (
      <div className={`${dims} bg-violet-500/15 border border-violet-400/25 flex items-center justify-center shrink-0`}>
        <FileVideo className={`${iconDims} text-violet-300`} />
      </div>
    );
  }
  if (previewKind === "audio") {
    return (
      <div className={`${dims} bg-amber-500/15 border border-amber-400/25 flex items-center justify-center shrink-0`}>
        <FileAudio className={`${iconDims} text-amber-300`} />
      </div>
    );
  }
  if (previewKind === "pdf") {
    return (
      <div className={`${dims} bg-rose-500/15 border border-rose-400/25 flex items-center justify-center shrink-0`}>
        <FileText className={`${iconDims} text-rose-300`} />
      </div>
    );
  }
  if (["zip", "rar", "7z", "tar", "gz", "bz2"].includes(ext)) {
    return (
      <div className={`${dims} bg-orange-500/15 border border-orange-400/25 flex items-center justify-center shrink-0`}>
        <FileArchive className={`${iconDims} text-orange-300`} />
      </div>
    );
  }
  if (["csv", "xls", "xlsx"].includes(ext)) {
    return (
      <div className={`${dims} bg-teal-500/15 border border-teal-400/25 flex items-center justify-center shrink-0`}>
        <FileSpreadsheet className={`${iconDims} text-teal-300`} />
      </div>
    );
  }
  if (["py", "js", "ts", "jsx", "tsx", "json", "html", "css", "yml", "yaml"].includes(ext)) {
    return (
      <div className={`${dims} bg-cyan-500/15 border border-cyan-400/25 flex items-center justify-center shrink-0`}>
        <FileCode2 className={`${iconDims} text-cyan-300`} />
      </div>
    );
  }
  if (previewKind === "text" || ["doc", "docx", "rtf"].includes(ext)) {
    return (
      <div className={`${dims} bg-blue-500/15 border border-blue-400/25 flex items-center justify-center shrink-0`}>
        <FileText className={`${iconDims} text-blue-300`} />
      </div>
    );
  }
  return (
    <div className={`${dims} bg-slate-500/15 border border-slate-400/20 flex items-center justify-center shrink-0`}>
      <File className={`${iconDims} text-slate-300`} />
    </div>
  );
}
