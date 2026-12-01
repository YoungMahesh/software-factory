import { CredentialsTransferResultSchema } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

// Passwords, passphrases and file contents stay in the request, never in a shared store or browser storage.
async function post(action: string, body: Record<string, string>) {
  const response = await fetch(`/api/credentials-transfer/${action}`, {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return response;
}

export async function exportCredentials(login_password: string, passphrase: string): Promise<string> {
  const response = await post("export", { login_password, passphrase });
  const text = await response.text();
  if (!text.startsWith("-----BEGIN AGE ENCRYPTED FILE-----")) throw new Error("The Factory returned no encrypted file.");
  return text;
}

export async function importCredentials(login_password: string, passphrase: string, file: string) {
  const response = await post("import", { login_password, passphrase, file });
  return CredentialsTransferResultSchema.parse(await response.json());
}

export function downloadCredentials(text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "software-factory-credentials.age";
  link.click();
  URL.revokeObjectURL(url);
}
