#!/usr/bin/env python
"""Verificaciones del manual de TradeoInsano.

Uso:
    python scripts/check_manual.py            # encoding, imágenes, TODOs
    python scripts/check_manual.py --facts     # además, cifras canónicas
    python scripts/check_manual.py --links     # además, rutas de la API citadas
    python scripts/check_manual.py --all
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"
CHAPTERS = MANUAL / "capitulos"

MOJIBAKE = ("Ã¡", "Ã©", "Ã­", "Ã³", "Ãº", "Ã±", "Â¿", "Â¡", "â€“", "â€”", "â‚¬")

FACTS = {
    "hora del ciclo": ("18:15",),
    "stop sugerido": ("−8 %", "−8%"),
    "máximo por posición": ("25 %", "25%"),
    "confianza mínima": ("60 %", "60%"),
    "anti-spam": ("3 días",),
    "cobertura por defecto": ("5 símbolos",),
}

IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
PLACEHOLDER_RE = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b")


def chapter_files() -> list[Path]:
    return sorted(CHAPTERS.glob("*.md"))


def check_encoding(files: list[Path], errors: list[str]) -> None:
    for path in files:
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"{path.name}: no es UTF-8 válido ({exc})")
            continue
        for marker in MOJIBAKE:
            if marker in text:
                errors.append(f"{path.name}: posible mojibake «{marker}»")


def check_images(files: list[Path], errors: list[str]) -> None:
    for path in files:
        text = path.read_text(encoding="utf-8")
        for ref in IMAGE_RE.findall(text):
            if ref.startswith(("http://", "https://")):
                continue
            target = (MANUAL / ref).resolve()
            if not target.exists():
                errors.append(f"{path.name}: imagen ausente «{ref}»")


def check_placeholders(files: list[Path], errors: list[str]) -> None:
    for path in files:
        text = path.read_text(encoding="utf-8")
        for match in PLACEHOLDER_RE.finditer(text):
            errors.append(f"{path.name}: marcador pendiente «{match.group(0)}»")


def check_facts(files: list[Path], errors: list[str]) -> None:
    corpus = "\n".join(p.read_text(encoding="utf-8") for p in files)
    for label, variants in FACTS.items():
        if not any(literal in corpus for literal in variants):
            errors.append(f"falta la cifra canónica de {label} ({variants[0]})")


def check_links(files: list[Path], errors: list[str]) -> None:
    api_doc = (ROOT / "frontend" / "README.md").read_text(encoding="utf-8")
    cited: set[str] = set()
    for path in files:
        for route in re.findall(r"`(/api/[A-Za-z0-9_/{}/.-]+)`", path.read_text(encoding="utf-8")):
            cited.add(route)
    missing = sorted(r for r in cited if r not in api_doc)
    for route in missing:
        errors.append(f"ruta citada no documentada en frontend/README.md: {route}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--facts", action="store_true")
    parser.add_argument("--links", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    files = chapter_files()
    if not files:
        print("No hay capítulos en docs/manual/capitulos")
        return 1

    errors: list[str] = []
    check_encoding(files, errors)
    check_images(files, errors)
    check_placeholders(files, errors)
    if args.facts or args.all:
        check_facts(files, errors)
    if args.links or args.all:
        check_links(files, errors)

    if errors:
        print(f"{len(errors)} hallazgo(s):")
        for error in errors:
            print(f"  - {error}")
        return 1

    print(f"OK: {len(files)} capítulo(s) sin hallazgos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
