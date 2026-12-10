// Carteira NO NAVEGADOR: o par de chaves do usuário é gerado e guardado
// aqui (localStorage) e a chave privada nunca sai do navegador — nem para o
// servidor da própria empresa. Toda transação é assinada aqui e viaja já
// assinada; o ledger confere a assinatura contra o endereço.

import { ed25519 } from "@noble/curves/ed25519";

import { canonico, sha256Hex } from "../verificacao.js";

const paraHex = (bytes) =>
  [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
const deHex = (hex) =>
  Uint8Array.from(hex.match(/.{2}/g).map((par) => parseInt(par, 16)));

const chaveLocal = (usuario, empresa) => `carteira:${usuario}@${empresa}`;

export function carregar(usuario, empresa) {
  const salva = localStorage.getItem(chaveLocal(usuario, empresa));
  return salva ? JSON.parse(salva) : null;
}

export function carregarOuCriar(usuario, empresa) {
  const existente = carregar(usuario, empresa);
  if (existente) return existente;
  const privada = paraHex(crypto.getRandomValues(new Uint8Array(32)));
  const endereco = paraHex(ed25519.getPublicKey(deHex(privada)));
  const carteira = { usuario, empresa, privada, endereco };
  localStorage.setItem(chaveLocal(usuario, empresa), JSON.stringify(carteira));
  return carteira;
}

export async function montarTx(carteira, tipo, dados, nonce) {
  const tx = {
    tipo, autor: carteira.endereco, nonce, dados,
    timestamp: Math.floor(Date.now() / 1000),
  };
  tx.id = await sha256Hex(canonico({
    tipo: tx.tipo, autor: tx.autor, nonce: tx.nonce,
    dados: tx.dados, timestamp: tx.timestamp,
  }));
  tx.assinatura = paraHex(ed25519.sign(deHex(tx.id), deHex(carteira.privada)));
  return tx;
}

export const centavos = (valor) => Math.round(Number(valor) * 100);

// Data/hora da viagem lida SEMPRE como UTC (igual ao comum/tempo.py do
// servidor): o mesmo "2026-12-20 08:00" vira o mesmo número em qualquer
// máquina, seja qual for o fuso do navegador ou do contêiner.
export function epochViagem(data, hora) {
  const [ano, mes, dia] = data.split("-").map(Number);
  const [hh, mm] = hora.split(":").map(Number);
  return Math.floor(Date.UTC(ano, mes - 1, dia, hh, mm) / 1000);
}
