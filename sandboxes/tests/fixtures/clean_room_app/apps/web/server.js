// Stand-in for the Next app: /api/health reports the database check the way the factory's db package does.
const http = require("node:http");
const net = require("node:net");

function databaseOk() {
  return new Promise((resolve) => {
    if (!process.env.DATABASE_URL) return resolve(undefined);
    const url = new URL(process.env.DATABASE_URL);
    const socket = net.connect({ host: url.hostname, port: Number(url.port || 5432), timeout: 2000 });
    socket.on("connect", () => { socket.end(); resolve("ok"); });
    socket.on("error", () => resolve("unavailable"));
    socket.on("timeout", () => { socket.destroy(); resolve("unavailable"); });
  });
}

http.createServer(async (request, response) => {
  if (request.url !== "/api/health") {
    response.writeHead(404).end();
    return;
  }
  const database = await databaseOk();
  const checks = database ? { database } : {};
  response.writeHead(200, { "content-type": "application/json" });
  response.end(JSON.stringify({ status: database === "unavailable" ? "degraded" : "ok", checks }));
}).listen(Number(process.env.PORT ?? 3000), process.env.HOSTNAME ?? "0.0.0.0");
