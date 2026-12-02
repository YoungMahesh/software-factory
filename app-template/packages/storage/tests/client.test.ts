import { describe, expect, it } from "vitest";
import { createS3Client, createStorage } from "../src/index.js";

const ENV = {
  AWS_ACCESS_KEY_ID: "key-id",
  AWS_SECRET_ACCESS_KEY: "secret",
  AWS_ENDPOINT_URL_S3: "https://s3.example.test:8333",
  AWS_REGION: "eu-west-1",
  S3_BUCKET_NAME: "my-app-files",
};

describe("createS3Client", () => {
  it("targets the endpoint and region with path-style addressing", async () => {
    const client = createS3Client({
      accessKeyId: "key-id",
      secretAccessKey: "secret",
      endpoint: "https://s3.example.test:8333",
      region: "eu-west-1",
      bucket: "my-app-files",
    });
    expect(await client.config.region()).toBe("eu-west-1");
    expect(await client.config.forcePathStyle).toBe(true);
    const endpoint = await client.config.endpoint?.();
    expect(endpoint?.hostname).toBe("s3.example.test");
    expect(endpoint?.port).toBe(8333);
    expect(await client.config.credentials()).toMatchObject({
      accessKeyId: "key-id",
      secretAccessKey: "secret",
    });
  });
});

describe("createStorage", () => {
  it("reads nothing until first use, so a build needs no environment", () => {
    const env = { AWS_ENDPOINT_URL_S3: "https://s3.example.test" };
    const storage = createStorage({ env });
    expect(storage).toBeDefined();
    expect(() => storage.bucket).toThrow("S3_BUCKET_NAME");
  });

  it("exposes the bucket and one shared client", () => {
    const storage = createStorage({ env: ENV });
    expect(storage.bucket).toBe("my-app-files");
    expect(storage.client).toBe(storage.client);
  });
});
