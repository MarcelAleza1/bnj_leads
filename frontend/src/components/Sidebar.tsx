import { Link, useLocation } from "react-router-dom";

const NAV = [
  { href: "/outreach", label: "Leads", sub: "Offres · scan" },
  { href: "/persons", label: "Contacts", sub: "Par personne" },
  { href: "/funding", label: "Levées de fonds", sub: "Investisseurs · tours" },
];

export default function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const { pathname } = useLocation();

  return (
    <aside
      className={`shrink-0 bg-white border-r border-slate-200 min-h-screen flex flex-col transition-all duration-200 ${
        collapsed ? "w-16" : "w-60"
      }`}
    >
      <div className={`flex items-center ${collapsed ? "justify-center px-2 py-5" : "justify-between px-6 py-7"}`}>
        {!collapsed && (
          <div>
            <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-slate-500 block mb-1">
              Machine
            </span>
            <span className="font-black text-slate-900 text-xl tracking-tight">à Lead</span>
          </div>
        )}
        <button
          onClick={onToggle}
          className="p-1.5 rounded hover:bg-slate-100 text-slate-500"
          type="button"
        >
          {collapsed ? "→" : "←"}
        </button>
      </div>

      <nav className={`flex-1 ${collapsed ? "px-1.5" : "px-3"}`}>
        {NAV.map(({ href, label, sub }) => {
          const active = pathname === href;
          return (
            <Link
              key={href}
              to={href}
              title={collapsed ? label : undefined}
              className={`flex items-center gap-3 rounded-lg px-4 py-2.5 mb-1 transition-colors ${
                active
                  ? "bg-goldenrod/20 text-ink border border-goldenrod/40"
                  : "text-stone hover:bg-pebble hover:text-ink"
              }`}
            >
              {!collapsed && (
                <div>
                  <div className="text-sm font-semibold">{label}</div>
                  <div className="text-[10px] uppercase tracking-wide text-slate-500">{sub}</div>
                </div>
              )}
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
