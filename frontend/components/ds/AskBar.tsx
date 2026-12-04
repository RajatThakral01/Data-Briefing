"use client";

import { useState, type FormEvent } from "react";
import { ArrowUp, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";

/** The question box, with starter questions as chips. */
export function AskBar({
  onAsk,
  suggestions = [],
  busy = false,
  placeholder = "Ask a question about your data…",
  className,
}: {
  onAsk: (question: string) => void;
  suggestions?: string[];
  busy?: boolean;
  placeholder?: string;
  className?: string;
}) {
  const [text, setText] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q || busy) return;
    onAsk(q);
    setText("");
  };
  return (
    <div className={className}>
      <form
        onSubmit={submit}
        className="flex items-center gap-2 rounded-card border border-line-strong bg-card py-2 pl-4 pr-2 transition-shadow focus-within:border-accent focus-within:shadow-[0_0_0_3px_var(--accent-wash)]"
      >
        <Sparkles aria-hidden className="size-5 shrink-0 text-accent" />
        <label htmlFor="ask-input" className="sr-only">
          Ask a question about your data
        </label>
        <input
          id="ask-input"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={500}
          placeholder={placeholder}
          autoComplete="off"
          className="h-10 min-w-0 flex-1 bg-transparent text-base text-ink-1 placeholder:text-ink-3 focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !text.trim()}
          aria-label="Ask"
          className="flex size-10 shrink-0 items-center justify-center rounded-control bg-accent text-white transition-colors hover:bg-accent-hover disabled:bg-line-strong"
        >
          <ArrowUp className={cn("size-5", busy && "animate-pulse")} aria-hidden />
        </button>
      </form>
      {suggestions.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2" aria-label="Suggested questions">
          {suggestions.map((s) => (
            <button
              key={s}
              type="button"
              disabled={busy}
              onClick={() => onAsk(s)}
              className="rounded-full border border-line bg-card px-3 py-1.5 text-sm text-ink-2 transition-colors hover:border-accent hover:text-accent disabled:opacity-50"
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
