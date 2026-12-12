# TradeoInsano — Plan de implementación F6 + G6 + hardening

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax for tracking. Implementación con `opencode-go/deepseek-v4.1-flash#high`; re-revisión final con `#max`.

**Goal:** Completar la visión opcional de gráficos, la cartera real de solo lectura, la Misión/Tesis/Mesa de G6 y el hardening de coordinación, seguridad, cobertura, costo y honestidad de reportes, sin ejecutar órdenes ni tocar dinero real.

**Architecture:** Cuatro capas nuevas y pequeñas: (1) `app/vision/` genera un PNG propio sin dependencias, lo envía a un endpoint OpenAI-compatible con visión y cachea la observación como evidencia; (2) `app/portfolio/real.py` guarda posiciones manuales y produce una opinión determinista; (3) `app/mission/`, `app/theses/graph.py` y `app/mesa/` alimentan sizing, grafo y estado operativo; (4) `app/core/locks.py` serializa ciclo/reset/reportes entre procesos con un lock de archivo. La UI añade `/mision`, `/tesis`, `/mesa`, la pestaña real de `/portfolio` y la tarjeta de visión en Configuración.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2, SQLite WAL, pytest, ruff; PNG con `zlib`/`struct` (sin Pillow); Next.js 16 + TypeScript + Tailwind; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md`

## Global Constraints

- **Paper-only:** ninguna ruta crea órdenes, contacta brokers ni pide llaves de trading. La cartera real se etiqueta “solo lectura, no se opera”.
- **Sin intradía, opciones, futuros, forex, apalancamiento ni short.** Solo long y datos diarios.
- **Un solo usuario**, escucha en `127.0.0.1`; JWT sigue en `localStorage` (`tradeo_token`) y se documenta el riesgo.
- **Secretos** (`vision.api_key`, tokens) cifrados con Fernet y enmascarados; nunca en logs, auditoría, commits ni respuestas.
- **LLM propone, código decide:** gate, sizing y opiniones son deterministas.
- **Costo controlado:** visión opcional con tope por ciclo y caché; LLM con caché por `context_hash` y límite diario opcional.
- **Visión sin proveedor real en esta sesión:** se implementa y prueba con cliente fake; si no hay configuración, el ciclo registra `vision.skipped` y sigue.
- **Sin Playwright/E2E** en esta sesión (decisión del usuario): se cubre con tests de API/UI estática y smoke manual documentado.
- **Skills citadas:** `ml4t-multi-agent-forecasting`, `ml4t-agent-tool-contracts`, `ml4t-data-leakage` (evidencia/visión), `ml4t-position-sizing`, `ml4t-risk-metrics`, `ml4t-kill-switch` (misión/riesgo), `ml4t-monitoring-alerting` (Mesa), `ml4t-point-in-time` (reportes), `position-sizer`, `pre-trade-discipline-gate` (opinión cartera real).
- **Gate por bloque:** `pytest backend/tests -q`, `ruff check backend scripts`, `npm --prefix frontend run build`, `npm --prefix frontend run lint`, `git status` limpio; commit en `prueba` con `git commit -F`.

## Review Focus

- **Visión caída o no configurada:** el ciclo debe completar y registrar `vision.skipped`; nunca debe bloquear todas las señales por un proveedor ausente. Test en Task 3.
- **Imagen enviada a un modelo sin visión:** si `vision.supports_images=false`, no se debe enviar `image_url`; el resultado es `skipped`. Test en Task 1/2.
- **Cartera real confundida con paper:** la UI y la API deben marcar `read_only`/`simulated:false` y no mezclar P&L; ninguna ruta debe crear órdenes. Test en Task 5/6.
- **Dos procesos a la vez:** ciclo + reset + reporte no deben corromper la DB ni duplicar envíos; el segundo debe recibir `LockBusy`/409 o un skip auditado. Test en Task 15.
- **Reporte histórico sin snapshot exacto:** no debe mostrar alpha como si fuera del periodo nominal; debe marcar `provisional` y exponer fechas reales. Test en Task 16.
- **DB caída en dashboard:** no debe devolver ceros “sanos”; debe devolver 503/degradado. Test en Task 17.

---

## File Structure

```
backend/app/core/locks.py                     # lock de archivo multi-proceso
backend/app/analytics/charts.py               # + render_chart_png (PNG puro)
backend/app/models/chart_observation.py       # caché de visión
backend/app/models/real.py                    # RealPosition
backend/app/models/mission.py                 # Mission singleton
backend/app/vision/service.py                 # settings, sesión, observe_chart
backend/app/portfolio/real.py                 # CRUD lógico + opinión + CSV
backend/app/mission/service.py                # defaults, upsert, universo
backend/app/theses/graph.py                   # grafo misión→tesis→evidencia→señal→posición→resultado
backend/app/mesa/service.py                   # agentes, corridas, tokens/costo
backend/app/llm/usage.py                      # usage/costo/límite diario
backend/app/api/real_portfolio.py
backend/app/api/mission.py
backend/app/api/mesa.py
backend/app/api/analysis.py                   # + settings/coverage
backend/app/api/settings.py                   # + /vision
backend/app/api/analysis.py                   # + /theses/graph (alias router)
backend/tests/test_vision.py
backend/tests/test_real_portfolio.py
backend/tests/test_mission.py
backend/tests/test_theses_graph.py
backend/tests/test_mesa.py
backend/tests/test_locks.py
backend/tests/test_f6_hardening.py
frontend/app/(app)/mision/page.tsx
frontend/app/(app)/tesis/page.tsx
frontend/app/(app)/mesa/page.tsx
frontend/app/(app)/portfolio/real-panel.tsx
frontend/components/logout-button.tsx
frontend/lib/urls.ts
.github/workflows/ci.yml
LICENSE
```

---

## Bloque 1 — F6a: visión de gráficos

### Task 1: PNG propio, modelo de caché y servicio de visión

**Files:**
- Modify: `backend/app/analytics/charts.py`
- Create: `backend/app/models/chart_observation.py`, `backend/app/vision/__init__.py`, `backend/app/vision/service.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_vision.py`

**Interfaces:**
- `render_chart_png(symbol: str, bars: list[dict], indicators: dict) -> bytes` — PNG RGBA 1200×700, velas, EMA20/50 y volumen; sin dependencias nuevas; `ValueError("No bars to render")` si no hay barras.
- `ChartObservation(id, symbol, as_of, image_hash unique, model, summary, observation, usage_json, created_at)`.
- `get_vision_settings(db) -> dict`: `{enabled, provider, base_url, model, api_key, max_images_per_cycle, timeout_seconds, supports_images, gate_required, cache_days, configured}`.
- `vision_client_from_settings(db)` → `LLMClient` o `None`.
- `observe_chart(db, symbol, client, *, settings=None, image=None) -> dict`: `{"status": "ok"|"cached"|"skipped"|"failed", "reason"?, "observation"?, "as_of"?, "image_hash"?, "model"?}`.
- `vision_evidence(result: dict, symbol: str) -> dict | None` → `{"kind":"chart_vision","ref":f"{symbol}@{as_of}","detail":summary,"model":model,"image_hash":hash}`.
- `VisionSession(db, *, client=None, settings=None)`: `.observe(db, symbol)`, `.stats` (`configured, images, cached, skipped, failed, limit`), `.close()` y context manager.

**Reglas:**
- `configured` exige `enabled`, `provider`, `base_url`, `model` y (`provider=="ollama"` o `api_key`).
- Si `supports_images` es falso → `skipped`/`model_without_vision` **sin** construir `image_url`.
- Caché por `image_hash` (SHA-256 del PNG) y `created_at >= now - cache_days`; un hit no llama al proveedor.
- Tope `max_images_per_cycle` (1..10, default 3) se aplica en `VisionSession`; las cachés no consumen tope.
- El prompt pide JSON `{summary, observations, risks, confidence}`; si falla el parseo, se usa el texto plano recortado a 800 caracteres.
- `usage_json` guarda `prompt_tokens/completion_tokens/total_tokens`; nunca se guarda la API key.

- [ ] **Step 1: Tests que fallan**

```python
def test_png_has_signature_and_ihdr():
    png = render_chart_png("AAPL", bars, {"trend": "up", "rsi14": 55})
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert png[12:16] == b"IHDR"
    assert int.from_bytes(png[16:20], "big") == 1200
    assert int.from_bytes(png[20:24], "big") == 700

def test_vision_skipped_without_config(db_session):
    result = observe_chart(db_session, "AAPL", client=None)
    assert result["status"] == "skipped"
    assert result["reason"] == "not_configured"

def test_vision_cache_avoids_second_call(db_session, fake_vision_client, png_bytes):
    first = observe_chart(db_session, "AAPL", fake_vision_client, image=png_bytes)
    second = observe_chart(db_session, "AAPL", fake_vision_client, image=png_bytes)
    assert first["status"] == "ok"
    assert second["status"] == "cached"
    assert fake_vision_client.calls == 1

def test_supports_images_false_never_sends_image(db_session, fake_vision_client, png_bytes):
    result = observe_chart(db_session, "AAPL", fake_vision_client, settings={..., "supports_images": False}, image=png_bytes)
    assert result["status"] == "skipped"
    assert result["reason"] == "model_without_vision"
    assert fake_vision_client.calls == 0
```

- [ ] **Step 2: Ejecutar y ver fallar** — `pytest backend/tests/test_vision.py -q`.
- [ ] **Step 3: Implementar** el rasterizador PNG (`zlib`, `struct`, `binascii.crc32`), el modelo y `app/vision/service.py`.
- [ ] **Step 4: Ejecutar y ver pasar** — `pytest backend/tests/test_vision.py -q`.
- [ ] **Step 5: Commit** — `feat(vision): png propio, cache y servicio de vision`.

### Task 2: Configuración `/api/settings/vision`, gate y pipeline

**Files:**
- Modify: `backend/app/api/settings.py`, `backend/app/analysis/pipeline.py`, `backend/app/analysis/gate.py`
- Test: `backend/tests/test_vision.py`

**Interfaces:**
- `GET/PUT /api/settings/vision` (Bearer): campos `enabled, provider, base_url, model, api_key, clear_api_key, max_images_per_cycle, timeout_seconds, supports_images, gate_required, cache_days`; respuesta con `api_key_masked`, `api_key_set`, `configured`.
- `run_analysis(db, symbol, llm, backtest_run_id=None, *, vision=None, vision_required=False)`; `vision` es callable `(db, symbol) -> dict` (normalmente `VisionSession.observe`).
- `evaluate_thesis(..., vision_required=False)` añade motivo duro `"Falta visión del gráfico"` cuando se exige y no hay evidencia `kind=="chart_vision"`.
- `ThesisResult` incorpora `cached: bool = False` y la evidencia de visión se añade a `evidence_json`.
- El mensaje de síntesis incluye la observación de visión como texto (`chart_analysis`) para que el sintetizador la considere.

**Reglas:**
- Escribir `vision.*` en `SecretsStore`; auditar `settings.vision.updated` sin secreto.
- Si `vision_required` es verdadero pero no hay visión configurada, el gate **no** exige (no se puede exigir lo ausente).
- Errores del proveedor de visión no abortan el análisis: se registra el fallo y la tesis sigue sin evidencia de visión.

- [ ] **Step 1: Tests**

```python
def test_vision_settings_masked(client):
    auth = _auth(client)
    client.put("/api/settings/vision", headers=auth, json={
        "enabled": True, "provider": "openai", "base_url": "https://api.example.com/v1",
        "model": "vision-x", "api_key": "sk-vision-1234", "supports_images": True,
    })
    body = client.get("/api/settings/vision", headers=auth).json()
    assert body["api_key_masked"] == "••••1234"
    assert "sk-vision" not in str(body)
    assert body["configured"] is True

def test_gate_requires_vision_when_configured():
    status, reasons = evaluate_thesis(thesis, evidence, vision_required=True)
    assert status == "rejected"
    assert "Falta visión del gráfico" in reasons

def test_analysis_keeps_working_when_vision_fails(db_session, fake_llm):
    result = run_analysis(db_session, "AAPL", fake_llm, vision=lambda db, s: {"status": "failed", "reason": "LLM timeout"})
    assert result.thesis_id > 0
    assert not any(item["kind"] == "chart_vision" for item in result.evidence)
```

- [ ] **Step 2: Ejecutar y ver fallar** — `pytest backend/tests/test_vision.py -q`.
- [ ] **Step 3: Implementar** endpoints, validación de URL, pipeline y gate.
- [ ] **Step 4: Ejecutar y ver pasar** — `pytest backend/tests/test_vision.py -q`.
- [ ] **Step 5: Commit** — `feat(vision): configuracion, gate y evidencia en pipeline`.

### Task 3: Visión en el ciclo, auditoría y UI

**Files:**
- Modify: `backend/app/services/scheduler.py`, `backend/app/api/analysis.py`
- Modify: `frontend/app/(app)/settings/page.tsx`, `frontend/app/(app)/analysis/page.tsx`
- Test: `backend/tests/test_vision.py`, `backend/tests/test_scheduler_cycle.py`

**Interfaces:**
- `run_daily_cycle` crea un `VisionSession` (una sola vez) y lo pasa a `_analyze_symbols`; el resumen incluye `vision: {configured, images, cached, skipped, failed, reason}`.
- Auditoría: `vision.skipped` una vez por ciclo si no está configurado; `vision.observed`/`vision.failed` por símbolo. El detalle de `cycle.run` conserva su forma exacta (6 claves) para no romper tests existentes; la visión va en eventos propios y en el resumen del ciclo.
- El análisis manual (`POST /api/analysis/run`) también usa una `VisionSession` de una sola imagen.
- UI Settings: tarjeta “Visión de gráficos” con on/off, proveedor, URL, modelo, API key enmascarada, `supports_images`, `gate_required`, máximo de imágenes, timeout y días de caché.
- UI Analysis: etiqueta `chart_vision` como “Visión del gráfico” y muestra modelo/resumen en la evidencia.

- [ ] **Step 1: Tests**

```python
def test_cycle_without_vision_does_not_fail(client, db_session, monkeypatch):
    seed_symbol(db_session, "AAPL")
    monkeypatch.setattr("app.services.scheduler.sync_watchlist", lambda db: [])
    summary = run_daily_cycle(db_session, llm=CycleFakeLLM())
    assert summary["status"] == "completed"
    assert summary["vision"]["configured"] is False
    assert summary["vision"]["skipped"] >= 1
    assert db_session.query(AuditEvent).filter(AuditEvent.action == "vision.skipped").count() == 1

def test_cycle_uses_fake_vision_and_respects_cap(...):
    ...
    assert summary["vision"]["images"] == 2  # max_images_per_cycle=2
```

- [ ] **Step 2: Ejecutar y ver fallar** — `pytest backend/tests/test_vision.py backend/tests/test_scheduler_cycle.py -q`.
- [ ] **Step 3: Implementar** integración, auditoría y UI.
- [ ] **Step 4: Ejecutar y ver pasar** + `npm --prefix frontend run build` + `npm --prefix frontend run lint`.
- [ ] **Step 5: Commit** — `feat(vision): ciclo, auditoria y ui`.

---

## Bloque 2 — F6b: cartera real de solo lectura

### Task 4: Modelo, servicio y opinión por posición

**Files:**
- Create: `backend/app/models/real.py`, `backend/app/portfolio/real.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/test_real_portfolio.py`

**Interfaces:**
- `RealPosition(id, symbol unique, quantity, avg_cost, opened_at, notes, created_at, updated_at)`.
- `real_portfolio_snapshot(db) -> dict` con `simulated: False`, `read_only: True`, `label: "solo lectura, no se opera"`, `total_value`, `total_cost`, `pnl`, `pnl_pct`, `positions`.
- Cada posición: `symbol, quantity, avg_cost, opened_at, notes, current_price, price_as_of, stale, market_value, cost_basis, pnl, pnl_pct, concentration_pct, stop_suggested, warnings[]`.
- `stop_suggested = avg_cost * 0.92` (regla de diseño §8.4: stop −8%); `warnings` incluye `sin precio`, `precio stale`, `concentración > max_position_pct`, `precio <= stop sugerido`.
- `create_real_position`, `update_real_position`, `delete_real_position`, `import_real_positions_csv`.

**Reglas:**
- `quantity` y `avg_cost` finitos y > 0; `opened_at` no futura; `notes` ≤ 500; símbolo `[A-Z0-9.\-]{1,20}`.
- Concentración se calcula sobre el valor total actual; si no hay precio se usa `avg_cost`.
- No se mezcla con `PaperPosition` ni con `paper_account`.

- [ ] **Step 1: Tests**

```python
def test_real_snapshot_is_read_only_and_weights(db_session):
    create_real_position(db_session, symbol="AAPL", quantity=10, avg_cost=100)
    create_real_position(db_session, symbol="MSFT", quantity=5, avg_cost=200)
    snap = real_portfolio_snapshot(db_session)
    assert snap["read_only"] is True and snap["simulated"] is False
    assert snap["positions"][0]["concentration_pct"] == pytest.approx(0.5)

def test_real_position_validation(db_session):
    with pytest.raises(ValueError):
        create_real_position(db_session, symbol="AAPL", quantity=0, avg_cost=100)
```

- [ ] **Step 2: Ejecutar y ver fallar** — `pytest backend/tests/test_real_portfolio.py -q`.
- [ ] **Step 3: Implementar** modelo, validaciones y snapshot.
- [ ] **Step 4: Ejecutar y ver pasar**.
- [ ] **Step 5: Commit** — `feat(real): modelo y opinion de cartera real`.

### Task 5: API CRUD + import CSV + garantía sin órdenes

**Files:**
- Create: `backend/app/api/real_portfolio.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_real_portfolio.py`

**Interfaces:**
- `GET /api/real-portfolio` → snapshot.
- `POST /api/real-portfolio` → 201, 409 si el símbolo existe.
- `PUT /api/real-portfolio/{id}` → 200, 404.
- `DELETE /api/real-portfolio/{id}` → 204, 404.
- `POST /api/real-portfolio/import` `{csv: str}` → `{imported, updated, errors:[{line,error}]}`.
- Todas con `Depends(get_current_user)`.

**Reglas:**
- CSV: cabecera `symbol,quantity,avg_cost[,opened_at,notes]`; máximo 200 filas; una fila inválida no aborta las demás; se hace upsert por símbolo.
- Auditoría `real_portfolio.created/updated/deleted/imported` sin datos sensibles.
- Test de garantía: ninguna ruta del router contiene `order`, `trade`, `execute` ni `broker`; métodos solo GET/POST/PUT/DELETE.

- [ ] **Step 1: Tests**

```python
def test_real_crud_and_auth(client):
    assert client.get("/api/real-portfolio").status_code == 401
    auth = _auth(client)
    created = client.post("/api/real-portfolio", headers=auth, json={
        "symbol": "AAPL", "quantity": 2, "avg_cost": 150.5, "notes": "manual"
    })
    assert created.status_code == 201
    assert client.post("/api/real-portfolio", headers=auth, json={...}).status_code == 409

def test_import_csv_partial(client):
    auth = _auth(client)
    body = client.post("/api/real-portfolio/import", headers=auth, json={
        "csv": "symbol,quantity,avg_cost\nAAPL,2,150\nBAD,0,10\n"
    }).json()
    assert body["imported"] == 1
    assert len(body["errors"]) == 1
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** router, validaciones y auditoría.
- [ ] **Step 4: Ejecutar y ver pasar**.
- [ ] **Step 5: Commit** — `feat(real): api crud e import csv sin ordenes`.

### Task 6: UI pestaña “Cartera real”

**Files:**
- Create: `frontend/app/(app)/portfolio/real-panel.tsx`
- Modify: `frontend/app/(app)/portfolio/page.tsx`
- Test: build/lint + smoke manual.

**Reglas:**
- Tabs “Paper (simulada)” y “Real (solo lectura)”; no romper el flujo paper existente.
- Alta/edición/borrado con confirmación; import CSV por archivo o textarea; errores parciales visibles.
- Etiqueta fija “solo lectura, no se opera”; avisos de concentración/stop/stale; P&L estimado.
- No hay botones de compra/venta/orden.

- [ ] **Step 1:** Crear el componente con carga, formulario y tabla.
- [ ] **Step 2:** Integrar tabs en `portfolio/page.tsx` sin reescribir la lógica paper.
- [ ] **Step 3:** `npm --prefix frontend run build` y `npm --prefix frontend run lint`.
- [ ] **Step 4:** Smoke manual con DB temporal: crear, editar, importar y borrar.
- [ ] **Step 5: Commit** — `feat(real): ui de cartera real solo lectura`.

---

## Bloque 3 — G6: Misión, Tesis y Mesa

### Task 7: Misión que alimenta sizing/riesgo y universo

**Files:**
- Create: `backend/app/models/mission.py`, `backend/app/mission/__init__.py`, `backend/app/mission/service.py`
- Modify: `backend/app/portfolio/service.py`, `backend/app/services/scheduler.py`, `backend/app/models/__init__.py`
- Test: `backend/tests/test_mission.py`

**Interfaces:**
- `Mission(id=1, name, reference_capital, tolerance, universe_json, max_position_pct, max_daily_loss_pct, max_positions, created_at, updated_at)`.
- `TOLERANCE_DEFAULTS`: conservadora `{risk 0.005, pos 0.20, daily 0.03, max_positions 5}`, moderada `{0.01, 0.25, 0.05, 5}`, agresiva `{0.02, 0.35, 0.08, 8}`.
- `get_mission(db)`, `mission_settings(db) -> dict | None`, `upsert_mission(db, values) -> Mission`, `mission_universe(db) -> list[str]`.
- `get_portfolio_settings(db)` superpone misión sobre `portfolio.*`; sin misión mantiene los defaults actuales (fallback).
- `_analysis_symbols` filtra por `mission_universe` cuando no está vacío y mantiene la rotación por `MAX(Thesis.created_at)`.

**Reglas:**
- `reference_capital` solo se usa al crear una cuenta paper nueva o como valor sugerido del reset; **no** reescribe una cartera existente.
- `universe_json` vacío = toda la watchlist; símbolos fuera de la watchlist se rechazan en `upsert_mission`.
- Validación: capital > 0; `max_position_pct`/`max_daily_loss_pct` en (0,1]; `max_positions` 1..20; tolerancia en el catálogo.
- El sizing de `create_signal` y `open_position` ya lee `get_portfolio_settings`; no se duplica lógica.

- [ ] **Step 1: Tests**

```python
def test_mission_overrides_portfolio_settings(db_session):
    upsert_mission(db_session, {..., "tolerance": "conservadora", "max_position_pct": 0.15,
                                "max_daily_loss_pct": 0.02, "max_positions": 3})
    settings = get_portfolio_settings(db_session)
    assert settings["max_position_pct"] == 0.15
    assert settings["risk_per_trade_pct"] == 0.005
    assert settings["max_positions"] == 3

def test_without_mission_falls_back(db_session):
    assert get_portfolio_settings(db_session)["max_position_pct"] == 0.25

def test_mission_universe_limits_cycle(db_session):
    ...
    assert _analysis_symbols(db_session) == ["AAPL"]
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** modelo, servicio, overlay y filtro.
- [ ] **Step 4: Ejecutar y ver pasar**.
- [ ] **Step 5: Commit** — `feat(mission): modelo, sizing y universo`.

### Task 8: API y UI `/mision`

**Files:**
- Create: `backend/app/api/mission.py`, `frontend/app/(app)/mision/page.tsx`
- Modify: `backend/app/main.py`, `frontend/components/sidebar.tsx`
- Test: `backend/tests/test_mission.py`

**Interfaces:**
- `GET /api/mission` → `{mission: {...}|null, defaults: {...}, universe, limits}`.
- `PUT /api/mission` → upsert; 422 con símbolos desconocidos o valores inválidos.
- UI: formulario de capital, tolerancia, `max_position_pct`, `max_daily_loss_pct`, `max_positions`, checkboxes de universo desde la watchlist; panel de límites derivados (riesgo por trade, tamaño máximo, stop −8%, límite diario).
- Sidebar `Misión` → `/mision`.

- [ ] **Step 1:** Tests de GET vacío, PUT válido, PUT inválido y 401.
- [ ] **Step 2:** Implementar API.
- [ ] **Step 3:** Implementar UI y habilitar sidebar.
- [ ] **Step 4:** `pytest backend/tests/test_mission.py -q` + build/lint.
- [ ] **Step 5: Commit** — `feat(mission): api y pagina de mision`.

### Task 9: Grafo de tesis, detalle con resultado y API

**Files:**
- Create: `backend/app/theses/__init__.py`, `backend/app/theses/graph.py`
- Modify: `backend/app/api/analysis.py`
- Test: `backend/tests/test_theses_graph.py`

**Interfaces:**
- `thesis_graph(db, limit=20) -> {"nodes": [...], "edges": [...]}`.
- Nodos: `mission:1` (si existe), `thesis:{id}`, `evidence:{thesis_id}:{idx}`, `signal:{id}`, `position:{id}`, `result:{position_id}`.
- Aristas: `mission→thesis` (`spawns`), `evidence→thesis` (`proves`), `thesis→signal` (`yields`), `signal→position` (`yields`), `position→result` (`yields`).
- `GET /api/theses/graph?limit=20` y `GET /api/analysis/theses/graph` (alias); **definir antes** de `/{thesis_id}`.
- `GET /api/analysis/theses/{id}` añade `signal`, `position`, `outcome` (`current_price, pnl, pnl_pct, status, as_of`) y `chart_vision` si existe.

**Reglas:**
- El grafo es de solo lectura y no inventa nodos sin filas.
- `outcome` usa `latest_price_details`; sin precio → `pnl: null` y razón.
- Mantener el contrato actual de `_detail` (no romper la UI de análisis).

- [ ] **Step 1: Tests**

```python
def test_graph_links_mission_thesis_signal_position(client, db_session):
    ...
    graph = thesis_graph(db_session)
    kinds = {edge["kind"] for edge in graph["edges"]}
    assert {"spawns", "proves", "yields"} <= kinds
    assert any(node["type"] == "result" for node in graph["nodes"])

def test_graph_route_is_not_thesis_id(client):
    auth = _auth(client)
    assert client.get("/api/theses/graph", headers=auth).status_code == 200
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** grafo, detalle y rutas.
- [ ] **Step 4: Ejecutar y ver pasar**.
- [ ] **Step 5: Commit** — `feat(theses): grafo y detalle con resultado`.

### Task 10: UI `/tesis`

**Files:**
- Create: `frontend/app/(app)/tesis/page.tsx`
- Modify: `frontend/components/sidebar.tsx`
- Test: build/lint + smoke manual.

**Reglas:**
- Lista de tesis + grafo SVG ligero (mismo lenguaje visual que `/market/graph`: fondo `#0a0a0b`, violeta/cian, nodos etiquetados).
- Layout por capas: misión → tesis → evidencia → señal → posición → resultado; aristas con color por `kind`.
- Click en nodo de tesis abre detalle: tesis, gate, backtest, evidencia (incluida visión), señal/posición y resultado hipotético.
- Estados vacío/error/cargando; sidebar `Tesis` → `/tesis`.

- [ ] **Step 1:** Crear página con fetch de grafo y lista.
- [ ] **Step 2:** Implementar SVG y panel de detalle navegable.
- [ ] **Step 3:** Habilitar sidebar; build/lint.
- [ ] **Step 4:** Smoke manual con datos de la DB temporal.
- [ ] **Step 5: Commit** — `feat(theses): grafo y detalle en ui`.

### Task 11: Mesa, corridas, tokens/costo, caché y límite diario

**Files:**
- Create: `backend/app/mesa/__init__.py`, `backend/app/mesa/service.py`, `backend/app/llm/usage.py`, `backend/app/api/mesa.py`
- Modify: `backend/app/services/scheduler.py`, `backend/app/analysis/pipeline.py`, `backend/app/api/analysis.py`, `backend/app/main.py`
- Test: `backend/tests/test_mesa.py`

**Interfaces:**
- `GET /api/mesa/status` → `{agents:[{key,label,configured,last_run_at,stance,confidence}], last_cycle, usage_today:{prompt_tokens,completion_tokens,total_tokens,cost}, limits:{daily_token_limit}}`.
- `GET /api/mesa/runs?limit=20` → `{runs:[{cycle_id,ran_at,duration_ms,trigger,status,analyzed,errors,symbols,usage,cost,vision}]}`.
- `usage_totals(db, since=None) -> dict` y `usage_cost(usage, price_input_per_1k, price_output_per_1k) -> float`.
- Settings nuevas en `SecretsStore`: `llm.price_input_per_1k`, `llm.price_output_per_1k`, `llm.daily_token_limit`, `analysis.cache_days` (default 1), `analysis.symbols_per_cycle` (default 5, 1..50).
- `run_analysis` cachea por `context_hash` dentro de `analysis.cache_days` y devuelve `cached=True` sin llamar al LLM.
- `run_daily_cycle` registra `cycle.started` y `cycle.finished` (uuid, duración, símbolos, errores, usage, cost, vision); si `daily_token_limit > 0` y el uso de hoy lo alcanza, registra `cycle.skipped` motivo `daily_token_limit`.

**Reglas:**
- El costo es 0 si no hay tarifas configuradas; la UI debe decir “sin tarifa configurada”, no inventar.
- El caché no duplica tokens en el resumen; el uso diario se lee de la DB (tesis de hoy).
- `cycle.finished` no rompe los tests existentes que filtran `cycle.run`/`cycle.skipped`.

- [ ] **Step 1: Tests**

```python
def test_mesa_runs_reads_cycle_finished(client, db_session):
    ...
    runs = client.get("/api/mesa/runs", headers=auth).json()["runs"]
    assert runs[0]["duration_ms"] >= 0
    assert runs[0]["usage"]["total_tokens"] == 45

def test_analysis_cache_hit_skips_llm(db_session):
    first = run_analysis(db_session, "AAPL", fake)
    second = run_analysis(db_session, "AAPL", fake)
    assert second.cached is True
    assert fake.calls == 3  # solo la primera corrida

def test_daily_token_limit_skips_cycle(client, db_session, monkeypatch):
    set_llm_settings(db_session, {"daily_token_limit": 10})
    ...
    summary = run_daily_cycle(db_session, llm=fake)
    assert summary["reason"] == "daily_token_limit"
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** usage, caché, auditoría, API.
- [ ] **Step 4: Ejecutar y ver pasar**.
- [ ] **Step 5: Commit** — `feat(mesa): corridas, costo, cache y limite diario`.

### Task 12: Cobertura de watchlist y UI `/mesa`

**Files:**
- Modify: `backend/app/api/analysis.py`, `backend/app/services/scheduler.py`
- Create: `frontend/app/(app)/mesa/page.tsx`
- Modify: `frontend/components/sidebar.tsx`
- Test: `backend/tests/test_mesa.py`

**Interfaces:**
- `GET/PUT /api/analysis/settings` → `{symbols_per_cycle, cache_days}`.
- `GET /api/analysis/coverage` → `{total, covered, coverage_pct, next_symbols, per_symbol:[{symbol,last_thesis_at,thesis_count}]}`.
- UI `/mesa`: tarjetas de agentes (técnico, noticias, visión; configurado/última corrida/stance), tabla de corridas (fecha, duración, símbolos, errores, tokens, costo), cobertura de watchlist y próximos símbolos, enlace a Análisis.
- Sidebar `Mesa` → `/mesa`; `Análisis` sigue accesible desde la Mesa y el dashboard.

- [ ] **Step 1:** Tests de settings y coverage (auth, límites, rotación).
- [ ] **Step 2:** Implementar endpoints.
- [ ] **Step 3:** Implementar UI y sidebar.
- [ ] **Step 4:** `pytest backend/tests/test_mesa.py -q` + build/lint.
- [ ] **Step 5: Commit** — `feat(mesa): ui y cobertura de watchlist`.

---

## Bloque 4 — Hardening y QA

### Task 13: Lock multi-proceso para ciclo, reset y reportes

**Files:**
- Create: `backend/app/core/locks.py`
- Modify: `backend/app/services/scheduler.py`, `backend/app/portfolio/service.py`, `backend/app/reports/engine.py`, `backend/app/reports/cli.py`, `backend/app/api/dashboard.py`
- Test: `backend/tests/test_locks.py`

**Interfaces:**
- `class LockBusy(Exception)`.
- `file_lock(name, *, timeout=0.0)` context manager: lock en `<data_dir>/locks/<name>.lock`; `msvcrt.locking(LK_NBLCK)` en Windows; `fcntl.flock(LOCK_EX|LOCK_NB)` en POSIX; reintenta cada 50 ms hasta `timeout`.
- `run_daily_cycle` adquiere `cycle` y lanza `LockBusy` si está ocupado; `POST /api/scheduler/run-now` mapea a 409; el scheduler captura y omite.
- `reset_portfolio` adquiere `portfolio`; `generate_report` adquiere `reports`; el CLI captura `LockBusy` y sale con código 1 y mensaje claro.
- Añadir `timeout: 30` a `connect_args` de SQLite.

**Reglas:**
- Los locks intra-proceso existentes se conservan; el lock de archivo es la garantía entre procesos.
- No dejar archivos de lock bloqueados tras una excepción.
- Documentar en README: un solo backend; el lock coordina CLI/API, no habilita multi-usuario.

- [ ] **Step 1: Test con dos procesos**

```python
def test_file_lock_blocks_second_process(tmp_path, monkeypatch):
    # lanza un subprocess con `file_lock("cycle")` y sleep 2
    child = subprocess.Popen([sys.executable, "-c", script], cwd=backend_dir, ...)
    assert child.stdout.readline().strip() == "locked"
    with pytest.raises(LockBusy):
        with file_lock("cycle", timeout=0.1):
            pass
    child.wait(timeout=5)
```

- [ ] **Step 2: Ejecutar y ver fallar** — `pytest backend/tests/test_locks.py -q`.
- [ ] **Step 3: Implementar** lock e integraciones.
- [ ] **Step 4: Ejecutar y ver pasar** + suite completa.
- [ ] **Step 5: Commit** — `feat(locks): coordinacion multi-proceso`.

### Task 14: Reportes históricos provisionales

**Files:**
- Modify: `backend/app/reports/engine.py`, `frontend/app/(app)/reports/page.tsx`
- Test: `backend/tests/test_reports.py`

**Interfaces:**
- `summary` añade: `provisional: bool`, `provisional_reason: str | None`, `alpha_reason: str | None`, `expected_equity_start_date`, `expected_equity_end_date`.
- La fecha esperada de inicio es el **día hábil anterior** a `start` (saltar sábado/domingo; sin calendario de festivos), no `start - 1` calendario: el ciclo solo corre lunes–viernes y un lunes debe comparar contra el viernes. Si falta el snapshot exacto (fecha devuelta ≠ esperada o `None`): `provisional=True`, `alpha_pct=None`, `alpha_reason="snapshots no exactos: ..."`.
- El cuerpo incluye “Reporte provisional” y “Alpha: no disponible” cuando aplica.
- UI Reports: badge `PROVISIONAL`, motivo y fechas reales; no pintar alpha si es null.

**Reglas:**
- Mantener `return_pct` y `spy_return_pct` calculados con las fechas reales, pero **no afirmar alpha**.
- Los reportes ya persistidos no se reescriben.
- Los tests existentes de snapshots exactos deben seguir dando alpha 0.0.

- [ ] **Step 1: Tests**

```python
def test_missing_exact_snapshot_marks_provisional(db_session):
    # snapshots con hueco: el motor usa el anterior
    report = generate_report(db_session, "daily", as_of=date(2026, 1, 10))
    summary = json.loads(report.summary_json)
    assert summary["provisional"] is True
    assert summary["alpha_pct"] is None
    assert summary["alpha_reason"]
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** motor y UI.
- [ ] **Step 4: Ejecutar y ver pasar** + build/lint.
- [ ] **Step 5: Commit** — `fix(reports): provisionales sin alpha falso`.

### Task 15: Dashboard degradado y allowlist de noticias

**Files:**
- Modify: `backend/app/api/dashboard.py`, `backend/app/api/market.py`, `frontend/app/(app)/dashboard/page.tsx`, `frontend/app/(app)/market/[symbol]/page.tsx`
- Create: `frontend/lib/urls.ts`
- Test: `backend/tests/test_dashboard.py`, `backend/tests/test_market_api.py`

**Interfaces:**
- `/api/dashboard/summary` hace `SELECT 1`; si falla → 503 `{api:"degraded", db:"error", detail:"..."}`. Las lecturas parciales ya probadas (settings, audit, counts) conservan su fallback actual y la respuesta sana mantiene su contrato exacto; **no** se añaden claves nuevas en el caso sano (tests existentes comparan el dict completo).
- `safe_http_url(value) -> str | None` en backend: solo `http`/`https`, con host, sin credenciales; se aplica a `NewsItem.link` en `/market/instruments/{symbol}/news`.
- `isSafeHttpUrl(value)` en `frontend/lib/urls.ts`; la UI solo renderiza enlace si es seguro; si no, muestra el título sin link.
- Dashboard muestra banner “Panel degradado” cuando `degraded` o 503.

**Reglas:**
- No romper `/api/health` (ya devuelve 503).
- Los enlaces `javascript:`, `data:`, `ftp:` y relativos se descartan.

- [ ] **Step 1: Tests**

```python
def test_dashboard_db_failure_is_503(client, monkeypatch):
    auth = _auth(client)
    monkeypatch.setattr("app.api.dashboard.SessionLocal", broken_factory)
    assert client.get("/api/dashboard/summary", headers=auth).status_code == 503

@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "ftp://x", "//x"])
def test_news_rejects_unsafe_links(client, db_session, url):
    ...
    assert item["link"] is None
```

- [ ] **Step 2: Ejecutar y ver fallar**.
- [ ] **Step 3: Implementar** backend y UI.
- [ ] **Step 4: Ejecutar y ver pasar** + build/lint.
- [ ] **Step 5: Commit** — `fix(security): dashboard degradado y allowlist de urls`.

### Task 16: Logout, CSP y documentación de JWT

**Files:**
- Create: `frontend/components/logout-button.tsx`
- Modify: `frontend/app/(app)/layout.tsx`, `frontend/components/sidebar.tsx`, `frontend/next.config.ts`, `README.md`, `frontend/README.md`
- Test: build/lint + smoke manual.

**Reglas:**
- Botón “Cerrar sesión” visible en desktop (sidebar) y móvil (drawer); limpia `localStorage` (`clearToken`) y `router.replace("/login")`; no deja token.
- CSP en `next.config.ts` con `default-src 'self'`, `connect-src 'self' http://127.0.0.1:8000`, `img-src 'self' data:`, `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`; `unsafe-eval` solo en desarrollo.
- Cabeceras `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`.
- README documenta que el JWT vive en `localStorage` (riesgo XSS mitigado con CSP; no hay cookies httpOnly en v1).

- [ ] **Step 1:** Crear botón y conectarlo en sidebar/layout.
- [ ] **Step 2:** Añadir CSP/cabeceras en `next.config.ts`.
- [ ] **Step 3:** Documentar JWT/CSP/logout en ambos README.
- [ ] **Step 4:** Build/lint + smoke manual (login → logout → `/login`).
- [ ] **Step 5: Commit** — `feat(security): logout, csp y docs de jwt`.

### Task 17: Docs, LICENSE y CI

**Files:**
- Create: `LICENSE`, `.github/workflows/ci.yml`
- Modify: `README.md`, `frontend/README.md`, `frontend/app/(app)/dashboard/page.tsx`
- Test: workflow syntax + gates locales.

**Reglas:**
- `LICENSE` MIT (texto estándar, año 2026, “TradeoInsano contributors”).
- CI: `backend` (ubuntu, Python 3.14, `pip install -r backend/requirements-dev.txt`, `pytest backend/tests -q`, `ruff check backend scripts`) y `frontend` (Node 24, `npm ci --prefix frontend`, `npm run build`, `npm run lint`). Sin E2E.
- README: roadmap real F0–F6, visión opcional, cartera real solo lectura, Misión/Tesis/Mesa, lock multi-proceso, CI, licencia; eliminar “Fase 0” del frontend README y “Fase 4” del dashboard.
- Documentar E2E Playwright como deuda diferida por decisión de producto.

- [ ] **Step 1:** Añadir MIT y workflow.
- [ ] **Step 2:** Actualizar README y textos de fase.
- [ ] **Step 3:** Verificar `npm run build/lint` y `pytest/ruff` locales.
- [ ] **Step 4:** Revisar que el workflow no expone secretos y usa `permissions: contents: read`.
- [ ] **Step 5: Commit** — `docs: readme, licencia mit y ci`.

---

## Verificación final

- [ ] `pytest backend/tests -q` verde (base 468 + nuevos).
- [ ] `ruff check backend scripts` limpio.
- [ ] `npm --prefix frontend run build` y `run lint` limpios.
- [ ] `git status` limpio; todo commiteado en `prueba`.
- [ ] Smoke con `data/f6smoke.db` + `TRADEO_ENABLE_SCHEDULER=0`: salud, dashboard, misión, cartera real CRUD/import, grafo, mesa, reporte provisional, visión skipped; borrar la DB temporal.
- [ ] Re-revisión de toda la rama con `opencode-go/deepseek-v4.1-flash#max`; corregir Critical/Important.
- [ ] **Detenerse sin merge ni push a `master`.**

## Diferido explícito (por decisión del usuario)

- E2E Playwright/Chromium y `npm run e2e`.
- Proveedor real de visión configurado (el flujo queda listo y probado con fake).
- Revocación de JWT en servidor (v1 sigue siendo logout local).
