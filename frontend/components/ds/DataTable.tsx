import { cn } from "@/lib/utils";

export interface Column {
  key: string;
  label: string;
  numeric?: boolean;
}

/** Plain, readable table: numbers right-aligned in tabular figures. */
export function DataTable({
  columns,
  rows,
  caption,
  maxRows,
  className,
}: {
  columns: Column[];
  rows: (string | number)[][];
  caption?: string;
  maxRows?: number;
  className?: string;
}) {
  const shown = maxRows ? rows.slice(0, maxRows) : rows;
  return (
    <div className={cn("overflow-x-auto rounded-control border border-line", className)}>
      <table className="w-full border-collapse text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="bg-subtle/60">
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={cn("px-3 py-2 text-left font-medium text-ink-2", c.numeric && "text-right")}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((row, i) => (
            <tr key={i} className="border-t border-line">
              {row.map((cell, j) => (
                <td key={j} className={cn("px-3 py-2 text-ink-1", columns[j]?.numeric && "tabular text-right")}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {maxRows && rows.length > maxRows && (
        <p className="border-t border-line px-3 py-2 text-xs text-ink-3">
          Showing {maxRows} of {rows.length.toLocaleString("en-US")} rows
        </p>
      )}
    </div>
  );
}
