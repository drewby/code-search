import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";

interface DataPoint {
  label: string;
  [key: string]: string | number | undefined;
}

interface Props {
  data: DataPoint[];
  lines: { key: string; color: string; label?: string }[];
  height?: number;
}

export default function TrendChart({ data, lines, height = 200 }: Props) {
  if (data.length === 0) {
    return <p className="text-gray-600 text-sm">No data yet</p>;
  }
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 5, right: 10, left: 0, bottom: 5 }}>
        <XAxis dataKey="label" tick={{ fill: "#6b7280", fontSize: 10 }} />
        <YAxis tick={{ fill: "#6b7280", fontSize: 10 }} domain={[0, 1]} />
        <Tooltip
          contentStyle={{ backgroundColor: "#1f2937", border: "1px solid #374151", borderRadius: 6 }}
          labelStyle={{ color: "#9ca3af" }}
        />
        {lines.map((l) => (
          <Line
            key={l.key}
            type="monotone"
            dataKey={l.key}
            stroke={l.color}
            strokeWidth={2}
            dot={{ r: 3 }}
            name={l.label || l.key}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
