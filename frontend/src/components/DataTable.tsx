interface Column<T> {
  key: string;
  label: string;
  render?: (row: T) => React.ReactNode;
}

interface Props<T> {
  columns: Column<T>[];
  rows: T[];
  onRowClick?: (row: T) => void;
  keyField: string;
}

export default function DataTable<T extends Record<string, any>>({
  columns,
  rows,
  onRowClick,
  keyField,
}: Props<T>) {
  return (
    <div className="overflow-x-auto border border-gray-800 rounded-lg">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-gray-800 bg-gray-900/50">
            {columns.map((col) => (
              <th key={col.key} className="text-left px-3 py-2 text-xs text-gray-500 font-medium uppercase">
                {col.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row[keyField]}
              onClick={() => onRowClick?.(row)}
              className={`border-b border-gray-800/50 ${onRowClick ? "cursor-pointer hover:bg-gray-800/50" : ""}`}
            >
              {columns.map((col) => (
                <td key={col.key} className="px-3 py-2 text-gray-300">
                  {col.render ? col.render(row) : String(row[col.key] ?? "")}
                </td>
              ))}
            </tr>
          ))}
          {rows.length === 0 && (
            <tr>
              <td colSpan={columns.length} className="px-3 py-6 text-center text-gray-600">
                No data
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
