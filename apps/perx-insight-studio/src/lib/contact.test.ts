import { describe, expect, it, vi } from "vitest";
import { contactSchema, handleContact } from "./contact";

const contact = contactSchema.parse({ name: "Ada <b>", email: "ADA@example.com", message: "Ciao", subscribeToNewsletter: true });

const run = async (statuses: number[], resendKey: string | undefined = "test-key") => {
  const fetchImpl = vi.fn(async () => new Response(null, { status: statuses.shift() ?? 200 }));
  const accepted = await handleContact(contact, { fetchImpl, resendKey });
  const calls = (fetchImpl.mock.calls as unknown as [string, RequestInit][]).map(([url, init]) => ({ url, body: JSON.parse(init.body as string) }));
  return { accepted, calls };
};

describe("handleContact", () => {
  it("salva il lead PerX, avvisa il team e conferma al mittente", async () => {
    const { accepted, calls } = await run([200, 200, 200]);
    expect(accepted).toBe(true);
    expect(calls[0].body).toMatchObject({ source: "perx-site", email: "ada@example.com", interests: ["PerX", "Aggiornamenti PerX"] });
    expect(calls[0].body.message).toContain("Consenso agli aggiornamenti PerX: sì");
    expect(calls[2].body).toMatchObject({ from: "PerX <info@perx.it>", to: ["ada@example.com"] });
    expect(calls[2].body.html).not.toContain("<b>");
    expect(calls[2].body.html).toContain("https://perx.it/it/privacy");
    expect(calls[2].body.text).toContain("Ciao");
  });

  it("segnala al team un lead non salvato", async () => {
    const { accepted, calls } = await run([500, 200, 200]);
    expect(accepted).toBe(true);
    expect(calls[1].body.subject).toContain("NON SALVATA");
  });

  it("non conferma se la richiesta non è arrivata da nessuna parte", async () => {
    const { accepted, calls } = await run([500, 500]);
    expect(accepted).toBe(false);
    expect(calls).toHaveLength(2);
  });

  it("salva il lead anche senza chiave Resend", async () => {
    const { accepted, calls } = await run([200], "");
    expect(accepted).toBe(true);
    expect(calls).toHaveLength(1);
  });
});
