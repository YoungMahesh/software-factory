// Port selection for the Local Factory processes.
import net from "node:net";

export function isPortFree(port, host = "127.0.0.1") {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.once("listening", () => server.close(() => resolve(true)));
    server.listen(port, host);
  });
}

/**
 * Uses the port from the environment when given (and fails if it is taken), else the
 * preferred default, else the next free port above it.
 */
export async function pickPort({ name, preferred, configured, isFree = isPortFree, scan = 50 }) {
  if (configured !== undefined && configured !== "") {
    const port = Number(configured);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      throw new Error(`${name} port "${configured}" is not a valid port number.`);
    }
    if (!(await isFree(port))) throw new Error(`${name} port ${port} is already in use.`);
    return port;
  }
  for (let port = preferred; port < preferred + scan; port += 1) {
    if (await isFree(port)) return port;
  }
  throw new Error(`No free port for ${name} between ${preferred} and ${preferred + scan - 1}.`);
}
