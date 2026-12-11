"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { setToken, getToken } from "@/lib/auth";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card } from "@/components/card";
import { Lock, AlertTriangle, Info } from "lucide-react";

type Mode = "setup" | "login";

interface AuthStatus {
  configured: boolean;
}

interface TokenResponse {
  access_token: string;
  token_type: string;
}

export default function LoginPage() {
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  // null = still asking the backend whether the owner exists.
  const [mode, setMode] = useState<Mode | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const router = useRouter();

  // Si ya hay sesión, ir al dashboard. Si no, elegir setup o login según el
  // estado real del backend (primer acceso vs. acceso ya configurado).
  useEffect(() => {
    if (getToken()) {
      router.replace("/dashboard");
      return;
    }

    let ignore = false;
    const loadStatus = async () => {
      try {
        const status = await api<AuthStatus>("/api/auth/status", {
          redirectOn401: false,
        });
        if (!ignore) setMode(status.configured ? "login" : "setup");
      } catch (err) {
        if (!ignore) {
          setMode("setup");
          setError(
            err instanceof Error
              ? err.message
              : "No se pudo comprobar el estado de acceso.",
          );
        }
      }
    };

    void loadStatus();
    return () => {
      ignore = true;
    };
  }, [router]);

  const doLogin = async (value: string) => {
    const data = await api<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password: value }),
      redirectOn401: false,
    });
    setToken(data.access_token);
    router.replace("/dashboard");
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setNotice("");

    if (mode === null) return;

    if (password.trim().length < 8) {
      setError("La contraseña debe tener al menos 8 caracteres.");
      return;
    }

    if (mode === "setup" && password !== confirmPassword) {
      setError("Las contraseñas no coinciden.");
      return;
    }

    setLoading(true);
    try {
      if (mode === "setup") {
        try {
          const data = await api<TokenResponse>("/api/auth/setup", {
            method: "POST",
            body: JSON.stringify({ password }),
            redirectOn401: false,
          });
          setToken(data.access_token);
          router.replace("/dashboard");
          return;
        } catch (err) {
          const apiErr = err as { status?: number };
          if (apiErr.status === 409) {
            // El acceso ya existía: avisar y reintentar el login con la misma
            // contraseña automáticamente.
            setMode("login");
            setNotice(
              "El acceso ya está configurado. Iniciando sesión con la contraseña introducida…",
            );
            await doLogin(password);
            return;
          }
          throw err;
        }
      }

      await doLogin(password);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Error de autenticación",
      );
    } finally {
      setLoading(false);
    }
  };

  const title =
    mode === null
      ? "Comprobando acceso"
      : mode === "setup"
        ? "Configurar acceso"
        : "Iniciar sesión";

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <Card className="w-full sm:max-w-md">
        <div className="px-6 py-5">
          <div className="flex items-center gap-2 mb-6">
            <Lock className="w-5 h-5 text-tradeo-accent" aria-hidden="true" />
            <h2 className="text-lg font-semibold text-tradeo-text">{title}</h2>
          </div>
          {error && (
            <div
              className="flex items-center gap-2 mb-4 p-2 rounded-lg border border-red-500/30 bg-red-500/10 text-sm text-red-400"
              role="alert"
            >
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
              {error}
            </div>
          )}
          {notice && (
            <div
              className="flex items-center gap-2 mb-4 p-2 rounded-lg border border-tradeo-border bg-tradeo-panel text-sm text-tradeo-muted"
              role="status"
            >
              <Info className="w-4 h-4 shrink-0" aria-hidden="true" />
              {notice}
            </div>
          )}
          {mode === null ? (
            <p className="text-sm text-tradeo-muted">Consultando el estado…</p>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-3">
              <Field
                id="password"
                label="Contraseña"
                type="password"
                value={password}
                onChange={setPassword}
                placeholder="Mínimo 8 caracteres"
                secret
              />
              {mode === "setup" && (
                <Field
                  id="confirm-password"
                  label="Confirmar contraseña"
                  type="password"
                  value={confirmPassword}
                  onChange={setConfirmPassword}
                  placeholder="Repite la contraseña"
                  secret
                />
              )}
              <Button
                type="submit"
                className="w-full"
                disabled={loading}
              >
                {loading
                  ? "Procesando..."
                  : mode === "setup"
                    ? "Crear acceso"
                    : "Ingresar"}
              </Button>
            </form>
          )}
          <p className="mt-4 text-xs text-tradeo-muted text-center">
            Primer uso: se crea la clave de acceso, con confirmación. Si ya
            existe, la pantalla pasa sola a iniciar sesión.
          </p>
        </div>
      </Card>
    </div>
  );
}
