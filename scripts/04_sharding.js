// IGARAPE - 04_sharding.js
// Estrategia de distribuicao (secao 5.3 do documento).
//
// NAO roda no MongoDB local de um no so: sharding exige um cluster fragmentado
// (config server, shards e mongos). Conecte no mongos:
//   mongosh "mongodb://<host-do-mongos>:27017" scripts/04_sharding.js

db = db.getSiblingDB("igarape");

// Fragmentacao horizontal de mensagens pelo identificador da conversa.
// A chave nao pode ser { conversa_id: "hashed", ts: 1 }: o indice unico
// ux_msg_client { conversa_id, client_msg_id } nao a contem como prefixo.
sh.enableSharding("igarape");

// Obrigatorio quando a colecao ja tem dados.
db.mensagens.createIndex({ conversa_id: "hashed" }, { name: "ix_msg_shard" });

sh.shardCollection("igarape.mensagens", { conversa_id: "hashed" });

sh.status();

// Replicacao: cada shard e um replica set de tres nos. Executar uma vez,
// conectado a um dos nos do shard (nao ao mongos):
//
// rs.initiate({
//   _id: "rs-igarape",
//   members: [
//     { _id: 0, host: "mongo-a:27017", priority: 2 },
//     { _id: 1, host: "mongo-b:27017", priority: 1 },
//     { _id: 2, host: "mongo-c:27017", priority: 1 }
//   ]
// });
//
// A aplicacao grava com writeConcern { w: 1 } (replicacao assincrona).
