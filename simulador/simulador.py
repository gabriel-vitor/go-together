"""
Simulador de passageiros do consórcio VAIJUNTO (Problemas 2 e 3).

Gera, de forma autônoma e sem interface gráfica, um grande volume de buscas
e reservas SIMULTÂNEAS a partir dos servidores de TODAS as empresas, para
avaliar o comportamento do sistema sob carga.

Funcionamento:
  1. semeia motoristas e caronas aleatórias em cada empresa (rotas sorteadas
     de um conjunto de cidades compartilhado — é o que cria itinerários que
     cruzam empresas); cada usuário simulado ganha uma CARTEIRA em memória;
  2. dispara N passageiros por empresa, cada um em um thread com sua própria
     conexão TCP, repetindo o ciclo buscar -> reservar (com o compromisso de
     pagamento assinado) -> às vezes concluir (liberação) ou cancelar;
  3. imprime as métricas: vazão, sucessos, conflitos (assento esgotado ou
     saldo insuficiente — desfechos ESPERADOS sob disputa) e latências.

Com o ledger desativado no servidor (sem VAIJUNTO_NO_LEDGER), o simulador
cai automaticamente no modo do Problema 2 (reserva sem pagamento).

Uso:
  python -m simulador.simulador --tcp host1:5000 host2:5001 host3:5002 \
      [--passageiros 5] [--duracao 30] [--semente 42]
"""

import argparse
import random
import statistics
import threading
import time
import uuid

from cliente import carteira as modulo_carteira
from cliente.comum import Conexao, ErroServidor
from comum.tempo import epoch_viagem
from ledger import chaves

CIDADES = ["Salvador", "Feira de Santana", "Itaberaba", "Vitoria da Conquista",
           "Jequie", "Ilheus", "Montes Claros"]
DATA = "2026-12-15"


class Metricas:
    def __init__(self):
        self.trava = threading.Lock()
        self.buscas = 0
        self.reservas_ok = 0
        self.conflitos = 0
        self.cancelamentos = 0
        self.erros = 0
        self.lat_busca: list[float] = []
        self.lat_reserva: list[float] = []

    def registrar(self, campo, latencia=None, lista=None):
        with self.trava:
            setattr(self, campo, getattr(self, campo) + 1)
            if lista is not None and latencia is not None:
                getattr(self, lista).append(latencia)


def conectar_logado(endereco: tuple[str, int], usuario: str):
    """Conecta, registra (com uma carteira gerada em memória) e entra.
    Devolve (conexao, carteira, ledger_ativo)."""
    conexao = Conexao(*endereco)
    privada, endereco_carteira = chaves.gerar_par()
    carteira = {"usuario": usuario, "privada": privada,
                "endereco": endereco_carteira}
    try:
        conexao.pedir("registrar", usuario=usuario, senha="simulador",
                      endereco=endereco_carteira)
    except ErroServidor:
        pass  # usuário de rodada anterior: a carteira antiga prevalece
    conexao.pedir("login", usuario=usuario, senha="simulador")
    try:
        conexao.pedir("ledger_conta")
        ledger_ativo = True
    except ErroServidor:
        ledger_ativo = False  # modo Problema 2 (sem pagamento)
    return conexao, carteira, ledger_ativo


def semear_caronas(enderecos, rodada, caronas_por_empresa, rng):
    """Publica caronas aleatórias em cada empresa (motoristas próprios)."""
    total = 0
    for indice, endereco in enumerate(enderecos):
        conexao, _, _ = conectar_logado(endereco, f"sim-mot-{rodada}-{indice}")
        for _ in range(caronas_por_empresa):
            inicio = rng.randrange(0, len(CIDADES) - 1)
            fim = rng.randrange(inicio + 1, min(inicio + 4, len(CIDADES)))
            rota = CIDADES[inicio:fim + 1]
            try:
                conexao.pedir("publicar_carona", rota=rota, data=DATA,
                              hora=f"{rng.randrange(5, 22):02d}:00",
                              assentos=rng.randrange(1, 5),
                              precos=[float(rng.randrange(20, 90))] * (len(rota) - 1))
                total += 1
            except ErroServidor:
                pass
        conexao.fechar()
    return total


def _tx_ledger(conexao, carteira, tipo, dados):
    """Versão sem espera do envio de transação: o simulador não bloqueia
    aguardando bloco (a consistência é verificada pelos testes, não aqui)."""
    conta = conexao.pedir("ledger_conta")
    tx = modulo_carteira.montar_tx(carteira, tipo, dados,
                                   conta["nonce_proximo"])
    return conexao.pedir("ledger_tx", tx=tx)


def passageiro(endereco, usuario, fim, metricas, rng):
    try:
        conexao, carteira, ledger_ativo = conectar_logado(endereco, usuario)
    except OSError:
        metricas.registrar("erros")
        return
    minhas: list[dict] = []
    while time.time() < fim:
        try:
            origem, destino = rng.sample(CIDADES, 2)
            inicio = time.perf_counter()
            resposta = conexao.pedir("buscar_itinerarios", origem=origem,
                                     destino=destino, data=DATA)
            metricas.registrar("buscas", time.perf_counter() - inicio, "lat_busca")
            itinerarios = resposta.get("itinerarios", []) \
                if isinstance(resposta, dict) else resposta
            if itinerarios and rng.random() < 0.7:
                alvo = rng.choice(itinerarios)
                etapas = [{"carona_id": e["carona_id"], "origem": e["origem"],
                           "destino": e["destino"]} for e in alvo["etapas"]]
                extras = {}
                if ledger_ativo:
                    if any(not e.get("motorista_endereco") for e in alvo["etapas"]):
                        continue  # motorista sem carteira (dado antigo)
                    conta = conexao.pedir("ledger_conta")
                    itinerario_id = f"itin-{uuid.uuid4().hex[:12]}"
                    trechos = [{"carona": e["carona_id"],
                                "motorista": e["motorista_endereco"],
                                "valor": modulo_carteira.centavos(e["preco"])}
                               for e in alvo["etapas"]]
                    extras = {"itinerario": itinerario_id,
                              "compromisso": modulo_carteira.montar_tx(
                                  carteira, "compromisso",
                                  {"itinerario": itinerario_id,
                                   "data_viagem": epoch_viagem(
                                       alvo["etapas"][0]["data"],
                                       alvo["etapas"][0]["hora"]),
                                   "trechos": trechos},
                                  conta["nonce_proximo"])}
                inicio = time.perf_counter()
                try:
                    reserva = conexao.pedir("reservar", etapas=etapas, **extras)
                    metricas.registrar("reservas_ok",
                                       time.perf_counter() - inicio, "lat_reserva")
                    minhas.append({"id": reserva["id"],
                                   "itinerario": reserva.get("itinerario")})
                except ErroServidor:
                    # Assento esgotado, saldo insuficiente ou empresa fora do
                    # ar: perder a disputa é desfecho correto sob carga.
                    metricas.registrar("conflitos",
                                       time.perf_counter() - inicio, "lat_reserva")
            if minhas and rng.random() < 0.25 and ledger_ativo:
                viagem = minhas.pop()
                try:  # conclui a viagem: libera o escrow aos motoristas
                    _tx_ledger(conexao, carteira, "liberacao",
                               {"itinerario": viagem["itinerario"]})
                except ErroServidor:
                    pass
            elif minhas and rng.random() < 0.2:
                viagem = minhas.pop()
                try:
                    if ledger_ativo and viagem.get("itinerario"):
                        _tx_ledger(conexao, carteira, "cancelamento",
                                   {"itinerario": viagem["itinerario"]})
                    conexao.pedir("cancelar_reserva", reserva_id=viagem["id"])
                    metricas.registrar("cancelamentos")
                except ErroServidor:
                    pass
        except (ConnectionError, OSError):
            metricas.registrar("erros")
            break
        except ErroServidor:
            metricas.registrar("erros")
    conexao.fechar()


def resumo(nome, valores):
    if not valores:
        return f"  {nome}: sem amostras"
    ordenados = sorted(valores)
    p95 = ordenados[max(0, int(len(ordenados) * 0.95) - 1)]
    return (f"  {nome}: n={len(valores)}  média={statistics.mean(valores)*1000:.1f}ms  "
            f"p95={p95*1000:.1f}ms  máx={max(valores)*1000:.1f}ms")


def principal():
    parser = argparse.ArgumentParser(description="Simulador de passageiros do consórcio")
    parser.add_argument("--tcp", nargs="+", required=True,
                        help="endereços TCP das empresas (host:porta ...)")
    parser.add_argument("--passageiros", type=int, default=5,
                        help="passageiros simultâneos POR empresa")
    parser.add_argument("--duracao", type=int, default=30, help="segundos de carga")
    parser.add_argument("--caronas", type=int, default=8, help="caronas semeadas por empresa")
    parser.add_argument("--semente", type=int, default=None)
    args = parser.parse_args()

    enderecos = []
    for item in args.tcp:
        host, _, porta = item.partition(":")
        enderecos.append((host, int(porta or 5000)))

    rodada = uuid.uuid4().hex[:6]
    rng = random.Random(args.semente)
    print(f"[simulador] rodada {rodada} | {len(enderecos)} empresas | "
          f"{args.passageiros} passageiros/empresa | {args.duracao}s")

    publicadas = semear_caronas(enderecos, rodada, args.caronas, rng)
    print(f"[simulador] {publicadas} caronas semeadas")

    metricas = Metricas()
    fim = time.time() + args.duracao
    threads = []
    for indice_empresa, endereco in enumerate(enderecos):
        for n in range(args.passageiros):
            usuario = f"sim-pas-{rodada}-{indice_empresa}-{n}"
            t = threading.Thread(
                target=passageiro,
                args=(endereco, usuario, fim, metricas,
                      random.Random((args.semente or 0) * 1000 + indice_empresa * 100 + n)))
            threads.append(t)
            t.start()
    for t in threads:
        t.join()

    duracao = args.duracao
    total_ops = metricas.buscas + metricas.reservas_ok + metricas.conflitos
    print("\n===== RESULTADO DA SIMULAÇÃO =====")
    print(f"  buscas: {metricas.buscas}  |  reservas confirmadas: {metricas.reservas_ok}  |  "
          f"conflitos (esgotado): {metricas.conflitos}")
    print(f"  cancelamentos: {metricas.cancelamentos}  |  erros de conexão: {metricas.erros}")
    print(f"  vazão: {total_ops / duracao:.1f} operações/s")
    print(resumo("busca distribuída", metricas.lat_busca))
    print(resumo("reserva (2PC)", metricas.lat_reserva))


if __name__ == "__main__":
    principal()
