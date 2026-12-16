"""Assemble les chapitres de docs/rapport/ en docs/rapport.pdf.

Markdown -> HTML (pandoc, formules en MathML, sans réseau) -> PDF (Chrome ou Edge headless).
Usage : python docs/rapport/build_pdf.py [--navigateur CHEMIN]
Dépendance d'outillage, hors service : pypandoc_binary (pandoc embarqué).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import pypandoc

ICI = Path(__file__).resolve().parent
SORTIE_PDF = ICI.parent / "rapport.pdf"
SORTIE_HTML = ICI / "_rapport.html"

CSS = """
@page { size: A4; margin: 2cm 2cm 2.2cm 2cm; }
body { font-family: "Segoe UI", Calibri, Arial, sans-serif; font-size: 10.5pt; line-height: 1.45;
       color: #111; max-width: none; margin: 0; }
h1 { font-size: 18pt; margin-top: 0; padding-bottom: .2em; border-bottom: 1px solid #999;
     break-before: page; }
h1.title { break-before: avoid; border: none; font-size: 24pt; margin-top: 30%;
           text-align: center; }
p.subtitle, p.author, p.date { text-align: center; }
h2 { font-size: 13.5pt; margin-top: 1.2em; break-after: avoid; }
h3 { font-size: 11.5pt; break-after: avoid; }
table { border-collapse: collapse; margin: .6em 0; font-size: 9.5pt; break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 3px 7px; vertical-align: top; }
th { background: #eee; }
code { font-family: Consolas, monospace; font-size: 9pt; }
pre { background: #f5f5f5; padding: .5em; font-size: 8.5pt; overflow: hidden; white-space: pre-wrap;
      break-inside: avoid; }
img { max-width: 100%; }
figure { break-inside: avoid; text-align: center; }
figcaption { font-size: 9pt; font-style: italic; }
nav#TOC { break-after: page; }
nav#TOC ul { list-style: none; padding-left: 1.2em; }
"""

NAVIGATEURS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge",
    "google-chrome",
    "chromium",
]


def chapitres() -> list[Path]:
    """Chapitres numérotés (00_ à 99_), dans l'ordre ; README et fichiers techniques exclus."""
    return sorted(p for p in ICI.glob("[0-9][0-9]_*.md"))


def trouver_navigateur(explicite: str | None) -> str:
    for candidat in [explicite] if explicite else NAVIGATEURS:
        if candidat and (Path(candidat).exists() or shutil.which(candidat)):
            return candidat
    sys.exit("Aucun navigateur Chromium trouvé : passer --navigateur CHEMIN.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--navigateur", help="chemin de Chrome ou Edge")
    args = parser.parse_args()

    fichiers = chapitres()
    texte = "\n\n".join(p.read_text(encoding="utf-8") for p in fichiers)
    css = ICI / "_rapport.css"
    css.write_text(CSS, encoding="utf-8")
    pypandoc.convert_text(
        texte,
        "html5",
        format="markdown+tex_math_dollars+pipe_tables",
        outputfile=str(SORTIE_HTML),
        extra_args=[
            "--standalone",
            "--mathml",
            "--toc",
            "--toc-depth=2",
            f"--css={css.name}",
            f"--resource-path={ICI}",
            "--metadata=lang:fr",
            "--metadata=title:TransMobil SA — prédiction fiable des durées de trajet",
            "--metadata=subtitle:Rapport technique, groupe G03",
            "--metadata=author:Danty Thiane NDOUR · Mouhamadou Gueram DIAGNE",
            "--metadata=date:Décembre 2026",
            "--metadata=toc-title:Sommaire",
        ],
    )
    navigateur = trouver_navigateur(args.navigateur)
    subprocess.run(
        [
            navigateur,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={SORTIE_PDF}",
            SORTIE_HTML.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    print(f"{len(fichiers)} chapitres -> {SORTIE_PDF}")


if __name__ == "__main__":
    main()
