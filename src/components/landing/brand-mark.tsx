export function LocalFlowMark({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <rect
        x="1.5"
        y="4.5"
        width="21"
        height="15"
        rx="7.5"
        stroke="currentColor"
        strokeWidth="1.4"
        className="text-white/25"
      />
      <path
        d="M5.5 12c1.6-3.2 3.1-3.2 4.6 0s3.1 3.2 4.7 0 2.5-2.6 3.7 0"
        stroke="#22d3ee"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M5.5 12c1.7 2.4 3.2 2.4 4.8 0s3-2.4 4.6 0 2.4 2 3.6 0"
        stroke="#34d399"
        strokeWidth="1.25"
        strokeLinecap="round"
        opacity="0.85"
      />
    </svg>
  );
}
