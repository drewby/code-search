interface Props {
  code: string;
  language?: string;
  startLine?: number;
}

export default function CodeBlock({ code, language, startLine }: Props) {
  return (
    <div className="relative rounded bg-gray-950 border border-gray-800 overflow-x-auto">
      {language && (
        <span className="absolute top-1 right-2 text-[10px] text-gray-600 uppercase">{language}</span>
      )}
      <pre className="p-3 text-xs leading-relaxed text-gray-300 font-mono whitespace-pre">
        {startLine !== undefined
          ? code.split("\n").map((line, i) => (
              <span key={i} className="flex">
                <span className="w-8 text-gray-600 select-none text-right mr-3 shrink-0">
                  {startLine + i}
                </span>
                <span>{line}</span>
              </span>
            ))
          : code}
      </pre>
    </div>
  );
}
