import { execFileSync, spawnSync } from "node:child_process";
import net from "node:net";

const IMAGE = "postgres:16-alpine";

export function dockerAvailable(): boolean {
  return spawnSync("docker", ["info"], { stdio: "ignore" }).status === 0;
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address() as net.AddressInfo;
      server.close(() => resolve(port));
    });
  });
}

function docker(args: string[]): string {
  return execFileSync("docker", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

/** A throwaway PostgreSQL 16 container on 127.0.0.1. */
export class PostgresContainer {
  private constructor(
    readonly name: string,
    readonly port: number,
  ) {}

  static async start(): Promise<PostgresContainer> {
    const name = `sf-auth-test-${Math.random().toString(36).slice(2, 10)}`;
    const port = await freePort();
    docker(["run", "-d", "--name", name, "-p", `127.0.0.1:${port}:5432`,
      "-e", "POSTGRES_PASSWORD=postgres", "-e", "POSTGRES_DB=app", IMAGE]);
    const container = new PostgresContainer(name, port);
    try {
      await container.waitReady();
    } catch (error) {
      container.remove();
      throw error;
    }
    return container;
  }

  url(): string {
    return `postgres://postgres:postgres@127.0.0.1:${this.port}/app`;
  }

  /** The server version number, to prove the tests run on PostgreSQL 16. */
  query(sql: string): string {
    return docker(["exec", this.name, "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "app", "-tAc", sql]).trim();
  }

  private async waitReady(): Promise<void> {
    const deadline = Date.now() + 90_000;
    while (Date.now() < deadline) {
      try {
        if (this.query("select 1") === "1") return;
      } catch {
        // Not accepting connections yet.
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    throw new Error(`${this.name} did not accept connections in time`);
  }

  remove(): void {
    spawnSync("docker", ["rm", "-f", this.name], { stdio: "ignore" });
  }
}
