"use client";

import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/** The "How we got this" disclosure: method, the exact numbers, and how sure we are. */
export function HowWeGotThis({ children, label = "How we got this", className }: { children: ReactNode; label?: string; className?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className={className}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1 rounded-control py-1 text-sm font-medium text-ink-2 hover:text-ink-1"
      >
        <ChevronDown aria-hidden className={cn("size-4 transition-transform duration-200", open && "rotate-180")} />
        {label}
      </button>
      {open && (
        <div id={id} className="mt-2 animate-fade-in rounded-control bg-subtle/70 p-4 text-sm text-ink-2">
          {children}
        </div>
      )}
    </div>
  );
}
