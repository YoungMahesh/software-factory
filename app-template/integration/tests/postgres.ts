import fs from "node:fs";
import path from "node:path";
import { freePort, run, tryRun, waitFor } from "./helpers.js";

export const POSTGRES_IMAGE = "postgres:16-alpine";
const PASSWORD = "postgres";
const DATABASE = "app";

export interface TlsMaterial {
  caPath: string;
  serverCertPath: string;
  serverKeyPath: string;
}

/**
 * Creates a certificate authority and a server certificate for `hosts`, the way
 * the Resource Plane's PostgreSQL has its own CA (a self-signed root that no
 * system trust store contains).
 */
export function generateTls(dir: string, hosts: string[]): TlsMaterial {
  fs.mkdirSync(dir, { recursive: true });
  const p = (name: string) => path.join(dir, name);
  const san = hosts
    .map((host, i) => (/^[\d.]+$/.test(host) ? `IP.${i + 1} = ${host}` : `DNS.${i + 1} = ${host}`))
    .join("\n");
  fs.writeFileSync(
    p("server.cnf"),
    `[req]\ndistinguished_name = dn\nprompt = no\n[dn]\nCN = ${hosts[0]}\n` +
      `[ext]\nsubjectAltName = @alt\nbasicConstraints = CA:FALSE\n[alt]\n${san}\n`,
  );
  run("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
    "-subj", "/CN=Integration Test Root CA", "-keyout", p("ca.key"), "-out", p("ca.crt")]);
  run("openssl", ["req", "-newkey", "rsa:2048", "-nodes", "-config", p("server.cnf"),
    "-keyout", p("server.key"), "-out", p("server.csr")]);
  run("openssl", ["x509", "-req", "-in", p("server.csr"), "-CA", p("ca.crt"), "-CAkey", p("ca.key"),
    "-CAcreateserial", "-days", "2", "-extfile", p("server.cnf"), "-extensions", "ext",
    "-out", p("server.crt")]);
  return { caPath: p("ca.crt"), serverCertPath: p("server.crt"), serverKeyPath: p("server.key") };
}

export class PostgresContainer {
  private constructor(
    readonly name: string,
    readonly port: number,
  ) {}

  /** Starts PostgreSQL 16 on 127.0.0.1:<port>. With `tls`, the server requires TLS. */
  static async start(options: {
    name: string;
    network?: string;
    networkAlias?: string;
    tls?: TlsMaterial;
  }): Promise<PostgresContainer> {
    const port = await freePort();
    const args = ["run", "-d", "--name", options.name, "-p", `127.0.0.1:${port}:5432`,
      "-e", `POSTGRES_PASSWORD=${PASSWORD}`, "-e", `POSTGRES_DB=${DATABASE}`];
    if (options.network) {
      args.push("--network", options.network);
      if (options.networkAlias) args.push("--network-alias", options.networkAlias);
    }
    if (options.tls) {
      // Postgres refuses a key it does not own, so copy the key in as root and chown it.
      const dir = path.dirname(options.tls.serverKeyPath);
      args.push("-v", `${dir}:/certs:ro`, "--entrypoint", "sh", POSTGRES_IMAGE, "-c",
        "cp /certs/server.crt /certs/server.key /var/lib/postgresql/ && " +
          "chown postgres:postgres /var/lib/postgresql/server.* && chmod 600 /var/lib/postgresql/server.key && " +
          "exec docker-entrypoint.sh postgres -c ssl=on " +
          "-c ssl_cert_file=/var/lib/postgresql/server.crt -c ssl_key_file=/var/lib/postgresql/server.key");
    } else {
      args.push(POSTGRES_IMAGE);
    }
    run("docker", args);
    const container = new PostgresContainer(options.name, port);
    await container.waitReady();
    return container;
  }

  /** A URL the host can use. `extra` is appended as query parameters. */
  url(extra = ""): string {
    return `postgres://postgres:${PASSWORD}@localhost:${this.port}/${DATABASE}${extra}`;
  }

  async waitReady(): Promise<void> {
    await waitFor(`${this.name} to accept connections`, () => {
      const result = tryRun("docker", ["exec", this.name, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", DATABASE, "-tAc", "select 1"]);
      return result.status === 0 && result.output.trim() === "1" ? true : undefined;
    }, 90_000);
  }

  /** Runs a query inside the container and returns the trimmed result. */
  query(sql: string): string {
    return run("docker", ["exec", this.name, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", DATABASE, "-tAc", sql]).trim();
  }

  stop(): void {
    run("docker", ["stop", this.name]);
  }

  async restart(): Promise<void> {
    run("docker", ["start", this.name]);
    await this.waitReady();
  }

  remove(): void {
    tryRun("docker", ["rm", "-f", this.name]);
  }
}
