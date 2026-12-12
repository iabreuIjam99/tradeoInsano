"use client";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { getToken } from "@/lib/auth";
import { NAV_ITEMS, Sidebar } from "@/components/sidebar";
import { LogoutButton } from "@/components/logout-button";
import { Menu, X } from "lucide-react";

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const [ready, setReady] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerRef = useRef<HTMLDivElement>(null);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const timer = setTimeout(() => {
      setReady(true);
    }, 0);
    if (!getToken()) {
      router.replace("/login");
    }
    return () => clearTimeout(timer);
  }, [router]);

  // Cierre con Escape y foco inicial dentro del drawer.
  useEffect(() => {
    if (!drawerOpen || !drawerRef.current) return;
    drawerRef.current.focus();
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", handleEscape);
    return () => {
      window.removeEventListener("keydown", handleEscape);
    };
  }, [drawerOpen]);

  if (!ready) {
    return null;
  }

  if (!getToken()) {
    return null;
  }

  return (
    <div className="flex flex-col md:flex-row min-h-screen">
      <Sidebar />

      {/* Barra superior móvil (ancho completo en móvil, oculta en desktop) */}
      <div className="md:hidden flex-shrink-0 w-full">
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

      <main className="flex-1 flex flex-col w-full md:pl-60">
        <div className="flex-1 overflow-y-auto bg-[#0a0a0b] p-6 sm:p-8">
          {children}
        </div>
      </main>

      {/* Drawer móvil */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex flex-col md:hidden">
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside
            ref={drawerRef}
            tabIndex={-1}
            aria-label="Menú móvil"
            role="dialog"
            aria-modal="true"
            className="flex h-full w-64 flex-col bg-tradeo-panel border-l border-tradeo-border outline-none"
          >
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
            <nav className="min-h-0 flex-1 overflow-y-auto px-4 space-y-1">
              {NAV_ITEMS.filter((item) => item.href).map((item) => {
                const href = item.href as string;
                const active =
                  pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <Link
                    key={item.key}
                    href={href}
                    onClick={() => setDrawerOpen(false)}
                    aria-current={active ? "page" : undefined}
                    className={`block rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                      active
                        ? "bg-[#151519] text-tradeo-accent"
                        : "text-tradeo-text hover:bg-[#151519] hover:text-tradeo-accent"
                    } focus-visible:ring-1 focus-visible:ring-tradeo-accent`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
            {/* Keep logout reachable on mobile, below the navigation. */}
            <div className="shrink-0 border-t border-tradeo-border p-3">
              <LogoutButton compact />
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
