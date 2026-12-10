// Verificação INDEPENDENTE da cadeia, no navegador do auditor.
//
// A serialização canônica e o SHA-256 replicam exatamente o que os nós
// fazem (ledger/transacao.py e ledger/bloco.py): chaves ordenadas, sem
// espaços. Assim o auditor NÃO precisa confiar no nó que respondeu: ele
// recalcula cada hash e cada elo da corrente localmente.

const CAMPOS_HASH = ["indice", "anterior", "timestamp", "proponente",
  "transacoes", "config"];
const CAMPOS_TX = ["tipo", "autor", "nonce", "dados", "timestamp"];

export function canonico(valor) {
  if (valor === null || valor === undefined) return "null";
  if (typeof valor !== "object") return JSON.stringify(valor);
  if (Array.isArray(valor)) {
    return "[" + valor.map(canonico).join(",") + "]";
  }
  const chaves = Object.keys(valor).sort();
  return "{" + chaves.map(
    (c) => JSON.stringify(c) + ":" + canonico(valor[c])).join(",") + "}";
}

export async function sha256Hex(texto) {
  const dados = new TextEncoder().encode(texto);
  const resumo = await crypto.subtle.digest("SHA-256", dados);
  return [...new Uint8Array(resumo)]
    .map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function hashDoBloco(bloco) {
  const conteudo = {};
  for (const campo of CAMPOS_HASH) {
    conteudo[campo] = bloco[campo] === undefined ? null : bloco[campo];
  }
  return sha256Hex(canonico(conteudo));
}

export async function hashDaTransacao(tx) {
  const conteudo = {};
  for (const campo of CAMPOS_TX) {
    conteudo[campo] = tx[campo] === undefined ? null : tx[campo];
  }
  return sha256Hex(canonico(conteudo));
}

// Verifica a cadeia inteira: hash de cada bloco, elo com o anterior, id de
// cada transação e contagem de assinaturas de validadores. Devolve um laudo
// por bloco: { indice, ok, problemas: [...] }.
export async function verificarCadeia(blocos) {
  const laudos = [];
  if (!blocos.length) return laudos;
  const config = blocos[0].config || {};
  const quorum = (config.regras || {}).quorum || 0;
  const validadores = Object.keys(config.validadores || {});
  for (let i = 0; i < blocos.length; i++) {
    const bloco = blocos[i];
    const problemas = [];
    const hash = await hashDoBloco(bloco);
    if (hash !== bloco.hash) {
      problemas.push("conteúdo não corresponde ao hash gravado (bloco editado)");
    }
    if (i > 0) {
      if (bloco.anterior !== blocos[i - 1].hash) {
        problemas.push("não encadeia com o hash do bloco anterior");
      }
      const assinantes = Object.keys(bloco.assinaturas || {})
        .filter((e) => validadores.includes(e));
      if (assinantes.length < quorum) {
        problemas.push(`assinaturas de validadores insuficientes `
          + `(${assinantes.length}/${quorum})`);
      }
      for (const tx of bloco.transacoes || []) {
        const idTx = await hashDaTransacao(tx);
        if (idTx !== tx.id) {
          problemas.push(`transação ${String(tx.id).slice(0, 12)}… com id adulterado`);
        }
      }
    }
    laudos.push({ indice: bloco.indice, ok: problemas.length === 0, problemas });
  }
  return laudos;
}
