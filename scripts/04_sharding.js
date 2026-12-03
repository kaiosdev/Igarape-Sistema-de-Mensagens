// Precisa de um cluster com mongos.
// mongosh "mongodb://<mongos>:27017" --file scripts/04_sharding.js

db = db.getSiblingDB("igarape");

sh.enableSharding("igarape");
db.mensagens.createIndex({ conversa_id: "hashed" }, { name: "ix_msg_shard" });
sh.shardCollection("igarape.mensagens", { conversa_id: "hashed" });
sh.status();

// Replica set de cada shard (rodar em um dos nos):
// rs.initiate({
//   _id: "rs-igarape",
//   members: [
//     { _id: 0, host: "mongo-a:27017", priority: 2 },
//     { _id: 1, host: "mongo-b:27017", priority: 1 },
//     { _id: 2, host: "mongo-c:27017", priority: 1 }
//   ]
// });
