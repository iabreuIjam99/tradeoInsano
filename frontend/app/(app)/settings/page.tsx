"use client";
import * as React from "react";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import { RefreshCw, AlertCircle, CheckCircle } from "lucide-react";

interface LlmSettings {
  provider: string;
  base_url: string;
  model: string;
  api_key_masked: string;
  configured: boolean;
}
interface TelegramSettings {
  chat_id: string;
  token_masked: string;
  configured: boolean;

}

type CardState = "idle" | "saving" | "saved" | "error";

export default function SettingsPage() {
  const [llm, setLlm] = useState<LlmSettings | null>(null);
  const [telegram, setTelegram] = useState<TelegramSettings | null>(null);
  const [llmState, setLlmState] = useState<CardState>("idle");
  const [tgState, setTgState] = useState<CardState>("idle");
  const [llmError, setLlmError] = useState("");
  const [tgError, setTgError] = useState("");
  const [testState, setTestState] = useState<CardState | null>(null);
  const [testDetail, setTestDetail] = useState("");

  const load = useCallback(async () => {
    const [llmData, tgData] = await Promise.all([
      api<LlmSettings>("/api/settings/llm"),
      api<TelegramSettings>("/api/settings/telegram"),
    ]);
    setLlm(llmData);
    setTelegram(tgData);
  }, []);

  useEffect(() => {
    let ignore = false;

    const run = async () => {
      try {
        const [llmData, tgData] = await Promise.all([
          api<LlmSettings>("/api/settings/llm"),
          api<TelegramSettings>("/api/settings/telegram"),
        ]);
        if (!ignore) {
          setLlm(llmData);
          setTelegram(tgData);
        }
      } catch (err) {
        if (!ignore) {
          setLlmError(err instanceof Error ? err.message : "Error al cargar");
        }
      }
    };

    run();
    return () => {
      ignore = true;
    };
  }, []);

  const maskedPlaceholder = (masked: string): string => {
    const visible = masked.replace(/[^0-9]/g, "").slice(-4);
    return visible.length > 0 ? `••••${visible}` : "••••1234";
  };

  const handleLlmSave = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!llm) return;
    setLlmState("saving");
    setLlmError("");
    try {
      const body: Record<string, string> = {};
      const form = event.currentTarget;
      const data = new FormData(form);
      for (const [key, value] of data.entries()) {
        if ((value as string).trim() !== "") {
          body[key] = value as string;
        }
      }
      await api<unknown>("/api/settings/llm", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      setLlmState("saved");
      await load();
    } catch (err) {
      setLlmState("error");
      setLlmError(err instanceof Error ? err.message : "Error al guardar");
    }
  };

  const handleTgSave = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!telegram) return;
    setTgState("saving");
    setTgError("");
    try {
      const body: Record<string, string> = {};
      const form = event.currentTarget;
      const data = new FormData(form);
      for (const [key, value] of data.entries()) {
        if ((value as string).trim() !== "") {
          body[key] = value as string;
        }
      }
      await api<unknown>("/api/settings/telegram", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      setTgState("saved");
      await load();
    } catch (err) {
      setTgState("error");
      setTgError(err instanceof Error ? err.message : "Error al guardar");
    }
  };

  const handleLlmTest = async () => {
    setTestState("saving");
    setTestDetail("");
    try {
      const result = await api<{ ok: boolean; detail: string }>(
        "/api/settings/llm/test",
        { method: "POST" },
      );
      setTestState(result.ok ? "saved" : "error");
      setTestDetail(result.detail);
    } catch (err) {
      setTestState("error");
      setTestDetail(err instanceof Error ? err.message : "Error en prueba");
    }
  };

  const renderSavedOrError = (
    state: CardState,
    message: string,
    detail?: string
  ): React.ReactNode | null => {
    if (state === "saved") {
      return (
        <div className="flex items-center gap-2 mt-2 p-2 rounded-lg border border-green-500/30 bg-green-500/10 text-xs text-green-400">
          <CheckCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
          {message}
        </div>
      );
    }
    if (state === "error") {
      return (
        <div className="flex items-center gap-2 mt-2 p-2 rounded-lg border border-red-500/30 bg-red-500/10 text-xs text-red-400">
          <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
          {message} {detail ? `( ${detail} )` : ""}
        </div>
      );
    }
    return null;
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-tradeo-text">Configuración</h1>
        <p className="text-tradeo-muted">
          Ajustes de proveedores de conexión. Los campos secretos solo se
          envían cuando se escribe un valor nuevo.
        </p>
      </div>

      {/* LLM */}
      <form onSubmit={handleLlmSave} className="space-y-4">
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <div className="rounded-lg p-1.5 bg-tradeo-accent/10">
              <RefreshCw className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
            </div>
            <h2 className="text-sm font-semibold text-tradeo-text">
              Proveedor LLM
            </h2>
          </div>
          <Field
            id="llm-provider"
            label="Proveedor"
            value={llm?.provider ?? ""}
            onChange={() => setLlmState("idle")}
            placeholder="ej. openai"
            helper="Se envía solo si se modifica."
          />
          <Field
            id="llm-base-url"
            label="URL base"
            value={llm?.base_url ?? ""}
            onChange={() => setLlmState("idle")}
            placeholder="https://api.example.com/v1"
          />
          <Field
            id="llm-model"
            label="Modelo"
            value={llm?.model ?? ""}
            onChange={() => setLlmState("idle")}
            placeholder="ej. gpt-4o"
          />
          <Field
            id="llm-api-key"
            label="API key"
            type="password"
            value=""
            onChange={() => setLlmState("idle")}
            secret
            placeholder={maskedPlaceholder(llm?.api_key_masked ?? "")}
            helper={
              llm?.api_key_masked
                ? maskedPlaceholder(llm.api_key_masked) + " (actual)"
                : "Sin configurar"
            }
          />
          <div className="flex items-center gap-2 pt-2">
            <Button type="button" onClick={handleLlmTest} disabled={testState === "saving"}>
              {testState === "saving" ? "Probando..." : "Probar conexión"}
            </Button>
            {testState !== null && (
              <span className={`ml-auto text-xs ${testState === "saved" ? "text-green-400" : "text-red-400"}`}>
                {testDetail}
              </span>
            )}
            <Button type="submit" disabled={llmState === "saving"}>
              {llmState === "saving" ? "Guardando..." : "Guardar"}
            </Button>
          </div>
          {renderSavedOrError(llmState, "Configuración LLM guardada.", llmError)}
        </Card>
      </form>

      {/* Telegram */}
      <form onSubmit={handleTgSave} className="space-y-4">
        <Card className="p-5">
          <div className="flex items-center gap-2 mb-4">
            <div className="rounded-lg p-1.5 bg-tradeo-accent/10">
              <RefreshCw className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
            </div>
            <h2 className="text-sm font-semibold text-tradeo-text">Telegram</h2>
          </div>
          <Field
            id="tg-token"
            label="Token del bot"
            type="password"
            value=""
            onChange={() => setTgState("idle")}
            secret
            placeholder={maskedPlaceholder(telegram?.token_masked ?? "")}
            helper={
              telegram?.token_masked
                ? maskedPlaceholder(telegram.token_masked) + " (actual)"
                : "Sin configurar"
            }
          />
          <Field
            id="tg-chat-id"
            label="Chat ID"
            value={telegram?.chat_id ?? ""}
            onChange={() => setTgState("idle")}
          />
          <Button type="submit" disabled={tgState === "saving"}>
            {tgState === "saving" ? "Guardando..." : "Guardar"}
          </Button>
          {renderSavedOrError(tgState, "Configuración de Telegram guardada.", tgError)}
        </Card>
      </form>

      <div className="rounded-lg border border-tradeo-border bg-tradeo-panel p-4 text-sm text-tradeo-muted">
        <p className="font-medium text-tradeo-text">Estado actual</p>
        <ul className="list-disc list-inside mt-1 space-y-1">
          <li>LLM: {llm ? (llm.configured ? "configurado" : "no configurado") : "—"}</li>
          <li>
            Telegram: {telegram ? (telegram.configured ? "configurado" : "no configurado") : "—"}
          </li>
        </ul>
      </div>
    </div>
  );
}
