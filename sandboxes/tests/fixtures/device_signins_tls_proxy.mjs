import https from "node:https";
import http from "node:http";
import net from "node:net";
import fs from "node:fs";
import { pathToFileURL } from "node:url";
import { signer } from "../../sandbox/t3_device_client/transport.mjs";

async function main() {
  if (process.argv[2] === "proof") {
    const input = JSON.parse(fs.readFileSync(0, "utf8"));
    process.stdout.write(signer(input.identity).proof("POST", input.url));
    return;
  }
  const [key, cert, upstreamPort] = process.argv.slice(2);
  const server = https.createServer({ key: fs.readFileSync(key), cert: fs.readFileSync(cert) }, (request, response) => {
    console.error(`${request.method} ${request.url.split("?", 1)[0]}`);
    const upstream = http.request({ host: "127.0.0.1", port: Number(upstreamPort), method: request.method,
      path: request.url, headers: { ...request.headers, host: request.headers.host, "x-forwarded-proto": "https" } }, (incoming) => {
      response.writeHead(incoming.statusCode ?? 502, incoming.headers);
      incoming.pipe(response);
    });
    upstream.on("error", (error) => { console.error(error.message); if (!response.headersSent) response.writeHead(502); response.end(); });
    request.pipe(upstream);
  });
  server.on("upgrade", (request, client, head) => {
    console.error(`UPGRADE ${request.url.split("?", 1)[0]}`);
    const upstream = net.connect(Number(upstreamPort), "127.0.0.1", () => {
      const headers = [];
      for (let i = 0; i < request.rawHeaders.length; i += 2) headers.push(`${request.rawHeaders[i]}: ${request.rawHeaders[i + 1]}`);
      headers.push("x-forwarded-proto: https");
      upstream.write(`${request.method} ${request.url} HTTP/${request.httpVersion}\r\n${headers.join("\r\n")}\r\n\r\n`);
      if (head.length) upstream.write(head);
      client.pipe(upstream).pipe(client);
    });
    let statusLogged = false;
    upstream.on("data", (chunk) => {
      if (!statusLogged) { console.error(`UPSTREAM ${String(chunk).split("\r\n", 1)[0]}`); statusLogged = true; }
    });
    upstream.on("error", (error) => { console.error(error.message); client.destroy(); });
  });
  server.listen(0, "127.0.0.1", () => process.stdout.write(`${server.address().port}\n`));
  for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => server.close(() => process.exit(0)));
}

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) await main();
