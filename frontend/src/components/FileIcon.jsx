import React, { useState } from "react";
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
  const dims = size === "sm" ? "w-9 h-9 rounded-lg" : "w-10 h-10 rounded-lg";
  const iconDims = size === "sm" ? "w-[18px] h-[18px]" : "w-5 h-5";
  return (
    <div
      className={`${dims} bg-surfaceHover border border-hairline flex items-center justify-center shrink-0`}
    >
      <Folder
        className={`${iconDims} text-accent fill-accent/15`}
        strokeWidth={1.5}
      />
    </div>
  );
}

export function FileThumbnailBadge({ file, size = "sm" }) {
  const [failed, setFailed] = useState(false);
  const ext = getFileExtension(file?.name || "");
  const canRenderImg =
    file?.id &&
    file?.preview_kind === "image" &&
    ext !== "svg" &&
    !failed;

  if (canRenderImg) {
    const dims =
      size === "lg"
        ? "w-12 h-12 rounded-lg"
        : size === "sm"
          ? "w-9 h-9 rounded-lg"
          : "w-10 h-10 rounded-lg";
    return (
      <div
        className={`${dims} bg-canvas border border-hairline overflow-hidden shrink-0 flex items-center justify-center`}
      >
        <img
          src={`/api/files/${file.id}/content`}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          onError={() => setFailed(true)}
          className="w-full h-full object-cover"
        />
      </div>
    );
  }

  return (
    <FileIcon
      previewKind={file?.preview_kind}
      filename={file?.name || ""}
      size={size}
    />
  );
}

export function FileGridPreview({ file }) {
  const [failed, setFailed] = useState(false);
  const ext = getFileExtension(file?.name || "");
  if (!file?.id || file.preview_kind !== "image" || ext === "svg" || failed) {
    return null;
  }

  return (
    <div className="w-full aspect-[16/10] rounded-md bg-canvas border border-hairline overflow-hidden">
      <img
        src={`/api/files/${file.id}/content`}
        alt={file.name}
        loading="lazy"
        decoding="async"
        draggable={false}
        onError={() => setFailed(true)}
        className="w-full h-full object-cover"
      />
    </div>
  );
}

export default function FileIcon({ previewKind, filename, size = "md" }) {
  const ext = getFileExtension(filename);
  const dims =
    size === "lg"
      ? "w-12 h-12 rounded-lg"
      : size === "sm"
        ? "w-9 h-9 rounded-lg"
        : "w-10 h-10 rounded-lg";
  const iconDims =
    size === "lg" ? "w-6 h-6" : size === "sm" ? "w-[18px] h-[18px]" : "w-5 h-5";

  let IconComponent = File;
  let iconTone = "text-inkMuted";

  if (previewKind === "image") {
    IconComponent = FileImage;
    iconTone = "text-ink";
  } else if (previewKind === "video") {
    IconComponent = FileVideo;
    iconTone = "text-ink";
  } else if (previewKind === "audio") {
    IconComponent = FileAudio;
    iconTone = "text-ink";
  } else if (previewKind === "pdf") {
    IconComponent = FileText;
    iconTone = "text-accent";
  } else if (["zip", "rar", "7z", "tar", "gz", "bz2"].includes(ext)) {
    IconComponent = FileArchive;
  } else if (["csv", "xls", "xlsx"].includes(ext)) {
    IconComponent = FileSpreadsheet;
  } else if (["py", "js", "ts", "jsx", "tsx", "json", "html", "css", "yml", "yaml"].includes(ext)) {
    IconComponent = FileCode2;
  } else if (previewKind === "text" || ["doc", "docx", "rtf"].includes(ext)) {
    IconComponent = FileText;
  }

  return (
    <div
      className={`${dims} bg-surfaceHover border border-hairline flex items-center justify-center shrink-0`}
    >
      <IconComponent className={`${iconDims} ${iconTone}`} strokeWidth={1.5} />
    </div>
  );
}
