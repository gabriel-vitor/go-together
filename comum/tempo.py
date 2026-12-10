"""
Conversão de data/hora da carona para o tempo do ledger.

O ledger trabalha com segundos de época (epoch) inteiros: é contra esse
número que a rede julga prazos de cancelamento e a liberação automática.

A data/hora da viagem é interpretada SEMPRE como UTC, nos clientes (terminal
e navegador) e no coordenador: assim o mesmo "2026-12-20 08:00" vira o mesmo
número em qualquer máquina, independentemente do fuso configurado no sistema
ou no contêiner — sem isso, um cliente em UTC-3 e um servidor em UTC
calculariam épocas diferentes e a conferência do compromisso falharia.
"""

import datetime


def epoch_viagem(data: str, hora: str) -> int:
    """'2026-12-20' + '08:00' -> segundos de época (data/hora lida como UTC)."""
    momento = datetime.datetime.strptime(f"{data} {hora}", "%Y-%m-%d %H:%M")
    return int(momento.replace(tzinfo=datetime.timezone.utc).timestamp())
