import { useState } from "react";

import { corDaEmpresa, Girando, useToast } from "../ux.jsx";
import { empresasPadrao, op } from "./api.js";
import { carregar, carregarOuCriar } from "./carteira.js";

export default function Acesso({ aoEntrar }) {
  const [empresas] = useState(empresasPadrao);
  const [indice, setIndice] = useState(0);
  const [usuario, setUsuario] = useState("");
  const [senha, setSenha] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const avisar = useToast();

  async function entrar(registrar) {
    if (!usuario.trim() || !senha) {
      avisar("preencha usuário e senha", "alerta");
      return;
    }
    const empresa = empresas[indice];
    setOcupado(true);
    try {
      let carteira;
      if (registrar) {
        // A carteira nasce AQUI no navegador; só o endereço vai ao servidor.
        carteira = carregarOuCriar(usuario.trim(), empresa.nome);
        const resposta = await op(empresa.url, {
          op: "registrar", usuario: usuario.trim(), senha,
          endereco: carteira.endereco,
        });
        avisar("carteira criada neste navegador e usuário registrado — "
          + "500,00 VJC a caminho", "ok");
        if (resposta.aviso) avisar(resposta.aviso, "alerta");
      }
      const dados = await op(empresa.url, {
        op: "login", usuario: usuario.trim(), senha,
      });
      carteira = carregar(usuario.trim(), empresa.nome);
      if (!carteira) {
        avisar("carteira não encontrada neste navegador: operações "
          + "financeiras indisponíveis (a chave privada só existe onde "
          + "foi criada)", "alerta");
      }
      aoEntrar({
        url: empresa.url, empresa: empresa.nome,
        usuario: dados.usuario, token: dados.token, carteira,
      });
    } catch (exc) {
      avisar(String(exc.message || exc), "erro");
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="acesso">
      <div className="formulario">
        <div>
          <h1 style={{ fontSize: 19 }}>Acesso</h1>
          <p className="sub" style={{ margin: "4px 0 0" }}>
            Cada usuário opera pela interface da própria empresa. No registro,
            a carteira (par de chaves Ed25519) é criada <b>neste navegador</b> —
            a chave privada nunca é enviada a servidor nenhum.
          </p>
        </div>
        <div>
          <label className="campo" style={{ marginBottom: 6 }}>Empresa</label>
          <div className="empresas-escolha">
            {empresas.map((em, i) => (
              <button key={em.nome} type="button"
                className={"empresa-opcao" + (i === indice ? " escolhida" : "")}
                onClick={() => setIndice(i)}>
                <span className="cor"
                  style={{ background: corDaEmpresa(em.nome) }} />
                {em.nome}
              </button>
            ))}
          </div>
        </div>
        <label className="campo">Usuário
          <input value={usuario} autoFocus
            onChange={(e) => setUsuario(e.target.value)} />
        </label>
        <label className="campo">Senha
          <input type="password" value={senha}
            onKeyDown={(e) => e.key === "Enter" && entrar(false)}
            onChange={(e) => setSenha(e.target.value)} />
        </label>
        <div className="linha">
          <button onClick={() => entrar(false)} disabled={ocupado}>
            {ocupado ? <Girando /> : "Entrar"}
          </button>
          <button className="secundario" onClick={() => entrar(true)}
            disabled={ocupado}>
            Registrar (cria a carteira)
          </button>
        </div>
      </div>
    </section>
  );
}
