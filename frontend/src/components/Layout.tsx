import { NavLink, Outlet } from "react-router-dom";

const links = [
  { to: "/", label: "Dashboard", icon: "⊞" },
  { to: "/experiments", label: "Experiments", icon: "🧪" },
  { to: "/pipeline", label: "Pipeline", icon: "⟳" },
  { to: "/eval", label: "Evaluation", icon: "◈" },
  { to: "/search", label: "Search", icon: "⌕" },
  { to: "/data", label: "Data Explorer", icon: "☰" },
  { to: "/learn", label: "Learn", icon: "📖" },
  { to: "/team", label: "Squad", icon: "👾" },
  { to: "/skills", label: "Skills", icon: "⚡" },
];

export default function Layout() {
  return (
    <div className="flex h-screen overflow-hidden">
      {/* Sidebar */}
      <nav className="w-56 bg-gray-900 border-r border-gray-800 flex flex-col py-4 shrink-0">
        <div className="px-4 mb-6">
          <h1 className="text-lg font-bold text-indigo-400">CodeSearch</h1>
          <p className="text-xs text-gray-500">Research UI</p>
        </div>
        <div className="flex flex-col gap-1 px-2">
          {links.map((l) => (
            <NavLink
              key={l.to}
              to={l.to}
              end={l.to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-2 px-3 py-2 rounded text-sm transition-colors ${
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 font-medium"
                    : "text-gray-400 hover:bg-gray-800 hover:text-gray-200"
                }`
              }
            >
              <span className="text-base">{l.icon}</span>
              {l.label}
            </NavLink>
          ))}
        </div>
      </nav>

      {/* Main content */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Top bar with settings */}
        <header className="flex items-center justify-end px-6 py-3 border-b border-gray-800 shrink-0">
          <NavLink
            to="/settings"
            className={({ isActive }) =>
              `flex items-center gap-1.5 px-3 py-1.5 rounded text-sm transition-colors ${
                isActive
                  ? "bg-indigo-600/20 text-indigo-300"
                  : "text-gray-400 hover:bg-gray-800 hover:text-gray-200"
              }`
            }
          >
            <span>⚙</span>
            Config
          </NavLink>
        </header>
        <main className="flex-1 overflow-y-auto p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
