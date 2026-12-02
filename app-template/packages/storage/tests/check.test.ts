import {
  ListObjectsV2Command,
  PutObjectCommand,
} from "@aws-sdk/client-s3";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  PROBE_PREFIX,
  createS3Client,
  createStorage,
  storageCheck,
  type StorageConfig,
} from "../src/index.js";
import { LocalObjectStorage, requireDockerOrSkip } from "./seaweedfs.js";

const docker = requireDockerOrSkip();

function envFor(config: StorageConfig): NodeJS.ProcessEnv {
  return {
    AWS_ACCESS_KEY_ID: config.accessKeyId,
    AWS_SECRET_ACCESS_KEY: config.secretAccessKey,
    AWS_ENDPOINT_URL_S3: config.endpoint,
    AWS_REGION: config.region,
    S3_BUCKET_NAME: config.bucket,
  };
}

describe.skipIf(docker.skip)(
  `storageCheck against SeaweedFS${docker.reason}`,
  () => {
    let seaweed: LocalObjectStorage;
    let config: StorageConfig;

    beforeAll(async () => {
      seaweed = await LocalObjectStorage.start();
      config = seaweed.config("check-bucket");
    }, 180_000);

    afterAll(() => seaweed?.remove());

    it("reports ok and leaves no probe object behind", async () => {
      const storage = createStorage({ env: envFor(config) });
      expect(await storageCheck(storage)()).toBe("ok");
      expect(await storageCheck(storage)()).toBe("ok");

      const listing = await storage.client.send(
        new ListObjectsV2Command({ Bucket: storage.bucket, Prefix: PROBE_PREFIX }),
      );
      expect(listing.KeyCount ?? 0).toBe(0);
    });

    it("does not touch the project's own objects", async () => {
      const storage = createStorage({ env: envFor(config) });
      await storage.client.send(
        new PutObjectCommand({ Bucket: storage.bucket, Key: "uploads/a.txt", Body: "a" }),
      );
      expect(await storageCheck(storage)()).toBe("ok");
      const listing = await storage.client.send(
        new ListObjectsV2Command({ Bucket: storage.bucket, Prefix: "uploads/" }),
      );
      expect(listing.Contents?.map((o) => o.Key)).toEqual(["uploads/a.txt"]);
    });

    it("accepts the local credentials the payload configures", async () => {
      // Only the endpoint differs from DEFAULT_LOCAL_STORAGE, so the defaults
      // and the payload agree on credentials.
      const client = createS3Client(config);
      const storage = { client, bucket: config.bucket };
      expect(await storageCheck(storage)()).toBe("ok");
    });

    it("reports unavailable with credentials the server does not know", async () => {
      const storage = createStorage({
        env: envFor({ ...config, accessKeyId: "wrong", secretAccessKey: "wrong" }),
      });
      expect(await storageCheck(storage)()).toBe("unavailable");
    });

    it("reports unavailable when the settings are incomplete", async () => {
      const storage = createStorage({
        env: { AWS_ENDPOINT_URL_S3: config.endpoint },
      });
      expect(await storageCheck(storage)()).toBe("unavailable");
    });

    it("reports unavailable while the container is stopped, then recovers", async () => {
      const storage = createStorage({ env: envFor(config) });
      expect(await storageCheck(storage)()).toBe("ok");

      seaweed.stop();
      const started = Date.now();
      expect(await storageCheck(storage)()).toBe("unavailable");
      expect(Date.now() - started).toBeLessThan(10_000);

      seaweed.restart();
      expect(await storageCheck(storage)()).toBe("ok");
    }, 180_000);
  },
);
