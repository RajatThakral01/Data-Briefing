import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import { cn } from "@/lib/utils";

export interface DeltaValue {
  direction: "up" | "down" | "flat";
  size: string;
  good: boolean | null;
}

/** A change, never colour alone: arrow + sign + words, coloured only when we know good from bad. */
export function Delta({ delta, suffix, className }: { delta: DeltaValue; suffix?: string; className?: string }) {
  const Icon = delta.direction === "up" ? ArrowUpRight : delta.direction === "down" ? ArrowDownRight : ArrowRight;
  const sign = delta.direction === "up" ? "+" : delta.direction === "down" ? "−" : "";
  const tone = delta.good === true ? "text-good" : delta.good === false ? "text-bad" : "text-ink-2";
  const words = delta.direction === "flat" ? "flat" : `${delta.direction} ${delta.size}`;
  return (
    <span className={cn("inline-flex items-center gap-1 text-sm font-medium", tone, className)}>
      <Icon aria-hidden className="size-4 shrink-0" strokeWidth={2.25} />
      <span className="sr-only">{words}</span>
      <span aria-hidden className="tabular">
        {sign}
        {delta.direction === "flat" ? "flat" : delta.size}
      </span>
      {suffix && <span className="font-normal text-ink-3">{suffix}</span>}
    </span>
  );
}
