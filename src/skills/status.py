import psutil

from diagnostics import memory_info
from registry import command


@command("status")
def status():
    """Mostra CPU, memória e tempo ligado do sistema."""
    memory = memory_info()
    cpu_percent = psutil.cpu_percent(interval=1)
    uptime_seconds = max(0, int(__import__("time").time() - psutil.boot_time()))
    hours, remainder = divmod(uptime_seconds, 3600)
    minutes = remainder // 60

    print(f"CPU: {cpu_percent:.1f}%")
    print(
        f"Memória: {memory['usada_gb']:.2f} GB usados de "
        f"{memory['total_gb']:.2f} GB ({memory['percentual_usado']:.1f}%)"
    )
    print(f"Tempo ligado: {hours}h {minutes}min")

if __name__ == "__main__":
    status()