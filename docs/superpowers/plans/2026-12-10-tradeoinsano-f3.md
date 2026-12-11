# TradeoInsano — Plan de implementación Fase 3 (agentes y tesis)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`).

**Goal:** Convertir datos e indicadores en **tesis con evidencia** usando el LLM configurado (DeepSeek/OpenAI-compatible), con roles de analista, gate de riesgo determinista y persistencia/UI. Sin órdenes ni alertas (F4).

**Architecture:** Un `LLMClient` OpenAI-compatible lee la config cifrada; un builder de contexto compacto (barras, indicadores, noticias) alimenta dos roles (técnico, noticias) y una síntesis que produce una tesis JSON. El código valida el JSON, adjunta evidencia concreta y aplica un **gate determinista** (confianza, 3+ evidencias, stop<entrada<objetivo, R:R≥1.5, horizonte). La tesis se persiste con sus evidencias, salidas de agentes y uso de tokens; la UI “Mesa” ejecuta y muestra el porqué.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, httpx, pytest, ruff; Next.js + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- **No ejecuta órdenes** ni envía alertas; solo analiza y recomienda (dry-run).
- LLM desde la config cifrada (`SecretsStore`); clave nunca en logs/respuestas; timeout 60 s.
- Un run = 2 roles + 1 síntesis (máximo 3 llamadas); contexto ≤ 90 barras + 8 noticias.
- La tesis debe ser JSON validado; si el LLM no cumple, error claro (no inventar).
- **Evidencia concreta** del contexto (precio, RSI, tendencia, noticia) + observaciones de agentes; mínimo 3.
- Gate determinista; el LLM propone, el código decide si la tesis es `approved`, `needs_review` o `rejected`.
- Tests sin red (LLM mockeado); Python 3.14; `pytest`; `ruff`; `git status` limpio.
- Skills: `ml4t-data-leakage`, `ml4t-point-in-time`, `ml4t-agent-tool-contracts`, `ml4t-multi-agent-forecasting`, `pre-trade-discipline-gate` (gate).

## Review Focus

- **Fuga de secretos:** la API key no aparece en prompts, logs, tesis ni errores.
- **JSON inválido:** respuesta del LLM malformada → error 502 claro, sin tesis a medias.
- **Evidencia:** toda tesis tiene ≥3 ítems verificables; no solo texto del LLM.
- **Gate:** confianza baja, R:R <1.5, stop≥entrada u objetivo≤entrada → no `approved`.
- **Coste:** máximo 3 llamadas, límites de tokens y contexto; sin bucles.
- **No determinismo:** mismo contexto puede variar; se guarda modelo/uso y no se promete reproducibilidad exacta.

---

## File Structure

```
backend/app/llm/{__init__,client}.py
backend/app/analysis/{__init__,context,prompts,pipeline,gate}.py
backend/app/models/thesis.py
backend/app/api/analysis.py
backend/tests/test_llm_client.py
backend/tests/test_analysis_context.py
backend/tests/test_analysis_pipeline.py
backend/tests/test_analysis_api.py
frontend/app/(app)/analysis/page.tsx
```

---

### Task 1: Cliente LLM y contexto

**Files:** `app/llm/{__init__,client}.py`, `app/analysis/{__init__,context}.py`, `tests/{test_llm_client,test_analysis_context}.py`.
**Interfaces:**
- `LLMError(Exception)`, `LLMNotConfigured(LLMError)`.
- `LLMResult(content: str, model: str, usage: dict)`.
- `LLMClient(base_url, api_key, model, timeout=60.0, client=None)`; `chat(messages, *, max_tokens=800, temperature=0.2) -> LLMResult`.
- `LLMClient.from_settings(db) -> LLMClient` (lee `llm.provider/base_url/model/api_key`; `LLMNotConfigured` si falta).
- `build_context(db, symbol, bar_limit=90, news_limit=8) -> dict` con `symbol,name,sector,as_of,bars,indicators,news`; `ContextError` si no hay barras.
**Steps:** tests de éxito/uso/401/JSON inválido/no configurado; tests de contexto (90 barras, indicadores, 8 noticias, sin secretos); implementación; commit.

### Task 2: Prompts, agentes, tesis y gate

**Files:** `app/analysis/{prompts,pipeline,gate}.py`, `app/models/thesis.py`, `tests/test_analysis_pipeline.py`, `app/models/__init__.py`.
**Interfaces:**
- `ROLE_PROMPTS` (technical, news, synthesis) con system/user builders.
- `parse_json_response(text) -> dict` (tolera fences; `ValueError` si no JSON).
- `run_analysis(db, symbol, llm) -> ThesisResult` (roles + síntesis + evidencia + gate; máximo 3 llamadas).
- `evaluate_thesis(thesis, evidence) -> (status, reasons)` con reglas del gate.
- Tabla `theses(id, symbol, action, confidence, entry, stop, target, horizon_days, thesis_text, evidence_json, risks_json, agent_outputs_json, gate_status, gate_reasons_json, model, usage_json, created_at)`.
**Steps:** tests de parseo, pipeline con LLM falso (JSON válido), JSON inválido, gate approved/needs_review/rejected, evidencia ≥3; implementación; commit.

### Task 3: API

**Files:** `app/api/analysis.py`, `app/main.py`, `tests/test_analysis_api.py`.
**Endpoints (Bearer):**
- `POST /api/analysis/run` `{symbol}` → 200 tesis; 422 sin LLM configurado; 404 sin barras; 502 error LLM; auditoría `analysis.run`.
- `GET /api/theses?limit=20` y `GET /api/theses/{id}`.
- 401 sin token.
**Steps:** tests (auth, no config, no bars, éxito/persistencia, 502, list/detail); implementación; commit.

### Task 4: UI Mesa

**Files:** `frontend/app/(app)/analysis/page.tsx`, `frontend/components/sidebar.tsx`.
**Steps:** formulario símbolo (datalist watchlist) y “Analizar”; estados de carga/error; tarjeta de tesis con acción, confianza, entrada/stop/objetivo, R:R, gate + motivos, texto, evidencia y salidas de agentes; historial con detalle; sidebar “Mesa” activo; `npm run build`/`lint`; commit.

---

## Verificación final

- [ ] `pytest` verde (LLM, contexto, pipeline, API + previos); `ruff` limpio.
- [ ] Build/lint del frontend limpios.
- [ ] Smoke real con DeepSeek: AAPL → tesis persistida con ≥3 evidencias, gate, uso de tokens; sin fuga de clave.
- [ ] `git status` vacío.
