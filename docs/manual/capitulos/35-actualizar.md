# 19. Actualizar y verificar

La app vive en la rama `prueba`. Los cambios se validan ahí antes de pasar a la
rama principal, y el push lo decide el dueño del repositorio.

## Antes de actualizar

1. Cierra el backend y el panel.
2. Haz un respaldo de `data/` y `keys/` (capítulo 17).
3. Anota la versión que funciona.

## Actualizar

```powershell
git status
git pull
```

Si hay dependencias nuevas:

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm --prefix frontend ci
```

## Verificar

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -q
backend\.venv\Scripts\python.exe -m ruff check backend scripts
npm --prefix frontend run build
npm --prefix frontend run lint
```

Las cuatro deben pasar. Si el build del panel falla, no arranques el panel: el
error te dice el archivo y la línea.

Comprobación rápida en caliente:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

## Volver atrás

Si la actualización rompe algo y ya hiciste respaldo:

1. Cierra los procesos.
2. `git log --oneline` para encontrar el commit anterior.
3. `git checkout <commit-anterior>` (o vuelve a la rama con `git switch`).
4. Restaura `data/` y `keys/` del respaldo si la base cambió de esquema.

> **Nunca** uses `git reset --hard` ni `git clean` en este repositorio: pueden
> borrar datos de ejecución y claves que no están versionados.

## Actualizar el manual

El manual se compila desde `docs/manual`. Si cambian pantallas o cifras:

```powershell
.\docs\manual\build.ps1
python scripts\check_manual.py --all
```

El PDF se regenera en `docs\manual\dist\tradeoinsano-manual.pdf`.
