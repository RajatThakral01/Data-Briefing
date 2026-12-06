"use client";

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { Settings } from "lucide-react";
import { Logo } from "@/components/brand/Logo";
import { Button } from "@/components/ds";
import type { AuditCall } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import type { Usage } from "@/lib/types";
import { SettingsPanel } from "./SettingsPanel";

/** Places in the shared header a page can fill: after the logo, before Settings, and a full-width bar below. */
type SlotName = "crumbs" | "actions" | "below";

/** What Settings shows about the file that is open, if any. */
export interface FileSettings {
  usage: () => Promise<Usage>;
  audit: (failuresOnly: boolean) => Promise<AuditCall[]>;
  privateColumns: string[];
  expiresInHours: number;
}

interface Shell {
  slots: Record<SlotName, HTMLElement | null>;
  setFile: (file: FileSettings | null) => void;
}

const ShellContext = createContext<Shell | null>(null);

/**
 * The frame every page shares: a header fixed to the top of the window with the logo and Settings, and one
 * Settings panel. Pages add their own header items with <HeaderSlot> and describe their open file with
 * useFileSettings().
 */
export function AppShell({ children }: { children: ReactNode }) {
  const [slots, setSlots] = useState<Record<SlotName, HTMLElement | null>>({ crumbs: null, actions: null, below: null });
  const [file, setFile] = useState<FileSettings | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const shell = useMemo<Shell>(() => ({ slots, setFile }), [slots]); // setFile is stable

  // Stable ref callbacks: a new function each render would detach and re-attach the slot, set state, and loop.
  const attachCrumbs = useCallback((el: HTMLElement | null) => setSlots((s) => (s.crumbs === el ? s : { ...s, crumbs: el })), []);
  const attachActions = useCallback((el: HTMLElement | null) => setSlots((s) => (s.actions === el ? s : { ...s, actions: el })), []);
  const attachBelow = useCallback((el: HTMLElement | null) => setSlots((s) => (s.below === el ? s : { ...s, below: el })), []);

  // Sticky elements further down (the Ask box, the section list) sit just under the header, whatever its height.
  useLayoutEffect(() => {
    const el = header.current;
    if (!el) return;
    const sync = () => document.documentElement.style.setProperty("--header-h", `${el.offsetHeight}px`);
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <ShellContext.Provider value={shell}>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3 focus:z-50 focus:rounded-control focus:bg-card focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <header ref={header} className="sticky top-0 z-30 border-b border-line bg-page/95 backdrop-blur print:static print:border-0">
        <div className="mx-auto flex h-14 max-w-[1400px] items-center justify-between gap-3 px-4 sm:gap-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2 text-sm">
            <Link href="/" className="shrink-0 rounded-control hover:opacity-80" aria-label={`${BRAND.name}: home`}>
              <Logo />
            </Link>
            <div ref={attachCrumbs} className="flex min-w-0 items-center gap-2" />
          </div>
          <div className="flex shrink-0 items-center gap-1 print:hidden">
            <div ref={attachActions} className="flex items-center gap-1" />
            <Button variant="ghost" size="sm" aria-label="Settings" onClick={() => setSettingsOpen(true)}>
              <Settings aria-hidden className="size-4" /> <span className="hidden sm:inline">Settings</span>
            </Button>
          </div>
        </div>
        <div ref={attachBelow} />
      </header>
      {children}
      <SettingsPanel open={settingsOpen} onClose={() => setSettingsOpen(false)} file={file} />
    </ShellContext.Provider>
  );
}

/** Put content into one of the shared header's places. */
export function HeaderSlot({ name, children }: { name: SlotName; children: ReactNode }) {
  const el = useContext(ShellContext)?.slots[name];
  return el ? createPortal(children, el) : null;
}

/** Tell Settings about the file this page shows (pass a memoised object); cleared when the page goes away. */
export function useFileSettings(file: FileSettings | null) {
  const setFile = useContext(ShellContext)?.setFile;
  useEffect(() => {
    if (!setFile) return;
    setFile(file);
    return () => setFile(null);
  }, [file, setFile]);
}
