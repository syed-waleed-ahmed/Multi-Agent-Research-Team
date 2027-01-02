import type { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { sheetClasses } from "../ui/styles";

interface DataTableProps {
  caption: string;
  /** The first column names the row; the others hold numbers. */
  columns: readonly string[];
  rows: readonly { key: string; cells: readonly ReactNode[] }[];
}

/** Figures by row, for reading across and comparing down. */
export function DataTable({ caption, columns, rows }: DataTableProps) {
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a wide table scrolls with the arrow keys
    <div role="region" aria-label={caption} tabIndex={0} className={cn(sheetClasses, "overflow-x-auto")}>
      <table className="w-full text-left text-sm tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-line-strong">
          <tr>
            {columns.map((column, index) => (
              <th
                key={column}
                scope="col"
                className={cn(
                  "px-4 py-2.5 font-semibold whitespace-nowrap sm:px-5",
                  index > 0 ? "text-right" : "sticky left-0 bg-surface",
                )}
              >
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map(({ key, cells }) => (
            <tr key={key}>
              {cells.map((cell, index) =>
                index === 0 ? (
                  <th key={index} scope="row" className="sticky left-0 bg-surface px-4 py-2.5 font-medium whitespace-nowrap sm:px-5">
                    {cell}
                  </th>
                ) : (
                  <td key={index} className="px-4 py-2.5 text-right whitespace-nowrap sm:px-5">
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
