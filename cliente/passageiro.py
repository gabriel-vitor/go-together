"""
Cliente PASSAGEIRO do VAIJUNTO (interface de terminal).

Permite: autenticar-se, buscar itinerários entre origem e destino em uma
data (inclusive combinando caronas de empresas diferentes), confirmar a
reserva atômica de um itinerário JÁ PAGANDO por ela (compromisso assinado
no ledger), concluir a viagem (liberar o pagamento aos motoristas),
cancelar (devolução regida pelas regras da rede), avaliar motoristas,
registrar denúncias e consultar a própria carteira (saldo e reputação).
"""

import sys
import uuid

from cliente import carteira as modulo_carteira
from cliente.comum import (Conexao, ErroServidor, autenticar,
                           endereco_servidor, entrada, transacao_ledger)
from comum.tempo import epoch_viagem


def _mostrar_itinerarios(itinerarios: list[dict]) -> None:
    for n, itinerario in enumerate(itinerarios, start=1):
        print(f"\n{n}. R$ {itinerario['preco_total']:.2f} "
              f"({itinerario['num_etapas']} etapa(s))")
        for etapa in itinerario["etapas"]:
            print(f"     {etapa['origem']} -> {etapa['destino']} | "
                  f"{etapa['data']} {etapa['hora']} | motorista: {etapa['motorista']} | "
                  f"R$ {etapa['preco']:.2f} | assentos: {etapa['assentos_disponiveis']} | "
                  f"carona {etapa['carona_id']}")


def buscar(conexao: Conexao, carteira, cache: dict) -> None:
    print("\n--- Buscar itinerários ---")
    origem = entrada("Cidade de origem: ").strip()
    destino = entrada("Cidade de destino: ").strip()
    data = entrada("Data (AAAA-MM-DD): ").strip()
    resposta = conexao.pedir("buscar_itinerarios", origem=origem, destino=destino, data=data)
    if isinstance(resposta, dict):
        itinerarios = resposta.get("itinerarios", [])
        indisponiveis = resposta.get("empresas_indisponiveis", [])
        if indisponiveis:
            print(f"\n[aviso] empresas sem resposta (resultado parcial): "
                  f"{', '.join(indisponiveis)}")
    else:
        itinerarios = resposta
    if not itinerarios:
        print("\nNenhum itinerário encontrado para esses critérios.")
        cache.pop("itinerarios", None)
        return
    print(f"\n{len(itinerarios)} itinerário(s) encontrado(s), do mais barato ao mais caro:")
    _mostrar_itinerarios(itinerarios)
    cache["itinerarios"] = itinerarios
    print("\nUse a opção 'Reservar' para confirmar um deles (a disponibilidade "
          "é garantida apenas na confirmação, e o pagamento acompanha a reserva).")


def reservar(conexao: Conexao, carteira, cache: dict) -> None:
    itinerarios = cache.get("itinerarios")
    if not itinerarios:
        print("Busque itinerários primeiro.")
        return
    if carteira is None:
        print("[erro] reservar exige a carteira (o pagamento é assinado por você).")
        return
    _mostrar_itinerarios(itinerarios)
    escolha = entrada("\nNúmero do itinerário a reservar (0 para voltar): ").strip()
    if not escolha.isdigit() or not (1 <= int(escolha) <= len(itinerarios)):
        return
    itinerario = itinerarios[int(escolha) - 1]

    # --- Compromisso de pagamento (escrow), assinado AQUI no cliente ---
    # Os créditos saem do saldo na confirmação e ficam presos ao itinerário;
    # os motoristas só recebem na conclusão da viagem. O coordenador confere
    # cada valor contra os dados dos donos das caronas.
    if any(not e.get("motorista_endereco") for e in itinerario["etapas"]):
        print("[erro] um dos motoristas ainda não possui carteira no ledger.")
        return
    itinerario_id = f"itin-{uuid.uuid4().hex[:12]}"
    trechos = [{"carona": e["carona_id"],
                "motorista": e["motorista_endereco"],
                "valor": modulo_carteira.centavos(e["preco"])}
               for e in itinerario["etapas"]]
    primeira = itinerario["etapas"][0]
    conta = conexao.pedir("ledger_conta")
    compromisso = modulo_carteira.montar_tx(
        carteira, "compromisso",
        {"itinerario": itinerario_id,
         "data_viagem": epoch_viagem(primeira["data"], primeira["hora"]),
         "trechos": trechos},
        conta["nonce_proximo"])
    total = sum(t["valor"] for t in trechos)
    print(f"Total a comprometer: {modulo_carteira.vjc(total)} "
          f"(saldo atual: {modulo_carteira.vjc(conta['saldo'])})")

    etapas = [
        {"carona_id": p["carona_id"], "origem": p["origem"], "destino": p["destino"]}
        for p in itinerario["etapas"]
    ]
    reserva = conexao.pedir("reservar", etapas=etapas,
                            itinerario=itinerario_id, compromisso=compromisso)
    print(f"\nReserva CONFIRMADA! id: {reserva['id']} | total R$ {reserva['preco_total']:.2f}")
    print(f"Pagamento comprometido no ledger (itinerário {itinerario_id}).")
    conta = conexao.pedir("ledger_conta")
    print(f"Saldo: {modulo_carteira.vjc(conta['saldo'])}")


def _escolher_reserva(conexao: Conexao, apenas_confirmadas=True) -> dict | None:
    reservas = [r for r in conexao.pedir("minhas_reservas")
                if r.get("itinerario")
                and (not apenas_confirmadas or r["status"] == "confirmada")]
    if not reservas:
        print("\nNenhuma reserva com pagamento no ledger.")
        return None
    for n, r in enumerate(reservas, start=1):
        print(f"{n}. [{r['id']}] {r['data']} | {r['status']} | "
              f"R$ {r['preco_total']:.2f} | itinerário {r['itinerario']}")
    escolha = entrada("Número da reserva (0 para voltar): ").strip()
    if not escolha.isdigit() or not (1 <= int(escolha) <= len(reservas)):
        return None
    return reservas[int(escolha) - 1]


def minhas_reservas(conexao: Conexao) -> None:
    reservas = conexao.pedir("minhas_reservas")
    if not reservas:
        print("\nVocê não possui reservas.")
        return
    for reserva in reservas:
        itin = reserva.get("itinerario")
        print(f"\n[{reserva['id']}] {reserva['data']} | {reserva['status']} | "
              f"R$ {reserva['preco_total']:.2f}"
              + (f" | itinerário {itin}" if itin else ""))
        for etapa in reserva["etapas"]:
            print(f"     {etapa['origem']} -> {etapa['destino']} | {etapa['hora']} | "
                  f"motorista: {etapa['motorista']} | carona {etapa['carona_id']}")
        if itin:
            try:
                escrow = conexao.pedir("ledger_escrow", itinerario=itin)
                print(f"     pagamento: {escrow['status']} "
                      f"({modulo_carteira.vjc(escrow['total'])})")
            except ErroServidor:
                pass


def concluir_viagem(conexao: Conexao, carteira) -> None:
    print("\n--- Concluir viagem (liberar o pagamento aos motoristas) ---")
    reserva = _escolher_reserva(conexao)
    if reserva is None:
        return
    situacao = transacao_ledger(conexao, carteira, "liberacao",
                                {"itinerario": reserva["itinerario"]})
    if situacao.get("estado") == "confirmada":
        print("Viagem concluída: o pagamento foi liberado a TODOS os "
              "motoristas na mesma transação.")
    else:
        print(f"[erro] liberação {situacao.get('estado')}: {situacao.get('motivo')}")


def cancelar(conexao: Conexao, carteira) -> None:
    print("\n--- Cancelar reserva ---")
    print("A devolução é decidida pela REGRA DA REDE: integral com "
          "antecedência, parcial (com retenção aos motoristas e registro "
          "público) em cima da hora.")
    reserva = _escolher_reserva(conexao)
    if reserva is None:
        return
    if entrada("Confirmar cancelamento? (s/N): ").strip().lower() != "s":
        return
    # 1) O dinheiro: cancelamento no ledger (a rede aplica devolução/retenção).
    situacao = transacao_ledger(conexao, carteira, "cancelamento",
                                {"itinerario": reserva["itinerario"]})
    if situacao.get("estado") != "confirmada":
        print(f"[erro] ledger recusou o cancelamento: {situacao.get('motivo')}")
        return
    # 2) Os assentos: cancelamento da reserva no consórcio (2PC do P2).
    conexao.pedir("cancelar_reserva", reserva_id=reserva["id"])
    conta = conexao.pedir("ledger_conta")
    print(f"Reserva cancelada. Saldo após a devolução: "
          f"{modulo_carteira.vjc(conta['saldo'])}")
    eventos = conta.get("reputacao", [])
    if any(e.get("itinerario") == reserva["itinerario"]
           and e.get("categoria") == "cancelamento_tardio" for e in eventos):
        print("[atenção] cancelamento TARDIO: houve retenção e o evento "
              "ficou registrado permanentemente na sua reputação.")


def avaliar(conexao: Conexao, carteira) -> None:
    print("\n--- Avaliar motorista (viagem concluída) ---")
    reserva = _escolher_reserva(conexao, apenas_confirmadas=False)
    if reserva is None:
        return
    escrow = conexao.pedir("ledger_escrow", itinerario=reserva["itinerario"])
    if escrow["status"] != "liberado":
        print(f"[erro] só se avalia viagem concluída (pagamento {escrow['status']}).")
        return
    trechos = escrow["trechos"]
    etiquetas = {e.get("motorista_endereco"): e["motorista"]
                 for e in reserva["etapas"]}
    for n, t in enumerate(trechos, start=1):
        print(f"{n}. {etiquetas.get(t['motorista'], t['motorista'][:12] + '...')} "
              f"(carona {t['carona']})")
    escolha = entrada("Motorista a avaliar (0 para voltar): ").strip()
    if not escolha.isdigit() or not (1 <= int(escolha) <= len(trechos)):
        return
    alvo = trechos[int(escolha) - 1]["motorista"]
    nota = entrada("Nota (1 a 5): ").strip()
    comentario = entrada("Comentário (opcional): ").strip()
    dados = {"itinerario": reserva["itinerario"], "alvo": alvo,
             "categoria": "avaliacao", "nota": int(nota) if nota.isdigit() else -1}
    if comentario:
        dados["comentario"] = comentario
    situacao = transacao_ledger(conexao, carteira, "reputacao", dados)
    if situacao.get("estado") == "confirmada":
        print("Avaliação registrada de forma pública e permanente, vinculada "
              "ao motorista (nenhuma empresa pode apagá-la).")
    else:
        print(f"[erro] avaliação {situacao.get('estado')}: {situacao.get('motivo')}")


def denunciar(conexao: Conexao, carteira) -> None:
    print("\n--- Denunciar motorista ---")
    reserva = _escolher_reserva(conexao, apenas_confirmadas=False)
    if reserva is None:
        return
    escrow = conexao.pedir("ledger_escrow", itinerario=reserva["itinerario"])
    trechos = escrow["trechos"]
    etiquetas = {e.get("motorista_endereco"): e["motorista"]
                 for e in reserva["etapas"]}
    for n, t in enumerate(trechos, start=1):
        print(f"{n}. {etiquetas.get(t['motorista'], t['motorista'][:12] + '...')}")
    escolha = entrada("Motorista a denunciar (0 para voltar): ").strip()
    if not escolha.isdigit() or not (1 <= int(escolha) <= len(trechos)):
        return
    alvo = trechos[int(escolha) - 1]["motorista"]
    comentario = entrada("Motivo da denúncia: ").strip()
    situacao = transacao_ledger(
        conexao, carteira, "reputacao",
        {"itinerario": reserva["itinerario"], "alvo": alvo,
         "categoria": "denuncia", "comentario": comentario})
    if situacao.get("estado") == "confirmada":
        print("Denúncia registrada publicamente no ledger.")
    else:
        print(f"[erro] denúncia {situacao.get('estado')}: {situacao.get('motivo')}")


def minha_carteira(conexao: Conexao, carteira) -> None:
    conta = conexao.pedir("ledger_conta")
    print(f"\nEndereço: {conta['endereco']}")
    print(f"Saldo:    {modulo_carteira.vjc(conta['saldo'])}")
    eventos = conta.get("reputacao", [])
    if not eventos:
        print("Reputação: nenhum evento registrado.")
        return
    print("Reputação (pública e permanente):")
    for e in eventos:
        extra = f" nota {e['nota']}" if "nota" in e else ""
        extra += f" — {e['comentario']}" if e.get("comentario") else ""
        print(f"  [{e['categoria']}]{extra} (itinerário {e['itinerario']})")


def principal() -> None:
    host, porta = endereco_servidor()
    try:
        conexao = Conexao(host, porta)
    except OSError as exc:
        print(f"[erro] não foi possível conectar a {host}:{porta} ({exc})")
        sys.exit(1)
    print(f"Conectado ao servidor VAIJUNTO em {host}:{porta}")
    usuario, carteira = autenticar(conexao)

    cache: dict = {}  # última busca, para o fluxo buscar -> reservar
    try:
        while True:
            print("\n=== VAIJUNTO - Passageiro ===")
            print("1. Buscar itinerários")
            print("2. Reservar itinerário da última busca (paga no ledger)")
            print("3. Minhas reservas")
            print("4. Concluir viagem (liberar pagamento)")
            print("5. Cancelar reserva")
            print("6. Avaliar motorista")
            print("7. Denunciar motorista")
            print("8. Minha carteira (saldo e reputação)")
            print("0. Sair")
            opcao = entrada("> ").strip()
            if opcao == "0":
                break
            try:
                if opcao == "1":
                    buscar(conexao, carteira, cache)
                elif opcao == "2":
                    reservar(conexao, carteira, cache)
                elif opcao == "3":
                    minhas_reservas(conexao)
                elif opcao == "4":
                    concluir_viagem(conexao, carteira)
                elif opcao == "5":
                    cancelar(conexao, carteira)
                elif opcao == "6":
                    avaliar(conexao, carteira)
                elif opcao == "7":
                    denunciar(conexao, carteira)
                elif opcao == "8":
                    minha_carteira(conexao, carteira)
            except ErroServidor as exc:
                print(f"[erro] {exc}")
    except (ConnectionError, OSError) as exc:
        print(f"[erro] conexão com o servidor perdida: {exc}")
    finally:
        conexao.fechar()


if __name__ == "__main__":
    principal()
