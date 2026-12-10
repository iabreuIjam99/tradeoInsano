"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getToken } from "@/lib/auth";
import { Sidebar } from "@/components/sidebar";
import { Menu, X } from "lucide-react";

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const [ready, setReady] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const router = useRouter();

  useEffect(() => {
    const timer = setTimeout(() => {
      setReady(true);
    }, 0);
    if (!getToken()) {
      router.replace("/login");
    }
    return () => clearTimeout(timer);
  }, [router]);

  if (!ready) {
    return null;
  }

  if (!getToken()) {
    return null;
  }

  return (
    <div className="flex min-h-screen">
      <Sidebar />

      {/* Barra superior móvil */}
      <div className="md:hidden flex-shrink-0">
        <header className="flex items-center justify-between border-b border-tradeo-border bg-tradeo-panel px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="text-tradeo-accent font-bold text-xl tracking-tight">T</span>
            <span className="font-semibold text-tradeo-text">TradeoInsano</span>
          </div>
          <button
            onClick={() => setDrawerOpen(true)}
            className="text-tradeo-muted hover:text-tradeo-text focus-visible:ring-1 focus-visible:ring-tradeo-accent"
            aria-label="Abrir menú"
          >
            <Menu className="w-5 h-5" aria-hidden="true" />
          </button>
        </header>
      </div>

      <main className="flex-1 flex flex-col md:pl-60">
        <div className="flex-1 overflow-y-auto bg-[#0a0a0b] p-6 sm:p-8">
          {children}
        </div>
      </main>

      {/* Drawer móvil */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex flex-col md:hidden">
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setDrawerOpen(false)} />
          <aside className="w-64 bg-tradeo-panel border-l border-tradeo-border flex flex-col">
            <div className="flex items-center justify-between border-b border-tradeo-border px-4 py-3">
              <span className="font-semibold text-tradeo-text">Menú</span>
              <button
                onClick={() => setDrawerOpen(false)}
                className="text-tradeo-muted hover:text-tradeo-text focus-visible:ring-1 focus-visible:ring-tradeo-accent"
                aria-label="Cerrar menú"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
            <nav className="flex-1 overflow-y-auto px-4 space-y-1">
              <a
                href="/dashboard"
                onClick={() => setDrawerOpen(false)}
                className="block px-3 py-2 rounded-lg text-sm font-medium text-tradeo-text hover:bg-[#151519]"
              >
                Dashboard
              </a>
              <a
                href="/settings"
                onClick={() => setDrawerOpen(false)}
                className="block px-3 py-2 rounded-lg text-sm font-medium text-tradeo-text hover:bg-[#151519]"
              >
                Configuración
              </a>
            </nav>
          </aside>
        </div>
      )}
    </div>
  );
}
