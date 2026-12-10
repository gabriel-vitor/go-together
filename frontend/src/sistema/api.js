// O frontend fala o MESMO protocolo dos clientes de terminal (as mesmas
// operações e campos), transportado por HTTP: POST /cliente/op no servidor
// da empresa escolhida. A sessão é um token devolvido no login.

import { montarTx } from "./carteira.js";

export async function op(urlEmpresa, mensagem, token) {
  const resposta = await fetch(urlEmpresa.replace(/\/$/, "") + "/cliente/op", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(token ? { ...mensagem, token } : mensagem),
  });
  const corpo = await resposta.json();
  if (corpo.status !== "ok") {
    throw new Error(corpo.erro || "erro desconhecido");
  }
  return corpo.dados;
}

export function empresasPadrao() {
  const maquina = window.location.hostname || "localhost";
  return [
    { nome: "vaijunto", url: `http://${maquina}:8000` },
    { nome: "expresso", url: `http://${maquina}:8001` },
    { nome: "rotasul", url: `http://${maquina}:8002` },
  ];
}

// Monta, assina NO NAVEGADOR e envia uma transação do ledger; acompanha a
// situação até confirmar ou ser rejeitada.
export async function transacaoLedger(url, token, carteira, tipo, dados) {
  const conta = await op(url, { op: "ledger_conta" }, token);
  const tx = await montarTx(carteira, tipo, dados, conta.nonce_proximo);
  let situacao = await op(url, { op: "ledger_tx", tx }, token);
  for (let i = 0; i < 24 && situacao.estado === "pendente"; i++) {
    await new Promise((r) => setTimeout(r, 500));
    situacao = await op(url, { op: "ledger_situacao", tx_id: tx.id }, token);
  }
  return situacao;
}
