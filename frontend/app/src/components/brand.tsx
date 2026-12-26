export function BrandMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} role="img" aria-label="VeriFlow X">
      <rect width="64" height="64" rx="14" fill="#4f46e5" />
      <path d="M14 18l18 30 18-30" fill="none" stroke="#fff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M20 40h24" stroke="#5eead4" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}
