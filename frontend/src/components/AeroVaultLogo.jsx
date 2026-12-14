import React from "react";

export default function AeroVaultLogo({ className = "w-5 h-5" }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <path
        d="M16 3.25L26.5 9.25V22.75L16 28.75L5.5 22.75V9.25L16 3.25Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <path
        d="M10.25 18.75L16 10.25L21.75 18.75"
        stroke="#4F8BFF"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M12.5 16.5H19.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
      <path
        d="M16 18.75V22.5"
        stroke="#8B92A0"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
