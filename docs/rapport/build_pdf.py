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
@page { size: A4; margin: 1.8cm 1.9cm 2cm 1.9cm; }
body { font-family: "Segoe UI", Calibri, Arial, sans-serif; font-size: 10pt; line-height: 1.38;
       color: #111; max-width: none; margin: 0; padding: 0; }
header#title-block-header { text-align: center; margin: 3.5cm 0 1.2cm; }
h1.title { font-size: 22pt; margin: 0 0 .3em; border: none; }
p.subtitle { font-size: 13pt; margin: 0 0 1.2em; }
p.author, p.date { margin: .2em 0; }
nav#TOC { break-after: page; width: 70%; margin: 0 auto; font-size: 10.5pt; }
nav#TOC ul { list-style: none; padding-left: 0; }
nav#TOC li { margin: .25em 0; }
h1 { font-size: 15pt; margin: 1.4em 0 .4em; padding-bottom: .15em; border-bottom: 1px solid #999;
     break-after: avoid; }
h2 { font-size: 12pt; margin: 1em 0 .3em; break-after: avoid; }
h3 { font-size: 10.5pt; margin: .8em 0 .2em; break-after: avoid; }
p, ul, ol { margin: .35em 0; }
li { margin: .1em 0; }
table { border-collapse: collapse; margin: .5em 0; font-size: 9pt; break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 2px 6px; vertical-align: top; }
th { background: #eee; }
code { font-family: Consolas, monospace; font-size: 8.5pt; }
pre { background: #f5f5f5; padding: .4em; font-size: 8pt; overflow: hidden; white-space: pre-wrap;
      break-inside: avoid; margin: .4em 0; }
img { max-width: 100%; max-height: 11cm; }
figure { break-inside: avoid; text-align: center; margin: .6em 0; }
figcaption { font-size: 8.5pt; font-style: italic; }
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
            "--toc-depth=1",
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
