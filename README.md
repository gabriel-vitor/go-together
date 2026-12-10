# VAIJUNTO — Consórcio de Caronas com Blockchain

Solução do **Problema 3** da disciplina TEC502 — Concorrência e Conectividade
(UEFS): o consórcio de caronas do Problema 2 ganha um **livro-razão (ledger)
distribuído implementado do zero** — uma blockchain permissionada operada
pelas próprias empresas — em que vivem a moeda digital do consórcio (VJC),
os pagamentos dos itinerários e a reputação pública dos usuários. Nenhuma
empresa guarda o dinheiro ou a conduta de ninguém: **a verdade é a cadeia**,
replicada, assinada e auditável por qualquer um.

> As versões anteriores estão preservadas nas tags
> [`problema-1`](../../tree/problema-1) (servidor central) e
> [`problema-2`](../../tree/problema-2) (consórcio com 2PC).

## Arquitetura

```
   passageiros/motoristas          frontend web (React)
    (TCP ou navegador)          Passageiro·Motorista·Auditor
            │                        │           │
     ┌──────▼──────────┐  /cliente/op│           │ auditoria direta nos nós
     │   servidor da   │◄────────────┘           │ (não passa pela empresa)
     │    empresa      │   REST 2PC              ▼
     │  (Problema 2)   │◄──────────► outras   ┌──────────────┐
     └──────┬──────────┘  empresas            │ nó do ledger │◄──► outros nós
            │ submete transações              │  (empresa)   │  blocos/votos/
            ▼ ASSINADAS pelos usuários        │ cadeia local │  gossip/sync
     ┌──────────────┐                         └──────────────┘
     │ nó do ledger │  um nó POR empresa: valida, vota e guarda
     │  da empresa  │  a CÓPIA COMPLETA da cadeia (sem BD: a
     └──────────────┘  própria blockchain é a persistência)
```

Cada empresa opera **dois processos**: o servidor do Problema 2 (TCP para os
próprios clientes + REST do consórcio para o 2PC de reservas) e o **nó
validador do ledger**. Os papéis não se misturam: o servidor cuida de
caronas e assentos; o nó cuida de dinheiro e reputação. O servidor é um mero
*relay* para o ledger — as transações chegam **assinadas pelos usuários** e
o nó só aceita o que as regras da rede validam.

**Plataforma: implementação própria** (não usamos Fabric/Besu/Ethereum).
Motivos: (i) o problema pede exatamente os mecanismos que um framework
esconderia — hash encadeado, assinatura, consenso, validação — e a
capacidade de *demonstrar a segurança* é parte da avaliação; (ii) uma rede
**permissionada** de 3 validadores conhecidos dispensa prova de trabalho e
toda a maquinaria de redes públicas; (iii) integra direto com o código do
Problema 2. A biblioteca `cryptography` entra só nas primitivas Ed25519
(uso liberado pelo enunciado); todo o resto do ledger são ~900 linhas
próprias no pacote [ledger/](ledger/).

**Tipo de rede: permissionada (consórcio).** Os validadores são os nós das
3 empresas, declarados no **bloco gênese** ([ledger/rede/genesis.json](ledger/rede/genesis.json)),
a "ata de fundação" que também fixa as regras acordadas: crédito inicial de
cadastro (500,00 VJC), prazo de cancelamento com devolução integral (12 h),
retenção do cancelamento tardio (30% por trecho) e **quórum de 2 assinaturas**
por bloco. Qualquer participante com o gênese valida a cadeia inteira sozinho.

## Como executar

### Consórcio completo em uma máquina (Docker)

```bash
docker compose up --build -d
```

Sobe 7 contêineres: as 3 empresas (`vaijunto` TCP 5000/REST 8000, `expresso`
5001/8001, `rotasul` 5002/8002), os 3 nós do ledger (`no-vaijunto` 9000,
`no-expresso` 9001, `no-rotasul` 9002) e o **frontend** em
<http://localhost:3000>.

**Frontend (recomendado para a demonstração):** abra <http://localhost:3000>.
Abas *Passageiro* e *Motorista* operam o sistema (registro cria a carteira
**no navegador**; buscar, reservar e pagar, concluir viagem, cancelar,
avaliar, denunciar, publicar caronas). A aba *Auditor* mostra os 3 nós, o
consenso, a cadeia inteira e **recalcula os hashes no próprio navegador**.

**Clientes de terminal** (os mesmos do P1/P2, agora com carteira):

```bash
docker compose run --rm -e VAIJUNTO_HOST=expresso passageiro
```

```bash
docker compose run --rm motorista
```

As carteiras dos clientes de terminal ficam no volume `./carteiras` da
máquina; as do frontend, no `localStorage` do navegador. **A chave privada
nunca é enviada a servidor nenhum.**

### Em máquinas distintas (laboratório)

Cada máquina sobe a(s) sua(s) empresa(s) com o nó, apontando as variáveis
para os IPs das outras. Exemplo com a `expresso` na máquina `10.0.0.42` e as
demais em `10.0.0.41`:

```bash
PARES_EXPRESSO="vaijunto=http://10.0.0.41:8000,rotasul=http://10.0.0.41:8002" \
LEDGER_EXPRESSO_PARES="vaijunto=http://10.0.0.41:9000,rotasul=http://10.0.0.41:9002" \
NO_EXPRESSO="http://no-expresso:9000" \
docker compose up -d expresso no-expresso
```

Libere as portas TCP 5000-5002, 8000-8002 e 9000-9002 no firewall. O gênese
e as chaves dos nós acompanham o repositório (ver *Limitações*), então todas
as máquinas nascem na mesma rede.

## Os conceitos que sustentam a segurança

### Identidade e assinatura (quem fez o quê)

Cada usuário tem um par de chaves **Ed25519** gerado no cliente
([cliente/carteira.py](cliente/carteira.py), ou no navegador em
[frontend/src/sistema/carteira.js](frontend/src/sistema/carteira.js)). O
**endereço do usuário é a própria chave pública** (64 hex). Toda transação é
o hash SHA-256 do seu conteúdo canônico, assinado pela chave privada do
autor ([ledger/transacao.py](ledger/transacao.py)); qualquer nó verifica a
autoria sem segredo compartilhado. Por isso ninguém gasta créditos alheios,
reserva em nome de outro nem avalia se passando por quem não viajou: a
operação sem a assinatura correta é rejeitada por **todos** os nós. Um
`nonce` sequencial por autor impede o *replay* de transações antigas.

### Moeda digital e gasto duplo

A moeda (VJC, em centavos inteiros) **nasce apenas no cadastro**: o nó
validador da empresa emite 500,00 VJC, uma única vez por endereço — regra do
gênese, conferida por todos ([ledger/estado_ledger.py](ledger/estado_ledger.py)).
Os **saldos são contas derivadas**: nenhum lugar guarda "o saldo de X" como
verdade; todo nó reaplica as transações da cadeia e chega aos mesmos
números. O gasto duplo morre duas vezes: o `nonce` barra a repetição da
mesma transação, e o saldo derivado barra duas transações gastando o mesmo
crédito — como a ordem dos blocos é única (consenso), todos os nós aceitam a
primeira e rejeitam a segunda. O teste de rede prova isso com duas
transferências do mesmo crédito submetidas simultaneamente a nós diferentes.

### Pagamento do itinerário (escrow casado com o 2PC)

Na confirmação da reserva, o passageiro assina um **compromisso**: os
créditos saem do seu saldo e ficam presos ao itinerário — nem dele, nem dos
motoristas. O coordenador do 2PC (Problema 2) **confere o compromisso contra
os dados autoritativos** devolvidos pelos donos das caronas no PREPARE
(preço, endereço do motorista, data — [consorcio/nucleo.py](consorcio/nucleo.py))
e só entrega a reserva com o pagamento **confirmado em bloco**; se o ledger
recusa (ex.: o saldo foi gasto numa reserva paralela), a reserva recém-criada
é desfeita por compensação. Assentos e dinheiro nunca divergem.

A **liberação** paga TODOS os motoristas (de quaisquer empresas) **na mesma
transação** — não existe estado em que parte recebeu e parte não. Libera o
passageiro ao concluir a viagem ou, passada a data, qualquer validador
(liberação automática: o motorista não fica refém).

### Cancelamento aplicado pela rede

As regras de devolução são **código que todo nó executa**
(`_aplicar_cancelamento` em [ledger/estado_ledger.py](ledger/estado_ledger.py)),
avaliadas contra o **tempo do bloco** (consensuado) — não contra o relógio
nem a boa vontade do servidor que recebeu o pedido. Antecedência ≥ 12 h:
devolução integral. Menos que isso: 30% de cada trecho vai ao motorista, o
resto volta, e o evento `cancelamento_tardio` entra **na mesma transação**
na reputação pública do passageiro.

### Reputação pública e permanente

Avaliações, ausências no embarque, cancelamentos tardios e denúncias são
transações vinculadas ao **endereço do usuário**, não à empresa. Mudar de
empresa não apaga nada (o endereço vai junto com a carteira), e **não existe
transação de apagar ou editar** — remover um registro exigiria reescrever a
cadeia, o que a imutabilidade impede. As regras garantem a legitimidade:
só avalia quem viajou (escrow liberado), só o motorista do trecho registra
ausência (e só após a data), autor e alvo precisam ser participantes do
itinerário.

### Consenso e disponibilidade

Consenso por **rodízio de proponente com quórum** ([ledger/no.py](ledger/no.py)):
o proponente da altura H é `sorted(empresas)[H % 3]`; ele junta as transações
válidas do mempool num bloco, assina e colhe votos — votar é revalidar TUDO
e assinar o hash. Com **2 assinaturas de validadores distintos** o bloco é
definitivo. Cada validador assina no máximo um bloco por altura, então dois
blocos diferentes jamais fecham quórum na mesma altura (**sem fork**). Se o
proponente da vez está fora do ar, a vez passa ao seguinte após 6 s — **a
rede opera com 2 dos 3 nós** (cai 1, nada para; caem 2, as escritas esperam,
e as consultas continuam). Nó que volta **sincroniza sozinho**: adota a
cadeia mais longa *que validar por inteiro*, nunca por confiança.

### Imutabilidade e adulteração (a demonstração da arguição)

Cada bloco carrega o hash do anterior e o seu próprio hash cobre todo o
conteúdo. Editar uma transação antiga invalida o hash do bloco; reescrever o
hash quebra o elo com o seguinte; reescrever a cadeia inteira esbarra nas
**assinaturas do quórum**, que o adulterador não consegue forjar (não tem as
chaves privadas das outras empresas). Não existe edição local que sobreviva.

Na prática ([ledger/cadeia.py](ledger/cadeia.py)): ao religar, o nó
**revalida a cadeia inteira do disco** — hashes, elos, quórum e cada
transação. Histórico adulterado é detectado, movido para quarentena
(`blocos.jsonl.adulterado-*`) e o nó **ressincroniza a cadeia honesta dos
pares, sem intervenção manual**. Para provocar na apresentação:

```bash
docker compose stop no-rotasul
python -m ledger.adulterar dados/no-rotasul/blocos.jsonl --bloco 1
docker compose start no-rotasul
```

(`--recalcular` mostra a variante "esperta", igualmente detectada). Os logs
do nó e o painel do Auditor mostram a detecção e a recuperação.

### Auditoria independente

Qualquer participante audita tudo **sem depender do servidor de nenhuma
empresa**: os nós servem a cadeia completa (`GET /blocos`) e o estado
derivado (`GET /auditoria/estado`, `GET /contas/{endereco}`,
`GET /escrows/{itinerario}`). A aba **Auditor** do frontend consome essas
rotas de qualquer nó e **recalcula no navegador** os hashes, os elos e o
quórum de cada bloco — a confiança vem da matemática, não de quem respondeu.
O histórico de um itinerário, de um saldo ou de um usuário é a sequência de
transações que o mencionam, legível bloco a bloco.

## Testes

```bash
python -m testes.teste_ledger          # núcleo (sem rede), ~5 s
```

Identidade/assinatura, emissão, **gasto duplo** (replay e saldo), escrow
tudo-ou-nada, liberação automática, cancelamento no prazo e tardio,
reputação (inclusive tentativas ilegítimas) e **três formas de adulteração**
detectadas (transação editada, hash reescrito, arquivo editado no disco).

```bash
python -m testes.teste_ledger_rede     # 3 nós REAIS (subprocessos), ~1 min
```

Convergência dos 3 nós, **gasto duplo em corrida** (mesmo crédito submetido
a dois nós ao mesmo tempo → exatamente UMA confirma), **queda e religada de
nó** (rede segue com 2/3; o que volta alcança sozinho) e **adulteração com
quarentena + ressincronização automática**. Não requer Docker.

```bash
python -m testes.teste_integracao      # empresa + nó reais, ~30 s
```

O caminho completo do dinheiro: registro/emissão → busca → reserva 2PC com
compromisso → **compromisso forjado recusado antes do COMMIT** → conclusão
pagando o motorista → avaliação → cancelamento com devolução.

```bash
python -m testes.teste_consorcio --empresa vaijunto=127.0.0.1:5000 \
  --empresa expresso=127.0.0.1:5001 --empresa rotasul=127.0.0.1:5002 --falhas
```

Os 4 cenários do Problema 2 (atomicidade, exclusão mútua, deadlock, injeção
de falha) continuam valendo para a camada de reservas.

**Simulador de carga** (semeia caronas, N passageiros por empresa, ciclo
buscar → reservar *pagando* → concluir/cancelar):

```bash
python -m simulador.simulador --tcp 127.0.0.1:5000 127.0.0.1:5001 127.0.0.2:5002 --passageiros 5 --duracao 30
```

## Emulação e demonstração

Um contêiner por processo (3 servidores + 3 nós + frontend), um ou mais por
máquina do laboratório (seção *Como executar*). Falhas são reais:
`docker compose stop no-expresso` derruba o nó (a rede segue com 2/3);
`stop expresso` derruba a empresa (busca parcial, como no P2); o script
`ledger.adulterar` forja o histórico de um nó parado para a demonstração de
imutabilidade. Nada disso exige intervenção manual na recuperação.

## Componentes

| Caminho | Papel |
|---|---|
| [ledger/](ledger/) | **A blockchain** (implementação própria): [chaves.py](ledger/chaves.py) identidade Ed25519 · [transacao.py](ledger/transacao.py) transações assinadas · [estado_ledger.py](ledger/estado_ledger.py) regras do consórcio e estado derivado · [bloco.py](ledger/bloco.py)/[cadeia.py](ledger/cadeia.py) blocos, quórum, persistência e detecção de adulteração · [no.py](ledger/no.py) consenso, gossip e sincronização · [rest_ledger.py](ledger/rest_ledger.py) API do nó · [gerar_rede.py](ledger/gerar_rede.py) gênese/chaves · [adulterar.py](ledger/adulterar.py) ferramenta da arguição |
| [ledger/rede/](ledger/rede/) | Gênese da rede e chaves dos validadores (ver *Limitações*) |
| [servidor/](servidor/) · [consorcio/](consorcio/) | O Problema 2 (TCP + 2PC + WAL + leases), agora integrado ao ledger: o coordenador confere e submete o compromisso de pagamento |
| [cliente/](cliente/) | Clientes de terminal com [carteira.py](cliente/carteira.py) (chaves locais) |
| [frontend/](frontend/) | Frontend React: Passageiro, Motorista e Auditor (verificação de hashes no navegador) |
| [testes/](testes/) · [simulador/](simulador/) | Suítes descritas acima |
| [docs/](docs/) | Especificações do P1/P2 (protocolo TCP, API REST do consórcio) |

**Dependências:** Python 3.10+ com `fastapi`, `uvicorn`, `requests` e
`cryptography` (`pip install -r requirements.txt`); Node 20 só para builds
do frontend (o Docker cuida disso). Blockchain, consenso e coordenação:
implementação própria, sem plataformas de ledger.

## Limitações e simplificações (assumidas e documentadas)

- **Chaves dos validadores no repositório**: para o laboratório, o gênese e
  as chaves dos 3 nós acompanham o código, permitindo subir a mesma rede em
  qualquer máquina. Num consórcio real, cada empresa geraria e guardaria a
  sua (HSM/cofre) e o gênese nasceria de uma cerimônia conjunta.
- **Quórum 2 de 3 tolera 1 falha por parada**; um validador *malicioso* não
  forja histórico (faltam-lhe as assinaturas alheias), mas conluio de 2
  empresas controlaria a rede — limite inerente a consórcios pequenos.
- **Timestamps dos blocos** vêm do proponente (tolerância de ±5 min nos
  votos); prazos de cancelamento herdam essa granularidade.
- Transações aguardando um `nonce` anterior que nunca chega expiram em 30 s
  (o autor recomeça com nonce novo) — escolha deliberada para autosserviço
  da fila, documentada em [ledger/no.py](ledger/no.py).
