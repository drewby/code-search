import { useState } from "react";

interface Skill {
  name: string;
  domain: string;
  confidence: "low" | "medium" | "high";
  description: string;
  location: "squad" | "copilot";
  usedBy: string[];
  phases: string[];
  details: string;
}

const skills: Skill[] = [
  {
    name: "Experiment Research",
    domain: "Search Quality / ML Experiments",
    confidence: "high",
    description: "Research prior experiments and identify the next high-value experiment to run.",
    location: "squad",
    usedBy: ["Kane", "Ripley"],
    phases: ["Research"],
    details: `Gathers all prior experiment results from the metadata DB, builds a comparison table, identifies gaps in what's been tried, and ranks candidate experiments by expected impact, effort, and risk. Outputs a prioritized list of 1-3 candidates with hypotheses.

Key capabilities:
• Query experiments table for historical results
• Score candidates by impact × effort × risk
• Reference common IR/RAG improvement categories
• Account for user-suggested directions`,
  },
  {
    name: "Experiment Execution",
    domain: "Search Quality / Evaluation",
    confidence: "high",
    description: "Plan, execute, and analyze search quality experiments end-to-end.",
    location: "squad",
    usedBy: ["Parker", "Kane"],
    phases: ["Plan", "Execute", "Analyze"],
    details: `Covers the full lifecycle: hypothesis documentation, config creation, implementation (if needed), running the pipeline + eval harness, and producing a structured analysis report.

Key capabilities:
• Create isolated experiment configs (separate DB)
• Script template with 4-step structure (pipeline → eval → compare → record)
• Background execution with progress monitoring
• Structured report format (metrics table, verdict, cost analysis, next steps)
• Record results to metadata DB for dashboard visibility`,
  },
  {
    name: "Experiment Workflow",
    domain: "Process / Orchestration",
    confidence: "high",
    description: "Coordinator-level orchestration for multi-phase experiment lifecycle.",
    location: "copilot",
    usedBy: ["Coordinator"],
    phases: ["Research", "Plan", "Execute", "Analyze"],
    details: `Defines which roles handle each experiment phase, handoff points between agents, parallelism opportunities, and decision gates requiring user input.

Routing:
• Research & Analysis → Search/Retrieval specialist (Kane)
• Planning & Execution → Pipeline/ML specialist (Parker)
• Architecture review → Lead (Ripley)

Decision gates (user input required):
1. After Research: approve experiment candidate
2. After Analysis: adopt results or iterate`,
  },
  {
    name: "Code ↔ Documentation Sync",
    domain: "Code Quality",
    confidence: "high",
    description: "Keep pipeline module docstrings and design docs in sync.",
    location: "squad",
    usedBy: ["All agents"],
    phases: ["Implementation"],
    details: `Every pipeline strategy module has a docstring preamble that acts as a quick-reference card. When code changes, docs must update (and vice versa).

Checklist:
• Module docstring matches design doc
• Default values consistent
• New tunables documented in both places
• Strategy IDs match between code and docs`,
  },
];

const confidenceColors = {
  low: "bg-yellow-900/30 text-yellow-400 border-yellow-700",
  medium: "bg-blue-900/30 text-blue-400 border-blue-700",
  high: "bg-green-900/30 text-green-400 border-green-700",
};

const phaseColors: Record<string, string> = {
  Research: "bg-purple-900/40 text-purple-300 border-purple-700",
  Plan: "bg-blue-900/40 text-blue-300 border-blue-700",
  Execute: "bg-amber-900/40 text-amber-300 border-amber-700",
  Analyze: "bg-emerald-900/40 text-emerald-300 border-emerald-700",
  Implementation: "bg-indigo-900/40 text-indigo-300 border-indigo-700",
};

export default function Skills() {
  const [expanded, setExpanded] = useState<string | null>(null);

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-xl font-semibold">Skills</h2>
        <p className="text-gray-400 text-sm mt-1">
          Reusable knowledge patterns that guide how the AI squad performs work. Skills encode best practices learned from past experiments and development cycles.
        </p>
      </div>

      {/* Skill locations legend */}
      <div className="flex gap-4 text-xs text-gray-500">
        <span className="flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-indigo-500"></span>
          Squad skill — team-level knowledge
        </span>
        <span className="flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
          Copilot skill — orchestration knowledge
        </span>
      </div>

      {/* Experiment workflow diagram */}
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-5">
        <h3 className="text-sm font-medium text-gray-300 mb-4">Experiment Lifecycle & Skills</h3>
        <div className="flex items-center gap-2 overflow-x-auto pb-2">
          {["Research", "Plan", "Execute", "Analyze"].map((phase, i) => (
            <div key={phase} className="flex items-center gap-2">
              <div className={`px-3 py-2 rounded border text-xs font-medium whitespace-nowrap ${phaseColors[phase]}`}>
                {phase}
              </div>
              {i < 3 && <span className="text-gray-600">→</span>}
            </div>
          ))}
        </div>
        <p className="text-xs text-gray-500 mt-3">
          Each phase uses specific skills and routes to the appropriate specialist. User approval gates exist after Research (pick experiment) and after Analysis (adopt or iterate).
        </p>
      </div>

      {/* Skills list */}
      <div className="space-y-3">
        {skills.map((skill) => (
          <div
            key={skill.name}
            className="bg-gray-900 border border-gray-800 rounded-lg overflow-hidden"
          >
            <button
              onClick={() => setExpanded(expanded === skill.name ? null : skill.name)}
              className="w-full flex items-center gap-4 p-4 text-left hover:bg-gray-800/50 transition-colors"
            >
              {/* Location indicator */}
              <span
                className={`w-2 h-2 rounded-full shrink-0 ${
                  skill.location === "squad" ? "bg-indigo-500" : "bg-emerald-500"
                }`}
              ></span>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-gray-200">{skill.name}</span>
                  <span className={`px-1.5 py-0.5 text-[10px] rounded border ${confidenceColors[skill.confidence]}`}>
                    {skill.confidence}
                  </span>
                </div>
                <p className="text-xs text-gray-500 mt-0.5 truncate">{skill.description}</p>
              </div>

              {/* Phases */}
              <div className="flex gap-1 shrink-0">
                {skill.phases.map((phase) => (
                  <span
                    key={phase}
                    className={`px-1.5 py-0.5 text-[10px] rounded border ${phaseColors[phase] || "bg-gray-800 text-gray-400 border-gray-700"}`}
                  >
                    {phase}
                  </span>
                ))}
              </div>

              {/* Expand indicator */}
              <span className="text-gray-600 text-sm shrink-0">
                {expanded === skill.name ? "▼" : "▶"}
              </span>
            </button>

            {expanded === skill.name && (
              <div className="px-4 pb-4 border-t border-gray-800 pt-3">
                <div className="flex gap-4 text-xs text-gray-500 mb-3">
                  <span>Domain: {skill.domain}</span>
                  <span>Used by: {skill.usedBy.join(", ")}</span>
                  <span>Source: .{skill.location}/skills/</span>
                </div>
                <pre className="text-xs text-gray-400 whitespace-pre-wrap font-sans leading-relaxed">
                  {skill.details}
                </pre>
              </div>
            )}
          </div>
        ))}
      </div>

      {/* How to use */}
      <div className="bg-indigo-950/30 border border-indigo-800/50 rounded-lg p-4">
        <h3 className="text-sm font-medium text-indigo-300 mb-2">Using Skills</h3>
        <div className="text-xs text-gray-400 space-y-2">
          <p>Skills are automatically applied when the squad handles relevant work. You can also reference them directly:</p>
          <ul className="list-disc list-inside space-y-1 text-gray-500">
            <li><span className="text-gray-300">"What should we experiment with next?"</span> → triggers experiment-research skill</li>
            <li><span className="text-gray-300">"Run an experiment testing vector-only retrieval"</span> → triggers experiment-execution skill</li>
            <li><span className="text-gray-300">"Kane, analyze the results"</span> → routes to specialist with analysis skill</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
