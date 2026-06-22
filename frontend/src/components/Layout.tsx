import { NavLink, Outlet } from "react-router-dom";

const links = [
  { to: "/", label: "Dashboard", icon: "⊞" },
  { to: "/pipeline", label: "Pipeline", icon: "⟳" },
  { to: "/search", label: "Search", icon: "⌕" },
  { to: "/eval", label: "Evaluation", icon: "◈" },
  { to: "/data", label: "Data Explorer", icon: "☰" },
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
      <main className="flex-1 overflow-y-auto p-6">
        <Outlet />
      </main>
    </div>
  );
}
