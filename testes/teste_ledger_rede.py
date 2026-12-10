"""
Teste da REDE do ledger: 3 nós reais (subprocessos), consenso, gasto duplo
em corrida, queda e religada de nó, e adulteração de histórico com
quarentena + ressincronização automática.

Execução:  python -m testes.teste_ledger_rede
(usa as portas 9311-9313 em 127.0.0.1; não requer Docker)
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time

import requests

from ledger import bloco as modulo_bloco
from ledger import chaves, transacao

PORTAS = {"vaijunto": 9311, "expresso": 9312, "rotasul": 9313}
REGRAS = {"credito_inicial": 50_000, "prazo_cancelamento": 12 * 3600,
          "retencao_tardia_pct": 30, "quorum": 2}
FALHAS = []


def checar(condicao: bool, mensagem: str) -> None:
    print(("  [ok] " if condicao else "  [FALHOU] ") + mensagem, flush=True)
    if not condicao:
        FALHAS.append(mensagem)


def url(empresa: str) -> str:
    return f"http://127.0.0.1:{PORTAS[empresa]}"


def obter(empresa: str, rota: str):
    try:
        resposta = requests.get(url(empresa) + rota, timeout=3)
        return resposta.status_code, resposta.json()
    except requests.RequestException:
        return None, None


def postar(empresa: str, rota: str, corpo):
    try:
        resposta = requests.post(url(empresa) + rota, json=corpo, timeout=3)
        return resposta.status_code, resposta.json()
    except requests.RequestException:
        return None, None


def esperar(condicao, timeout: float, descricao: str):
    limite = time.time() + timeout
    while time.time() < limite:
        if condicao():
            return True
    print(f"  [tempo esgotado] {descricao}", flush=True)
    return False


class Rede:
    def __init__(self):
        self.pasta = tempfile.mkdtemp(prefix="ledger-rede-")
        self.processos: dict[str, subprocess.Popen] = {}
        self.logs: dict[str, object] = {}
        self._gerar_rede()

    def _gerar_rede(self):
        pasta_chaves = os.path.join(self.pasta, "rede", "chaves")
        os.makedirs(pasta_chaves)
        validadores = {}
        for empresa in PORTAS:
            privada, endereco = chaves.gerar_par()
            validadores[empresa] = endereco
            with open(os.path.join(pasta_chaves, f"{empresa}.json"), "w",
                      encoding="utf-8") as arquivo:
                json.dump({"empresa": empresa, "privada": privada,
                           "endereco": endereco}, arquivo)
        genese = modulo_bloco.criar_genese(validadores, REGRAS, int(time.time()))
        with open(os.path.join(self.pasta, "rede", "genesis.json"), "w",
                  encoding="utf-8") as arquivo:
            json.dump(genese, arquivo)

    def dados_de(self, empresa: str) -> str:
        return os.path.join(self.pasta, f"no-{empresa}")

    def subir(self, empresa: str):
        pares = ",".join(f"{outra}={url(outra)}" for outra in PORTAS
                         if outra != empresa)
        ambiente = {**os.environ,
                    "EMPRESA": empresa,
                    "PORTA_LEDGER": str(PORTAS[empresa]),
                    "DADOS_LEDGER": self.dados_de(empresa),
                    "REDE_LEDGER": os.path.join(self.pasta, "rede"),
                    "PARES_LEDGER": pares}
        log = open(os.path.join(self.pasta, f"{empresa}.log"), "a",
                   encoding="utf-8")
        self.logs[empresa] = log
        self.processos[empresa] = subprocess.Popen(
            [sys.executable, "-m", "ledger.servidor_no"], env=ambiente,
            stdout=log, stderr=subprocess.STDOUT)

    def derrubar(self, empresa: str):
        processo = self.processos.pop(empresa, None)
        if processo:
            processo.terminate()
            processo.wait(timeout=10)

    def encerrar(self):
        for empresa in list(self.processos):
            self.derrubar(empresa)
        for log in self.logs.values():
            log.close()

    def mostrar_logs(self):
        for empresa in PORTAS:
            caminho = os.path.join(self.pasta, f"{empresa}.log")
            if os.path.exists(caminho):
                with open(caminho, encoding="utf-8") as arquivo:
                    conteudo = arquivo.read()[-2000:]
                print(f"\n----- log {empresa} -----\n{conteudo}", flush=True)


def no_ar(empresa: str) -> bool:
    status, _ = obter(empresa, "/ping")
    return status == 200


def confirmada(empresa: str, tid: str) -> bool:
    _, situacao = obter(empresa, f"/transacoes/{tid}")
    return bool(situacao) and situacao.get("estado") == "confirmada"


def alturas_iguais(empresas) -> bool:
    valores = []
    for e in empresas:
        status, resumo = obter(e, "/cadeia/resumo")
        if status != 200:
            return False
        valores.append((resumo["altura"], resumo["topo"]))
    return len(set(valores)) == 1


def nova_conta():
    return chaves.gerar_par()


def tx_assinada(privada, endereco, tipo, dados, nonce):
    return transacao.assinar(
        transacao.nova(tipo, endereco, nonce, dados), privada)


def cenario_1_convergencia(rede: Rede):
    print("\n[1] Emissão e convergência entre os 3 nós", flush=True)
    privada, ana = nova_conta()
    status, resultado = postar("vaijunto", "/emitir", {"destino": ana})
    checar(status == 200 and resultado.get("estado") == "pendente",
           "emissão aceita pelo nó da empresa")
    tid = resultado["tx"]
    checar(esperar(lambda: confirmada("vaijunto", tid), 25,
                   "emissão confirmada"),
           "emissão entra em um bloco com quórum")
    checar(esperar(lambda: all(
        obter(e, f"/contas/{ana}")[1].get("saldo") == 50_000
        for e in PORTAS if no_ar(e)), 20, "saldos iguais"),
        "os 3 nós derivam o MESMO saldo da MESMA cadeia")
    checar(esperar(lambda: alturas_iguais(PORTAS), 20, "alturas iguais"),
           "alturas e topos idênticos nos 3 nós")
    return privada, ana


def cenario_2_gasto_duplo(rede: Rede, privada, ana):
    print("\n[2] Gasto duplo em corrida (mesmo nonce em nós diferentes)",
          flush=True)
    _, b1 = nova_conta()
    _, b2 = nova_conta()
    _, conta = obter("vaijunto", f"/contas/{ana}")
    nonce = conta["nonce_proximo"]
    tx1 = tx_assinada(privada, ana, "transferencia",
                      {"destino": b1, "valor": 40_000}, nonce)
    tx2 = tx_assinada(privada, ana, "transferencia",
                      {"destino": b2, "valor": 40_000}, nonce)
    threads = [threading.Thread(target=postar,
                                args=(e, "/transacoes", t))
               for e, t in (("vaijunto", tx1), ("expresso", tx2))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    def desfecho():
        confirmadas = sum(1 for tid in (tx1["id"], tx2["id"])
                          if any(confirmada(e, tid) for e in PORTAS))
        _, c = obter("vaijunto", f"/contas/{ana}")
        return confirmadas == 1 and c and c["saldo"] == 10_000
    checar(esperar(desfecho, 30, "exatamente uma confirmada"),
           "das duas transações com o mesmo crédito, exatamente UMA confirma")
    _, c1 = obter("expresso", f"/contas/{b1}")
    _, c2 = obter("expresso", f"/contas/{b2}")
    checar((c1["saldo"] + c2["saldo"]) == 40_000,
           "nenhum centavo é criado nem some na disputa")
    checar(esperar(lambda: alturas_iguais(PORTAS), 20, "alturas iguais"),
           "rede converge após a corrida")


def cenario_3_queda_de_no(rede: Rede, privada, ana):
    print("\n[3] Queda e religada de um nó", flush=True)
    rede.derrubar("rotasul")
    checar(not no_ar("rotasul"), "rotasul derrubado")
    _, destino = nova_conta()
    _, conta = obter("vaijunto", f"/contas/{ana}")
    tx = tx_assinada(privada, ana, "transferencia",
                     {"destino": destino, "valor": 1_000},
                     conta["nonce_proximo"])
    postar("vaijunto", "/transacoes", tx)
    checar(esperar(lambda: confirmada("vaijunto", tx["id"]), 30,
                   "confirmação com 2 nós"),
           "a rede segue confirmando com quórum 2 de 3 (um nó fora do ar)")
    rede.subir("rotasul")
    checar(esperar(lambda: no_ar("rotasul"), 20, "rotasul no ar"),
           "rotasul religado")
    checar(esperar(lambda: alturas_iguais(PORTAS), 30, "rotasul alcança"),
           "nó que volta sincroniza sozinho e alcança a cadeia")
    _, conta_r = obter("rotasul", f"/contas/{destino}")
    checar(conta_r and conta_r["saldo"] == 1_000,
           "o nó religado deriva o estado correto, incluindo o que perdeu")


def cenario_4_adulteracao(rede: Rede):
    print("\n[4] Adulteração de histórico: quarentena + ressincronização",
          flush=True)
    rede.derrubar("expresso")
    caminho = os.path.join(rede.dados_de("expresso"), "blocos.jsonl")
    with open(caminho, encoding="utf-8") as arquivo:
        blocos = [json.loads(l) for l in arquivo if l.strip()]
    alvo = next(b for b in blocos if b["transacoes"])
    alvo["transacoes"][0]["dados"]["valor"] = 99_999_999
    with open(caminho, "w", encoding="utf-8") as arquivo:
        for b in blocos:
            arquivo.write(json.dumps(b, ensure_ascii=False) + "\n")
    print("  (histórico do expresso adulterado no disco)", flush=True)
    rede.subir("expresso")
    checar(esperar(lambda: no_ar("expresso"), 20, "expresso no ar"),
           "nó adulterado sobe mesmo assim (sem intervenção manual)")
    _, resumo = obter("expresso", "/cadeia/resumo")
    checar(bool(resumo and resumo.get("aviso_adulteracao")),
           "o nó DETECTOU a própria adulteração na subida")
    quarentena = [a for a in os.listdir(rede.dados_de("expresso"))
                  if "adulterado" in a]
    checar(bool(quarentena), "histórico falso foi para quarentena "
                             f"({quarentena[0] if quarentena else '-'})")
    checar(esperar(lambda: alturas_iguais(PORTAS), 30,
                   "expresso ressincroniza"),
           "nó ressincroniza a cadeia HONESTA dos pares")
    _, estado = obter("expresso", "/auditoria/estado")
    checar(all(v < 99_999_999 for v in estado["saldos"].values()),
           "o valor forjado NÃO existe no estado final de nenhum nó")


def principal():
    rede = Rede()
    try:
        for empresa in PORTAS:
            rede.subir(empresa)
        if not esperar(lambda: all(no_ar(e) for e in PORTAS), 30,
                       "3 nós no ar"):
            raise SystemExit("nós não subiram; veja os logs")
        privada, ana = cenario_1_convergencia(rede)
        cenario_2_gasto_duplo(rede, privada, ana)
        cenario_3_queda_de_no(rede, privada, ana)
        cenario_4_adulteracao(rede)
    finally:
        if FALHAS:
            rede.mostrar_logs()
        rede.encerrar()
    print(flush=True)
    if FALHAS:
        print(f"RESULTADO: {len(FALHAS)} verificação(ões) FALHARAM")
        raise SystemExit(1)
    print("RESULTADO: todas as verificações passaram")


if __name__ == "__main__":
    principal()
