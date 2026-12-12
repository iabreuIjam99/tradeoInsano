# Manual de TradeoInsano

Manual en PDF, en español, con tres partes: usar el panel, operar y mantener la
app. El diseño aprobado está en
`docs/superpowers/specs/2026-12-12-manual-pdf-design.md` y el plan de ejecución
en `docs/superpowers/plans/2026-12-12-manual-pdf-tradeoinsano.md`.

## Requisitos

- Pandoc 3.x en el `PATH`.
- Typst 0.15 o superior:

```powershell
winget install --id Typst.Typst -e
```

## Compilar

```powershell
.\docs\manual\build.ps1
```

Genera `dist/tradeoinsano-manual.pdf`. Para revisar página por página:

```powershell
.\docs\manual\build.ps1 -Pages
```

Deja `dist/pagina-N.png` con cada página renderizada.

## Estructura

```
docs/manual/
  capitulos/           # un .md por capítulo, en orden alfabético
  assets/capturas/     # capturas de la instancia demo
  assets/diagramas/    # SVG propios
  plantilla.typ        # plantilla Pandoc -> Typst
  build.ps1            # compilación
  dist/                # PDF final (versionado)
  manual.typ           # intermedio generado (ignorado por Git)
```

## Orden de los capítulos

El número del prefijo fija el orden. Portada y aviso son contenido, no
plantilla: van en `00-` y `01-`.

## Capturas

Las capturas salen de una instancia aislada con datos sembrados
(`docs/manual/demo/`), nunca de `data/` ni de `keys/` reales. Cada captura se
rotula como ejemplo con datos simulados.

## Verificaciones

```powershell
python scripts/check_manual.py --all
```

Comprueba UTF-8 sin mojibake, imágenes referenciadas que existan, marcadores
`TODO` pendientes, cifras canónicas y rutas de API citadas.
