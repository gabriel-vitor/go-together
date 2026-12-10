"""
Teste de INTEGRAÇÃO do Problema 3: servidor de empresa + nó do ledger reais
(subprocessos), exercitando o caminho completo do dinheiro:

  registro (emissão) -> busca -> reserva 2PC com compromisso assinado ->
  conclusão (liberação aos motoristas) -> avaliação -> cancelamento no prazo
  -> compromisso forjado recusado antes do COMMIT.

Execução:  python -m testes.teste_integracao
(portas 5321/8321/9321 em 127.0.0.1; não requer Docker)
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time

import requests

os.environ.setdefault("VAIJUNTO_CARTEIRAS",
                      os.path.join(tempfile.mkdtemp(prefix="carteiras-"), "c"))

from cliente import carteira as modulo_carteira  # noqa: E402
from cliente.comum import Conexao, ErroServidor  # noqa: E402
from comum.tempo import epoch_viagem  # noqa: E402
from ledger import bloco as modulo_bloco  # noqa: E402
from ledger import chaves  # noqa: E402

PORTA_TCP, PORTA_REST, PORTA_NO = 5321, 8321, 9321
REGRAS = {"credito_inicial": 50_000, "prazo_cancelamento": 12 * 3600,
          "retencao_tardia_pct": 30, "quorum": 1}  # 1 nó: quórum 1
FALHAS = []


def checar(condicao, mensagem):
    print(("  [ok] " if condicao else "  [FALHOU] ") + mensagem, flush=True)
    if not condicao:
        FALHAS.append(mensagem)


def esperar(condicao, timeout, descricao):
    limite = time.time() + timeout
    while time.time() < limite:
        try:
            if condicao():
                return True
        except Exception:
            pass
        time.sleep(0.3)
    print(f"  [tempo esgotado] {descricao}", flush=True)
    return False


def preparar_ambiente(pasta):
    pasta_chaves = os.path.join(pasta, "rede", "chaves")
    os.makedirs(pasta_chaves)
    privada, endereco = chaves.gerar_par()
    with open(os.path.join(pasta_chaves, "vaijunto.json"), "w",
              encoding="utf-8") as arquivo:
        json.dump({"empresa": "vaijunto", "privada": privada,
                   "endereco": endereco}, arquivo)
    genese = modulo_bloco.criar_genese({"vaijunto": endereco}, REGRAS,
                                       int(time.time()))
    with open(os.path.join(pasta, "rede", "genesis.json"), "w",
              encoding="utf-8") as arquivo:
        json.dump(genese, arquivo)

    ambiente_no = {**os.environ, "EMPRESA": "vaijunto",
                   "PORTA_LEDGER": str(PORTA_NO),
                   "DADOS_LEDGER": os.path.join(pasta, "no"),
                   "REDE_LEDGER": os.path.join(pasta, "rede"),
                   "PARES_LEDGER": ""}
    ambiente_srv = {**os.environ, "EMPRESA": "vaijunto",
                    "VAIJUNTO_PORTA": str(PORTA_TCP),
                    "VAIJUNTO_PORTA_REST": str(PORTA_REST),
                    "VAIJUNTO_DADOS": os.path.join(pasta, "estado.json"),
                    "VAIJUNTO_WAL": os.path.join(pasta, "wal.jsonl"),
                    "PARES": "",
                    "VAIJUNTO_NO_LEDGER": f"http://127.0.0.1:{PORTA_NO}"}
    log_no = open(os.path.join(pasta, "no.log"), "w", encoding="utf-8")
    log_srv = open(os.path.join(pasta, "srv.log"), "w", encoding="utf-8")
    processos = [
        subprocess.Popen([sys.executable, "-m", "ledger.servidor_no"],
                         env=ambiente_no, stdout=log_no,
                         stderr=subprocess.STDOUT),
        subprocess.Popen([sys.executable, "-m", "servidor.servidor"],
                         env=ambiente_srv, stdout=log_srv,
                         stderr=subprocess.STDOUT),
    ]
    return processos, (log_no, log_srv)


def tcp_no_ar():
    try:
        with socket.create_connection(("127.0.0.1", PORTA_TCP), timeout=1):
            return True
    except OSError:
        return False


def no_no_ar():
    try:
        return requests.get(f"http://127.0.0.1:{PORTA_NO}/ping",
                            timeout=1).status_code == 200
    except requests.RequestException:
        return False


def entrar(usuario, senha="1234"):
    conexao = Conexao("127.0.0.1", PORTA_TCP)
    carteira = modulo_carteira.criar_ou_carregar(usuario, "vaijunto")
    try:
        conexao.pedir("registrar", usuario=usuario, senha=senha,
                      endereco=carteira["endereco"])
    except ErroServidor:
        pass  # já registrado
    conexao.pedir("login", usuario=usuario, senha=senha)
    return conexao, carteira


def montar_compromisso(conexao, carteira, itinerario_escolhido, itinerario_id):
    trechos = [{"carona": e["carona_id"], "motorista": e["motorista_endereco"],
                "valor": modulo_carteira.centavos(e["preco"])}
               for e in itinerario_escolhido["etapas"]]
    primeira = itinerario_escolhido["etapas"][0]
    conta = conexao.pedir("ledger_conta")
    return modulo_carteira.montar_tx(
        carteira, "compromisso",
        {"itinerario": itinerario_id,
         "data_viagem": epoch_viagem(primeira["data"], primeira["hora"]),
         "trechos": trechos},
        conta["nonce_proximo"])


def principal():
    pasta = tempfile.mkdtemp(prefix="integracao-p3-")
    processos, logs = preparar_ambiente(pasta)
    try:
        if not (esperar(no_no_ar, 25, "nó no ar")
                and esperar(tcp_no_ar, 25, "servidor TCP no ar")):
            raise SystemExit("ambiente não subiu; veja os logs em " + pasta)

        print("\n[1] Registro com carteira e emissão de créditos", flush=True)
        motorista, carteira_motorista = entrar("carlos")
        passageira, carteira_ana = entrar("ana")
        checar(esperar(lambda: passageira.pedir("ledger_conta")["saldo"] == 50_000,
                       20, "emissão da ana"),
               "registro emite 500,00 VJC para a passageira")
        checar(motorista.pedir("ledger_conta")["saldo"] == 50_000,
               "registro emite 500,00 VJC para o motorista")

        print("\n[2] Reserva 2PC com compromisso de pagamento", flush=True)
        motorista.pedir("publicar_carona", rota=["Salvador", "Feira de Santana"],
                        data="2027-06-20", hora="08:00", assentos=2,
                        precos=[50.0])
        busca = passageira.pedir("buscar_itinerarios", origem="Salvador",
                                 destino="Feira de Santana", data="2027-06-20")
        itinerarios = busca["itinerarios"]
        checar(len(itinerarios) == 1
               and itinerarios[0]["etapas"][0].get("motorista_endereco")
               == carteira_motorista["endereco"],
               "busca devolve o endereço de carteira do motorista")
        escolhido = itinerarios[0]
        etapas = [{"carona_id": e["carona_id"], "origem": e["origem"],
                   "destino": e["destino"]} for e in escolhido["etapas"]]

        # Compromisso FORJADO (valor menor que o preço): abortado antes do COMMIT.
        forjado = montar_compromisso(passageira, carteira_ana, escolhido, "itin-forjado")
        try:
            passageira.pedir("reservar", etapas=etapas, itinerario="itin-forjado",
                             compromisso=modulo_carteira.montar_tx(
                                 carteira_ana, "compromisso",
                                 {**forjado["dados"],
                                  "trechos": [{**forjado["dados"]["trechos"][0],
                                               "valor": 1}]},
                                 passageira.pedir("ledger_conta")["nonce_proximo"]))
            checar(False, "compromisso com valor forjado deveria ser recusado")
        except ErroServidor as exc:
            checar("não confere" in str(exc),
                   f"compromisso forjado recusado antes do COMMIT ({exc})")

        compromisso = montar_compromisso(passageira, carteira_ana, escolhido,
                                         "itin-ok")
        reserva = passageira.pedir("reservar", etapas=etapas,
                                   itinerario="itin-ok",
                                   compromisso=compromisso)
        checar(reserva["status"] == "confirmada", "reserva confirmada via 2PC")
        conta_ana = passageira.pedir("ledger_conta")
        checar(conta_ana["saldo"] == 45_000,
               "créditos da passageira comprometidos no ledger (500 - 50)")
        escrow = passageira.pedir("ledger_escrow", itinerario="itin-ok")
        checar(escrow["status"] == "comprometido",
               "escrow 'comprometido': motorista ainda não recebeu")

        print("\n[3] Conclusão da viagem libera o pagamento", flush=True)
        conta = passageira.pedir("ledger_conta")
        liberacao = modulo_carteira.montar_tx(
            carteira_ana, "liberacao", {"itinerario": "itin-ok"},
            conta["nonce_proximo"])
        passageira.pedir("ledger_tx", tx=liberacao)
        checar(esperar(lambda: passageira.pedir(
            "ledger_situacao", tx_id=liberacao["id"])["estado"] == "confirmada",
            20, "liberação confirmada"), "liberação confirmada em bloco")
        checar(motorista.pedir("ledger_conta")["saldo"] == 55_000,
               "motorista recebeu o valor do trecho (500 + 50)")

        print("\n[4] Avaliação vinculada ao motorista", flush=True)
        conta = passageira.pedir("ledger_conta")
        avaliacao = modulo_carteira.montar_tx(
            carteira_ana, "reputacao",
            {"itinerario": "itin-ok", "alvo": carteira_motorista["endereco"],
             "categoria": "avaliacao", "nota": 5, "comentario": "pontual"},
            conta["nonce_proximo"])
        passageira.pedir("ledger_tx", tx=avaliacao)
        checar(esperar(lambda: any(
            e["categoria"] == "avaliacao"
            for e in motorista.pedir("ledger_conta")["reputacao"]), 20,
            "avaliação visível"),
            "avaliação pública aparece na conta do motorista")

        print("\n[5] Cancelamento dentro do prazo devolve tudo", flush=True)
        compromisso2 = montar_compromisso(passageira, carteira_ana, escolhido,
                                          "itin-2")
        reserva2 = passageira.pedir("reservar", etapas=etapas,
                                    itinerario="itin-2",
                                    compromisso=compromisso2)
        conta = passageira.pedir("ledger_conta")
        checar(conta["saldo"] == 40_000, "segundo compromisso debitado")
        cancelamento = modulo_carteira.montar_tx(
            carteira_ana, "cancelamento", {"itinerario": "itin-2"},
            conta["nonce_proximo"])
        passageira.pedir("ledger_tx", tx=cancelamento)
        checar(esperar(lambda: passageira.pedir("ledger_conta")["saldo"] == 45_000,
                       20, "devolução"),
               "cancelamento com antecedência devolve o valor integral")
        passageira.pedir("cancelar_reserva", reserva_id=reserva2["id"])
        checar(not passageira.pedir("ledger_conta")["reputacao"],
               "cancelamento no prazo não mancha a reputação")

        motorista.fechar()
        passageira.fechar()
    finally:
        for p in processos:
            p.terminate()
        for p in processos:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        for log in logs:
            log.close()
        if FALHAS:
            for nome in ("no.log", "srv.log"):
                caminho = os.path.join(pasta, nome)
                if os.path.exists(caminho):
                    with open(caminho, encoding="utf-8") as arquivo:
                        print(f"\n----- {nome} -----\n{arquivo.read()[-2000:]}")
    print(flush=True)
    if FALHAS:
        print(f"RESULTADO: {len(FALHAS)} verificação(ões) FALHARAM")
        raise SystemExit(1)
    print("RESULTADO: todas as verificações passaram")


if __name__ == "__main__":
    principal()
