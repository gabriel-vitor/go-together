"""
API REST do nó do ledger (FastAPI, handlers síncronos em threadpool).

Duas audiências:
  * os OUTROS NÓS (gossip de transações, propostas/votos, blocos, sincronia);
  * os servidores das empresas e o auditor (submeter transações assinadas e
    CONSULTAR a cadeia/estado — é daqui que sai a auditoria independente).

CORS liberado para GETs/POSTs: o auditor (frontend) roda fora do nó e
consulta QUALQUER nó diretamente — auditoria não depende do servidor de
empresa nenhuma (requisito do barema).
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ledger.no import NoLedger


def criar_api(no: NoLedger) -> FastAPI:
    api = FastAPI(title=f"Nó do ledger — {no.empresa}", docs_url=None,
                  redoc_url=None)
    api.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["GET", "POST"], allow_headers=["*"])

    # ----------------------- consultas --------------------------------
    @api.get("/ping")
    def ping():
        return no.resumo()

    @api.get("/cadeia/resumo")
    def cadeia_resumo():
        return no.resumo()

    @api.get("/blocos")
    def blocos(desde: int = 0):
        return {"blocos": no.blocos_desde(desde)}

    @api.get("/transacoes/{tid}")
    def situacao(tid: str):
        return no.situacao_de(tid)

    @api.get("/contas/{endereco}")
    def conta(endereco: str):
        return no.conta(endereco)

    @api.get("/escrows/{itinerario}")
    def escrow(itinerario: str):
        registro = no.escrow_de(itinerario)
        if registro is None:
            return JSONResponse({"erro": "itinerário sem compromisso"},
                                status_code=404)
        return registro

    @api.get("/auditoria/estado")
    def estado():
        return no.estado_completo()

    # ----------------------- escrita ----------------------------------
    @api.post("/transacoes")
    async def transacoes(requisicao: Request, gossip: int = 0):
        tx = await requisicao.json()
        resultado = no.submeter(tx, origem_gossip=bool(gossip))
        codigo = 200 if resultado["estado"] != "rejeitada" else 422
        return JSONResponse(resultado, status_code=codigo)

    @api.post("/emitir")
    async def emitir(requisicao: Request):
        corpo = await requisicao.json()
        destino = corpo.get("destino") if isinstance(corpo, dict) else None
        if not isinstance(destino, str) or len(destino) != 64:
            return JSONResponse({"erro": "destino deve ser um endereço de 64 hex"},
                                status_code=422)
        return no.emitir(destino)

    # ----------------------- consenso (nó <-> nó) ----------------------
    @api.post("/propostas")
    async def propostas(requisicao: Request):
        bloco = await requisicao.json()
        assinatura, motivo = no.receber_proposta(bloco)
        if assinatura is None:
            return JSONResponse({"erro": motivo}, status_code=409)
        return {"assinatura": assinatura, "empresa": no.empresa}

    @api.post("/blocos")
    async def receber_bloco(requisicao: Request):
        bloco = await requisicao.json()
        resultado = no.receber_bloco(bloco)
        return JSONResponse(resultado,
                            status_code=200 if resultado.get("ok") else 409)

    return api
