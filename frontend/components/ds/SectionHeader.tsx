import type { ReactNode } from "react";

export function SectionHeader({
  id,
  eyebrow,
  title,
  description,
  actions,
}: {
  id?: string;
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-prose">
        {eyebrow && <p className="mb-1 text-xs font-medium uppercase tracking-[0.08em] text-ink-3">{eyebrow}</p>}
        <h2 id={id} className="text-2xl font-semibold text-ink-1">
          {title}
        </h2>
        {description && <p className="mt-2 text-ink-2">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}
