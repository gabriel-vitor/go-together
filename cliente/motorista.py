"""
Cliente MOTORISTA do VAIJUNTO (interface de terminal).

Permite: autenticar-se, publicar uma carona (rota, data, assentos e preço
por trecho), consultar as caronas publicadas com os passageiros confirmados
em cada trecho, e cancelar uma carona.
"""

import sys
import time

from cliente import carteira as modulo_carteira
from cliente.comum import (Conexao, ErroServidor, autenticar,
                           endereco_servidor, entrada, ler_inteiro,
                           transacao_ledger)


def publicar(conexao: Conexao) -> None:
    print("\n--- Publicar carona ---")
    rota_texto = entrada("Rota (cidades separadas por vírgula, na ordem do percurso):\n> ")
    rota = [c.strip() for c in rota_texto.split(",") if c.strip()]
    if len(rota) < 2:
        print("[erro] informe pelo menos duas cidades")
        return
    data = entrada("Data da partida (AAAA-MM-DD): ").strip()
    hora = entrada("Hora da partida (HH:MM): ").strip()
    assentos = ler_inteiro("Assentos livres no veículo: ")

    # Preço por trecho: um valor único aplicado a todos, ou uma lista.
    n_trechos = len(rota) - 1
    print(f"A rota tem {n_trechos} trecho(s):")
    for k in range(n_trechos):
        print(f"  {k + 1}. {rota[k]} -> {rota[k + 1]}")
    precos_texto = entrada(
        f"Preço por trecho ({n_trechos} valores separados por vírgula, ou 1 valor para todos): ")
    try:
        valores = [float(v.strip().replace(",", ".")) for v in precos_texto.split(",") if v.strip()] \
            if "," in precos_texto else [float(precos_texto.strip().replace(",", "."))]
    except ValueError:
        print("[erro] preços inválidos")
        return
    precos = valores * n_trechos if len(valores) == 1 else valores

    carona = conexao.pedir(
        "publicar_carona", rota=rota, data=data, hora=hora, assentos=assentos, precos=precos)
    print(f"\nCarona publicada! id: {carona['id']}")


def listar(conexao: Conexao) -> None:
    caronas = conexao.pedir("minhas_caronas")
    if not caronas:
        print("\nVocê ainda não publicou caronas.")
        return
    for carona in caronas:
        situacao = "CANCELADA" if carona["cancelada"] else "ativa"
        print(f"\n[{carona['id']}] {carona['data']} {carona['hora']} "
              f"({situacao}, {carona['assentos']} assentos)")
        print("  Rota: " + " -> ".join(carona["rota"]))
        for trecho in carona["trechos"]:
            passageiros = ", ".join(trecho["passageiros"]) or "-"
            print(f"    {trecho['trecho']:40s} R$ {trecho['preco']:>7.2f}  "
                  f"livres: {trecho['disponiveis']}  passageiros: {passageiros}")


def cancelar(conexao: Conexao) -> None:
    carona_id = entrada("Id da carona a cancelar: ").strip()
    print("As reservas de passageiros nesta carona serão canceladas por inteiro.")
    if entrada("Confirmar cancelamento? (s/N): ").strip().lower() != "s":
        return
    resultado = conexao.pedir("cancelar_carona", carona_id=carona_id)
    print(f"Carona cancelada ({resultado['reservas_canceladas']} reserva(s) desfeita(s)).")


def minha_carteira(conexao: Conexao, carteira) -> None:
    conta = conexao.pedir("ledger_conta")
    print(f"\nEndereço: {conta['endereco']}")
    print(f"Saldo:    {modulo_carteira.vjc(conta['saldo'])} "
          "(pagamentos de trechos entram aqui na conclusão das viagens)")
    eventos = conta.get("reputacao", [])
    if not eventos:
        print("Reputação: nenhum evento registrado.")
        return
    print("Reputação (pública e permanente):")
    for e in eventos:
        extra = f" nota {e['nota']}" if "nota" in e else ""
        extra += f" — {e['comentario']}" if e.get("comentario") else ""
        print(f"  [{e['categoria']}]{extra} (itinerário {e['itinerario']})")


def _escolher_viagem(conexao: Conexao) -> dict | None:
    """Lista os itinerários do ledger em que este motorista dirige um trecho."""
    viagens = [v for v in conexao.pedir("ledger_meus_escrows")
               if v["papel"] == "motorista"]
    if not viagens:
        print("\nNenhuma viagem sua registrada no ledger.")
        return None
    for n, v in enumerate(viagens, start=1):
        quando = time.strftime("%Y-%m-%d %H:%M", time.localtime(v["data_viagem"]))
        print(f"{n}. itinerário {v['itinerario']} | viagem {quando} | "
              f"pagamento {v['status']} | passageiro {v['passageiro'][:12]}...")
    escolha = entrada("Número da viagem (0 para voltar): ").strip()
    if not escolha.isdigit() or not (1 <= int(escolha) <= len(viagens)):
        return None
    return viagens[int(escolha) - 1]


def registrar_ausencia(conexao: Conexao, carteira) -> None:
    print("\n--- Registrar ausência de passageiro (no-show) ---")
    print("Só é aceita APÓS a data da viagem, e fica pública e permanente.")
    viagem = _escolher_viagem(conexao)
    if viagem is None:
        return
    situacao = transacao_ledger(
        conexao, carteira, "reputacao",
        {"itinerario": viagem["itinerario"], "alvo": viagem["passageiro"],
         "categoria": "ausencia"})
    if situacao.get("estado") == "confirmada":
        print("Ausência registrada, vinculada ao passageiro no ledger.")
    else:
        print(f"[erro] registro {situacao.get('estado')}: {situacao.get('motivo')}")


def denunciar(conexao: Conexao, carteira) -> None:
    print("\n--- Denunciar passageiro ---")
    viagem = _escolher_viagem(conexao)
    if viagem is None:
        return
    comentario = entrada("Motivo da denúncia: ").strip()
    situacao = transacao_ledger(
        conexao, carteira, "reputacao",
        {"itinerario": viagem["itinerario"], "alvo": viagem["passageiro"],
         "categoria": "denuncia", "comentario": comentario})
    if situacao.get("estado") == "confirmada":
        print("Denúncia registrada publicamente no ledger.")
    else:
        print(f"[erro] denúncia {situacao.get('estado')}: {situacao.get('motivo')}")


def principal() -> None:
    host, porta = endereco_servidor()
    try:
        conexao = Conexao(host, porta)
    except OSError as exc:
        print(f"[erro] não foi possível conectar a {host}:{porta} ({exc})")
        sys.exit(1)
    print(f"Conectado ao servidor VAIJUNTO em {host}:{porta}")
    usuario, carteira = autenticar(conexao)

    try:
        while True:
            print("\n=== VAIJUNTO - Motorista ===")
            print("1. Publicar carona")
            print("2. Minhas caronas (passageiros por trecho)")
            print("3. Cancelar carona")
            print("4. Minha carteira (saldo e reputação)")
            print("5. Registrar ausência de passageiro")
            print("6. Denunciar passageiro")
            print("0. Sair")
            opcao = entrada("> ").strip()
            if opcao == "0":
                break
            try:
                if opcao == "1":
                    publicar(conexao)
                elif opcao == "2":
                    listar(conexao)
                elif opcao == "3":
                    cancelar(conexao)
                elif opcao == "4":
                    minha_carteira(conexao, carteira)
                elif opcao == "5":
                    registrar_ausencia(conexao, carteira)
                elif opcao == "6":
                    denunciar(conexao, carteira)
            except ErroServidor as exc:
                print(f"[erro] {exc}")
    except (ConnectionError, OSError) as exc:
        print(f"[erro] conexão com o servidor perdida: {exc}")
    finally:
        conexao.fechar()


if __name__ == "__main__":
    principal()
