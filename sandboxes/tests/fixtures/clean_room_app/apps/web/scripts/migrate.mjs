// Stand-in for the project's migration runner: succeeds only when the database in DATABASE_URL accepts a connection.
import net from "node:net";

const url = new URL(process.env.DATABASE_URL ?? "postgres://localhost:5432/app");
const socket = net.connect({ host: url.hostname, port: Number(url.port || 5432), timeout: 5000 });
socket.on("connect", () => {
  console.log("migrations applied");
  socket.end();
});
socket.on("error", (error) => {
  console.error(`cannot reach the database at ${url.hostname}:${url.port}: ${error.code}`);
  process.exit(1);
});
socket.on("timeout", () => {
  console.error("database connection timed out");
  process.exit(1);
});
