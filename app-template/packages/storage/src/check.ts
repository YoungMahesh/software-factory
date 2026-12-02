import {
  DeleteObjectCommand,
  GetObjectCommand,
  PutObjectCommand,
} from "@aws-sdk/client-s3";
import { randomUUID } from "node:crypto";
import type { Storage } from "./client.js";

/** Where probe objects live, apart from the project's own keys. */
export const PROBE_PREFIX = ".factory-health/";

/**
 * The `checks.storage` probe for the health handler: writes a probe object,
 * reads it back and deletes it. Any failure, including a probe that reads back
 * different bytes, is `unavailable`.
 *
 * @example
 * export const GET = createHealthHandler({ storage: storageCheck(storage) });
 */
export function storageCheck(
  storage: Storage,
): () => Promise<"ok" | "unavailable"> {
  return async () => {
    let key: string | undefined;
    try {
      const { client, bucket } = storage;
      const probeKey = `${PROBE_PREFIX}${randomUUID()}`;
      const body = `probe ${new Date().toISOString()}`;
      key = probeKey;
      await client.send(
        new PutObjectCommand({ Bucket: bucket, Key: probeKey, Body: body }),
      );
      const read = await client.send(
        new GetObjectCommand({ Bucket: bucket, Key: probeKey }),
      );
      if ((await read.Body?.transformToString()) !== body) {
        return "unavailable";
      }
      await client.send(
        new DeleteObjectCommand({ Bucket: bucket, Key: probeKey }),
      );
      key = undefined;
      return "ok";
    } catch {
      return "unavailable";
    } finally {
      // Best effort: do not leave a probe behind when a step in between failed.
      if (key !== undefined) {
        await storage.client
          .send(new DeleteObjectCommand({ Bucket: storage.bucket, Key: key }))
          .catch(() => undefined);
      }
    }
  };
}
