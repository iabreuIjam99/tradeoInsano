# Integración de skills (ML4T + Monty) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`).

**Goal:** Unificar dos fuentes de skills de trading en un solo índice y flujo de instalación: ML4T (método quant, ya integrado) y un subconjunto curado de Monty (proceso de trader: sizing, disciplina, circuit breaker, backtest, calidad de datos).

**Architecture:** `vendor/<source>` conserva la copia upstream con su licencia y commit; `scripts/install_skills.py` lee un manifiesto de fuentes, aplana/copia cada skill a `skills/<source>/<name>/` (SKILL.md + references + scripts) y genera `skills/index.json` con `source`, `license` y metadatos. `AGENTS.md` y `docs/skills/` mapean fase→skill.

**Tech Stack:** Python 3.14, PyYAML, pytest, ruff. Sin dependencias nuevas de runtime.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md` + repos upstream.

## Estado

- **ML4T:** integrado en `3eaefbe` (61 skills, Apache-2.0, commit `d15f42f`).
- **Monty:** pendiente (este plan).

## Global Constraints

- **ML4T** Apache-2.0; **Monty** MIT. Conservar `LICENSE` de cada upstream y un `NOTICE` raíz con autoría, URL y commit.
- Copiar skills **sin modificar**; solo aplanar/copiar y indexar.
- El instalador no usa red: `--source` local; los tests usan fixtures.
- Rechazar `name` con `/`, `\` o `..`; nada de symlinks.
- Copiar solo `SKILL.md`, `references/` y `scripts/` (sin `scripts/tests`, assets ni requirements de proveedores); tamaño total del subconjunto Monty < 500 KB.
- Sin ejecución de skills en runtime; son guía y especificación.
- `git status` limpio; commits con `git commit -F`.

## Review Focus

- **Licencia:** NOTICE y LICENSE de ambas fuentes, commits exactos.
- **Path traversal:** nombres y rutas de copia confinados a `skills/<source>/`.
- **Idempotencia:** dos ejecuciones dejan el mismo árbol/índice.
- **Índice:** cada entrada con `source`, `license`, `name`, `description`, `path`; `when_to_use` opcional (Monty solo trae description).
- **Sin red** en tests y sin scripts de proveedor externo.

---

## Parte A — ML4T (hecho)

- [x] Vendorizar `vendor/ml4t-skills` + commit + LICENSE.
- [x] Instalador, index, AGENTS.md, mapping, NOTICE, tests (61 skills).

---

## Parte B — Monty curado

### Task 4: Vendorizar el subconjunto Monty

**Files:**
- Create: `vendor/monty-skills/{LICENSE,NOTICE,COMMIT}`
- Create: `vendor/monty-skills/skills/<skill>/**` para las 5 skills:
  `position-sizer`, `pre-trade-discipline-gate`, `drawdown-circuit-breaker`,
  `backtest-expert`, `data-quality-checker`.

**Steps:**
- [ ] Clonar upstream a un temporal (`git clone --depth 1 https://github.com/tradermonty/claude-trading-skills`).
- [ ] Copiar `LICENSE` y el commit `232755f8bfd81c342522623d1bd2bb48a295811c` a `COMMIT`.
- [ ] Copiar cada skill desde `skills/<name>/` conservando `SKILL.md`, `references/` y `scripts/` (excluir `scripts/tests`, assets y requirements).
- [ ] Añadir `NOTICE` con autoría MIT.
- [ ] Verificar que no hay `.git` ni archivos > 200 KB en el vendor.

### Task 5: Instalador multi-fuente

**Files:**
- Modify: `scripts/install_skills.py` (renombrar desde `install_ml4t_skills.py`)
- Create: `skills/sources.json`
- Modify: `backend/tests/test_skills_installer.py`

**Interfaces:**
- `parse_frontmatter(text) -> (dict, str)` (sin cambios).
- `install_source(source: Path, target: Path, *, source_name: str, license_name: str, layout: str, require_when_to_use: bool) -> list[dict]`.
- `install_all(manifest: Path, target: Path) -> list[dict]`.
- `manifest`: lista de `{name, source, license, layout, require_when_to_use, categories?}`.
- Entrada: `{name, description, when_to_use?, category, path, source, license, source_commit}`.

**Steps:**
- [ ] Test de layout `category` (ML4T) y `flat` (Monty) con fixtures.
- [ ] Test de idempotencia y path traversal para ambos.
- [ ] Implementar copia de árbol (`copytree`) filtrando `scripts/tests`, `assets`, `requirements.txt`.
- [ ] Escribir `skills/sources.json` con las dos fuentes.
- [ ] Ejecutar `python scripts/install_skills.py` y verificar 61 + 5 entradas.
- [ ] Commit.

### Task 6: Índice, docs y manifiesto

**Files:**
- Modify: `skills/index.json` (generado)
- Modify: `backend/tests/test_skills_manifest.py`
- Modify: `AGENTS.md`, `docs/skills/ml4t-mapping.md` (o nuevo `docs/skills/monty-mapping.md`)
- Create: `docs/skills/monty-mapping.md`

**Steps:**
- [ ] Test: las 5 skills Monty están indexadas con `source="monty"`, `license="MIT"` y `path` existente.
- [ ] Test: las 9 skills ML4T siguen presentes con `source="ml4t"`.
- [ ] Test: NOTICE contiene `ml4t/skills` (Apache-2.0) y `tradermonty` (MIT).
- [ ] Documentar en `AGENTS.md` el uso Monty: F2 `backtest-expert`; F4 `position-sizer`, `pre-trade-discipline-gate`, `drawdown-circuit-breaker`; F1/F2 `data-quality-checker`.
- [ ] `docs/skills/monty-mapping.md`: qué se porta a código y qué queda como checklist.
- [ ] Gate completo y commit.

---

## Verificación final

- [ ] `pytest backend/tests -q` verde (instalador + manifiesto + resto).
- [ ] `ruff check backend scripts` limpio.
- [ ] `skills/index.json` con 66 entradas (61 ML4T + 5 Monty) y dos fuentes/licencias.
- [ ] `NOTICE` con ambas atribuciones; `vendor/*/LICENSE` presentes.
- [ ] `git status --short` vacío; tamaño de `vendor/monty-skills` < 500 KB.

## Fuera de alcance

- Screeners Monty (CANSLIM, VCP, PEAD, finviz) y skills con FMP/opciones/futuros hasta F6.
- Ejecución de scripts Monty en runtime; la lógica se porta a `backend/app/risk/` con tests en F4.
- UI de playbooks y selección top-k (F3).
