# IGARAPÉ

App de mensagens diretas feito para a disciplina Sistemas de Banco de Dados II (Tema 4),
do curso de Sistemas de Informação, ICET/UFAM. Professor: Dr. Edson de Araújo Silva.

Equipe: Gustavo Pinheiro de Souza, Kaio Sobral Moreira e Marcelo Barros da Silva.

Usamos Python (Flask e Flask-SocketIO) e MongoDB. O documento do projeto está em
[docs/IGARAPE-AV3-SBDII.pdf](docs/IGARAPE-AV3-SBDII.pdf).

## O que o sistema faz

- Conversas individuais e em grupo, em tempo real
- Mensagens de texto, imagem, áudio, documento e localização
- Reações
- Apagar para todos (até 15 minutos) ou só para mim
- Status de enviada, entregue e lida
- Cadastro, login e administração de grupo

## Como rodar

Precisa de Python 3.11 ou mais novo, MongoDB na porta 27017 e internet.

No PowerShell, dentro da pasta do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

$env:MONGO_URL="mongodb://localhost:27017/?directConnection=true"
$env:PASTA_MIDIA=".\dados-midia"
.\.venv\Scripts\python.exe -m app.app
```

Depois abra http://localhost:5000.

Na primeira vez o banco é preenchido com dados de teste. A senha dos usuários de teste é
1234. Para começar de novo, apague o banco `igarape` pelo Compass.

Também dá para usar Docker: `docker compose up --build`.

### Pelo celular

Com o celular na mesma rede do computador, libere a porta (PowerShell como administrador):

```powershell
New-NetFirewallRule -DisplayName "Igarape 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow
```

Veja o IP com `ipconfig` e abra `http://IP:5000` no celular. O GPS não funciona por HTTP,
então escolha o local tocando no mapa.

## Réplicas

Para subir três nós na própria máquina:

```powershell
.\.venv\Scripts\python.exe scripts\replicaset.py iniciar
$env:MONGO_URL="mongodb://127.0.0.1:27021,127.0.0.1:27022,127.0.0.1:27023/?replicaSet=igarape-local"
.\.venv\Scripts\python.exe -m app.app
```

Na tela Diagnóstico dá para derrubar o primário e ver a eleição. Para religar, rode
`replicaset.py iniciar` de novo; para desligar tudo, `replicaset.py parar`.

A gravação usa `w: 1` (replicação assíncrona). É mais rápido, mas uma mensagem confirmada
pode se perder se o primário cair antes de copiar.

## Mídia na nuvem

Sem configurar nada, os arquivos ficam em `dados-midia`. Para usar um serviço compatível
com S3, defina antes de rodar (não salvar as chaves no repositório):

```powershell
$env:S3_BUCKET="nome-do-bucket"
$env:S3_ENDPOINT="https://endereco-do-servico"   # na AWS não precisa
$env:S3_REGIAO="auto"                            # na AWS, ex. sa-east-1
$env:AWS_ACCESS_KEY_ID="..."
$env:AWS_SECRET_ACCESS_KEY="..."
```

## Scripts

Precisam do `mongosh`:

```bash
mongosh "mongodb://localhost:27017/?directConnection=true" --file scripts/01_init.js
mongosh "mongodb://localhost:27017/?directConnection=true" --file scripts/02_seed.js
mongosh "mongodb://localhost:27017/?directConnection=true" --file scripts/03_consultas.js
```

O `02_seed.js` apaga e recria os dados (reinicie o app depois). O `04_sharding.js` só roda
em um cluster com `mongos`.

## Pastas

```
app/        código (db.py tem as operações do banco)
scripts/    scripts do banco
docs/       documento do projeto
```

## Limitações

- A interface é feita com páginas Flask, e não com o PWA previsto no projeto
- A fila do status fica em memória, sem Redis
- Não há sharding rodando; os três nós ficam no mesmo computador
- Não há administrador do sistema, notificações nem recuperação de senha
