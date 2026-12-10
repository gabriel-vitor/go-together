"""
Conversão de data/hora da carona para o tempo do ledger.

O ledger trabalha com segundos de época (epoch) inteiros: é contra esse
número que a rede julga prazos de cancelamento e a liberação automática.
Cliente e coordenador usam ESTA MESMA função, então o compromisso assinado
pelo passageiro e a conferência do coordenador chegam ao mesmo valor.
"""

import datetime


def epoch_viagem(data: str, hora: str) -> int:
    """'2026-12-20' + '08:00' -> segundos de época (fuso local da máquina)."""
    momento = datetime.datetime.strptime(f"{data} {hora}", "%Y-%m-%d %H:%M")
    return int(momento.timestamp())
