import { useState } from "react";

// 8-bit pixel art avatars as inline SVGs
// Each avatar is a 16x16 pixel grid rendered at 80x80
// Characters are distinct fictional archetypes matching their roles

function PixelAvatar({ pixels, bg }: { pixels: string[]; bg: string }) {
  return (
    <svg viewBox="0 0 16 16" width="80" height="80" className="rounded-lg border border-gray-700" style={{ imageRendering: "pixelated" }}>
      <rect width="16" height="16" fill={bg} />
      {pixels.map((row, y) =>
        row.split("").map((cell, x) => {
          if (cell === ".") return null;
          const color =
            cell === "#" ? "#e2e8f0" :
            cell === "@" ? "#818cf8" :
            cell === "%" ? "#34d399" :
            cell === "&" ? "#fbbf24" :
            cell === "^" ? "#f87171" :
            cell === "~" ? "#67e8f9" :
            cell === "+" ? "#c084fc" :
            cell === "=" ? "#fb923c" :
            cell === "o" ? "#f0abfc" :
            cell === "x" ? "#4ade80" :
            "#94a3b8";
          return <rect key={`${x}-${y}`} x={x} y={y} width="1" height="1" fill={color} />;
        })
      )}
    </svg>
  );
}

// Distinct 8-bit characters for each team member
const avatars: Record<string, { pixels: string[]; bg: string }> = {
  // Ripley: Wizard/Mage with pointy hat and staff — the architect who designs systems
  ripley: {
    bg: "#1e1b4b",
    pixels: [
      "......@@........",
      ".....@@@@.......",
      "....@@@@@@......",
      "...@@@@@@@@.....",
      "..@@@@@@@@@@....",
      "...#@@##@@#.....",
      "...#@@@@@@#.....",
      "...#@#@@#@#.....",
      "....#@..@#......",
      "..@@@@@@@@@@....",
      ".@@@@@@@@@@@@...",
      "..@@@@@@@@@@....",
      "...@@@@@@@@.....",
      "....@@..@@......",
      "....@@..@@......",
      "...@@@..@@@.....",
    ],
  },
  // Dallas: Commander with helmet visor and epaulets — the TPM who coordinates
  dallas: {
    bg: "#1a2e1a",
    pixels: [
      "..&&&&&&&&&&....",
      ".&&&&&&&&&&&&...",
      ".&&##&&&&##&&...",
      ".&&&&&&&&&&&&...",
      "..&&&#..#&&&....",
      "..&&&&&&&&&&....",
      "...&&&&&&&&.....",
      "....&&..&&......",
      "..&&&&&&&&&&....",
      ".&&&&&&&&&&&&...",
      "&&&&&&&&&&&&&&&.",
      ".&&&&&&&&&&&&...",
      "..&&&&&&&&&&....",
      "...&&....&&.....",
      "...&&....&&.....",
      "..&&&&..&&&&....",
    ],
  },
  // Kane: Detective/Explorer with magnifying glass — the search specialist
  kane: {
    bg: "#1b2838",
    pixels: [
      "......~~~.......",
      ".....~~~~~......",
      "....~~~~~~~.....",
      "....~~#.#~~.....",
      "....~~~~~~~.....",
      "....~~..~~~.....",
      ".....~~~~~......",
      "......~~~.......",
      "...#~~~~~~~.....",
      "..~~~~~~~~~~~...",
      "..~~~~###~~~....",
      "..~~~~~~~~~.##..",
      "...~~~~~~~..##..",
      "...~~..~~...#...",
      "...~~..~~.......",
      "..~~~..~~~......",
    ],
  },
  // Parker: Robot/Mech with gears and antenna — the pipeline engineer
  parker: {
    bg: "#1a2818",
    pixels: [
      ".......%%.......",
      "......%%%%......",
      "...%%%%%%%%%%...",
      "..%##%%##%%##%..",
      "..%%%%%%%%%%%%..",
      "..%##%%%%%##%..",
      "..%%%%%.%%%%%..",
      "..%%%%%%%%%%%%..",
      "...%%%%%%%%%%...",
      "..%%%%%%%%%%%%..",
      ".%%%%%%%%%%%%%#.",
      ".%%#%%####%%#%#.",
      ".%%%%%%%%%%%%%%.",
      "..%%%%%.%%%%%...",
      "...%%%...%%%....",
      "..%%%%%,%%%%%...",
    ],
  },
  // Lambert: Knight with shield — the backend/API defender
  lambert: {
    bg: "#1f1520",
    pixels: [
      "....@@@@@@......",
      "...@@@@@@@@.....",
      "...@@#..#@@.....",
      "...@@@@@@@@.....",
      "....@@@@@@......",
      "..@@@@@@@@@@....",
      ".@@@@@@@@@@@@...",
      ".@@@@@@@@@@@@...",
      ".@@@@@@@@@@@@...",
      "..@@@@@@@@@@..+.",
      "...@@@@@@@@..++.",
      "...@@@@@@@@.+++.",
      "....@@..@@..++..",
      "....@@..@@.+....",
      "...@@@..@@@.....",
      "..@@@@..@@@@....",
    ],
  },
  // Brett: Dwarf/Builder with hard hat and wrench — the infra engineer
  brett: {
    bg: "#1a1a2e",
    pixels: [
      "..^^^^^^^^^^^^..",
      ".^^^^^^^^^^^^^^.",
      ".^^^^^^^^^^^^^^.",
      "...^^#..#^^.....",
      "...^^^^^^^^.....",
      "...^^#^^#^^.....",
      "....^^..^^......",
      "...^^^^^^^^.....",
      "..^^^^^^^^^^^^..",
      ".^^^^^^^^^^^^^^.",
      ".^^#^^^^^^^^#^..",
      ".^^^^^^^^^^^^^^.",
      "..^^^^^^^^^^^^..",
      "...^^^^.^^^^....",
      "..^^^^...^^^^...",
      ".^^^^^...^^^^^..",
    ],
  },
  // Ash: Painter/Artist with beret and palette — the designer
  ash: {
    bg: "#2e1a2e",
    pixels: [
      "...&&&&&&&&.....",
      "..&&&&&&&&&&....",
      "..&&&&&&&&&&....",
      "...&&#..#&&.....",
      "...&&&&&&&&.....",
      "...&&#&&# &.....",
      "....&&..&&......",
      ".....&&&&.......",
      "...&&&&&&&&.....",
      "..&&&&&&&&&&....",
      "..&&&&&&&&&&....",
      "..&&&&&&&&.=....",
      "...&&&&&&.===...",
      "...&&..&.=^~%=..",
      "...&&..&..===...",
      "..&&&..&&&......",
    ],
  },
  // Scribe: Scroll/paper — the silent logger
  scribe: {
    bg: "#1a1a1a",
    pixels: [
      "................",
      "..############..",
      ".#############..",
      ".##..........#..",
      ".##.###.####.#..",
      ".##..........#..",
      ".##.########.#..",
      ".##..........#..",
      ".##.######...#..",
      ".##..........#..",
      ".##.########.#..",
      ".##..........#..",
      ".##.####.....#..",
      ".##..........#..",
      "..############..",
      "...###########..",
    ],
  },
};

interface TeamMember {
  name: string;
  role: string;
  emoji: string;
  description: string;
  focus: string[];
}

const team: TeamMember[] = [
  {
    name: "Ripley",
    role: "Dev Lead / Architect",
    emoji: "🏗️",
    description: "System design authority and technical quality owner. Reviews architecture decisions and enforces standards.",
    focus: ["Architecture", "Code Review", "Design Decisions"],
  },
  {
    name: "Dallas",
    role: "Technical Program Manager",
    emoji: "🎯",
    description: "Owns the roadmap, cross-team dependencies, and coordination between pipeline, search, and infrastructure work.",
    focus: ["Roadmap", "Sprint Planning", "Coordination"],
  },
  {
    name: "Kane",
    role: "Search / Retrieval Engineer",
    emoji: "🔍",
    description: "The heart of the project. Builds and owns the retrieval pipeline, search quality metrics, and experiment research.",
    focus: ["Hybrid Search", "Evaluation", "Experiment Research", "RRF Fusion"],
  },
  {
    name: "Parker",
    role: "Data / ML Pipeline Engineer",
    emoji: "🔧",
    description: "Builds the ingestion pipeline from webhook to searchable index. Owns experiment execution and pipeline operations.",
    focus: ["Chunking", "Embeddings", "Experiment Execution", "Deduplication"],
  },
  {
    name: "Lambert",
    role: "Backend / API Engineer",
    emoji: "⚙️",
    description: "Builds the API layer, server endpoints, and integrates the search pipeline with the frontend.",
    focus: ["FastAPI", "REST Endpoints", "Query API"],
  },
  {
    name: "Brett",
    role: "Infrastructure / Platform Engineer",
    emoji: "☁️",
    description: "Owns Azure infrastructure, Bicep IaC, monitoring, and the operational platform.",
    focus: ["Azure", "IaC", "Container Apps", "AI Search"],
  },
  {
    name: "Ash",
    role: "Designer",
    emoji: "🎨",
    description: "Owns the search results experience, admin dashboard UX, and visual design of the research UI.",
    focus: ["UI/UX", "Data Visualization", "Accessibility"],
  },
  {
    name: "Scribe",
    role: "Session Logger",
    emoji: "📋",
    description: "Silent background agent. Maintains decisions log, cross-agent context sharing, and session history.",
    focus: ["Decisions", "Memory", "Session Logs"],
  },
];

export default function Team() {
  const [selected, setSelected] = useState<TeamMember | null>(null);

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-xl font-semibold">AI Squad</h2>
        <p className="text-gray-400 text-sm mt-1">
          Meet the team that powers experiment research, execution, and evaluation. Each member is an AI specialist with a defined role and expertise.
        </p>
      </div>

      {/* How it works */}
      <div className="bg-indigo-950/30 border border-indigo-800/50 rounded-lg p-4">
        <h3 className="text-sm font-medium text-indigo-300 mb-2">How the Squad works</h3>
        <p className="text-gray-400 text-xs leading-relaxed">
          The squad is an AI team that collaborates on code search experiments. Address a member by name to route work to them,
          or describe what you need and the coordinator will dispatch the right specialist. Members share decisions and build on
          each other's work — Kane researches experiments, Parker executes them, and Ripley reviews results.
        </p>
      </div>

      {/* Team grid */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {team.map((member) => (
          <button
            key={member.name}
            onClick={() => setSelected(selected?.name === member.name ? null : member)}
            className={`flex flex-col items-center gap-2 p-4 rounded-lg border transition-all text-center ${
              selected?.name === member.name
                ? "bg-indigo-900/30 border-indigo-600"
                : "bg-gray-900 border-gray-800 hover:border-gray-600"
            }`}
          >
            <PixelAvatar
              pixels={avatars[member.name.toLowerCase()]?.pixels || avatars.scribe.pixels}
              bg={avatars[member.name.toLowerCase()]?.bg || "#1a1a1a"}
            />
            <div>
              <div className="text-sm font-medium text-gray-200">
                {member.emoji} {member.name}
              </div>
              <div className="text-xs text-gray-500">{member.role}</div>
            </div>
          </button>
        ))}
      </div>

      {/* Selected member detail */}
      {selected && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-5 animate-in fade-in">
          <div className="flex items-start gap-4">
            <PixelAvatar
              pixels={avatars[selected.name.toLowerCase()]?.pixels || avatars.scribe.pixels}
              bg={avatars[selected.name.toLowerCase()]?.bg || "#1a1a1a"}
            />
            <div className="flex-1">
              <h3 className="text-lg font-semibold text-gray-100">
                {selected.emoji} {selected.name}
              </h3>
              <p className="text-sm text-indigo-400">{selected.role}</p>
              <p className="text-sm text-gray-400 mt-2">{selected.description}</p>
              <div className="flex flex-wrap gap-2 mt-3">
                {selected.focus.map((tag) => (
                  <span
                    key={tag}
                    className="px-2 py-0.5 text-xs rounded-full bg-gray-800 text-gray-300 border border-gray-700"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Experiment workflow callout */}
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-5">
        <h3 className="text-sm font-medium text-gray-300 mb-3">Experiment Workflow</h3>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          {[
            { phase: "1. Research", agent: "Kane", desc: "Analyze past experiments, identify candidates" },
            { phase: "2. Plan", agent: "Parker", desc: "Create config, implement new components" },
            { phase: "3. Execute", agent: "Parker", desc: "Run pipeline + evaluation harness" },
            { phase: "4. Analyze", agent: "Kane", desc: "Interpret metrics, write report" },
          ].map((step) => (
            <div key={step.phase} className="bg-gray-800/50 border border-gray-700 rounded p-3">
              <div className="text-xs font-medium text-indigo-400">{step.phase}</div>
              <div className="text-xs text-gray-500 mt-0.5">→ {step.agent}</div>
              <div className="text-xs text-gray-400 mt-1">{step.desc}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
