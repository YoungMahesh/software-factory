import { spawnSync } from "node:child_process";
import net from "node:net";
import path from "node:path";
import { DEFAULT_LOCAL_STORAGE, type StorageConfig } from "../src/index.js";

export const COMPOSE_FILE = path.resolve(
  import.meta.dirname,
  "../payload/docker-compose.storage.yml",
);

export function dockerAvailable(): boolean {
  return spawnSync("docker", ["info"], { stdio: "ignore" }).status === 0;
}

/** Skips a Docker suite with a stated reason, or fails when CI requires Docker. */
export function requireDockerOrSkip(): { skip: boolean; reason: string } {
  const available = dockerAvailable();
  if (!available && process.env.REQUIRE_DOCKER_INTEGRATION === "1") {
    throw new Error("REQUIRE_DOCKER_INTEGRATION=1 but Docker is not available");
  }
  return { skip: !available, reason: available ? "" : " (skipped: Docker is not available)" };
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

/**
 * The factory's own local object-storage definition (`payload/`), started with
 * `docker compose` on a free host port, so the tests exercise the file a
 * project receives.
 */
export class LocalObjectStorage {
  private constructor(
    private readonly project: string,
    private readonly env: NodeJS.ProcessEnv,
    readonly port: number,
  ) {}

  static async start(): Promise<LocalObjectStorage> {
    const port = await freePort();
    const project = `sf-storage-${Math.random().toString(36).slice(2, 8)}`;
    const storage = new LocalObjectStorage(
      project,
      { ...process.env, S3_LOCAL_PORT: String(port), STORAGE_CONTAINER_NAME: project },
      port,
    );
    storage.compose(["up", "-d", "--wait", "--wait-timeout", "120"]);
    return storage;
  }

  /** Settings that reach this container with the local credentials. */
  config(bucket = DEFAULT_LOCAL_STORAGE.bucket): StorageConfig {
    return { ...DEFAULT_LOCAL_STORAGE, endpoint: `http://127.0.0.1:${this.port}`, bucket };
  }

  stop(): void {
    this.compose(["stop"]);
  }

  restart(): void {
    this.compose(["up", "-d", "--wait", "--wait-timeout", "120"]);
  }

  remove(): void {
    spawnSync("docker", this.args(["down", "-v"]), { env: this.env });
  }

  private args(rest: string[]): string[] {
    return ["compose", "-p", this.project, "-f", COMPOSE_FILE, ...rest];
  }

  private compose(rest: string[]): void {
    const result = spawnSync("docker", this.args(rest), { env: this.env, encoding: "utf8" });
    if (result.status !== 0) {
      throw new Error(`docker compose ${rest.join(" ")} failed: ${result.stdout}${result.stderr}`);
    }
  }
}
