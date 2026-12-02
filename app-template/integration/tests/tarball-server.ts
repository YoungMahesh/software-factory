import http from "node:http";
import type { AddressInfo } from "node:net";

/**
 * Serves tarballs the way GitHub release downloads are served (ADR 0141): the
 * asset URL, `http://127.0.0.1:<port>/<asset>`, answers 302 with a
 * `Location` on another host name (`localhost`) and an extension-less path, and
 * that location answers the bytes.
 *
 * `serve` also swaps the bytes behind a URL, to check that a lockfile refuses a
 * changed tarball. `requests` lists the paths asked for, to prove that an
 * install with a fresh cache really downloaded the file.
 */
export class TarballServer {
  readonly requests: string[] = [];
  private readonly files = new Map<string, Buffer>();
  private constructor(private readonly server: http.Server) {}

  static async start(): Promise<TarballServer> {
    let instance!: TarballServer;
    const server = http.createServer((request, response) => {
      instance.handle(request, response);
    });
    instance = new TarballServer(server);
    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    return instance;
  }

  get port(): number {
    return (this.server.address() as AddressInfo).port;
  }

  /** The URL a project writes in its `package.json`. */
  url(asset: string): string {
    return `http://127.0.0.1:${this.port}/${asset}`;
  }

  /** Serves `bytes` at the URL of `asset`, replacing whatever was there. */
  serve(asset: string, bytes: Buffer): void {
    this.files.set(asset, bytes);
  }

  async stop(): Promise<void> {
    this.server.closeAllConnections();
    await new Promise<void>((resolve) => this.server.close(() => resolve()));
  }

  private handle(request: http.IncomingMessage, response: http.ServerResponse): void {
    const pathname = new URL(request.url ?? "/", "http://127.0.0.1").pathname;
    this.requests.push(pathname);
    if (pathname.startsWith("/download/")) {
      // The signed, extension-less location of the redirect.
      const asset = decodeURIComponent(pathname.slice("/download/".length).split("/")[0] ?? "");
      return this.send(response, this.files.get(asset));
    }
    const asset = decodeURIComponent(pathname.slice(1));
    if (!this.files.has(asset)) return this.send(response, undefined);
    response.writeHead(302, {
      location: `http://localhost:${this.port}/download/${encodeURIComponent(asset)}/signed-1a2b3c4d`,
    });
    response.end();
  }

  private send(response: http.ServerResponse, bytes: Buffer | undefined): void {
    if (!bytes) {
      response.writeHead(404, { "content-type": "text/plain" });
      response.end("not found");
      return;
    }
    response.writeHead(200, {
      "content-type": "application/octet-stream",
      "content-length": String(bytes.length),
    });
    response.end(bytes);
  }
}
