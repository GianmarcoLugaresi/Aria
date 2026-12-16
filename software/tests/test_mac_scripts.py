"""Gli script per Mac girano con la bash 3.2 di macOS. Nel Terminale (lingua UTF-8) quella bash prende il primo byte di una lettera
accentata o di «»» come parte del nome di una variabile: "«$NOME»" diventa la variabile "NOME\\xc2". Con set -u lo script si ferma
(«unbound variable»: install.sh si fermava così subito dopo aver firmato l'app), senza set -u stampa testo sbagliato.
Prima di un carattere non ASCII la variabile va tra graffe: "«${NOME}»"."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
_SKIP = {"venv", "build", "dist", "node_modules", "__pycache__"}
GLUED = re.compile(rb"\$[A-Za-z_][A-Za-z0-9_]*(?=[\x80-\xff])")


def _is_bash(path: Path) -> bool:
    if path.suffix and path.suffix not in (".sh", ".command"):
        return False
    try:
        with open(path, "rb") as f:
            first = f.readline(200)
    except OSError:
        return False
    if b"zsh" in first:                                  # zsh legge bene le lettere accentate
        return False
    return bool(path.suffix) or (first.startswith(b"#!") and re.search(rb"\b(ba)?sh\b", first) is not None)


def _scripts():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in _SKIP)
        out += [Path(dirpath) / n for n in sorted(filenames) if _is_bash(Path(dirpath) / n)]
    return out


SCRIPTS = _scripts()


def test_the_mac_scripts_are_checked():
    assert {"build_app.sh", "install.sh"} <= {p.name for p in SCRIPTS}


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_variable_is_glued_to_an_accented_letter_or_a_guillemet(script):
    lines = script.read_bytes().split(b"\n")
    bad = [f"{i}: {line.decode('utf-8', 'replace').strip()}" for i, line in enumerate(lines, 1) if GLUED.search(line)]
    assert not bad, "metti la variabile tra graffe, per esempio «${IDENTITY}»:\n" + "\n".join(bad)


def test_the_check_tells_the_glued_form_from_the_safe_ones():
    assert GLUED.search("echo «$IDENTITY»".encode())
    assert GLUED.search("echo $NOMEè".encode())
    assert not GLUED.search("echo «${IDENTITY}»".encode())
    assert not GLUED.search("echo «$1» $? costa 3€".encode())          # $1 e $? sono un carattere solo
    assert not GLUED.search("echo $IDENTITY: «ok»".encode())


@pytest.mark.skipif(sys.platform != "darwin" or not os.path.exists("/bin/bash"), reason="serve la bash di macOS")
def test_with_braces_the_macos_bash_prints_the_name_in_a_utf8_terminal():
    env = {"PATH": "/usr/bin:/bin", "LANG": "it_IT.UTF-8", "LC_ALL": "it_IT.UTF-8"}
    out = subprocess.run(["/bin/bash", "-uc", 'IDENTITY=x; echo "Firmata con «${IDENTITY}»"'],
                         env=env, capture_output=True, timeout=10)
    assert out.returncode == 0, out.stderr
    assert out.stdout.decode() == "Firmata con «x»\n"
