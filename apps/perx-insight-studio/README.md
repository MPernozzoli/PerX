# PerX Insight Studio (landing marketing)

Landing di `perx.it`: home localizzate `/it` e `/en`, percorso prodotto
`/it/come-funziona` e `/en/how-it-works`.
Dettaglio → vault
[`Documentation/Piattaforme/Altre-Web-App.md`](../../Documentation/Piattaforme/Altre-Web-App.md).

## Modulo di contatto

`POST /api/contact` registra il lead nel CRM di admin.pynkstudio.eu (origine `perx-site`) e invia
con Resend l’avviso a `info@perx.it` e la conferma al mittente. Variabili solo server:
`RESEND_API_KEY` (obbligatoria per le email, dominio `perx.it` verificato) e
`PYNK_CRM_CONTACT_URL` (facoltativa, default sul CRM di produzione: in locale puntarla altrove per
non creare lead veri).

## Comandi

Dalla root del monorepo o da questa cartella:

```sh
npm install
npm run dev
npm run check
npm run build
```

## Percorso della pratica demo

Il percorso marketing usa una pratica inventata da fenomeno elettrico. La selezione delle fasce
riusa il componente del portale assicurati; le superfici native sono interpretazioni web delle
viste SwiftUI. L'esperienza è una simulazione, senza invii o chiamate reali.
