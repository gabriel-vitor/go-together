import { useState } from "react";

import { empresasPadrao, op } from "./api.js";
import { carregar, carregarOuCriar } from "./carteira.js";

export default function Acesso({ aoEntrar }) {
  const [empresas] = useState(empresasPadrao);
  const [indice, setIndice] = useState(0);
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  async function entrar(registrar) {
    setErro(""); setAviso("");
    const empresa = empresas[indice];
    try {
      let carteira;
      if (registrar) {
        // A carteira nasce AQUI no navegador; só o endereço vai ao servidor.
        carteira = carregarOuCriar(usuario.trim(), empresa.nome);
        const resposta = await op(empresa.url, {
          op: "registrar", usuario: usuario.trim(), senha,
          endereco: carteira.endereco,
        });
        if (resposta.aviso) setAviso(resposta.aviso);
      }
      const dados = await op(empresa.url, {
        op: "login", usuario: usuario.trim(), senha,
      });
      carteira = carregar(usuario.trim(), empresa.nome);
      if (!carteira) {
        setAviso("carteira não encontrada neste navegador: operações "
          + "financeiras indisponíveis (a chave privada não existe em outro lugar)");
      }
      aoEntrar({
        url: empresa.url, empresa: empresa.nome,
        usuario: dados.usuario, token: dados.token, carteira,
      });
    } catch (exc) {
      setErro(String(exc.message || exc));
    }
  }

  return (
    <section className="acesso">
      <h2>Acesso</h2>
      <p className="sub">
        Cada usuário opera pela interface da própria empresa. No registro, a
        carteira (par de chaves Ed25519) é criada <b>neste navegador</b>.
      </p>
      <div className="formulario">
        <label>Empresa
          <select value={indice} onChange={(e) => setIndice(Number(e.target.value))}>
            {empresas.map((em, i) => (
              <option key={em.nome} value={i}>{em.nome} — {em.url}</option>
            ))}
          </select>
        </label>
        <label>Usuário
          <input value={usuario} onChange={(e) => setUsuario(e.target.value)} />
        </label>
        <label>Senha
          <input type="password" value={senha}
            onChange={(e) => setSenha(e.target.value)} />
        </label>
        <div className="linha-nos">
          <button onClick={() => entrar(false)}>Entrar</button>
          <button className="secundario" onClick={() => entrar(true)}>
            Registrar (cria a carteira)
          </button>
        </div>
        {erro && <p className="consenso-nao">{erro}</p>}
        {aviso && <p className="alerta">{aviso}</p>}
      </div>
    </section>
  );
}
