# IGARAPÉ — app de mensagens diretas

Prova de conceito do Projeto Final de **Sistemas de Banco de Dados II**
(Prof. Dr. Edson de Araújo Silva), Tema 4, curso de Sistemas de Informação — ICET/UFAM.

Equipe: Gustavo Pinheiro de Souza, Kaio Sobral Moreira e Marcelo Barros da Silva.

Aplicação web de mensagens em **Python (Flask + Flask-SocketIO)** com persistência em
**MongoDB**. O documento do projeto está em
[docs/IGARAPE-AV3-SBDII.pdf](docs/IGARAPE-AV3-SBDII.pdf).

## Requisitos do tema

| Requisito | Como é atendido |
|---|---|
| RF01 | Texto, imagem, áudio, documento e localização na mesma coleção `mensagens`, com `conteudo` variável |
| RF02 | Criação de grupos e entrega em tempo real por WebSocket |
| RF03 | Adicionar e remover reações, com contador derivado do array |
| RN01 | O arquivo fica fora do banco; o documento guarda URL e metadados. Na PoC, o armazenamento é uma pasta local, e não um serviço em nuvem |
| RN02 | "Apagar para todos" só até 15 minutos; "Apagar para mim" a qualquer momento |
| RN03 | Status enviada, entregue e lida, gravados por um worker assíncrono |

---

## 1. Como rodar (MongoDB local)

Você precisa de:

- **Python 3.11+**
- **MongoDB Community Server** rodando na porta 27017
  (<https://www.mongodb.com/try/download/community>); o Compass pode ser instalado junto
- conexão com a internet (Socket.IO, mapa e fontes vêm de CDN)

No PowerShell, **dentro da pasta do projeto**:

```powershell
# só na primeira vez
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# toda vez
$env:MONGO_URL="mongodb://localhost:27017/?directConnection=true"
$env:PASTA_MIDIA=".\dados-midia"
.\.venv\Scripts\python.exe -m app.app
```

Linux ou macOS:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
MONGO_URL="mongodb://localhost:27017/?directConnection=true" PASTA_MIDIA="./dados-midia" \
  .venv/bin/python -m app.app
```

Abra <http://localhost:5000>. Para parar: `Ctrl + C`.

Na primeira execução a aplicação cria os índices, o validador e a carga inicial
(4 usuários, 2 conversas e 121 mensagens). Se o banco já tem mensagens, nada é apagado.
Para recomeçar do zero, apague o banco `igarape` no Compass e suba a aplicação de novo.

### Alternativa opcional: Docker

```bash
docker compose up --build        # sobe MongoDB e aplicação
docker compose down -v           # para e apaga os dados
```

O Docker usa um *replica set* de um nó com MongoDB 8.0. Não é necessário para a
demonstração.

---

## 2. Primeiros passos

1. Na tela de entrada, escolha **Edson Silva (Adm)**. Os outros usuários são
   **Gustavo Souza**, **Marcelo Barros** e **Kaio Sobral**. Não há senha.
2. Abra o grupo **Turma SI 2026**.
3. Abra uma janela anônima (`Ctrl + Shift + N`), entre como **Gustavo Souza** e coloque
   as duas lado a lado.
4. Para criar um grupo, use **＋ Novo grupo** acima da lista de conversas.

### Usar um celular na demonstração

O computador e o celular precisam estar na mesma rede (o roteador do próprio celular
serve; redes de faculdade às vezes bloqueiam a conexão entre aparelhos).

1. Libere a porta, uma única vez, em um PowerShell **como administrador**:
   ```powershell
   New-NetFirewallRule -DisplayName "Igarape 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow
   ```
2. Descubra o IP do computador com `ipconfig` (campo *Endereço IPv4*).
3. No celular, abra `http://IP-DO-COMPUTADOR:5000` e entre com outro usuário.

Por HTTP, o navegador do celular não libera o GPS: na localização, toque no mapa para
escolher o ponto. Depois da apresentação, remova a regra com
`Remove-NetFirewallRule -DisplayName "Igarape 5000"`.

---

## 3. Roteiro da demonstração

| # | O que fazer | O que demonstra |
|---|---|---|
| 1 | Com duas janelas abertas, enviar um texto | RF01 e RF02: tempo real |
| 2 | Criar um grupo e enviar a primeira mensagem | RF02: criação de grupo e entrega a vários |
| 3 | Pelo clipe, enviar imagem, áudio e documento | RF01: outros formatos na mesma coleção |
| 4 | Enviar uma localização (**Usar minha localização** ou toque no mapa) | RF01: `conteudo` muda conforme o tipo |
| 5 | Clicar em **Mídias** | Q3 e RN01: o banco guarda só URL e metadados |
| 6 | Reagir pelo **＋** e clicar de novo no mesmo emoji | RF03: contador sobe e volta |
| 7 | Em mensagem recente, **Apagar para todos** | RN02: dentro dos 15 minutos |
| 8 | **Carregar mensagens anteriores** e **Apagar para mim** em uma antiga | RN02: fora do prazo só resta a exclusão local (`oculta_para`) |
| 9 | **Teste de reenvio** e **Enviar duas vezes** | RNF07: o índice único `ux_msg_client` impede duplicar |
| 10 | Gustavo envia para Marcelo: ✓. Marcelo entra e fica na lista: ✓✓. Abre a conversa: ✓✓ em destaque | RN03: enviada, entregue e lida |
| 11 | Abrir **Diagnóstico** | Q1 a Q5 com `explain`, mostrando o índice usado |

Em grupo, a mensagem só aparece como lida quando todos os outros participantes leram.

---

## 4. Ver o banco por dentro

**Compass:** conecte em `mongodb://localhost:27017/?directConnection=true`, abra o banco
`igarape` e a coleção `mensagens`. Há documentos de texto, áudio e localização lado a
lado, com campos diferentes. Use **Refresh** para ver o que acabou de ser enviado.

**Scripts:** precisam do `mongosh` (`winget install MongoDB.Shell`).

```bash
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/01_init.js       # validador e índices
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/02_seed.js       # APAGA e recria os dados
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/03_consultas.js  # Q1–Q5, reenvio, reações, RN02
```

`04_sharding.js` é a estratégia de fragmentação (seção 5.3) e **não** roda em um nó
único: exige um cluster com `mongos`.

---

## 5. Distribuição

A aplicação grava com `writeConcern: { w: 1 }` (**replicação assíncrona**): o primário
confirma a escrita e as réplicas a recebem depois. Ganha-se velocidade; em troca, uma
escrita confirmada pode ser perdida se o primário cair antes de replicá-la.

A chave de fragmentação é `{ conversa_id: "hashed" }`. Uma chave composta com `ts` é
recusada por causa do índice único `{ conversa_id, client_msg_id }`.

Com um nó só não há réplica, então replicação, eleição de primário e distribuição entre
vários shards são **projeto**, e não algo demonstrado.

---

## 6. Diferenças entre a PoC e a arquitetura projetada

| Projetado | Na PoC |
|---|---|
| PWA em React | Páginas Flask com HTML, CSS e JavaScript |
| MinIO ou S3 | Pasta `dados-midia/` servida pela aplicação |
| Fila Redis e worker separado | Fila em memória e *thread* |
| Cluster fragmentado, três nós por shard | Um nó |
| Leitura em secundários (Q2, Q3) | Leitura no primário |
| Cadastro e autenticação | Escolha de um usuário de demonstração |
| Administração de grupo (remover, renomear, apagar de outros) | Não implementada |

---

## 7. Se algo der errado

| Sintoma | O que fazer |
|---|---|
| `ServerSelectionTimeoutError` ou a aplicação não sobe | Verifique o serviço **MongoDB Server** em `services.msc` |
| Porta 5000 ocupada | `$env:PORT="5001"` antes de subir |
| "Tempo real indisponível" | Sem acesso ao CDN. O chat segue atualizando a cada 3 segundos |
| Mapa em branco | Sem internet |
| Celular não abre a página | Confira o IP, a regra de firewall e se os dois estão na mesma rede |

---

## 8. Onde está cada coisa

```
igarape/
├── app/
│   ├── db.py            # todas as operações do banco (Q1–Q5, RN01–RN03)
│   ├── app.py           # rotas HTTP e canal WebSocket
│   ├── worker.py        # worker assíncrono de status (RN03)
│   ├── seed.py          # carga inicial
│   ├── exemplos/        # mídias da carga inicial
│   ├── templates/       # telas (inclui grupo.html)
│   └── static/          # chat.js, entregas.js, estilo.css e logos
├── scripts/             # 01_init, 02_seed, 03_consultas, 04_sharding
├── docs/                # documento do projeto (PDF e DOCX)
├── requirements.txt
├── Dockerfile           # opcional
└── docker-compose.yml   # opcional
```

O arquivo principal para a defesa é **`app/db.py`**: cada função informa no comentário o
requisito que atende.
