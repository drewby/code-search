import { useState, useRef, useEffect } from "react";

interface Props {
  term: string;
  definition: string;
  target?: string;
  children: React.ReactNode;
}

export default function InfoTooltip({ term, definition, target, children }: Props) {
  const [show, setShow] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!show) return;
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setShow(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [show]);

  return (
    <span className="relative inline-flex items-center gap-1" ref={ref}>
      {children}
      <button
        onClick={() => setShow(!show)}
        onMouseEnter={() => setShow(true)}
        onMouseLeave={() => setShow(false)}
        className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-full border border-gray-600 text-[9px] text-gray-500 hover:text-indigo-400 hover:border-indigo-400 transition-colors cursor-help"
        aria-label={`Info: ${term}`}
      >
        ?
      </button>
      {show && (
        <div className="absolute z-50 bottom-full left-0 mb-2 w-72 p-3 bg-gray-800 border border-gray-700 rounded-lg shadow-xl text-xs animate-in fade-in duration-150">
          <p className="font-semibold text-indigo-300 mb-1">{term}</p>
          <p className="text-gray-300 leading-relaxed">{definition}</p>
          {target && <p className="text-gray-500 mt-1.5">Target: <span className="text-emerald-400">{target}</span></p>}
        </div>
      )}
    </span>
  );
}
