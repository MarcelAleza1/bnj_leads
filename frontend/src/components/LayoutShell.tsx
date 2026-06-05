import Sidebar from "@/components/Sidebar";
import { useState } from "react";

export default function LayoutShell({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div className="flex min-h-screen bg-white">
      <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      <main className="flex-1 min-h-screen overflow-y-auto bg-slate-50/70">
        <div className="px-6 md:px-8 xl:px-10 py-8 w-full max-w-[1600px]">{children}</div>
        <footer className="px-8 py-4 text-[10px] uppercase tracking-widest text-stone text-center border-t border-beige/60">
          Machine à Lead · Prospection B2B
        </footer>
      </main>
    </div>
  );
}
