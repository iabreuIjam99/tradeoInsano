"use client";

import { useRouter } from "next/navigation";
import { LogOut } from "lucide-react";
import { clearToken } from "@/lib/auth";

export interface LogoutButtonProps {
  /** Extra classes for placement (for example margins inside a drawer footer). */
  className?: string;
  /** Tighter sizing for the mobile drawer. */
  compact?: boolean;
}

export function LogoutButton({
  className = "",
  compact = false,
}: LogoutButtonProps) {
  const router = useRouter();

  const handleLogout = () => {
    // Cierre de sesión local: el JWT es sin estado, así que no hay nada que
    // revocar en el servidor. Borrar el token termina la sesión en el navegador.
    clearToken();
    router.replace("/login");
  };

  const sizing = compact ? "px-3 py-2" : "px-3 py-2.5";

  return (
    <button
      type="button"
      onClick={handleLogout}
      className={`inline-flex w-full items-center justify-start gap-2 rounded-lg border border-tradeo-border bg-transparent text-sm font-medium text-tradeo-text transition-colors hover:bg-[#151519] hover:text-tradeo-accent focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent ${sizing} ${className}`}
    >
      <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>Cerrar sesión</span>
    </button>
  );
}
