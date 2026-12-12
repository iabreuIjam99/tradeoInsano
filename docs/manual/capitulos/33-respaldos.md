# 17. Respaldos

Toda tu historia vive en dos carpetas. Si las pierdes, no hay recuperación
posible: no hay nube ni copia automática.

## Qué copiar

| Carpeta | Qué contiene | Si la pierdes |
|---|---|---|
| `data/` | Base SQLite, locks, cartera, tesis, señales, reportes | Pierdes el historial y la cartera paper |
| `keys/` | `secret.key` y `jwt.key` | **No puedes descifrar** las claves guardadas |

> **La clave es la llave.** `keys\secret.key` cifra el token de Telegram y las
> API keys del LLM. Si restauras la base sin esa clave, los secretos quedan
> ilegibles. Copia siempre las dos carpetas juntas.

## Cómo hacer un respaldo

Con la app cerrada:

```powershell
$fecha = Get-Date -Format "yyyy-MM-dd"
New-Item -ItemType Directory -Force -Path "..\respaldos\tradeoinsano-$fecha" | Out-Null
Copy-Item -Recurse -Force .\data "..\respaldos\tradeoinsano-$fecha\data"
Copy-Item -Recurse -Force .\keys "..\respaldos\tradeoinsano-$fecha\keys"
```

Si prefieres respaldar con la app abierta, copia también los archivos
`tradeoinsano.db-wal` y `tradeoinsano.db-shm`; sin ellos la copia puede estar
incompleta.

## Cómo restaurar

1. Cierra el backend y el panel.
2. Renombra las carpetas actuales (no las borres todavía).
3. Copia `data\` y `keys\` del respaldo a la raíz del repositorio.
4. Arranca el backend y comprueba `/api/health`.
5. Entra al panel y revisa cartera, tesis y reportes.

## Qué borra el reset

**Portafolio → Reiniciar cartera** con un capital nuevo:

- borra todas las posiciones paper,
- borra los snapshots de equity,
- borra los reportes,
- conserva tesis, señales y alertas.

No hay deshacer. Haz un respaldo antes.

## Qué no debes borrar nunca

- `data/`
- `keys/`
- `.superpowers/` (si usas el flujo de trabajo del repositorio)

Y no ejecutes `git clean` ni `git reset --hard`: pueden eliminar datos de
ejecución y secretos que no están versionados.
