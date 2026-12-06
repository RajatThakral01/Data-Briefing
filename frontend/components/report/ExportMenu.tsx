"use client";

import { useEffect, useRef, useState } from "react";
import { Download, FileText, Printer, Table2 } from "lucide-react";
import { Button } from "@/components/ds";
import type { ReportActions } from "./actions";

export function ExportMenu({ actions }: { actions: ReportActions }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const csv = actions.exportUrl("cleaned.csv");
  const changes = actions.exportUrl("changes.txt");
  const item = "flex w-full items-start gap-3 rounded-control px-3 py-2.5 text-left text-sm hover:bg-subtle";

  return (
    <div ref={ref} className="relative">
      <Button
        variant="ghost"
        size="sm"
        aria-label="Export"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <Download aria-hidden className="size-4" /> <span className="hidden sm:inline">Export</span>
      </Button>
      {open && (
        <div role="menu" className="absolute right-0 top-10 z-40 w-72 animate-fade-in rounded-card border border-line bg-card p-1.5 shadow-panel">
          <button
            role="menuitem"
            type="button"
            className={item}
            onClick={() => {
              setOpen(false);
              window.setTimeout(() => window.print(), 50);
            }}
          >
            <Printer aria-hidden className="mt-0.5 size-4 text-ink-3" />
            <span>
              <span className="block font-medium">Save report as PDF</span>
              <span className="text-xs text-ink-3">Uses your browser’s print dialog</span>
            </span>
          </button>
          {csv && (
            <a role="menuitem" href={csv} className={item} onClick={() => setOpen(false)}>
              <Table2 aria-hidden className="mt-0.5 size-4 text-ink-3" />
              <span>
                <span className="block font-medium">Cleaned data (CSV)</span>
                <span className="text-xs text-ink-3">With our fixes; personal columns masked</span>
              </span>
            </a>
          )}
          {changes && (
            <a role="menuitem" href={changes} className={item} onClick={() => setOpen(false)}>
              <FileText aria-hidden className="mt-0.5 size-4 text-ink-3" />
              <span>
                <span className="block font-medium">List of changes (text)</span>
                <span className="text-xs text-ink-3">Every fix we made, and the ones we didn’t</span>
              </span>
            </a>
          )}
        </div>
      )}
    </div>
  );
}
