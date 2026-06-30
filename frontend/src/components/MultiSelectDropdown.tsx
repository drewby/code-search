import { useEffect, useRef, useState } from "react";

interface MultiSelectDropdownProps {
  label: string;
  options: string[];
  selected: string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
}

export default function MultiSelectDropdown({
  label,
  options,
  selected,
  onChange,
  placeholder = "All",
}: MultiSelectDropdownProps) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const filtered = options.filter((o) =>
    o.toLowerCase().includes(filter.toLowerCase())
  );

  function toggle(value: string) {
    if (selected.includes(value)) {
      onChange(selected.filter((v) => v !== value));
    } else {
      onChange([...selected, value]);
    }
  }

  function clear() {
    onChange([]);
    setFilter("");
  }

  return (
    <div ref={ref} className="relative text-xs">
      <span className="text-gray-500 text-[10px] uppercase tracking-wide block mb-0.5">
        {label}
      </span>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300 w-44 text-left flex items-center gap-1 hover:border-gray-500 transition-colors"
      >
        {selected.length === 0 ? (
          <span className="text-gray-500">{placeholder}</span>
        ) : (
          <span className="truncate flex-1">
            {selected.length === 1 ? selected[0] : `${selected.length} selected`}
          </span>
        )}
        {selected.length > 0 && (
          <span
            onClick={(e) => { e.stopPropagation(); clear(); }}
            className="text-gray-500 hover:text-gray-200 ml-auto"
          >
            ✕
          </span>
        )}
        <span className="text-gray-600 ml-1">▾</span>
      </button>

      {/* Selected pills */}
      {selected.length > 1 && (
        <div className="flex flex-wrap gap-1 mt-1 max-w-44">
          {selected.map((v) => (
            <span
              key={v}
              className="bg-gray-800 text-gray-300 rounded px-1.5 py-0.5 text-[10px] flex items-center gap-0.5"
            >
              {v}
              <span
                onClick={() => toggle(v)}
                className="text-gray-500 hover:text-gray-200 cursor-pointer"
              >
                ✕
              </span>
            </span>
          ))}
        </div>
      )}

      {open && (
        <div className="absolute z-50 mt-1 w-56 bg-gray-900 border border-gray-700 rounded shadow-lg max-h-60 flex flex-col">
          <input
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Type to filter..."
            className="bg-gray-800 border-b border-gray-700 px-2 py-1.5 text-gray-300 text-xs outline-none w-full"
            autoFocus
          />
          <div className="overflow-y-auto flex-1">
            {filtered.length === 0 ? (
              <div className="px-2 py-2 text-gray-500 text-xs">No matches</div>
            ) : (
              filtered.map((opt) => (
                <label
                  key={opt}
                  className="flex items-center gap-2 px-2 py-1.5 hover:bg-gray-800 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={selected.includes(opt)}
                    onChange={() => toggle(opt)}
                    className="rounded border-gray-600 bg-gray-800 text-blue-500 focus:ring-0 focus:ring-offset-0"
                  />
                  <span className="text-gray-300 truncate">{opt}</span>
                </label>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
