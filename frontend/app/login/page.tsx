"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { setToken, getToken } from "@/lib/auth";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card } from "@/components/card";
import { Lock, AlertTriangle } from "lucide-react";

type Mode = "setup" | "login";

export default function LoginPage() {
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<Mode>("setup");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const router = useRouter();

  // Si ya hay sesión, ir al dashboard.
  useEffect(() => {
    if (getToken()) {
      router.replace("/dashboard");
    }
  }, [router]);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");

    if (password.trim().length < 8) {
      setError("La contraseña debe tener al menos 8 caracteres.");
      return;
    }

    setLoading(true);
    try {
      if (mode === "setup") {
        try {
          const data = await api<{
            access_token: string;
            token_type: string;
          }>("/api/auth/setup", {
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
            setMode("login");
            setError(
              "El acceso ya está configurado. Introduce la contraseña para iniciar sesión.",
            );
            setLoading(false);
            return;
          }
          throw err;
        }
      }

      const data = await api<{
        access_token: string;
        token_type: string;
      }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ password }),
        redirectOn401: false,
      });
      setToken(data.access_token);
      router.replace("/dashboard");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Error de autenticación",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <Card className="w-full sm:max-w-md">
        <div className="px-6 py-5">
          <div className="flex items-center gap-2 mb-6">
            <Lock className="w-5 h-5 text-tradeo-accent" aria-hidden="true" />
            <h2 className="text-lg font-semibold text-tradeo-text">
              {mode === "setup" ? "Configurar acceso" : "Iniciar sesión"}
            </h2>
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
            <Button
              type="submit"
              className="w-full"
              disabled={loading}
            >
              {loading ? "Procesando..." : mode === "setup" ? "Crear acceso" : "Ingresar"}
            </Button>
          </form>
          <p className="mt-4 text-xs text-tradeo-muted text-center">
            Primera vez: se crea la clave de acceso. Si ya existe, se inicia sesión.
          </p>
        </div>
      </Card>
    </div>
  );
}
