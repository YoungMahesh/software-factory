import {spawn} from "node:child_process";
import {mkdir} from "node:fs/promises";
import path from "node:path";

const FFMPEG_ARGS = ["-f", "image2pipe", "-c:v", "mjpeg", "-framerate", "5", "-i", "pipe:0", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y"];

export async function startScreencastRecording({session, outputPath, ffmpegPath = "ffmpeg", log = () => {}}) {
  let child;
  let frames = 0;
  let stopped = false;
  let failure = null;
  let stderr = "";
  await mkdir(path.dirname(outputPath), {recursive: true});
  try {
    child = spawn(ffmpegPath, [...FFMPEG_ARGS, outputPath], {stdio: ["pipe", "ignore", "pipe"]});
    child.stderr.on("data", (chunk) => { stderr = `${stderr}${chunk}`.slice(-4000); });
    child.on("error", (error) => { failure = `Could not start ${ffmpegPath}: ${error.message}`; });
    child.stdin.on("error", (error) => { failure ||= error.message; });
    session.on("Page.screencastFrame", async ({sessionId, data}) => {
      try {
        if (!stopped && child.stdin.writable) { child.stdin.write(Buffer.from(data, "base64")); frames += 1; }
      } catch (error) { failure ||= error.message; }
      try { await session.call("Page.screencastFrameAck", {sessionId}); } catch (error) { failure ||= error.message; }
    });
    await session.call("Page.startScreencast", {format: "jpeg", quality: 80});
  } catch (error) {
    failure ||= error.message;
  }
  let stopPromise;
  const stop = () => {
    if (stopPromise) return stopPromise;
    stopped = true;
    stopPromise = (async () => {
      try { await session.call("Page.stopScreencast"); } catch (error) { failure ||= error.message; }
      if (!child) return {status: "failed", reason: failure || `Could not start ${ffmpegPath}`};
      if (child.exitCode === null && child.signalCode === null) {
        try { child.stdin.end(); } catch (error) { failure ||= error.message; }
        await new Promise((resolve) => {
          if (child.exitCode !== null || child.signalCode !== null) return resolve();
          child.once("close", resolve);
          child.once("error", resolve);
        });
      }
      if (failure) return {status: "failed", reason: failure};
      if (child.exitCode !== 0) return {status: "failed", reason: `${ffmpegPath} exited ${child.exitCode ?? child.signalCode}: ${stderr.trim().split("\n").slice(-8).join("\n")}`.slice(-1200)};
      if (!frames) return {status: "failed", reason: "zero frames captured"};
      try {
        const {stat} = await import("node:fs/promises");
        const bytes = (await stat(outputPath)).size;
        log(`Recorded ${frames} browser frames (${bytes} bytes)`);
        return {status: "recorded", bytes, frames};
      } catch (error) { return {status: "failed", reason: error.message}; }
    })().catch((error) => ({status: "failed", reason: error.message}));
    return stopPromise;
  };
  return {stop};
}
