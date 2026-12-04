"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { api, ApiError, type AnalysisStatus, type Dataset } from "@/lib/api";
import type { ReportActions, ReportData } from "./actions";
import { ProgressView } from "./ProgressView";
import { ReportView } from "./ReportView";

type Phase = "loading" | "progress" | "report" | "expired" | "failed";

/** The live report: start or follow the analysis, then show it. */
export function ReportScreen({ id }: { id: string }) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [status, setStatus] = useState<AnalysisStatus | null>(null);
  const [data, setData] = useState<ReportData | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const source = useRef<EventSource | null>(null);
  const poll = useRef<number | null>(null);
  /** False once the page has gone away: nothing may start following after that. */
  const alive = useRef(true);

  const stopFollowing = () => {
    source.current?.close();
    source.current = null;
    if (poll.current) window.clearTimeout(poll.current);
    poll.current = null;
  };

  const fail = useCallback((e: unknown) => {
    stopFollowing();
    if (e instanceof ApiError && (e.code === "session_expired" || e.code === "not_found" || e.status === 404)) {
      setPhase("expired");
      return;
    }
    setMessage(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    setPhase("failed");
  }, []);

  const loadAll = useCallback(async () => {
    stopFollowing();
    try {
      const [ds, profile, cleaning, analysis] = await Promise.all([api.dataset(id), api.profile(id), api.cleaning(id), api.analysis(id)]);
      if (!alive.current) return;
      setData({ dataset: ds, profile, cleaning, analysis });
      setVersion((v) => v + 1); // a fresh report view for fresh data
      setPhase("report");
      window.scrollTo({ top: 0 });
    } catch (e) {
      if (alive.current) fail(e);
    }
  }, [id, fail]);

  const onStatus = useCallback(
    (raw: Partial<AnalysisStatus>) => {
      // Error events from the stream (timeout, session gone) carry no step list.
      const s: AnalysisStatus = { state: raw.state ?? "error", step: raw.step ?? null, steps: raw.steps ?? [], error: raw.error ?? null };
      if (s.state === "done") {
        stopFollowing();
        loadAll();
      } else if (s.state === "error") {
        stopFollowing();
        setMessage(s.error ?? "Something went wrong. Please try again.");
        setPhase("failed");
      } else if (s.state === "idle") {
        // The result was invalidated while we were following (e.g. an edit in another tab).
        stopFollowing();
      }
      setStatus(s);
    },
    [loadAll],
  );

  const follow = useCallback(() => {
    if (!alive.current) return;
    stopFollowing();
    setPhase("progress");
    // Polling: one request at a time, and a few network blips are tolerated before giving up.
    let misses = 0;
    const pollOnce = () => {
      poll.current = window.setTimeout(async () => {
        try {
          const s = await api.status(id);
          misses = 0;
          if (poll.current === null) return; // stopped while the request was in flight
          onStatus(s);
          if (s.state === "running") pollOnce();
        } catch (e) {
          if (poll.current === null) return;
          if (e instanceof ApiError && e.status === 404) return fail(e);
          if (++misses >= 5) return fail(e);
          pollOnce();
        }
      }, 1000);
    };
    const startPolling = () => {
      source.current?.close();
      source.current = null;
      if (poll.current) return;
      pollOnce();
    };
    if (typeof EventSource === "undefined") return startPolling();
    const es = new EventSource(api.eventsUrl(id));
    source.current = es;
    const handle = (e: Event) => {
      const data = (e as MessageEvent).data;
      if (!data) return startPolling(); // the connection dropped: carry on by polling
      try {
        onStatus(JSON.parse(data) as AnalysisStatus);
      } catch {
        startPolling();
      }
    };
    es.addEventListener("progress", handle);
    es.addEventListener("done", handle);
    es.addEventListener("error", handle);
  }, [id, onStatus, fail]);

  /** Start (or join) the analysis. Throws if it can't start, so each caller decides how to show that. */
  const run = useCallback(async () => {
    const s = await api.startAnalysis(id);
    if (!alive.current) return;
    setStatus(s);
    if (s.state === "done") await loadAll();
    else follow();
  }, [id, follow, loadAll]);

  const start = useCallback(async () => {
    try {
      await run();
      setMessage(null);
    } catch (e) {
      if (alive.current) fail(e);
    }
  }, [run, fail]);

  useEffect(() => {
    alive.current = true;
    (async () => {
      try {
        const ds = await api.dataset(id);
        if (!alive.current) return;
        setDataset(ds);
        const s = await api.status(id);
        if (!alive.current) return;
        setStatus(s);
        if (s.state === "done") loadAll();
        else if (s.state === "running") follow();
        else start();
      } catch (e) {
        if (alive.current) fail(e);
      }
    })();
    return () => {
      alive.current = false;
      stopFollowing();
    };
  }, [id, follow, start, loadAll, fail]);

  const actions = useMemo<ReportActions>(
    () => ({
      ask: (q) => api.ask(id, q),
      conversation: async () => (await api.conversation(id)).turns,
      clearConversation: async () => {
        await api.clearConversation(id);
      },
      suggestions: async () => (await api.suggestions(id)).suggestions,
      decideFix: (fixId, applied) => api.decideFix(id, fixId, applied),
      editColumn: (name, changes) => api.editColumn(id, name, changes),
      rebuildCleaning: () => api.buildCleaning(id),
      update: async () => {
        await run(); // errors go back to the report, which stays up
        window.scrollTo({ top: 0 });
      },
      filterOptions: () => api.filterOptions(id),
      dashboard: (body) => api.dashboard(id, body),
      usage: () => api.usage(id),
      audit: (failuresOnly) => api.audit(id, failuresOnly),
      exportUrl: (file) => api.exportUrl(id, file),
    }),
    [id, run],
  );

  if (phase === "expired") {
    return (
      <main id="main" className="mx-auto max-w-prose px-6 pt-20">
        <h1 className="text-3xl font-semibold">This report has expired</h1>
        <p className="mt-3 text-lg text-ink-2">Files and their reports are deleted 24 hours after upload, to keep your data private.</p>
        <Link href="/" className="mt-8 inline-flex h-10 items-center rounded-control bg-accent px-4 text-sm font-medium text-white hover:bg-accent-hover">
          Start again
        </Link>
      </main>
    );
  }
  if (phase === "report" && data) return <ReportView key={version} data={data} actions={actions} />;
  if (phase === "failed") {
    return <ProgressView dataset={dataset} status={{ state: "error", step: null, steps: [], error: message }} onRetry={start} />;
  }
  return <ProgressView dataset={dataset} status={status} onRetry={start} />;
}
