# IGARAPÉ — app de mensagens diretas

Prova de conceito do Projeto Final de **Sistemas de Banco de Dados II** (Prof. Dr. Edson Silva),
Tema 4, curso de Sistemas de Informação — ICET/UFAM.

Equipe: Gustavo Pinheiro de Souza, Kaio Sobral Moreira e Marcelo Barros da Silva.

Aplicação web de mensagens com persistência em **MongoDB**, cobrindo os requisitos do tema:
mensagens de tipos variados na mesma coleção (RF01), conversas em grupo em tempo real (RF02),
reações com contador (RF03), mídia fora do banco (RN01), "apagar para todos" em até 15 minutos
(RN02) e status de leitura assíncrono (RN03).

---

## 1. O jeito mais fácil de rodar: Docker

Você precisa apenas do **Docker Desktop** instalado e aberto
(<https://www.docker.com/products/docker-desktop/>). Nada de Python, nada de MongoDB.

Abra o terminal **dentro da pasta do projeto** (a pasta que tem o arquivo
`docker-compose.yml`) e rode:

```bash
docker compose up --build
```

Na primeira vez isso baixa o MongoDB e monta a aplicação, o que leva alguns minutos.
Está pronto quando aparecer no terminal:

```
igarape-app  | [seed] 3 usuarios, 2 conversas e 121 mensagens.
igarape-app  | [worker] consumidor de status iniciado
igarape-app  |  * Running on http://0.0.0.0:5000
```

Agora abra no navegador: **<http://localhost:5000>**

Para parar: `Ctrl + C` no terminal.
Para parar e apagar os dados: `docker compose down -v`.

> **Se `docker compose` não for reconhecido**, seu Docker é mais antigo: use
> `docker-compose up --build` (com hífen).

---

## 2. Primeiros passos na interface

1. A tela de entrada lista três usuários. Clique em **Ana Castro**.
2. Você cai na lista de conversas (consulta **Q2**). Abra **Turma ES 2026**.
3. Para ver a entrega em tempo real, abra uma **segunda janela anônima**
   (`Ctrl + Shift + N`) em <http://localhost:5000> e entre como **Bruno Lima**.
   Coloque as duas janelas lado a lado.
4. Envie uma mensagem de uma janela: ela aparece na outra na hora (**RF02**).

> Se o banco foi criado por uma versão anterior, recrie os dados (`docker compose down -v`)
> para que a prévia das conversas da carga inicial acompanhe as exclusões.

Para criar um grupo (**RF02**), clique em **＋ Novo grupo** acima da lista de conversas.

---

## 3. Roteiro da demonstração ao vivo

Esta é a sequência que cobre todos os requisitos na frente do professor.

| # | O que fazer | O que isso demonstra |
|---|---|---|
| 1 | Enviar uma mensagem de texto com as duas janelas abertas | RF01 e RF02: entrega em tempo real por WebSocket |
| 2 | Clicar no clipe (📎), escolher **Imagem** e enviar | RF01: outro formato na **mesma coleção**, sem migração de esquema |
| 3 | Mandar um áudio e uma localização | RF01: `conteudo` muda de forma a cada tipo |
| 4 | Clicar em **Mídias**, no topo da conversa | Q3 e **RN01**: a coluna "Metadados no documento" mostra que o banco guarda só URL, tamanho e duração — o arquivo está fora dele |
| 5 | Clicar no **＋** sob uma mensagem e escolher um emoji. Clicar **de novo no mesmo emoji** | RF03: o contador vai a 1 e volta a 0; `$addToSet` impede que a mesma pessoa conte duas vezes |
| 6 | Numa mensagem que você acabou de enviar, clicar **Apagar para todos** e recarregar a página | RN02: dentro dos 15 minutos, apaga e aparece "Esta mensagem foi apagada". Se era a última, a prévia na lista vira "Mensagem apagada" |
| 7 | Rolar para cima, clicar **Carregar mensagens anteriores** e, numa mensagem antiga, clicar **Apagar para mim** | RN02: depois de 15 minutos **Apagar para todos** nem aparece (pela API, o servidor recusa: a regra é condição do `updateOne`, com o relógio do servidor). A exclusão local grava o usuário em `oculta_para` com `$addToSet`: a mensagem some só para ele, no chat, nas mídias e na prévia |
| 8 | Abrir **Teste de reenvio** e clicar **Enviar duas vezes** | RNF07: a segunda gravação é recusada pelo índice único `ux_msg_client`. Nada é duplicado |
| 9 | Entrar como **Bruno Lima** numa janela e deixar a do **Caio Souza** fechada. Bruno envia na conversa com Caio: ✓ (enviada). Caio entra e fica só na lista de conversas: ✓✓ (entregue). Caio abre a conversa: ✓✓ em destaque (lida) | RN03: o status é gravado por um *worker* separado, sem bloquear a interface. Em grupo, "Lida" só aparece quando **todos** os outros participantes leram |
| 10 | Abrir **Diagnóstico**, no menu de cima | Seção 4.4: Q1 a Q5 rodando com `explain("executionStats")`, cada uma com **IXSCAN** e o índice usado |

A tela de **Diagnóstico** é a que mais pesa na nota de "Integração NoSQL": ela prova,
ao vivo, que as consultas usam os índices projetados e não varrem a coleção.

---

## 4. Ver os dados por dentro (opcional, mas rende na defesa)

### Pelo MongoDB Compass

Baixe o Compass (<https://www.mongodb.com/products/tools/compass>) e conecte em:

```
mongodb://localhost:27017/?directConnection=true
```

Banco `igarape`, coleções `usuarios`, `conversas` e `mensagens`. Abra `mensagens` e role:
dá para mostrar, lado a lado, um documento de texto, um de áudio e um de localização,
todos na mesma coleção com campos diferentes.

### Pelo terminal, rodando os scripts

Com a aplicação de pé, em **outro terminal**:

```bash
# Índices (seção 4.4)
docker compose exec mongo mongosh "mongodb://localhost:27017/?directConnection=true" --file /scripts/01_init.js
```

Os scripts estão na pasta `scripts/` do projeto. Para rodá-los de fora do container,
tendo o `mongosh` instalado na sua máquina:

```bash
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/01_init.js
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/02_seed.js
mongosh "mongodb://localhost:27017/?directConnection=true" scripts/03_consultas.js
```

O `03_consultas.js` é o mais interessante: executa Q1 a Q5, testa o reenvio duplicado,
as reações, a janela de 15 minutos e imprime o plano de execução de cada consulta.

> Atenção: `02_seed.js` **apaga e recria** os dados. Rode-o só se quiser voltar ao estado inicial.

---

## 5. Rodar sem Docker (caminho alternativo)

Só use este caminho se o Docker não funcionar na sua máquina.

Você vai precisar de **Python 3.11+** e de um **MongoDB** rodando localmente.

```bash
# 1. instalar as dependências
pip install -r requirements.txt

# 2. apontar para o seu MongoDB e escolher a pasta de mídia
#    (Linux/macOS)
export MONGO_URL="mongodb://localhost:27017/?directConnection=true"
export PASTA_MIDIA="./dados-midia"
#    (Windows PowerShell)
#    $env:MONGO_URL="mongodb://localhost:27017/?directConnection=true"
#    $env:PASTA_MIDIA=".\dados-midia"

# 3. subir a aplicação
python -m app.app
```

Abra <http://localhost:5000>.

A aplicação grava com `writeConcern: { w: 1 }` (**replicação assíncrona**): o nó primário
confirma a escrita e as réplicas a recebem depois. Prioriza velocidade; em troca, uma
escrita confirmada pode ser perdida se o primário cair antes de replicá-la.

---

## 6. Se algo der errado

| Sintoma | O que fazer |
|---|---|
| `port is already allocated` na porta 5000 ou 27017 | Algo já usa a porta. Pare o outro programa, ou troque `"5000:5000"` por `"5001:5000"` no `docker-compose.yml` e use <http://localhost:5001> |
| A página abre, mas aparece "Tempo real indisponível (Socket.IO não carregou)" | O navegador não conseguiu baixar a biblioteca do CDN. O chat **continua funcionando**, atualizando a cada 3 segundos. Para o tempo real, confira a conexão com a internet |
| O terminal fica repetindo `MongoDB ainda nao respondeu` | Normal nos primeiros segundos. Se passar de um minuto, rode `docker compose down -v` e `docker compose up --build` de novo |
| A tela de Diagnóstico mostra erro no explain | Confirme que o MongoDB subiu como replica set: `docker compose logs mongo \| tail` |
| Quero recomeçar do zero | `docker compose down -v && docker compose up --build` |

---

## 7. Onde está cada coisa

```
igarape/
├── docker-compose.yml     # sobe MongoDB + aplicação com um comando
├── Dockerfile             # imagem da aplicação
├── requirements.txt       # dependências Python
├── app/
│   ├── db.py              # TODAS as consultas e operações do banco (Q1–Q5, RN01–RN03)
│   ├── app.py             # rotas HTTP e canal WebSocket
│   ├── worker.py          # worker assíncrono de status (RN03)
│   ├── seed.py            # carga inicial
│   ├── templates/         # telas
│   └── static/            # chat.js, entregas.js e estilo.css
└── scripts/
    ├── 01_init.js         # coleções, validador e índices
    ├── 02_seed.js         # carga inicial em mongosh
    └── 03_consultas.js    # Q1–Q5 com explain, reenvio, reações e RN02
```

O arquivo que o professor mais vai querer ver é **`app/db.py`**: cada função traz, no
comentário, o requisito que atende e a consulta correspondente do documento.

---

## 8. Diferenças entre esta PoC e a arquitetura do documento

Foram simplificações deliberadas, para que tudo suba com um comando. Vale citá-las na defesa.

| No documento | Nesta PoC | Por quê |
|---|---|---|
| Armazenamento de objetos (MinIO/S3) | Pasta em disco servida pela aplicação | A RN01 continua cumprida: o arquivo fica **fora** do banco e o documento guarda só URL e metadados. Muda o destino do arquivo, não a modelagem |
| Fila Redis + processo *worker* separado | Fila em memória + *thread* separada | A RN03 continua cumprida: o envio não espera a gravação do status. Evita um container a mais |
| *Replica set* de três nós | *Replica set* de um nó | Com um nó não há réplica para receber os dados. Para demonstrar a replicação assíncrona e a eleição de primário seriam necessários três nós |
| Fragmentação (*sharding*) por `conversa_id` | Não ativada | Os comandos estão documentados na seção 5.3. Um cluster fragmentado exigiria *config servers* e `mongos`, sem ganho didático neste volume |
| Frontend como PWA | Página web simples | Mesma interface, sem *service worker* nem instalação |
