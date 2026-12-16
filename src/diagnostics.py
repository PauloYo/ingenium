"""Coleta estruturada de diagnóstico, compartilhada pela CLI e pelo agente.

Cada função devolve um dict com números; quem apresenta (comando `status`,
agente) decide o texto. Assim o modelo e a CLI enxergam os mesmos valores.
"""

import os

import psutil

GB = 1000**3


def default_disk_path():
    """Disco do sistema: `C:\\` no Windows, `/` nos demais."""
    if os.name == "nt":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def memory_info():
    memory = psutil.virtual_memory()
    return {
        "total_gb": round(memory.total / GB, 2),
        "usada_gb": round(memory.used / GB, 2),
        "disponivel_gb": round(memory.available / GB, 2),
        "percentual_usado": round(memory.percent, 1),
    }


def disk_info(caminho=None):
    """`caminho` tem o mesmo nome do argumento que o modelo recebe (ver capabilities.py)."""
    caminho = caminho or default_disk_path()
    usage = psutil.disk_usage(caminho)
    return {
        "caminho": caminho,
        "total_gb": round(usage.total / GB, 2),
        "usado_gb": round(usage.used / GB, 2),
        "livre_gb": round(usage.free / GB, 2),
        "percentual_usado": round(usage.percent, 1),
    }
