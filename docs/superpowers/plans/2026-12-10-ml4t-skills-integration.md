# Integración de skills ML4T — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Vendorizar las skills de `ml4t/skills` (Apache-2.0), aplanarlas en un índice legible por agentes y dejar el mapa fase→skill para que F2–F5 se implementen con método cuantitativo correcto.

**Architecture:** Copia inmutable del repo en `vendor/ml4t-skills` (fuente y licencia), un instalador en Python que aplana `categoria/skill/SKILL.md` a `skills/ml4t/<name>/SKILL.md` y genera `skills/index.json` (frontmatter + commit de origen), y documentación de uso en `AGENTS.md` + `docs/skills/ml4t-mapping.md`. En esta fase las skills son guía dev-time; la inyección en agentes runtime queda para F3.

**Tech Stack:** Python 3.14, PyYAML, pytest, ruff. Sin dependencias nuevas de runtime en el backend.

**Spec:** `docs/superpowers/specs/2026-12-10-tradeoinsano-design.md` + `https://github.com/ml4t/skills`

## Global Constraints

- Licencia **Apache-2.0**: conservar `LICENSE` del repo vendorizado y un `NOTICE` raíz con autoría, URL y commit exacto.
- Los `SKILL.md` copiados no se modifican; solo se aplanan y se indexan.
- El commit de origen se registra en `vendor/ml4t-skills/COMMIT` y en `skills/index.json`.
- Sin red en tests: el instalador acepta `--source` local y los tests usan fixtures temporales.
- Sin ejecución de skills en runtime: son texto de guía; el código determinista sigue mandando.
- Python 3.14; `pytest`; `ruff`; `git status` limpio; commits con `git commit -F`.
- No tocar frontend ni la lógica de mercado en esta fase.

## Review Focus

- **Licencia/atribución:** si falta LICENSE, NOTICE o el commit, la integración no es legalmente trazable.
- **Path traversal:** un `name` de frontmatter con `../` no debe escribir fuera de `skills/ml4t/`.
- **Idempotencia:** ejecutar el instalador dos veces debe dejar el mismo árbol e índice.
- **Cobertura del índice:** las skills obligatorias de F2 deben estar y tener `name/description/when_to_use`.
- **Sin red en CI:** los tests no deben clonar GitHub.

---

## File Structure

```
vendor/ml4t-skills/          # copia del repo (LICENSE incluida) + COMMIT
scripts/install_ml4t_skills.py
skills/
  index.json                 # generado
  ml4t/<skill-name>/SKILL.md # aplanado
docs/skills/ml4t-mapping.md
AGENTS.md
NOTICE
backend/tests/test_skills_installer.py
backend/tests/test_skills_manifest.py
```

---

### Task 1: Vendorizar el repo y fijar la licencia

**Files:**
- Create: `vendor/ml4t-skills/**` (copia)
- Create: `vendor/ml4t-skills/COMMIT`
- Create: `NOTICE`

**Interfaces:** ninguna de código.

- [ ] **Step 1: Clonar en modo superficial**

Run:
```bash
git clone --depth 1 https://github.com/ml4t/skills vendor/ml4t-skills
```
Expected: repo con `LICENSE`, `README.md` y carpetas `data/`, `backtest/`, etc.

- [ ] **Step 2: Registrar el commit**

Run:
```bash
git -C vendor/ml4t-skills rev-parse HEAD > vendor/ml4t-skills/COMMIT
```
Expected: hash de 40 caracteres.

- [ ] **Step 3: Crear `NOTICE`**

Contenido: skills de `ml4t/skills` (Apache-2.0), URL, commit, copyright de sus autores; nota de que se usan como guía y no se modifican.

- [ ] **Step 4: Verificar licencia**

Run: `dir vendor\ml4t-skills\LICENSE`
Expected: existe y contiene `Apache License`.

---

### Task 2: Instalador que aplana e indexa

**Files:**
- Create: `scripts/install_ml4t_skills.py`
- Create: `backend/tests/test_skills_installer.py`

**Interfaces:**
- `parse_frontmatter(text: str) -> tuple[dict, str]` (frontmatter YAML entre `---` y cuerpo).
- `discover_skills(root: Path) -> list[Path]` (todos los `*/SKILL.md` a un nivel de categoría).
- `install(source: Path, target: Path) -> list[dict]` (copia `skills/ml4t/<name>/SKILL.md`, escribe `index.json`, devuelve entradas).
- CLI: `python scripts/install_ml4t_skills.py --source vendor/ml4t-skills --target skills`.
- Entrada de índice: `name, description, when_to_use, dependencies, category, path, source_commit`.

- [ ] **Step 1: Test de parseo y aplanado (falla)**

```python
def test_install_flattens_and_indexes(tmp_path):
    src = tmp_path / "src" / "backtest" / "run-backtest"
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text(
        "---\nname: ml4t-run-backtest\ndescription: \"Event-driven backtests\"\n"
        "when_to_use: \"When simulating fills\"\ndependencies: [cost-model]\n---\n"
        "# Body\n", encoding="utf-8")
    target = tmp_path / "skills"
    entries = install(tmp_path / "src", target)
    assert (target / "ml4t" / "ml4t-run-backtest" / "SKILL.md").exists()
    assert entries[0]["category"] == "backtest"
    assert (target / "index.json").exists()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `backend\.venv\Scripts\python.exe -m pytest backend\tests\test_skills_installer.py -q`
Expected: FAIL (`install` no existe).

- [ ] **Step 3: Implementar el instalador**

Parsear YAML con `PyYAML`; rechazar `name` vacío o con `/`, `\`, `..`; copiar el cuerpo tal cual; ordenar entradas por categoría/nombre; escribir `index.json` con `indent=2`, UTF-8; incluir `source_commit` leído de `COMMIT` si existe.

- [ ] **Step 4: Test de idempotencia y path traversal**

```python
def test_idempotent_and_rejects_traversal(tmp_path):
    ...
    first = install(src, target)
    second = install(src, target)
    assert first == second
    bad = src / "x" / "bad"
    bad.mkdir(parents=True)
    (bad / "SKILL.md").write_text("---\nname: ../evil\n---\n", encoding="utf-8")
    with pytest.raises(ValueError):
        install(src, target)
```

- [ ] **Step 5: Ejecutar tests y ruff; commit**

```bash
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_skills_installer.py -q
backend\.venv\Scripts\python.exe -m ruff check scripts backend
git add scripts backend/tests/test_skills_installer.py
git commit -F <archivo>
```

---

### Task 3: Generar skills, mapa de fases y tests de manifiesto

**Files:**
- Create: `skills/**` (generado), `skills/index.json`
- Create: `AGENTS.md`
- Create: `docs/skills/ml4t-mapping.md`
- Create: `backend/tests/test_skills_manifest.py`

**Interfaces:** `install()` de Task 2.

- [ ] **Step 1: Ejecutar el instalador**

Run:
```bash
backend\.venv\Scripts\python.exe scripts\install_ml4t_skills.py --source vendor\ml4t-skills --target skills
```
Expected: `skills/index.json` con ~60 entradas y `skills/ml4t/*/SKILL.md`.

- [ ] **Step 2: Test de manifiesto (falla si falta algo)**

```python
def test_required_skills_and_fields():
    root = Path(__file__).resolve().parents[2]
    index = json.loads((root / "skills" / "index.json").read_text(encoding="utf-8"))
    names = {entry["name"] for entry in index}
    required = {
        "ml4t-run-backtest", "ml4t-cost-model", "ml4t-walk-forward-cv",
        "ml4t-purging-embargo", "ml4t-deflated-sharpe", "ml4t-lookahead-bias",
        "ml4t-survivorship-bias", "ml4t-position-sizing", "ml4t-kill-switch",
    }
    assert required <= names
    assert all(entry["description"] and entry["when_to_use"] for entry in index)
    notice = (root / "NOTICE").read_text(encoding="utf-8")
    assert "ml4t/skills" in notice and "Apache-2.0" in notice
```

- [ ] **Step 3: Escribir `AGENTS.md` y el mapa**

`AGENTS.md` raíz: reglas del repo, cómo correr tests, y mapa:
- F2 → `run-backtest`, `cost-model`, `walk-forward-cv`, `purging-embargo`, `deflated-sharpe`, `backtest-overfitting`, `lookahead-bias`, `survivorship-bias`, `transaction-costs`.
- F3 → `data-leakage`, `point-in-time`, `feature-validation`, `multi-agent-forecasting`, `agent-tool-contracts`.
- F4 → `position-sizing`, `risk-metrics`, `stress-test`, `kill-switch`, `monitoring-alerting`.
Instrucción: antes de implementar una tarea de F2+, leer el `SKILL.md` correspondiente y citarlo en el plan/test.

- [ ] **Step 4: Ejecutar tests y ruff; commit**

```bash
backend\.venv\Scripts\python.exe -m pytest backend\tests\test_skills_manifest.py -q
backend\.venv\Scripts\python.exe -m ruff check backend
git add skills AGENTS.md docs/skills NOTICE vendor backend/tests/test_skills_manifest.py
git commit -F <archivo>
```

---

## Verificación final

- [ ] `backend\.venv\Scripts\python.exe -m pytest backend\tests -q` verde (incluye instalador + manifiesto).
- [ ] `backend\.venv\Scripts\python.exe -m ruff check backend scripts` limpio.
- [ ] `skills/index.json` tiene las 9 skills obligatorias y `source_commit`.
- [ ] `NOTICE` y `vendor/ml4t-skills/LICENSE` presentes.
- [ ] `git status --short` vacío.

## Fuera de alcance (F3)

- `SkillLibrary` runtime, `GET /api/skills`, selección top-k e inyección en prompts.
- UI de “Playbooks” y auditoría de skill usada por tesis.
