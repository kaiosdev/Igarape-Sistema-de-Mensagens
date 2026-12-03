db = db.getSiblingDB("igarape");

["usuarios", "conversas", "mensagens"].forEach(function (nome) {
  if (!db.getCollectionNames().includes(nome)) {
    db.createCollection(nome);
    print("colecao criada: " + nome);
  }
});

// RNF03
db.runCommand({
  collMod: "mensagens",
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: ["conversa_id", "client_msg_id", "de", "ts", "tipo", "conteudo"],
      properties: {
        conversa_id:   { bsonType: "string" },
        client_msg_id: { bsonType: "string" },
        de:            { bsonType: "string" },
        ts:            { bsonType: "date" },
        tipo: { enum: ["texto", "imagem", "audio", "documento", "localizacao"] }
        // RF01
      }
    }
  },
  validationLevel: "moderate"
});

db.usuarios.createIndex({ telefone: 1 }, { unique: true, name: "ux_telefone" });

// Q2
db.conversas.createIndex(
  { "participantes.usuario_id": 1, "ultima_mensagem.ts": -1 },
  { name: "ix_conv_user_ts" }
);

// Q1
db.mensagens.createIndex({ conversa_id: 1, ts: -1 }, { name: "ix_msg_conv_ts" });

// Q4, RNF07
db.mensagens.createIndex(
  { conversa_id: 1, client_msg_id: 1 },
  { unique: true, name: "ux_msg_client" }
);

// Q3
db.mensagens.createIndex(
  { conversa_id: 1, tipo: 1, ts: -1 },
  { name: "ix_msg_conv_tipo_ts" }
);

print("indices de mensagens: " + db.mensagens.getIndexes().map(function (i) { return i.name; }));
print("indices de conversas: " + db.conversas.getIndexes().map(function (i) { return i.name; }));
