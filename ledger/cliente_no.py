"""
Cliente HTTP do servidor de empresa para o SEU nó do ledger.

O servidor de empresa não guarda saldo nem reputação: toda pergunta e toda
escrita financeira vai ao nó (que por sua vez só acredita na cadeia). Nó
fora do ar vira None, nunca exceção — o atendimento TCP da empresa continua,
apenas sem as operações de ledger.
"""

import time

import requests

TIMEOUT = (0.8, 4.0)


class ClienteNo:
    def __init__(self, url_base: str):
        self.url_base = url_base.rstrip("/")
        self._sessao = requests.Session()

    def _chamar(self, metodo: str, rota: str, corpo=None):
        try:
            resposta = self._sessao.request(
                metodo, self.url_base + rota, json=corpo, timeout=TIMEOUT)
            return resposta.status_code, resposta.json()
        except (requests.RequestException, ValueError):
            return None, None

    def conta(self, endereco: str) -> dict | None:
        status, dados = self._chamar("GET", f"/contas/{endereco}")
        return dados if status == 200 else None

    def emitir(self, destino: str) -> dict | None:
        status, dados = self._chamar("POST", "/emitir", {"destino": destino})
        return dados if status == 200 else None

    def submeter(self, tx: dict) -> dict | None:
        status, dados = self._chamar("POST", "/transacoes", tx)
        return dados if status in (200, 422) else None

    def situacao(self, tx_id: str) -> dict | None:
        status, dados = self._chamar("GET", f"/transacoes/{tx_id}")
        return dados if status == 200 else None

    def escrow(self, itinerario: str) -> dict | None:
        status, dados = self._chamar("GET", f"/escrows/{itinerario}")
        return dados if status == 200 else None

    def estado_completo(self) -> dict | None:
        status, dados = self._chamar("GET", "/auditoria/estado")
        return dados if status == 200 else None

    def esperar_desfecho(self, tx_id: str, timeout: float = 15.0) -> dict:
        """Acompanha uma transação até confirmar ou ser rejeitada (ou até o
        prazo). O chamador decide o que fazer com cada desfecho."""
        limite = time.time() + timeout
        ultimo = {"id": tx_id, "estado": "desconhecida", "motivo": None}
        while time.time() < limite:
            situacao = self.situacao(tx_id)
            if situacao is not None:
                ultimo = situacao
                if situacao.get("estado") in ("confirmada", "rejeitada"):
                    return situacao
            time.sleep(0.4)
        return ultimo
