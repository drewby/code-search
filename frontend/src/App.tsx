import { Component, type ReactNode } from "react";
import { Routes, Route } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Pipeline from "./pages/Pipeline";
import Search from "./pages/Search";
import Eval from "./pages/Eval";
import DataExplorer from "./pages/DataExplorer";
import Learn from "./pages/Learn";
import Team from "./pages/Team";
import Skills from "./pages/Skills";
import Experiments from "./pages/Experiments";
import Settings from "./pages/Settings";

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-gray-950 flex items-center justify-center p-8">
          <div className="bg-red-950 border border-red-800 rounded-lg p-6 max-w-lg">
            <h2 className="text-red-300 font-semibold mb-2">Something crashed</h2>
            <pre className="text-red-400 text-xs whitespace-pre-wrap">{this.state.error.message}</pre>
            <button onClick={() => this.setState({ error: null })} className="mt-4 px-3 py-1 bg-red-800 text-red-200 rounded text-sm hover:bg-red-700">
              Retry
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  return (
    <ErrorBoundary>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/pipeline" element={<Pipeline />} />
          <Route path="/search" element={<Search />} />
          <Route path="/eval" element={<Eval />} />
          <Route path="/data" element={<DataExplorer />} />
          <Route path="/learn" element={<Learn />} />
          <Route path="/team" element={<Team />} />
          <Route path="/skills" element={<Skills />} />
          <Route path="/experiments" element={<Experiments />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
      </Routes>
    </ErrorBoundary>
  );
}
