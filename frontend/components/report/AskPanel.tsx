"use client";

import { useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { AnswerCard, AnswerSkeleton, AskBar } from "@/components/ds";
import { ApiError } from "@/lib/api";
import type { AskResult } from "@/lib/types";
import type { ReportActions } from "./actions";

/** Ask AI: the pinned box, starter questions, and the conversation (newest first). */
export function AskPanel({ actions, onPin }: { actions: ReportActions; onPin: (answer: AskResult) => void }) {
  const [thread, setThread] = useState<AskResult[]>([]);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    actions.conversation().then((turns) => setThread([...turns].reverse())).catch(() => undefined);
    actions.suggestions().then(setSuggestions).catch(() => undefined);
  }, [actions]);

  const ask = async (question: string) => {
    if (pending !== null) return; // one question at a time (follow-up chips stay clickable)
    setPending(question);
    setError(null);
    try {
      const answer = await actions.ask(question);
      setThread((t) => [answer, ...t]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setPending(null);
    }
  };

  const clear = async () => {
    await actions.clearConversation().catch(() => undefined);
    setThread([]);
  };

  return (
    <>
      <div className="sticky top-[var(--header-h,3.5rem)] z-20 -mx-2 bg-page px-2 pb-3 pt-6 print:hidden">
        <AskBar onAsk={ask} busy={pending !== null} />
      </div>
      <div className="print:hidden">
        {!thread.length && !pending && suggestions.length > 0 && (
          <div className="flex flex-wrap gap-2" aria-label="Suggested questions">
            {suggestions.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => ask(s)}
                className="rounded-full border border-line bg-card px-3 py-1.5 text-sm text-ink-2 transition-colors hover:border-accent hover:text-accent"
              >
                {s}
              </button>
            ))}
          </div>
        )}
        {error && (
          <p role="alert" className="mt-3 rounded-control bg-bad-wash px-4 py-3 text-sm text-bad">
            {error}
          </p>
        )}
        <div className="space-y-4" aria-live="polite">
          {(pending || thread.length > 0) && <div className="h-2" />}
          {pending && <AnswerSkeleton question={pending} />}
          {thread.map((r, i) => (
            <AnswerCard key={`${thread.length - i}-${r.question}`} result={r} onFollowUp={ask} onPin={r.chart ? () => onPin(r) : undefined} />
          ))}
          {thread.length > 0 && (
            <button type="button" onClick={clear} className="inline-flex items-center gap-1.5 text-sm text-ink-3 hover:text-ink-1">
              <RotateCcw aria-hidden className="size-3.5" /> Clear questions
            </button>
          )}
        </div>
      </div>
    </>
  );
}
