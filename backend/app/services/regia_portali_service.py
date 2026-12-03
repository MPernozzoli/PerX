"""Sessioni dei portali e controlli della coda dell'estensione, per studio (`tenants.settings_json["regia_coda"]`).

Nessuna migrazione: lo stato è piccolo (due portali, qualche flag, un avviso) e per studio.
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.regia_portali import (
    NOMI,
    PORTALI,
    SEGUE,
    coda_normalizzata,
    mancanti,
    nota_attesa,
    normalizza,
    registra,
    richiesti,
    segue_ammette,
    testo_di_sessione,
)
from app.models.claim import Claim
from app.models.process_job import ProcessJob
from app.models.tenant import Tenant
from app.models.user import User

logger = logging.getLogger(__name__)
CHIAVE = "regia_coda"


def _blocco(tenant: Tenant) -> dict[str, Any]:
    settings = tenant.settings_json if isinstance(tenant.settings_json, dict) else {}
    blocco = settings.get(CHIAVE)
    return dict(blocco) if isinstance(blocco, dict) else {}


def _scrivi(tenant: Tenant, blocco: dict[str, Any]) -> None:
    settings = dict(tenant.settings_json) if isinstance(tenant.settings_json, dict) else {}
    settings[CHIAVE] = blocco
    tenant.settings_json = settings


class PortaliService:
    @staticmethod
    async def _tenant(db: AsyncSession, tenant_id: str) -> Tenant:
        from app.services.regia_service import RegiaError

        tenant = await db.get(Tenant, tenant_id)
        if tenant is None:
            raise RegiaError("Studio non trovato")
        return tenant

    @staticmethod
    def vista(tenant: Tenant) -> dict[str, Any]:
        blocco = _blocco(tenant)
        portali = normalizza(blocco.get("portali"))
        coda = coda_normalizzata(blocco.get("coda"))
        ostacolo = coda["ostacolo"]
        return {
            "portali": {
                nome: {**portali[nome], "etichetta": NOMI[nome]} for nome in PORTALI
            },
            "coda": {
                "sospesa": coda["sospesa"],
                "segue": coda["segue"],
                "ostacolo": (
                    {k: ostacolo.get(k) for k in ("rif", "nota", "tipo", "portali", "aggiornato")} if ostacolo else None
                ),
            },
            # Il login mancante blocca la gestione dei sinistri: la UI lo mostra in evidenza.
            "serve_login": [nome for nome in PORTALI if not portali[nome]["attiva"]],
        }

    @staticmethod
    async def leggi(db: AsyncSession, *, tenant_id: str) -> dict[str, Any]:
        return PortaliService.vista(await PortaliService._tenant(db, tenant_id))

    @staticmethod
    async def registra(db: AsyncSession, *, tenant_id: str, nome: str, stato: str, fonte: str) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        tenant = await PortaliService._tenant(db, tenant_id)
        blocco = _blocco(tenant)
        try:
            portali, _ = registra(blocco.get("portali"), nome, stato, fonte=fonte)
        except ValueError as exc:
            raise RegiaError(str(exc)) from exc
        blocco["portali"] = portali
        coda = coda_normalizzata(blocco.get("coda"))
        ostacolo = coda["ostacolo"]
        # Il portale è tornato: l'avviso «serve il login» non ha più senso, la coda riparte da sola.
        if ostacolo and ostacolo.get("tipo") == "portale" and not mancanti(tuple(ostacolo.get("portali") or ()), portali):
            coda["ostacolo"] = None
        blocco["coda"] = {**(blocco.get("coda") or {}), **coda}
        _scrivi(tenant, blocco)
        await db.flush()
        return PortaliService.vista(tenant)

    @staticmethod
    async def comando_coda(db: AsyncSession, *, tenant_id: str, comando: str, valore: str | bool | None = None) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        tenant = await PortaliService._tenant(db, tenant_id)
        blocco = _blocco(tenant)
        coda = dict(blocco.get("coda") or {})
        if comando == "sospendi":
            coda["sospesa"] = True
        elif comando == "riprendi":
            coda["sospesa"] = False
        elif comando == "segue":
            if valore not in SEGUE:
                raise RegiaError("segue: aperture, chiusure o entrambe")
            coda["segue"] = valore
        elif comando == "procedi":
            # Come il tasto «Procedi» del cruscotto: toglie l'avviso e riprova subito.
            coda["ostacolo"] = None
        else:
            raise RegiaError("Comando sconosciuto: sospendi, riprendi, segue, procedi")
        blocco["coda"] = coda
        _scrivi(tenant, blocco)
        await db.flush()
        return PortaliService.vista(tenant)

    # ------------------------------------------------------------------ gate del lease

    @staticmethod
    def ammette(tenant: Tenant, job: ProcessJob) -> tuple[bool, list[str]]:
        """Un lavoro Chrome parte solo se la coda non è sospesa, la modalità lo segue e le sessioni ci sono.

        Ritorna (ammesso, portali mancanti). I lavori che non usano l'estensione passano sempre.
        """
        if job.resource != "chrome":
            return True, []
        blocco = _blocco(tenant)
        coda = coda_normalizzata(blocco.get("coda"))
        if coda["sospesa"] or not segue_ammette(coda["segue"], job.phase):
            return False, []
        necessari = richiesti(job.job_type, job.phase, job.input_json)
        manca = mancanti(necessari, blocco.get("portali"))
        return (not manca), manca

    @staticmethod
    async def segnala_attesa(db: AsyncSession, tenant: Tenant, job: ProcessJob, manca: list[str]) -> None:
        """Pratica ferma per un login mancante: avviso in coda e notifica al perito (una volta per cambio)."""
        blocco = _blocco(tenant)
        coda = dict(blocco.get("coda") or {})
        precedente = coda.get("ostacolo") if isinstance(coda.get("ostacolo"), dict) else None
        rif = None
        if job.claim_id:
            claim = await db.get(Claim, job.claim_id)
            rif = claim.external_ref if claim else None
        nota = nota_attesa(manca)
        nuovo = not (precedente and precedente.get("tipo") == "portale" and precedente.get("portali") == manca)
        coda["ostacolo"] = {
            "rif": rif or "",
            "nota": nota,
            "tipo": "portale",
            "portali": manca,
            "aggiornato": (precedente or {}).get("aggiornato") if not nuovo else None,
        }
        if nuovo:
            from datetime import datetime, timezone

            coda["ostacolo"]["aggiornato"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        blocco["coda"] = coda
        _scrivi(tenant, blocco)
        await db.flush()
        if nuovo:
            await PortaliService.avvisa_perito(
                db,
                tenant.id,
                titolo="Serve il login su ReClaim" if manca == ["reclaim"] else "Serve il login sui portali",
                testo=nota,
                dati={"tipo": "regia_login", "portali": ",".join(manca)},
            )

    @staticmethod
    async def sessione_scaduta(db: AsyncSession, job: ProcessJob, errore: str | None) -> list[str] | None:
        """L'estensione ha trovato la sessione scaduta mentre lavorava: la segna, la pratica non è in errore."""
        portale = testo_di_sessione(errore)
        if not portale:
            return None
        tenant = await PortaliService._tenant(db, job.tenant_id)
        blocco = _blocco(tenant)
        portali, _ = registra(blocco.get("portali"), portale, "scaduta", fonte="estensione")
        blocco["portali"] = portali
        _scrivi(tenant, blocco)
        await PortaliService.segnala_attesa(db, tenant, job, [portale])
        return [portale]

    @staticmethod
    async def avvisa_perito(
        db: AsyncSession, tenant_id: str, *, titolo: str, testo: str, dati: dict[str, str] | None = None
    ) -> int:
        """Notifica push ai dispositivi degli utenti dello studio. Mai bloccante: un errore non ferma la coda."""
        from app.services.push_notifier import notify_alert

        try:
            async with db.begin_nested():
                utenti = (
                    await db.execute(select(User.id).where(User.tenant_id == tenant_id, User.is_active.is_(True)))
                ).scalars().all()
                return await notify_alert(db, utenti, title=titolo, body=testo, data=dati, thread_id="regia-login")
        except Exception:  # noqa: BLE001
            logger.warning("Notifica del login mancante non inviata", exc_info=True)
            return 0
