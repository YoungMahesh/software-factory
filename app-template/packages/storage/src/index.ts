export {
  DEFAULT_LOCAL_STORAGE,
  resolveStorageConfig,
} from "./config.js";
export type { ResolveStorageConfigOptions, StorageConfig } from "./config.js";
export { createS3Client, createStorage } from "./client.js";
export type {
  CreateS3ClientOptions,
  CreateStorageOptions,
  Storage,
} from "./client.js";
export { PROBE_PREFIX, storageCheck } from "./check.js";
