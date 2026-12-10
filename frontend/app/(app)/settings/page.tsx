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

interface LlmForm {
  provider: string;
  base_url: string;
  model: string;
  api_key: string;
}
interface TelegramForm {
  token: string;
  chat_id: string;
}

type CardState = "idle" | "saving" | "saved" | "error";

export default function SettingsPage() {
  const [llm, setLlm] = useState<LlmSettings | null>(null);
  const [telegram, setTelegram] = useState<TelegramSettings | null>(null);
  const [llmForm, setLlmForm] = useState<LlmForm>({
    provider: "",
    base_url: "",
    model: "",
    api_key: "",
  });
  const [tgForm, setTgForm] = useState<TelegramForm>({
    token: "",
    chat_id: "",
  });
  const [llmState, setLlmState] = useState<CardState>("idle");
  const [tgState, setTgState] = useState<CardState>("idle");
  const [llmError, setLlmError] = useState("");
  const [tgError, setTgError] = useState("");
  const [testState, setTestState] = useState<CardState | null>(null);
  const [testDetail, setTestDetail] = useState("");

  const loadLlm = useCallback(async () => {
    const llmData = await api<LlmSettings>("/api/settings/llm");
    setLlm(llmData);
    setLlmForm({
      provider: llmData.provider,
      base_url: llmData.base_url,
      model: llmData.model,
      api_key: "",
    });
  }, []);

  const loadTelegram = useCallback(async () => {
    const tgData = await api<TelegramSettings>("/api/settings/telegram");
    setTelegram(tgData);
    setTgForm({
      token: "",
      chat_id: tgData.chat_id,
    });
  }, []);

  useEffect(() => {
    let ignore = false;

    const run = async () => {
      try {
        await Promise.all([loadLlm(), loadTelegram()]);
      } catch (err) {
        if (!ignore) {
          setLlmState("error");
          setLlmError(err instanceof Error ? err.message : "Error al cargar");
        }
      }
    };

    run();
    return () => {
      ignore = true;
    };
  }, [loadLlm, loadTelegram]);

  const maskedPlaceholder = (masked: string): string => {
    const digits = masked.replace(/[^0-9]/g, "");
    return digits.length > 0 ? `••••${digits.slice(-4)}` : "••••";
  };

  const buildLlmBody = (form: LlmForm): Record<string, string> => {
    const body: Record<string, string> = {};
    if (form.provider.trim() !== "") body.provider = form.provider.trim();
    if (form.base_url.trim() !== "") body.base_url = form.base_url.trim();
    if (form.model.trim() !== "") body.model = form.model.trim();
    // api_key solo se envía si el usuario escribió algo (vacío = conservar)
    if (form.api_key.trim() !== "") body.api_key = form.api_key.trim();
    return body;
  };

  const buildTgBody = (form: TelegramForm): Record<string, string> => {
    const body: Record<string, string> = {};
    if (form.token.trim() !== "") body.token = form.token.trim();
    if (form.chat_id.trim() !== "") body.chat_id = form.chat_id.trim();
    return body;
  };

  const handleLlmSave = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!llm) return;
    setLlmState("saving");
    setLlmError("");
    try {
      const body = buildLlmBody(llmForm);
      await api<unknown>("/api/settings/llm", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      setLlmState("saved");
      // Refrescar solo LLM en su propio try/catch: no marcar error un guardado exitoso.
      try {
        await loadLlm();
      } catch {
        // El guardado sí ocurrió; solo falló la recarga de estado.
      }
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
      const body = buildTgBody(tgForm);
      await api<unknown>("/api/settings/telegram", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      setTgState("saved");
      // Refrescar solo Telegram en su propio try/catch: no marcar error un guardado exitoso.
      try {
        await loadTelegram();
      } catch {
        // El guardado sí ocurrió; solo falló la recarga de estado.
      }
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
        <div
          className="flex items-center gap-2 mt-2 p-2 rounded-lg border border-green-500/30 bg-green-500/10 text-xs text-green-400"
          role="status"
        >
          <CheckCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
          {message}
        </div>
      );
    }
    if (state === "error") {
      return (
        <div
          className="flex items-center gap-2 mt-2 p-2 rounded-lg border border-red-500/30 bg-red-500/10 text-xs text-red-400"
          role="alert"
        >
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

      {llmError && (
        <div
          className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
          role="alert"
        >
          {llmError}
        </div>
      )}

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
            name="provider"
            label="Proveedor"
            value={llmForm.provider}
            onChange={(value) =>
              setLlmForm((prev) => ({ ...prev, provider: value }))
            }
            placeholder="ej. openai"
            helper="Se envía solo si se modifica."
          />
          <Field
            id="llm-base-url"
            name="base_url"
            label="URL base"
            value={llmForm.base_url}
            onChange={(value) =>
              setLlmForm((prev) => ({ ...prev, base_url: value }))
            }
            placeholder="https://api.example.com/v1"
          />
          <Field
            id="llm-model"
            name="model"
            label="Modelo"
            value={llmForm.model}
            onChange={(value) =>
              setLlmForm((prev) => ({ ...prev, model: value }))
            }
            placeholder="ej. gpt-4o"
          />
          <Field
            id="llm-api-key"
            name="api_key"
            label="API key"
            type="password"
            value={llmForm.api_key}
            onChange={(value) =>
              setLlmForm((prev) => ({ ...prev, api_key: value }))
            }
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
            name="token"
            label="Token del bot"
            type="password"
            value={tgForm.token}
            onChange={(value) =>
              setTgForm((prev) => ({ ...prev, token: value }))
            }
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
            name="chat_id"
            label="Chat ID"
            value={tgForm.chat_id}
            onChange={(value) =>
              setTgForm((prev) => ({ ...prev, chat_id: value }))
            }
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
