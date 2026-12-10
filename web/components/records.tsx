"use client";

import { Badge, Card } from "./ui";

/** Records returned by the DB specialist (read-only lookup in the gold tables). */
export function RecordsCard({ table, rows }: { table: string; rows: Record<string, unknown>[] }) {
  const columns = Object.keys(rows[0] ?? {});
  return (
    <Card>
      <div className="flex items-center gap-2">
        <h2 className="text-[17px] font-semibold tracking-tight">Records</h2>
        <Badge tone="neutral">{table}</Badge>
      </div>
      {rows.length === 0 ? (
        <p className="mt-3 text-[12px] text-muted">No matching records.</p>
      ) : (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-[11.5px]">
            <thead>
              <tr className="text-muted">
                {columns.map((column) => (
                  <th key={column} className="whitespace-nowrap pb-1 pr-4 font-medium">{column}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index} className="border-t border-line/60">
                  {columns.map((column) => (
                    <td key={column} className="whitespace-nowrap py-1 pr-4">
                      {row[column] === null || row[column] === undefined ? "-" : String(row[column])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
