"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useDropzone } from "react-dropzone";
import {
  ArrowRight,
  BriefcaseBusiness,
  Calculator,
  Clock,
  FileUp,
  Info,
  Loader2,
  Lock,
  Megaphone,
  MessagesSquare,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Users,
  Wand2,
} from "lucide-react";
import { api, ApiError, type Sample } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { cn } from "@/lib/utils";

// One chart-series colour per kind of data, so the sample cards are told apart at a glance.
const KINDS: Record<string, { icon: typeof ShoppingBag; tint: string }> = {
  retail: { icon: ShoppingBag, tint: "--series-1" },
  saas: { icon: BriefcaseBusiness, tint: "--series-3" },
  marketing: { icon: Megaphone, tint: "--series-2" },
  hr: { icon: Users, tint: "--series-5" },
};

/** The sample the briefing preview comes from; clicking the preview opens it. */
const PREVIEW_SAMPLE = "retail_sales";

const STEPS = [
  { icon: FileUp, title: "Drop in a spreadsheet", text: "A CSV or Excel export from your shop, CRM, ad account or HR system." },
  { icon: Wand2, title: "We tidy and check it", text: "Spelling, repeats and blanks fixed, every change shown and yours to undo." },
  { icon: MessagesSquare, title: "Read it, then ask", text: "The headline, what changed, why and what to do, plus answers to your own questions." },
];

const TRUST = [
  { icon: Lock, text: "Names, emails, phone numbers and IDs never reach the AI and never appear in answers." },
  { icon: Calculator, text: "Every number is worked out from your file, never typed by the AI." },
  { icon: Clock, text: "Your file and its report are deleted after 24 hours." },
];

const ACCEPT = {
  "text/csv": [".csv"],
  "application/vnd.ms-excel": [".xls"],
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
};

/** The start page. `preview` is the example briefing, rendered on the server (see BriefingPreview). */
export function StartScreen({ preview }: { preview?: ReactNode }) {
  const router = useRouter();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aiOff, setAiOff] = useState(false);

  useEffect(() => {
    api.samples().then(setSamples).catch((e: ApiError) => setError(e.message));
    api
      .limits()
      .then((l) => setAiOff(!l.ai_available))
      .catch(() => {});
  }, []);

  const go = async (key: string, load: () => Promise<{ session_id: string }>) => {
    setBusy(key);
    setError(null);
    try {
      const dataset = await load();
      router.push(`/report/${dataset.session_id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
      setBusy(null);
    }
  };

  const { getRootProps, getInputProps, isDragActive, open } = useDropzone({
    accept: ACCEPT,
    maxFiles: 1,
    maxSize: 20 * 1024 * 1024,
    noClick: true,
    disabled: busy !== null,
    onDropAccepted: ([file]) => go("upload", () => api.upload(file)),
    onDropRejected: ([rejection]) =>
      setError(
        rejection?.errors[0]?.code === "file-too-large"
          ? "This file is larger than 20 MB. Please upload a smaller file."
          : "Please upload a CSV or Excel file (.csv, .xlsx or .xls).",
      ),
  });

  const cut = BRAND.tagline.lastIndexOf(BRAND.taglineEmphasis);

  return (
    <div className="relative overflow-hidden">
      <div aria-hidden className="hero-backdrop pointer-events-none absolute inset-x-0 top-0 h-[760px]" />
      <div aria-hidden className="hero-grid pointer-events-none absolute inset-x-0 top-0 h-[640px] opacity-60" />

      <main id="main" className="relative mx-auto max-w-[1200px] px-6 pb-24 pt-12 md:pt-16">
        <div className="grid items-center gap-12 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div className="fade-up">
            <p className="inline-flex items-center gap-2 rounded-full border border-line bg-card/80 px-3 py-1 text-xs font-medium text-ink-2">
              <Sparkles aria-hidden className="size-3.5 text-accent" />
              Briefing, dashboard and answers from one file
            </p>
            <h1 className="mt-5 max-w-[16ch] text-3xl font-semibold md:text-[52px] md:leading-[58px] md:tracking-[-0.025em]">
              {cut > 0 ? (
                <>
                  {BRAND.tagline.slice(0, cut)}
                  <span className="text-accent">{BRAND.taglineEmphasis}</span>
                </>
              ) : (
                BRAND.tagline
              )}
            </h1>
            <p className="mt-5 max-w-[56ch] text-lg text-ink-2">
              Drop in your sales, customer, marketing or people data. In under a minute you get the headline numbers, what changed, what’s driving it
              and what to do next, in plain words, and you can ask it anything.
            </p>

            <div
              {...getRootProps()}
              className={cn(
                "mt-8 flex flex-col items-center justify-center rounded-card border-2 border-dashed bg-card/90 px-6 py-9 text-center shadow-sm transition-colors",
                isDragActive ? "border-accent bg-accent-wash/60" : "border-line-strong hover:border-accent/60",
              )}
            >
              {/* react-dropzone hides the input with an inline style the browser rewrites before React 19 compares it */}
              <input {...getInputProps()} aria-label="Upload a CSV or Excel file" suppressHydrationWarning />
              <span className="flex size-12 items-center justify-center rounded-full bg-accent-wash text-accent">
                {busy === "upload" ? <Loader2 aria-hidden className="size-6 animate-spin" /> : <FileUp aria-hidden className="size-6" />}
              </span>
              <p className="mt-3 text-lg font-medium">{busy === "upload" ? "Reading your file…" : isDragActive ? "Drop it here" : "Drop a CSV or Excel file here"}</p>
              <p className="mt-1 text-sm text-ink-3">Up to 20 MB · one table per file</p>
              <button
                type="button"
                onClick={open}
                disabled={busy !== null}
                className="mt-4 inline-flex h-10 items-center rounded-control bg-accent px-4 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50"
              >
                Choose a file
              </button>
            </div>

            {aiOff && (
              <p className="mt-4 flex items-start gap-2 rounded-control bg-warn-wash px-4 py-3 text-sm text-warn">
                <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
                The AI assistant is resting right now (this demo has a daily allowance). You still get every number, chart and check, with a simpler
                written briefing; asking questions comes back soon.
              </p>
            )}

            {error && (
              <p role="alert" className="mt-4 rounded-control bg-bad-wash px-4 py-3 text-sm text-bad">
                {error}
              </p>
            )}
          </div>

          {preview && (
            <div className="fade-up [animation-delay:150ms]">
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => go(PREVIEW_SAMPLE, () => api.loadSample(PREVIEW_SAMPLE))}
                aria-label="Open this example briefing"
                className="block w-full rounded-card text-left transition-transform duration-300 hover:-translate-y-1 disabled:opacity-60"
              >
                {preview}
              </button>
              <p className="mt-3 text-center text-xs text-ink-3">Real output from the “Online store sales” sample. Click it to open the full report.</p>
            </div>
          )}
        </div>

        <section aria-labelledby="how-h" className="fade-up mt-20 [animation-delay:250ms]">
          <h2 id="how-h" className="font-semibold">
            How it works
          </h2>
          <ol className="mt-4 grid gap-3 sm:grid-cols-3">
            {STEPS.map(({ icon: Icon, title, text }, i) => (
              <li key={title} className="rounded-card border border-line bg-card p-5">
                <div className="flex items-center gap-3">
                  <span className="flex size-9 items-center justify-center rounded-control bg-accent-wash text-accent">
                    <Icon aria-hidden className="size-[18px]" />
                  </span>
                  <span className="tabular text-xs font-medium text-ink-3">Step {i + 1}</span>
                </div>
                <p className="mt-3 font-medium text-ink-1">{title}</p>
                <p className="mt-1 text-sm text-ink-2">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="samples-h" className="mt-14">
          <h2 id="samples-h" className="font-semibold">
            No file to hand? Try a sample
          </h2>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {samples.map((s) => {
              const { icon: Icon, tint } = KINDS[s.domain] ?? KINDS.retail;
              return (
                <button
                  key={s.id}
                  type="button"
                  disabled={busy !== null}
                  onClick={() => go(s.id, () => api.loadSample(s.id))}
                  className="group flex items-start gap-4 rounded-card border border-line bg-card p-5 text-left transition-all hover:-translate-y-0.5 hover:border-accent hover:shadow-sm disabled:opacity-60"
                >
                  <span
                    className="flex size-10 shrink-0 items-center justify-center rounded-control"
                    style={{ color: `var(${tint})`, background: `color-mix(in srgb, var(${tint}) 12%, transparent)` }}
                  >
                    {busy === s.id ? <Loader2 aria-hidden className="size-5 animate-spin" /> : <Icon aria-hidden className="size-5" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between gap-2 font-medium text-ink-1">
                      {s.title}
                      <ArrowRight aria-hidden className="size-4 text-ink-3 transition-transform group-hover:translate-x-0.5 group-hover:text-accent" />
                    </span>
                    <span className="mt-1 block text-sm text-ink-2">{s.description}</span>
                  </span>
                </button>
              );
            })}
            {!samples.length && !error && [0, 1, 2, 3].map((i) => <div key={i} className="h-[92px] animate-pulse rounded-card bg-subtle" />)}
          </div>
        </section>

        <section aria-labelledby="trust-h" className="mt-14 rounded-card border border-line bg-subtle/60 p-6">
          <h2 id="trust-h" className="flex items-center gap-2 font-semibold">
            <ShieldCheck aria-hidden className="size-5 text-good" />
            Your data stays yours
          </h2>
          <ul className="mt-4 grid gap-4 text-sm text-ink-2 sm:grid-cols-3">
            {TRUST.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-start gap-2.5">
                <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3" />
                {text}
              </li>
            ))}
          </ul>
        </section>
      </main>
    </div>
  );
}
