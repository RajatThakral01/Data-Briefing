"use client";

import { useState } from "react";
import { Button, ROLE_LABEL, SlideOver } from "@/components/ds";
import type { ColumnProfile, Role, Sensitivity } from "@/lib/types";

const SENSITIVITY: Record<Sensitivity, string> = {
  public: "Public — fine to show",
  internal: "Internal — business data",
  personal: "Personal — about a person",
  highly_sensitive: "Sensitive — salary, health, ID numbers",
};

/** Correct how a column was read. Saving updates this column now; the rest updates with the report.
 * The parent keys it by column, so each column starts with a fresh draft. */
export function ColumnEditor({
  column,
  onClose,
  onSave,
}: {
  column: ColumnProfile | null;
  onClose: () => void;
  onSave: (changes: Partial<ColumnProfile>) => Promise<void>;
}) {
  const [draft, setDraft] = useState<Partial<ColumnProfile>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!column) return null;
  const value = <K extends keyof ColumnProfile>(key: K) => (draft[key] ?? column[key]) as ColumnProfile[K];
  const changed = Object.keys(draft).filter((k) => draft[k as keyof ColumnProfile] !== column[k as keyof ColumnProfile]);
  const field = "mt-1.5 h-10 w-full rounded-control border border-line-strong bg-card px-3 text-base text-ink-1";

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await onSave(Object.fromEntries(changed.map((k) => [k, draft[k as keyof ColumnProfile]])));
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "We couldn’t save that. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <SlideOver open onClose={onClose} title={`Edit “${column.label}”`} description={`Column ${column.name} in your file.`}>
      <div className="space-y-5">
        <label className="block text-sm font-medium text-ink-2">
          Name
          <input className={field} value={value("label")} maxLength={60} onChange={(e) => setDraft((d) => ({ ...d, label: e.target.value }))} />
        </label>
        <label className="block text-sm font-medium text-ink-2">
          What it means
          <textarea
            className={`${field} h-auto min-h-[84px] py-2`}
            value={value("description")}
            maxLength={300}
            onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
          />
        </label>
        <label className="block text-sm font-medium text-ink-2">
          How we use it
          <select className={field} value={value("role")} onChange={(e) => setDraft((d) => ({ ...d, role: e.target.value as Role }))}>
            {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm font-medium text-ink-2">
          Privacy
          <select
            className={field}
            value={value("sensitivity")}
            onChange={(e) => setDraft((d) => ({ ...d, sensitivity: e.target.value as Sensitivity }))}
          >
            {(Object.keys(SENSITIVITY) as Sensitivity[]).map((s) => (
              <option key={s} value={s}>
                {SENSITIVITY[s]}
              </option>
            ))}
          </select>
        </label>
        {value("role") === "metric" && (
          <label className="flex items-center gap-2.5 text-sm text-ink-1">
            <input
              type="checkbox"
              className="size-4 accent-[var(--accent)]"
              checked={value("is_main_metric")}
              onChange={(e) => setDraft((d) => ({ ...d, is_main_metric: e.target.checked }))}
            />
            This is the main number the report should focus on
          </label>
        )}
        <p className="rounded-control bg-warn-wash px-3 py-2.5 text-sm text-warn">
          Changing how a column is read starts the cleaning step again, so any fixes you switched on or off will go back to our suggestions.
        </p>
        {error && <p className="text-sm text-bad">{error}</p>}
        <div className="flex gap-2">
          <Button variant="primary" onClick={save} disabled={!changed.length || saving}>
            {saving ? "Saving…" : "Save"}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </SlideOver>
  );
}
