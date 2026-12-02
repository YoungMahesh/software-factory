import { S3Client, type S3ClientConfig } from "@aws-sdk/client-s3";
import { resolveStorageConfig, type StorageConfig } from "./config.js";

const CONNECTION_TIMEOUT_MS = 3000;
const REQUEST_TIMEOUT_MS = 10_000;
const MAX_ATTEMPTS = 2;

export interface CreateS3ClientOptions {
  /** Extra client settings, for example `maxAttempts`. */
  client?: Omit<
    S3ClientConfig,
    "endpoint" | "region" | "credentials" | "forcePathStyle"
  >;
}

/**
 * Creates an S3 client for the given settings.
 *
 * It uses path-style addressing (`<endpoint>/<bucket>/<key>`) because the
 * Resource Plane's object storage has no wildcard DNS for virtual-hosted
 * buckets. The timeouts (3 s to connect, 10 s without a response) and two
 * attempts keep a request against an unreachable endpoint from hanging a page.
 */
export function createS3Client(
  config: StorageConfig = resolveStorageConfig(),
  options: CreateS3ClientOptions = {},
): S3Client {
  return new S3Client({
    requestHandler: {
      connectionTimeout: CONNECTION_TIMEOUT_MS,
      requestTimeout: REQUEST_TIMEOUT_MS,
      throwOnRequestTimeout: true,
    },
    maxAttempts: MAX_ATTEMPTS,
    ...options.client,
    endpoint: config.endpoint,
    region: config.region,
    forcePathStyle: true,
    credentials: {
      accessKeyId: config.accessKeyId,
      secretAccessKey: config.secretAccessKey,
    },
  });
}

/** The client and bucket a project reads and writes. */
export interface Storage {
  readonly client: S3Client;
  readonly bucket: string;
}

export interface CreateStorageOptions extends CreateS3ClientOptions {
  /** The variable-name prefix `create-s3 --prefix` used. Default: none. */
  prefix?: string;
  /** The environment to read. Default: `process.env`. */
  env?: NodeJS.ProcessEnv;
}

/**
 * The project's storage: an S3 client and the bucket name from the
 * environment.
 *
 * Settings are read and the client is built on first use, so importing this
 * module during a build needs no environment and no object storage.
 *
 * @example
 * // lib/storage.ts
 * export const storage = createStorage();
 * // app/api/health/route.ts
 * export const GET = createHealthHandler({ storage: storageCheck(storage) });
 */
export function createStorage(options: CreateStorageOptions = {}): Storage {
  let config: StorageConfig | undefined;
  let client: S3Client | undefined;
  const resolve = () =>
    (config ??= resolveStorageConfig(options.env, { prefix: options.prefix }));
  return {
    get client() {
      return (client ??= createS3Client(resolve(), options));
    },
    get bucket() {
      return resolve().bucket;
    },
  };
}
