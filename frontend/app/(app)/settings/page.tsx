"use client";
import * as React from "react";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import { RefreshCw, AlertCircle, CheckCircle, Trash2, Eye } from "lucide-react";

interface LlmSettings {
  provider: string | null;
  base_url: string | null;
  model: string | null;
  api_key_masked: string;
  api_key_set: boolean;
  configured: boolean;
}
interface TelegramSettings {
  chat_id: string | null;
  token_masked: string;
  token_set: boolean;
  configured: boolean;
}
interface VisionSettings {
  enabled: boolean;
  provider: string | null;
  base_url: string | null;
  model: string | null;
  max_images_per_cycle: number;
  timeout_seconds: number;
  supports_images: boolean;
  gate_required: boolean;
  cache_days: number;
  api_key_masked: string;
  api_key_set: boolean;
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
interface VisionForm {
  enabled: boolean;
  provider: string;
  base_url: string;
  model: string;
  api_key: string;
  supports_images: boolean;
  gate_required: boolean;
  max_images_per_cycle: string;
  timeout_seconds: string;
  cache_days: string;
}

type CardState = "idle" | "saving" | "saved" | "error";

interface ProviderPreset {
  id: string;
  label: string;
  base_url: string;
  model: string;
}

const PROVIDERS: ProviderPreset[] = [
  {
    id: "ollama",
    label: "Ollama (local)",
    base_url: "http://127.0.0.1:11434/v1",
    model: "qwen2.5:7b",
  },
  {
    id: "openai",
    label: "OpenAI o compatible",
    base_url: "https://api.openai.com/v1",
    model: "",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    base_url: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
  },
];

export default function SettingsPage() {
  const [llm, setLlm] = useState<LlmSettings | null>(null);
  const [telegram, setTelegram] = useState<TelegramSettings | null>(null);
  const [vision, setVision] = useState<VisionSettings | null>(null);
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
  const [visionForm, setVisionForm] = useState<VisionForm>({
    enabled: false,
    provider: "",
    base_url: "",
    model: "",
    api_key: "",
    supports_images: true,
    gate_required: false,
    max_images_per_cycle: "3",
    timeout_seconds: "60",
    cache_days: "7",
  });
  const [llmState, setLlmState] = useState<CardState>("idle");
  const [tgState, setTgState] = useState<CardState>("idle");
  const [visionState, setVisionState] = useState<CardState>("idle");
  const [llmError, setLlmError] = useState("");
  const [tgError, setTgError] = useState("");
  const [visionError, setVisionError] = useState("");
  const [testState, setTestState] = useState<CardState | null>(null);
  const [testDetail, setTestDetail] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [modelsState, setModelsState] = useState<"idle" | "loading" | "ok" | "error">(
    "idle"
  );
  const [modelsDetail, setModelsDetail] = useState("");

  const loadLlm = useCallback(async () => {
    const llmData = await api<LlmSettings>("/api/settings/llm");
    setLlm(llmData);
    setLlmForm({
      provider: llmData.provider ?? "",
      base_url: llmData.base_url ?? "",
      model: llmData.model ?? "",
      api_key: "",
    });
  }, []);

  const loadTelegram = useCallback(async () => {
    const tgData = await api<TelegramSettings>("/api/settings/telegram");
    setTelegram(tgData);
    setTgForm({
      token: "",
      chat_id: tgData.chat_id ?? "",
    });
  }, []);

  const loadVision = useCallback(async () => {
    const visionData = await api<VisionSettings>("/api/settings/vision");
    setVision(visionData);
    setVisionForm({
      enabled: visionData.enabled,
      provider: visionData.provider ?? "",
      base_url: visionData.base_url ?? "",
      model: visionData.model ?? "",
      api_key: "",
      supports_images: visionData.supports_images,
      gate_required: visionData.gate_required,
      max_images_per_cycle: String(visionData.max_images_per_cycle),
      timeout_seconds: String(visionData.timeout_seconds),
      cache_days: String(visionData.cache_days),
    });
  }, []);

  useEffect(() => {
    let ignore = false;

    const run = async () => {
      try {
        await Promise.all([loadLlm(), loadTelegram(), loadVision()]);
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
  }, [loadLlm, loadTelegram, loadVision]);

  const buildLlmBody = (form: LlmForm): Record<string, string> => {
    // Send every non-secret field, including empty strings, so the user can
    // clear them. Secrets are only sent when a new value is typed.
    const body: Record<string, string> = {
      provider: form.provider.trim(),
      base_url: form.base_url.trim(),
      model: form.model.trim(),
    };
    if (form.api_key.trim() !== "") body.api_key = form.api_key.trim();
    return body;
  };

  const buildTgBody = (form: TelegramForm): Record<string, string> => {
    const body: Record<string, string> = {
      // Empty chat_id is sent on purpose: it clears the stored value.
      chat_id: form.chat_id.trim(),
    };
    if (form.token.trim() !== "") body.token = form.token.trim();
    return body;
  };

  const toInt = (value: string, fallback: number): number => {
    const parsed = Number.parseInt(value.trim(), 10);
    return Number.isFinite(parsed) ? parsed : fallback;
  };

  const buildVisionBody = (form: VisionForm): Record<string, unknown> => {
    // Non-secret fields are always sent (empty strings clear them); the API
    // key only travels when the user types a new value.
    const body: Record<string, unknown> = {
      enabled: form.enabled,
      provider: form.provider.trim(),
      base_url: form.base_url.trim(),
      model: form.model.trim(),
      supports_images: form.supports_images,
      gate_required: form.gate_required,
      max_images_per_cycle: toInt(
        form.max_images_per_cycle,
        vision?.max_images_per_cycle ?? 3,
      ),
      timeout_seconds: toInt(
        form.timeout_seconds,
        vision?.timeout_seconds ?? 60,
      ),
      cache_days: toInt(form.cache_days, vision?.cache_days ?? 7),
    };
    if (form.api_key.trim() !== "") body.api_key = form.api_key.trim();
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

  const handleLlmClearKey = async () => {
    setLlmState("saving");
    setLlmError("");
    try {
      await api<unknown>("/api/settings/llm", {
        method: "PUT",
        body: JSON.stringify({ clear_api_key: true }),
      });
      setLlmForm((prev) => ({ ...prev, api_key: "" }));
      setLlmState("saved");
      try {
        await loadLlm();
      } catch {
        // El borrado sí ocurrió; solo falló la recarga de estado.
      }
    } catch (err) {
      setLlmState("error");
      setLlmError(err instanceof Error ? err.message : "Error al quitar la API key");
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

  const handleTgClearToken = async () => {
    setTgState("saving");
    setTgError("");
    try {
      await api<unknown>("/api/settings/telegram", {
        method: "PUT",
        body: JSON.stringify({ clear_token: true }),
      });
      setTgForm((prev) => ({ ...prev, token: "" }));
      setTgState("saved");
      try {
        await loadTelegram();
      } catch {
        // El borrado sí ocurrió; solo falló la recarga de estado.
      }
    } catch (err) {
      setTgState("error");
      setTgError(err instanceof Error ? err.message : "Error al quitar el token");
    }
  };

  const handleVisionSave = async (
    event: React.FormEvent<HTMLFormElement>,
  ) => {
    event.preventDefault();
    if (!vision) return;
    setVisionState("saving");
    setVisionError("");
    try {
      await api<unknown>("/api/settings/vision", {
        method: "PUT",
        body: JSON.stringify(buildVisionBody(visionForm)),
      });
      setVisionState("saved");
      // Refrescar solo Visión en su propio try/catch.
      try {
        await loadVision();
      } catch {
        // El guardado sí ocurrió; solo falló la recarga de estado.
      }
    } catch (err) {
      setVisionState("error");
      setVisionError(
        err instanceof Error ? err.message : "Error al guardar",
      );
    }
  };

  const handleVisionClearKey = async () => {
    setVisionState("saving");
    setVisionError("");
    try {
      await api<unknown>("/api/settings/vision", {
        method: "PUT",
        body: JSON.stringify({ clear_api_key: true }),
      });
      setVisionForm((prev) => ({ ...prev, api_key: "" }));
      setVisionState("saved");
      try {
        await loadVision();
      } catch {
        // El borrado sí ocurrió; solo falló la recarga de estado.
      }
    } catch (err) {
      setVisionState("error");
      setVisionError(
        err instanceof Error ? err.message : "Error al quitar la API key",
      );
    }
  };

  const handleProviderChange = (value: string) => {
    const preset = PROVIDERS.find((provider) => provider.id === value);
    setLlmForm((prev) => {
      const next = { ...prev, provider: value };
      if (preset) {
        const otherBases = PROVIDERS.filter((p) => p.id !== value).map(
          (p) => p.base_url
        );
        if (!prev.base_url.trim() || otherBases.includes(prev.base_url.trim())) {
          next.base_url = preset.base_url;
        }
        const otherModels = PROVIDERS.filter((p) => p.id !== value)
          .map((p) => p.model)
          .filter(Boolean);
        if (!prev.model.trim() || otherModels.includes(prev.model.trim())) {
          next.model = preset.model;
        }
      }
      return next;
    });
    setModels([]);
    setModelsState("idle");
    setModelsDetail("");
  };

  const handleLoadModels = async () => {
    setModelsState("loading");
    setModelsDetail("");
    try {
      const result = await api<{
        ok: boolean;
        models: string[];
        detail: string;
      }>("/api/settings/llm/models", {
        method: "POST",
        body: JSON.stringify({
          provider: llmForm.provider.trim(),
          base_url: llmForm.base_url.trim(),
          model: llmForm.model.trim(),
          api_key: llmForm.api_key.trim(),
        }),
      });
      const list = result.models ?? [];
      setModels(list);
      setModelsState(result.ok ? "ok" : "error");
      setModelsDetail(
        result.ok
          ? list.length
            ? `${list.length} modelos disponibles`
            : "El proveedor no devolvió modelos"
          : result.detail || "No se pudieron cargar los modelos"
      );
      if (result.ok && list.length > 0 && !llmForm.model.trim()) {
        setLlmForm((prev) => ({ ...prev, model: list[0] }));
      }
    } catch (err) {
      setModelsState("error");
      setModelsDetail(
        err instanceof Error ? err.message : "Error al cargar modelos"
      );
    }
  };

  const handleLlmTest = async () => {
    setTestState("saving");
    setTestDetail("");
    try {
      // Test the values currently in the form, not the stored ones.
      const result = await api<{ ok: boolean; detail: string }>(
        "/api/settings/llm/test",
        {
          method: "POST",
          body: JSON.stringify({
            provider: llmForm.provider.trim(),
            base_url: llmForm.base_url.trim(),
            model: llmForm.model.trim(),
            api_key: llmForm.api_key.trim(),
          }),
        },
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
          Ajustes de proveedores de conexión. Los campos no secretos se guardan
          siempre (vacíos los borran); los secretos solo se envían cuando se
          escribe un valor nuevo.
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
          {!llm && (
            <p className="mb-3 text-sm text-amber-400" role="status">
              No se pudo cargar la configuración actual. Recarga la página antes
              de guardar.
            </p>
          )}
          <div className="space-y-1.5">
            <label
              htmlFor="llm-provider"
              className="block text-sm font-medium text-tradeo-text"
            >
              Proveedor
            </label>
            <select
              id="llm-provider"
              name="provider"
              value={llmForm.provider}
              onChange={(event) =>
                handleProviderChange(event.currentTarget.value)
              }
              className="w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors"
            >
              <option value="">— sin definir —</option>
              {PROVIDERS.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {provider.label}
                </option>
              ))}
            </select>
          </div>
          {llmForm.provider === "deepseek" && (
            <p className="text-xs text-tradeo-muted">
              DeepSeek: pega tu API key (se guarda cifrada). URL base
              <code className="mx-1">https://api.deepseek.com/v1</code>. Modelos:
              <code className="mx-1">deepseek-chat</code> (rápido) y
              <code className="mx-1">deepseek-reasoner</code> (razonamiento).
            </p>
          )}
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
          <div className="flex items-end gap-2">
            <div className="flex-1">
              <Field
                id="llm-model"
                name="model"
                label="Modelo"
                value={llmForm.model}
                onChange={(value) =>
                  setLlmForm((prev) => ({ ...prev, model: value }))
                }
                placeholder="ej. deepseek-chat"
                list="llm-model-options"
                helper={
                  modelsState === "ok"
                    ? modelsDetail
                    : modelsState === "error"
                      ? modelsDetail
                      : "Puedes escribirlo o cargar la lista del proveedor."
                }
              />
            </div>
            <Button
              type="button"
              variant="ghost"
              onClick={handleLoadModels}
              disabled={modelsState === "loading"}
              className="mb-6"
            >
              {modelsState === "loading" ? "Cargando..." : "Cargar modelos"}
            </Button>
          </div>
          <datalist id="llm-model-options">
            {models.map((model) => (
              <option key={model} value={model} />
            ))}
          </datalist>
          <div className="flex items-end gap-2">
            <div className="flex-1">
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
                placeholder={llm?.api_key_masked ?? ""}
                helper={
                  llm?.api_key_set
                    ? `${llm.api_key_masked} (actual)`
                    : "Sin configurar"
                }
              />
            </div>
            {llm?.api_key_set && (
              <Button
                type="button"
                variant="ghost"
                onClick={handleLlmClearKey}
                disabled={llmState === "saving"}
                className="flex items-center gap-1 mb-6"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                Quitar
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2 pt-2">
            <Button
              type="button"
              onClick={handleLlmTest}
              disabled={testState === "saving"}
            >
              {testState === "saving" ? "Probando..." : "Probar conexión"}
            </Button>
            {testState !== null && (
              <span
                className={`ml-auto text-xs ${testState === "saved" ? "text-green-400" : "text-red-400"}`}
              >
                {testDetail}
              </span>
            )}
            <Button
              type="submit"
              disabled={!llm || llmState === "saving"}
            >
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
          {!telegram && (
            <p className="mb-3 text-sm text-amber-400" role="status">
              No se pudo cargar la configuración actual. Recarga la página antes
              de guardar.
            </p>
          )}
          <div className="flex items-end gap-2">
            <div className="flex-1">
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
                placeholder={telegram?.token_masked ?? ""}
                helper={
                  telegram?.token_set
                    ? `${telegram.token_masked} (actual)`
                    : "Sin configurar"
                }
              />
            </div>
            {telegram?.token_set && (
              <Button
                type="button"
                variant="ghost"
                onClick={handleTgClearToken}
                disabled={tgState === "saving"}
                className="flex items-center gap-1 mb-6"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                Quitar
              </Button>
            )}
          </div>
          <Field
            id="tg-chat-id"
            name="chat_id"
            label="Chat ID"
            value={tgForm.chat_id}
            onChange={(value) =>
              setTgForm((prev) => ({ ...prev, chat_id: value }))
            }
            helper="Déjalo vacío y guarda para borrarlo."
          />
          <Button type="submit" disabled={!telegram || tgState === "saving"}>
            {tgState === "saving" ? "Guardando..." : "Guardar"}
          </Button>
          {renderSavedOrError(tgState, "Configuración de Telegram guardada.", tgError)}
        </Card>
      </form>

      {/* Visión de gráficos */}
      <form onSubmit={handleVisionSave} className="space-y-4">
        <Card className="p-5">
          <div className="flex items-start gap-2 mb-4">
            <div className="rounded-lg p-1.5 bg-tradeo-accent/10">
              <Eye className="w-4 h-4 text-tradeo-accent" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-tradeo-text">
                Visión de gráficos
              </h2>
              <p className="text-xs text-tradeo-muted">
                Opcional. Si no hay un modelo configurado, el ciclo diario
                continúa sin visión y no se exige evidencia visual.
              </p>
            </div>
          </div>
          {!vision && (
            <p className="mb-3 text-sm text-amber-400" role="status">
              No se pudo cargar la configuración actual. Recarga la página antes
              de guardar.
            </p>
          )}
          <label className="flex items-center gap-2 text-sm text-tradeo-text">
            <input
              type="checkbox"
              checked={visionForm.enabled}
              onChange={(event) =>
                setVisionForm((prev) => ({
                  ...prev,
                  enabled: event.currentTarget.checked,
                }))
              }
              className="h-4 w-4 rounded border-tradeo-border bg-tradeo-bg accent-tradeo-accent"
            />
            Activar visión de gráficos
          </label>
          <Field
            id="vision-provider"
            name="vision_provider"
            label="Proveedor"
            value={visionForm.provider}
            onChange={(value) =>
              setVisionForm((prev) => ({ ...prev, provider: value }))
            }
            placeholder="openai, ollama u otro compatible"
            helper="Texto libre: se usa como etiqueta del proveedor."
          />
          <Field
            id="vision-base-url"
            name="vision_base_url"
            label="URL base"
            value={visionForm.base_url}
            onChange={(value) =>
              setVisionForm((prev) => ({ ...prev, base_url: value }))
            }
            placeholder="https://api.example.com/v1"
            helper="Déjala vacía y guarda para borrarla."
          />
          <Field
            id="vision-model"
            name="vision_model"
            label="Modelo"
            value={visionForm.model}
            onChange={(value) =>
              setVisionForm((prev) => ({ ...prev, model: value }))
            }
            placeholder="ej. gpt-4o-mini"
            helper="Modelo con capacidad de imagen. Sin modelo no hay visión."
          />
          <div className="flex items-end gap-2">
            <div className="flex-1">
              <Field
                id="vision-api-key"
                name="vision_api_key"
                label="API key"
                type="password"
                value={visionForm.api_key}
                onChange={(value) =>
                  setVisionForm((prev) => ({ ...prev, api_key: value }))
                }
                secret
                placeholder={vision?.api_key_masked ?? ""}
                helper={
                  vision?.api_key_set
                    ? `${vision.api_key_masked} (actual)`
                    : "Sin configurar (Ollama no necesita key)."
                }
              />
            </div>
            {vision?.api_key_set && (
              <Button
                type="button"
                variant="ghost"
                onClick={handleVisionClearKey}
                disabled={visionState === "saving"}
                className="flex items-center gap-1 mb-6"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                Quitar
              </Button>
            )}
          </div>
          <div className="space-y-2">
            <label className="flex items-center gap-2 text-sm text-tradeo-text">
              <input
                type="checkbox"
                checked={visionForm.supports_images}
                onChange={(event) =>
                  setVisionForm((prev) => ({
                    ...prev,
                    supports_images: event.currentTarget.checked,
                  }))
                }
                className="h-4 w-4 rounded border-tradeo-border bg-tradeo-bg accent-tradeo-accent"
              />
              El modelo admite imágenes
            </label>
            <label className="flex items-center gap-2 text-sm text-tradeo-text">
              <input
                type="checkbox"
                checked={visionForm.gate_required}
                onChange={(event) =>
                  setVisionForm((prev) => ({
                    ...prev,
                    gate_required: event.currentTarget.checked,
                  }))
                }
                className="h-4 w-4 rounded border-tradeo-border bg-tradeo-bg accent-tradeo-accent"
              />
              Exigir visión del gráfico para aprobar compras
            </label>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <Field
              id="vision-max-images"
              name="max_images_per_cycle"
              label="Máx. imágenes/ciclo"
              type="number"
              value={visionForm.max_images_per_cycle}
              onChange={(value) =>
                setVisionForm((prev) => ({
                  ...prev,
                  max_images_per_cycle: value,
                }))
              }
              helper="Entre 1 y 10 (por defecto 3)."
            />
            <Field
              id="vision-timeout"
              name="timeout_seconds"
              label="Timeout (s)"
              type="number"
              value={visionForm.timeout_seconds}
              onChange={(value) =>
                setVisionForm((prev) => ({ ...prev, timeout_seconds: value }))
              }
              helper="Entre 5 y 180 (por defecto 60)."
            />
            <Field
              id="vision-cache-days"
              name="cache_days"
              label="Días de caché"
              type="number"
              value={visionForm.cache_days}
              onChange={(value) =>
                setVisionForm((prev) => ({ ...prev, cache_days: value }))
              }
              helper="Entre 0 y 30 (0 desactiva)."
            />
          </div>
          <Button type="submit" disabled={!vision || visionState === "saving"}>
            {visionState === "saving" ? "Guardando..." : "Guardar"}
          </Button>
          {renderSavedOrError(
            visionState,
            "Configuración de visión guardada.",
            visionError,
          )}
        </Card>
      </form>

      <div className="rounded-lg border border-tradeo-border bg-tradeo-panel p-4 text-sm text-tradeo-muted">
        <p className="font-medium text-tradeo-text">Estado actual</p>
        <ul className="list-disc list-inside mt-1 space-y-1">
          <li>LLM: {llm ? (llm.configured ? "configurado" : "no configurado") : "—"}</li>
          <li>
            Telegram: {telegram ? (telegram.configured ? "configurado" : "no configurado") : "—"}
          </li>
          <li>
            Visión de gráficos:{" "}
            {vision
              ? vision.configured
                ? "configurada"
                : vision.enabled
                  ? "incompleta"
                  : "desactivada"
              : "—"}
          </li>
        </ul>
      </div>
    </div>
  );
}
