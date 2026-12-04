import { CalendarDays, Hash, KeyRound, Lock, Pencil, Shapes, Type } from "lucide-react";
import type { ColumnProfile, Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Pill } from "./Pill";

export const ROLE_LABEL: Record<Role, string> = {
  metric: "Number to measure",
  dimension: "Grouping",
  time: "Date",
  identifier: "ID",
  ignore: "Not used",
};
const ROLE_ICON = { metric: Hash, dimension: Shapes, time: CalendarDays, identifier: KeyRound, ignore: Type };

const PRIVACY: Record<string, { label: string; tone: "warn" | "bad" } | undefined> = {
  personal: { label: "Personal", tone: "warn" },
  highly_sensitive: { label: "Sensitive", tone: "bad" },
};

/** What a column means, how we'll use it, and whether it's private. */
export function ColumnCard({
  column,
  onEdit,
  className,
}: {
  column: ColumnProfile;
  onEdit?: () => void;
  className?: string;
}) {
  const Icon = ROLE_ICON[column.role];
  const privacy = PRIVACY[column.sensitivity];
  return (
    <div className={cn("flex flex-col gap-3 rounded-card border border-line bg-card p-4", column.role === "ignore" && "opacity-70", className)}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-semibold text-ink-1" title={column.label}>
            {column.label}
          </p>
          {column.label !== column.name && <p className="truncate font-mono text-xs text-ink-3">{column.name}</p>}
        </div>
        {onEdit && (
          <button
            type="button"
            onClick={onEdit}
            aria-label={`Edit ${column.label}`}
            className="rounded-control p-1.5 text-ink-3 hover:bg-subtle hover:text-ink-1"
          >
            <Pencil className="size-4" aria-hidden />
          </button>
        )}
      </div>
      <p className="text-sm text-ink-2">{column.description}</p>
      <div className="flex flex-wrap gap-1.5">
        <Pill icon={<Icon aria-hidden />}>{ROLE_LABEL[column.role]}</Pill>
        {column.is_main_metric && <Pill tone="accent">Main number</Pill>}
        {privacy && (
          <Pill tone={privacy.tone} icon={<Lock aria-hidden />}>
            {privacy.label}
          </Pill>
        )}
        {column.user_edited.length > 0 && <Pill>Edited by you</Pill>}
      </div>
      <div className="mt-auto border-t border-line pt-3 text-xs text-ink-3">
        {column.stats.examples.length > 0 && (
          <p className="truncate">
            e.g. <span className="text-ink-2">{column.stats.examples.slice(0, 3).join(" · ")}</span>
          </p>
        )}
        <p className="mt-1">
          {column.stats.unique_count.toLocaleString("en-US")} different values
          {column.stats.missing_pct > 0 && ` · ${column.stats.missing_pct.toFixed(1)}% empty`}
        </p>
      </div>
    </div>
  );
}
