"""
Cliente HTTP entre os nós do ledger.

Mesma filosofia do consórcio (Problema 2): TODA chamada tem timeout curto e
nó fora do ar vira resposta (None, None), nunca erro fatal — a rede segue
operando com o subconjunto de nós vivos (requisito do enunciado).
"""

import requests

TIMEOUT = (0.8, 3.0)  # (conexão, resposta) em segundos


class ParesLedger:
    def __init__(self, empresa: str, mapa: dict[str, str]):
        """`mapa`: nome da empresa -> URL base do nó dela."""
        self.empresa = empresa
        self.mapa = dict(mapa)
        self._sessao = requests.Session()

    def todos(self) -> list[str]:
        return [e for e in self.mapa if e != self.empresa]

    def _chamar(self, metodo: str, empresa: str, rota: str, corpo=None):
        base = self.mapa.get(empresa)
        if not base:
            return None, None
        try:
            resposta = self._sessao.request(
                metodo, base.rstrip("/") + rota, json=corpo, timeout=TIMEOUT)
        except requests.RequestException:
            return None, None
        try:
            dados = resposta.json()
        except ValueError:
            dados = None
        return resposta.status_code, dados

    # ----- operações entre nós -----
    def enviar_transacao(self, empresa: str, tx: dict):
        return self._chamar("POST", empresa, "/transacoes?gossip=1", tx)

    def pedir_voto(self, empresa: str, bloco: dict):
        return self._chamar("POST", empresa, "/propostas", bloco)

    def enviar_bloco(self, empresa: str, bloco: dict):
        return self._chamar("POST", empresa, "/blocos", bloco)

    def resumo(self, empresa: str):
        return self._chamar("GET", empresa, "/cadeia/resumo")

    def blocos(self, empresa: str, desde: int = 0):
        return self._chamar("GET", empresa, f"/blocos?desde={desde}")
