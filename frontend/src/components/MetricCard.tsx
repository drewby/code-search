import InfoTooltip from "./InfoTooltip";

interface Props {
  label: string;
  value: string | number;
  sub?: string;
  tooltip?: { term: string; definition: string; target?: string };
}

export default function MetricCard({ label, value, sub, tooltip }: Props) {
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
      <div className="flex items-center gap-1">
        {tooltip ? (
          <InfoTooltip term={tooltip.term} definition={tooltip.definition} target={tooltip.target}>
            <p className="text-xs text-gray-500 uppercase tracking-wide">{label}</p>
          </InfoTooltip>
        ) : (
          <p className="text-xs text-gray-500 uppercase tracking-wide">{label}</p>
        )}
      </div>
      <p className="text-2xl font-semibold text-gray-100 mt-1">{value}</p>
      {sub && <p className="text-xs text-gray-500 mt-1">{sub}</p>}
    </div>
  );
}
