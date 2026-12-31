r"""
Lanzador de Comp/flet_form.py FUERA del entorno de DaVinci Resolve.

Uso:
    python Comp/launch.py          # desde cualquier directorio
    doble clic en launch.py        # Windows (abre una consola con los mensajes)
    exec(open(r"C:\...\Comp\launch.py", encoding="utf-8").read())
                                   # desde el editor de scripts de Resolve

Si existe el venv del proyecto (Comp/.venv o .venv junto a Comp), el formulario
se abre con el Python de ese venv. Así se usan siempre las dependencias
instaladas (flet, playwright, ...), aunque el Python que invoque el lanzador
sea el del sistema o el embebido de DaVinci Resolve. El lanzador en sí solo usa
la biblioteca estándar.

Si se ejecuta con exec() (sin __file__), se busca flet_form.py en sys.argv[0],
en el directorio actual y en sus vecinos. Si aun así no se encuentra, define
COMP_DIR con la ruta de la carpeta Comp.

Para forzar el intérprete actual (depuración):
    $env:LAUNCH_NO_VENV = '1'; python Comp/launch.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def directorio_script() -> Path:
    """Localiza la carpeta que contiene launch.py y flet_form.py.

    __file__ no existe cuando el código se ejecuta con exec() (por ejemplo,
    desde el editor de scripts de DaVinci Resolve), así que se prueban todas
    las fuentes posibles hasta encontrar flet_form.py.
    """
    candidatos: list[Path] = []

    if "__file__" in globals():
        candidatos.append(Path(__file__).resolve().parent)

    if sys.argv and sys.argv[0] and not sys.argv[0].startswith("-"):
        try:
            ruta = Path(sys.argv[0]).resolve()
            if ruta.is_file():
                candidatos.append(ruta.parent)
        except OSError:
            pass

    if os.environ.get("COMP_DIR"):
        candidatos.append(Path(os.environ["COMP_DIR"]).resolve())

    cwd = Path.cwd().resolve()
    candidatos.extend((cwd, cwd / "Comp", cwd.parent, cwd.parent / "Comp"))

    for base in candidatos:
        if (base / "flet_form.py").is_file():
            return base

    # No se encontró el formulario: devolvemos el mejor candidato para que
    # el mensaje de error indique dónde se ha buscado.
    return candidatos[0] if candidatos else cwd


DIR_SCRIPT = directorio_script()
FORMULARIO = DIR_SCRIPT / "flet_form.py"

# Valores por defecto del scripting de Resolve (los mismos que flet_form.py).
# Si ya están definidos en el entorno, se respetan.
RESOLVE_SCRIPT_API = Path(os.environ.get(
    "RESOLVE_SCRIPT_API",
    r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting",
))
RESOLVE_SCRIPT_LIB = os.environ.get(
    "RESOLVE_SCRIPT_LIB",
    r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll",
)


def encontrar_venv() -> Path | None:
    """Devuelve el directorio del venv del proyecto, si existe."""
    for candidato in (
        DIR_SCRIPT / ".venv",
        DIR_SCRIPT.parent / ".venv",
        DIR_SCRIPT / "venv",
        DIR_SCRIPT.parent / "venv",
    ):
        if (candidato / "pyvenv.cfg").is_file():
            return candidato
    return None


def python_del_venv(venv: Path) -> Path | None:
    """Localiza el ejecutable de Python dentro del venv."""
    if os.name == "nt":
        ruta = venv / "Scripts" / "python.exe"
    else:
        ruta = venv / "bin" / "python"
    return ruta if ruta.is_file() else None


def parece_python(ruta: Path) -> bool:
    """Descarta ejecutables que no son un intérprete de Python (p. ej. Resolve.exe)."""
    return "python" in ruta.name.lower() or "pypy" in ruta.name.lower()


def tiene_flet(ruta: Path) -> bool:
    """Comprueba que el intérprete elegido pueda importar Flet."""
    try:
        return subprocess.run(
            [str(ruta), "-c", "import flet"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=20,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def preparar_entorno() -> dict[str, str]:
    """Construye el entorno que necesita el formulario."""
    entorno = os.environ.copy()
    entorno["RESOLVE_SCRIPT_API"] = str(RESOLVE_SCRIPT_API)
    entorno["RESOLVE_SCRIPT_LIB"] = RESOLVE_SCRIPT_LIB

    # flet_form.py ya lo hace, pero así el lanzador es autocontenido y el
    # formulario también funciona si se importa desde otro script.
    modulos = os.path.normpath(str(RESOLVE_SCRIPT_API / "Modules"))
    actual = entorno.get("PYTHONPATH", "")
    partes = [p for p in actual.split(os.pathsep)
              if p and os.path.normpath(p) != modulos]
    entorno["PYTHONPATH"] = os.pathsep.join([modulos, *partes])

    # Evita errores de codificación al imprimir acentos en la consola de Windows.
    entorno.setdefault("PYTHONIOENCODING", "utf-8")
    return entorno


def main() -> int:
    if not FORMULARIO.is_file():
        print(
            f"No se encuentra el formulario: {FORMULARIO}\n"
            "Ejecuta launch.py desde su carpeta o define COMP_DIR con la ruta "
            "de la carpeta Comp.",
            file=sys.stderr,
        )
        return 1

    entorno = preparar_entorno()
    venv = encontrar_venv()
    python_venv = python_del_venv(venv) if venv else None
    usar_actual = entorno.get("LAUNCH_NO_VENV") == "1"
    python = Path(sys.executable) if usar_actual else (python_venv or Path(sys.executable))

    if venv and not python_venv and not usar_actual:
        print(f"Aviso: {venv} no tiene un intérprete usable; "
              f"se usa {sys.executable}.", file=sys.stderr)
    if python == python_venv:
        print(f"Usando el venv del proyecto: {venv}")

    if not parece_python(python):
        print(
            f"{python} no es un intérprete de Python ejecutable.\n"
            "Ejecuta launch.py con un Python normal, o define COMP_DIR con la "
            "ruta de la carpeta Comp para que se encuentre el venv.",
            file=sys.stderr,
        )
        return 1
    if not tiene_flet(python):
        print(
            f"El intérprete {python} no tiene instalado Flet.\n"
            f"Instálalo con: \"{python}\" -m pip install -U flet",
            file=sys.stderr,
        )
        return 1

    print(f"Lanzando {FORMULARIO.name} con {python}")

    try:
        resultado = subprocess.run(
            [str(python), "-u", str(FORMULARIO), *sys.argv[1:]],
            cwd=str(DIR_SCRIPT),
            env=entorno,
            check=False,
        )
    except OSError as ex:
        print(f"No se pudo iniciar el formulario: {ex}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nFormulario interrumpido.")
        return 130

    if resultado.returncode:
        print(f"El formulario terminó con código {resultado.returncode}.",
              file=sys.stderr)
    return resultado.returncode


if __name__ == "__main__":
    raise SystemExit(main())
