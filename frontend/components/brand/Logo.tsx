import { BRAND } from "@/lib/brand";

/** The mark: a page with a rising line. Shares its drawing with app/icon.svg. */
export function LogoMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden focusable="false">
      <rect x="3" y="3" width="26" height="26" rx="7" fill="var(--accent)" />
      <path d="M9 21.5 14 16l3.5 3L23 11.5" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-semibold tracking-[-0.01em] text-ink">
      <LogoMark />
      {/* On phones the header is short of room: the mark alone (the home link keeps its label). */}
      <span className="hidden sm:inline">{BRAND.name}</span>
    </span>
  );
}
