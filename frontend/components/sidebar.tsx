"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Settings,
  ShieldAlert,
  Briefcase,
  Building,
  BookOpen,
  BarChart3,
  Bell,
  FileText,
  FlaskConical,
} from "lucide-react";
import { LogoutButton } from "@/components/logout-button";

type NavItem = {
  key: string;
  label: string;
  href?: string;
  icon?: React.ElementType;
};

const ITEMS: NavItem[] = [
  { key: "dashboard", label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { key: "mision", label: "Misión", href: "/mision", icon: ShieldAlert },
  { key: "mesa", label: "Mesa", href: "/mesa", icon: Briefcase },
  { key: "portafolio", label: "Portafolio", href: "/portfolio", icon: Building },
  { key: "tesis", label: "Tesis", href: "/tesis", icon: BookOpen },
  { key: "mercado", label: "Mercado", href: "/market", icon: BarChart3 },
  { key: "backtest", label: "Backtest", href: "/backtest", icon: FlaskConical },
  { key: "alertas", label: "Alertas", href: "/alerts", icon: Bell },
  { key: "reportes", label: "Reportes", href: "/reports", icon: FileText },
  { key: "configuracion", label: "Configuración", href: "/settings", icon: Settings },
];

// Shared with the mobile drawer so desktop and mobile never drift apart.
export const NAV_ITEMS = ITEMS;

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="fixed inset-y-0 left-0 z-20 w-60 border-r border-tradeo-border bg-tradeo-panel hidden md:flex flex-col">
      <div className="flex h-16 items-center gap-3 px-4 shrink-0 border-b border-tradeo-border">
        <span className="text-tradeo-accent font-bold text-xl tracking-tight">T</span>
        <span className="font-semibold text-tradeo-text">TradeoInsano</span>
      </div>
      <nav className="flex-1 overflow-y-auto px-3 space-y-1">
        {ITEMS.map((item) => {
          const Icon = item.icon as React.ElementType;
          const active = Boolean(
            item.href &&
              (pathname === item.href ||
                pathname.startsWith(`${item.href}/`))
          );

          if (item.href) {
            return (
              <Link
                key={item.key}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "bg-[#151519] text-tradeo-accent"
                    : "text-tradeo-text hover:bg-[#151519] hover:text-tradeo-accent"
                } focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent`}
              >
                <Icon className="w-5 h-5 shrink-0" aria-hidden="true" />
                {item.label}
              </Link>
            );
          }

          return (
            <div
              key={item.key}
              className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-tradeo-muted cursor-default select-none"
            >
              <Icon className="w-5 h-5 shrink-0" aria-hidden="true" />
              {item.label}
              <span className="ml-auto inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold border border-tradeo-accent text-tradeo-accent">
                pronto
              </span>
            </div>
          );
        })}
      </nav>
      <div className="mt-auto shrink-0 border-t border-tradeo-border p-3">
        <LogoutButton />
      </div>
    </aside>
  );
}
