"""
Ferramenta de ADULTERAÇÃO de histórico — para a demonstração da arguição.

Edita a cadeia local de um nó (o arquivo blocos.jsonl), simulando o operador
desonesto que o tutor pedirá: aumenta o valor de uma transação já confirmada.

    python -m ledger.adulterar dados/no-rotasul/blocos.jsonl --bloco 1
    python -m ledger.adulterar dados/no-rotasul/blocos.jsonl --bloco 1 --recalcular

Sem --recalcular, o conteúdo muda mas o hash gravado fica velho: o nó detecta
na subida ("conteúdo não corresponde ao hash"). Com --recalcular, o hash do
bloco é reescrito — e aí quebra o elo com o bloco seguinte e, reescrevendo
todos, faltam as assinaturas do quórum: a fraude é detectada do mesmo jeito.
Não existe edição local capaz de sobreviver à validação dos outros nós.
"""

import argparse
import json

from ledger import bloco as modulo_bloco


def principal() -> None:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("arquivo", help="blocos.jsonl do nó a adulterar")
    analisador.add_argument("--bloco", type=int, default=1,
                            help="índice do bloco a editar (padrão 1)")
    analisador.add_argument("--valor", type=int, default=99_999_999,
                            help="novo valor da primeira transação")
    analisador.add_argument("--recalcular", action="store_true",
                            help="também reescreve o hash do bloco editado")
    argumentos = analisador.parse_args()

    with open(argumentos.arquivo, encoding="utf-8") as arquivo:
        blocos = [json.loads(linha) for linha in arquivo if linha.strip()]
    if not 0 < argumentos.bloco < len(blocos):
        raise SystemExit(f"a cadeia tem blocos 1..{len(blocos) - 1}")
    alvo = blocos[argumentos.bloco]
    if not alvo["transacoes"]:
        raise SystemExit("o bloco escolhido não tem transações")

    tx = alvo["transacoes"][0]
    antes = tx["dados"].get("valor")
    tx["dados"]["valor"] = argumentos.valor
    print(f"bloco {argumentos.bloco}, transação {tx['id'][:16]}...: "
          f"valor {antes} -> {argumentos.valor}")
    if argumentos.recalcular:
        alvo["hash"] = modulo_bloco.calcular_hash(alvo)
        print("hash do bloco reescrito (as assinaturas do quórum NÃO podem "
              "ser forjadas — a fraude continua detectável)")

    with open(argumentos.arquivo, "w", encoding="utf-8") as arquivo:
        for b in blocos:
            arquivo.write(json.dumps(b, ensure_ascii=False) + "\n")
    print("histórico local adulterado. Suba o nó e observe a rede rejeitá-lo.")


if __name__ == "__main__":
    principal()
