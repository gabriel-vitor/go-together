// Acesso aos nós do ledger. O auditor fala DIRETO com os nós (CORS liberado
// na API dos nós): auditar não depende do servidor de empresa nenhuma.

async function obter(url, rota, timeoutMs = 2500) {
  const controlador = new AbortController();
  const alarme = setTimeout(() => controlador.abort(), timeoutMs);
  try {
    const resposta = await fetch(url.replace(/\/$/, "") + rota, {
      signal: controlador.signal,
    });
    if (!resposta.ok) return null;
    return await resposta.json();
  } catch {
    return null;
  } finally {
    clearTimeout(alarme);
  }
}

export const resumoDoNo = (url) => obter(url, "/cadeia/resumo");
export const blocosDoNo = (url) => obter(url, "/blocos", 8000);
export const estadoDoNo = (url) => obter(url, "/auditoria/estado", 5000);
export const contaDoNo = (url, endereco) => obter(url, `/contas/${endereco}`);

export function nosPadrao() {
  const salvos = localStorage.getItem("auditor-nos");
  if (salvos) {
    try {
      const lista = JSON.parse(salvos);
      if (Array.isArray(lista) && lista.length) return lista;
    } catch { /* ignora */ }
  }
  const maquina = window.location.hostname || "localhost";
  return [9000, 9001, 9002].map((porta) => `http://${maquina}:${porta}`);
}

export function salvarNos(lista) {
  localStorage.setItem("auditor-nos", JSON.stringify(lista));
}

export const vjc = (centavos) =>
  (Number(centavos || 0) / 100).toFixed(2) + " VJC";

export const abreviar = (hex, n = 10) =>
  typeof hex === "string" && hex.length > n ? hex.slice(0, n) + "…" : hex;

// Momentos REAIS (timestamps de blocos): exibidos no fuso local.
export const quando = (epoch) =>
  new Date(Number(epoch) * 1000).toLocaleString("pt-BR");

// Data/hora de VIAGEM: gravada como UTC no ledger, exibida como UTC —
// o que se vê é exatamente o que o motorista publicou.
export const quandoViagem = (epoch) =>
  new Date(Number(epoch) * 1000).toLocaleString("pt-BR", { timeZone: "UTC" });
