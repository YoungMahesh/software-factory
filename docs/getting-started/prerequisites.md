# Prerequisites and Setup

## Install the factory CLI

Use Linux, macOS, or WSL2 with Python 3.11+, Git, and an OpenSSH client. The sandbox base image uses Ubuntu 24.04 with Python 3.12.

```bash
git clone https://github.com/YoungMahesh/software-factory.git
cd software-factory
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
modal setup
modal-sandbox --help
```

`requirements.txt` installs the package with both `dev` and `docs` extras. A minimal runtime installation is `python -m pip install -e .`; test and documentation dependencies are optional for that installation.

`modal setup` authenticates the launch host. A basic standalone launch does not require `.env` or `MODAL_TOKENS`. The `--modal` option separately enables Modal tooling inside the sandbox and requires valid `MODAL_TOKENS`.

## Prepare SSH access

The launcher authorizes the public key read from `sandboxes/shared/ssh-key.pub`. You need its matching private key at `~/.ssh/modal-sandbox`, with permissions `0600`. The repository does not contain that private key.

If you do not have the matching key, create a dedicated pair and replace the launch host's public-key file before launching:

```bash
# Use an unused filename; ssh-keygen prompts before overwriting an existing key.
ssh-keygen -t ed25519 -f ~/.ssh/modal-sandbox
cp ~/.ssh/modal-sandbox.pub sandboxes/shared/ssh-key.pub
chmod 600 ~/.ssh/modal-sandbox
```

For dashboard launches, save your SSH public key under Factory Settings → Host Defaults; the tracked file is only the fallback. Startup generates SSH **server host keys**, not the client key pair. An authenticated Modal client can also connect with `modal shell <sandbox-id>`.

## Configure the Factory

Run `pnpm install` and `pnpm run dev` for a Local Factory with no `.env`. In the dashboard, add a Modal Profile and runtime GitHub access under Factory Settings → Connections, save your SSH public key under Host Defaults, and add Provider Sign-ins under Factory Settings → Providers. The Builder's Setup Checklist explains missing optional Connections.

To deploy a Factory Host instead, copy `.env.example` to `.env` and fill the Bootstrap Configuration: dashboard login, domain, explicit SSH host/key, deployment GitHub access, DNS and Factory Docs credentials. Runtime Connections are configured after the dashboard is reachable. `GHCR_TOKEN` is optional for public images.

Direct CLI launches without `--remote` are contributor-only. Their optional variables are documented under [local development](../reference/environment.md#local-development-and-migration-seeds), rather than in the bootstrap template. Without a Cloudflare token, sandbox startup skips its tunnel.

See [environment variables](../reference/environment.md) and [secrets](../architecture/secrets.md) for scope and precedence. Node.js and pnpm are needed for `pnpm run dev`, which starts a [Local Factory](https://github.com/YoungMahesh/software-factory#local-development) (Factory Backend and Factory Dashboard, no `.env`), for the [Factory Dashboard](../guides/control-plane.md), [application scaffolding](../guides/applications.md), and [Resource Plane local development](../guides/resource-plane-deployment.md#local-development).
