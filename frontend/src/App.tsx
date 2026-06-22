import { Routes, Route } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Pipeline from "./pages/Pipeline";
import Search from "./pages/Search";
import Eval from "./pages/Eval";
import DataExplorer from "./pages/DataExplorer";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/pipeline" element={<Pipeline />} />
        <Route path="/search" element={<Search />} />
        <Route path="/eval" element={<Eval />} />
        <Route path="/data" element={<DataExplorer />} />
      </Route>
    </Routes>
  );
}
