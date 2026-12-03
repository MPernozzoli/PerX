"""Importa le pratiche del JSON Chiari. Di default è una prova a vuoto.

    python scripts/import_chiari_sinistri.py
    python scripts/import_chiari_sinistri.py --apply

Non copia i file del dossier: conta solo i record. Le prove a vuoto non stampano nomi.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.domain.chiari_import import map_claim, summarize
from scripts.bootstrap_chiari import TENANT_ID, _connection_params, ensure_vittoria_company

DEFAULT_SOURCE = Path.home() / "Downloads" / "sinistri chiari" / "db" / "sinistri.json"


def load_mapped(path: Path, tenant_id: str) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("sinistri") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise SystemExit("Il file non contiene l'elenco sinistri.")
    live_dir = path.parent / "live"
    mapped = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rif = row.get("rif_chiari") or row.get("rif")
        session_path = live_dir / f"{rif}.json"
        claim = row
        if rif and session_path.is_file():
            try:
                session = json.loads(session_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                session = None
            agent = session.get("agente") if isinstance(session, dict) else None
            if agent:
                claim = {**row, "_agente_lavoro": agent}
        mapped.append(map_claim(tenant_id, claim))
    return mapped


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    if len(text) == 10:
        text = text + "T00:00:00+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def apply(mapped: list[dict], tenant_id: str, *, only_new: bool = False, validate: bool = False) -> int:
    import asyncpg

    dsn, kwargs = _connection_params()
    conn = await asyncpg.connect(dsn, **kwargs)
    validation_tx = conn.transaction() if validate else None
    if validation_tx:
        await validation_tx.start()
    now = datetime.now(timezone.utc)
    claims = []
    workflows = []
    events = []
    revisions = []
    atti = []
    groups = []
    members = []
    seen_groups: set[str] = set()
    by_ref = {item["external_ref"]: item for item in mapped}
    try:
        if only_new:
            existing = await conn.fetch("SELECT external_ref FROM claims WHERE tenant_id = $1", tenant_id)
            known_refs = {row["external_ref"] for row in existing}
            mapped = [claim for claim in mapped if claim["external_ref"] not in known_refs]
            if not mapped:
                if validation_tx:
                    await validation_tx.rollback()
                return 0
        for claim in mapped:
            claims.append((
                claim["id"], tenant_id, claim["external_ref"], claim["numero_sinistro"], claim["compagnia"], claim["compagnia_id"],
                claim["stato_corrente"], claim["nome_assicurato"], claim["numero_polizza"], claim["agenzia"],
                claim["garanzia"], claim["richiesta"], claim["liquidato"], claim["danno_accertato"],
                _when(claim["data_sinistro"]), _when(claim["data_incarico"]), _when(claim["data_assegnazione"]),
                _when(claim["data_invio_atto"]), _when(claim["data_ritorno_atto"]), _when(claim["data_revoca"]),
                _when(claim["closed_at"]), now,
                json.dumps(claim["substati"]),
            ))
            workflow = claim["workflow"]
            workflows.append((
                claim["id"], tenant_id, workflow["salesforce_id"], workflow["company_claim_number"],
                workflow["ispettorato"], workflow["liquidatore"], workflow["salesforce_status"],
                workflow["closed_on"], workflow["outcome"], workflow["expected_close_on"],
                json.dumps(workflow["passages"]) if workflow["passages"] is not None else None,
                json.dumps(workflow["checks"]) if workflow["checks"] is not None else None,
                workflow["reclaim_model"], workflow["chiari_state"],
            ))
            for index, event in enumerate(claim["events"]):
                events.append((
                    str(uuid.uuid5(uuid.NAMESPACE_URL, f"{claim['id']}:evento:{index}")),
                    tenant_id, claim["id"], event["event_type"], _when(event["event_time"]) or now,
                    json.dumps({"descrizione": event["description"]}),
                ))
            for revision in claim["revisions"]:
                revisions.append((
                    str(uuid.uuid5(uuid.NAMESPACE_URL, f"{claim['id']}:revisione:{revision['revision_number']}")),
                    tenant_id, claim["id"], revision["revision_number"],
                    json.dumps(revision["input_json"]), json.dumps(revision["calculation_json"]),
                    revision["calculation_hash"], revision["economic_hash"], revision["liquidabile"],
                    _when(revision["approved_at"]), _when(revision["updated_at"]) or now,
                ))
            for index, atto in enumerate(claim["atti"]):
                atti.append((
                    str(uuid.uuid5(uuid.NAMESPACE_URL, f"{claim['id']}:atto:{atto['kind']}:{index}")),
                    tenant_id, claim["id"], atto["kind"], atto.get("amount"),
                    _when(atto.get("sent_at")), _when(atto.get("signed_at")), atto.get("fingerprint"), now,
                ))
            for group in claim["groups"]:
                key = f"{group['kind']}:{group['external_key']}"
                if key in seen_groups:
                    continue
                seen_groups.add(key)
                group_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{tenant_id}:{key}"))
                groups.append((group_id, tenant_id, group["kind"], group["external_key"], group["reason"], now))
                for member_ref in group["members"]:
                    member = by_ref.get(member_ref)
                    if member is None:
                        continue
                    members.append((
                        str(uuid.uuid5(uuid.NAMESPACE_URL, f"{group_id}:{member['id']}")),
                        tenant_id, group_id, member["id"],
                    ))
        async with conn.transaction():
            vittoria_id = await ensure_vittoria_company(conn, tenant_id, now)
            claims = [(*row[:5], vittoria_id if row[5] else None, *row[6:]) for row in claims]
            await conn.executemany(
                """
                INSERT INTO claims (
                    id, tenant_id, external_ref, numero_sinistro, compagnia, compagnia_id, stato_corrente,
                    nome_assicurato, numero_polizza, agenzia, garanzia, richiesta, liquidato,
                    danno_accertato, data_sinistro, data_incarico, data_assegnazione, data_invio_atto,
                    data_ritorno_atto, data_revoca, closed_at, created_at, updated_at,
                    priority, version, iban, sinistro_collegato, sopralluogo, giustificativi,
                    foto, oltre_dieci_beni, concordata, negativa, ubicazione_validata,
                    stato_substati
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7,
                    $8, $9, $10, $11, $12, $13,
                    $14, $15, $16, $17, $18, $19, $20, $21, $22, $22,
                    0, 1, false, false, false, false,
                    false, false, false, false, false,
                    $23::jsonb
                )
                """ + ("" if only_new else """
                ON CONFLICT (id) DO UPDATE SET
                    compagnia = EXCLUDED.compagnia,
                    compagnia_id = COALESCE(EXCLUDED.compagnia_id, claims.compagnia_id),
                    stato_corrente = EXCLUDED.stato_corrente,
                    stato_substati = EXCLUDED.stato_substati,
                    nome_assicurato = EXCLUDED.nome_assicurato,
                    numero_sinistro = EXCLUDED.numero_sinistro,
                    numero_polizza = EXCLUDED.numero_polizza,
                    liquidato = EXCLUDED.liquidato,
                    richiesta = EXCLUDED.richiesta,
                    danno_accertato = EXCLUDED.danno_accertato,
                    data_incarico = EXCLUDED.data_incarico,
                    data_assegnazione = EXCLUDED.data_assegnazione,
                    data_invio_atto = EXCLUDED.data_invio_atto,
                    data_ritorno_atto = EXCLUDED.data_ritorno_atto,
                    data_revoca = EXCLUDED.data_revoca,
                    closed_at = EXCLUDED.closed_at,
                    updated_at = EXCLUDED.updated_at
                """),
                claims,
            )
            await conn.executemany(
                """
                INSERT INTO claim_workflows (
                    claim_id, tenant_id, salesforce_id, company_claim_number, ispettorato,
                    liquidatore, salesforce_status, closed_on, outcome, expected_close_on,
                    passages_json, checks_json, reclaim_model, tenant_state_code
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11::json, $12::json, $13, $14)
                ON CONFLICT (claim_id) DO UPDATE SET
                    salesforce_id = EXCLUDED.salesforce_id,
                    salesforce_status = EXCLUDED.salesforce_status,
                    closed_on = EXCLUDED.closed_on,
                    outcome = EXCLUDED.outcome,
                    reclaim_model = EXCLUDED.reclaim_model,
                    passages_json = EXCLUDED.passages_json,
                    checks_json = EXCLUDED.checks_json,
                    tenant_state_code = EXCLUDED.tenant_state_code
                """,
                workflows,
            )
            await conn.executemany(
                """
                INSERT INTO claim_events (id, tenant_id, claim_id, event_type, event_time, data_json, source)
                VALUES ($1, $2, $3, $4, $5, $6::json, 'import_chiari')
                ON CONFLICT (id) DO NOTHING
                """,
                events,
            )
            await conn.executemany(
                """
                INSERT INTO claim_estimate_revisions (
                    id, tenant_id, claim_id, revision_number, input_json, calculation_json,
                    calculation_hash, economic_hash, liquidabile, approved_at, created_at
                )
                VALUES ($1, $2, $3, $4, $5::json, $6::json, $7, $8, $9, $10, $11)
                ON CONFLICT (claim_id, revision_number) DO UPDATE SET
                    economic_hash = EXCLUDED.economic_hash,
                    liquidabile = EXCLUDED.liquidabile,
                    approved_at = COALESCE(claim_estimate_revisions.approved_at, EXCLUDED.approved_at)
                """,
                revisions,
            )
            await conn.executemany(
                """
                INSERT INTO claim_atti (
                    id, tenant_id, claim_id, kind, amount, sent_at, signed_at, fingerprint, created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                ON CONFLICT (id) DO NOTHING
                """,
                atti,
            )
            if groups:
                await conn.executemany(
                    """
                    INSERT INTO claim_groups (id, tenant_id, kind, external_key, reason, created_at)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (tenant_id, kind, external_key) DO NOTHING
                    """,
                    groups,
                )
            if members:
                await conn.executemany(
                    """
                    INSERT INTO claim_group_members (id, tenant_id, group_id, claim_id)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (group_id, claim_id) DO NOTHING
                    """,
                    members,
                )
        if validation_tx:
            await validation_tx.rollback()
        return len(mapped)
    finally:
        await conn.close()


async def backfill_missing(mapped: list[dict], *, validate: bool = False) -> None:
    """Integra solo date mancanti e compagnia, senza sovrascrivere il lavoro PerX."""
    import asyncpg

    dsn, kwargs = _connection_params()
    conn = await asyncpg.connect(dsn, **kwargs)
    validation_tx = conn.transaction() if validate else None
    if validation_tx:
        await validation_tx.start()
    try:
        async with conn.transaction():
            tenant_id = await conn.fetchval("SELECT id FROM tenants WHERE slug = 'chiari'")
            if not tenant_id:
                raise RuntimeError("Tenant chiari non trovato: nessuna modifica eseguita")
            company_id = await ensure_vittoria_company(conn, tenant_id, datetime.now(timezone.utc))
            rows = [(
                tenant_id, claim["external_ref"],
                _when(claim["data_incarico"]), _when(claim["data_assegnazione"]),
                _when(claim["data_invio_atto"]), _when(claim["data_ritorno_atto"]),
                _when(claim["data_revoca"]), _when(claim["closed_at"]),
                company_id if claim["compagnia_id"] else None,
            ) for claim in mapped]
            await conn.executemany(
                """
                UPDATE claims SET
                    data_incarico = COALESCE(data_incarico, $3::timestamptz),
                    data_assegnazione = COALESCE(data_assegnazione, $4::timestamptz),
                    data_invio_atto = COALESCE(data_invio_atto, $5::timestamptz),
                    data_ritorno_atto = COALESCE(data_ritorno_atto, $6::timestamptz),
                    data_revoca = COALESCE(data_revoca, $7::timestamptz),
                    closed_at = CASE WHEN lower(stato_corrente) IN ('chiusa', 'chiuso')
                                     THEN COALESCE(closed_at, $8::timestamptz) ELSE closed_at END,
                    compagnia_id = COALESCE(compagnia_id, $9::varchar)
                WHERE tenant_id = $1 AND external_ref = $2 AND (
                    (data_incarico IS NULL AND $3::timestamptz IS NOT NULL) OR
                    (data_assegnazione IS NULL AND $4::timestamptz IS NOT NULL) OR
                    (data_invio_atto IS NULL AND $5::timestamptz IS NOT NULL) OR
                    (data_ritorno_atto IS NULL AND $6::timestamptz IS NOT NULL) OR
                    (data_revoca IS NULL AND $7::timestamptz IS NOT NULL) OR
                    (closed_at IS NULL AND $8::timestamptz IS NOT NULL AND lower(stato_corrente) IN ('chiusa', 'chiuso')) OR
                    (compagnia_id IS NULL AND $9::varchar IS NOT NULL)
                )
                """,
                rows,
            )
        if validation_tx:
            await validation_tx.rollback()
    finally:
        await conn.close()


def _can_sync_state(claim: dict, existing: dict) -> bool:
    """Una scelta PerX o una modifica più recente ha sempre la precedenza."""
    changed = _when(claim.get("state_changed_at"))
    updated = existing.get("updated_at")
    return bool(
        changed and updated and changed > updated
        and existing.get("manual_state_at") is None
        and existing.get("stato_corrente") != claim["stato_corrente"]
    )


async def sync_preview(mapped: list[dict]) -> tuple[str, dict[str, int]]:
    import asyncpg

    dsn, kwargs = _connection_params()
    conn = await asyncpg.connect(dsn, **kwargs)
    try:
        tenant_id = await conn.fetchval("SELECT id FROM tenants WHERE slug = 'chiari'")
        if not tenant_id:
            raise RuntimeError("Tenant chiari non trovato: nessuna modifica eseguita")
        rows = await conn.fetch(
            """SELECT c.external_ref, c.stato_corrente, c.updated_at, w.manual_state_at
               FROM claims c LEFT JOIN claim_workflows w ON w.claim_id = c.id AND w.tenant_id = c.tenant_id
               WHERE c.tenant_id = $1""",
            tenant_id,
        )
        existing = {row["external_ref"]: dict(row) for row in rows}
        counts = {
            "nuove_pratiche": sum(claim["external_ref"] not in existing for claim in mapped),
            "stati_sorgente_piu_recenti": sum(
                _can_sync_state(claim, existing[claim["external_ref"]])
                for claim in mapped if claim["external_ref"] in existing
            ),
        }
        return tenant_id, counts
    finally:
        await conn.close()


async def sync_newer_states(mapped: list[dict], tenant_id: str, *, validate: bool = False) -> int:
    import asyncpg

    dsn, kwargs = _connection_params()
    conn = await asyncpg.connect(dsn, **kwargs)
    validation_tx = conn.transaction() if validate else None
    if validation_tx:
        await validation_tx.start()
    changed_count = 0
    try:
        async with conn.transaction():
            candidates = {claim["external_ref"]: claim for claim in mapped if claim.get("state_changed_at")}
            rows = await conn.fetch(
                """SELECT c.id, c.external_ref, c.stato_corrente, c.updated_at, w.manual_state_at
                   FROM claims c JOIN claim_workflows w ON w.claim_id = c.id AND w.tenant_id = c.tenant_id
                   WHERE c.tenant_id = $1 AND c.external_ref = ANY($2::varchar[])
                   ORDER BY c.id FOR UPDATE OF c, w""",
                tenant_id, list(candidates),
            )
            changes = [(candidates[row["external_ref"]], row) for row in rows
                       if _can_sync_state(candidates[row["external_ref"]], dict(row))]
            now = datetime.now(timezone.utc)
            await conn.executemany(
                """UPDATE claims SET stato_corrente=$3::varchar, stato_substati=$4::jsonb,
                       closed_at=CASE WHEN $3::varchar='chiusa' THEN COALESCE($5,closed_at) ELSE closed_at END,
                       updated_at=$6
                   WHERE tenant_id=$1 AND id=$2""",
                [(tenant_id, row["id"], claim["stato_corrente"], json.dumps(claim["substati"]),
                  _when(claim["closed_at"]), now) for claim, row in changes],
            )
            await conn.executemany(
                "UPDATE claim_workflows SET tenant_state_code=$3 WHERE tenant_id=$1 AND claim_id=$2",
                [(tenant_id, row["id"], claim["chiari_stato"]) for claim, row in changes],
            )
            await conn.executemany(
                """INSERT INTO claim_events (id, tenant_id, claim_id, event_type, event_time, data_json, source)
                   VALUES ($1,$2,$3,'stato',$4,$5::json,'import_chiari_sync') ON CONFLICT (id) DO NOTHING""",
                [(str(uuid.uuid5(uuid.NAMESPACE_URL, f"{row['id']}:sync-stato:{claim['state_changed_at']}:{claim['chiari_stato']}")),
                  tenant_id, row["id"], _when(claim["state_changed_at"]),
                  json.dumps({"descrizione": "Stato aggiornato dalla sorgente Chiari più recente.",
                              "precedente": row["stato_corrente"], "nuovo": claim["stato_corrente"]}))
                 for claim, row in changes],
            )
            changed_count = len(changes)
        if validation_tx:
            await validation_tx.rollback()
        return changed_count
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import pratiche Chiari")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--backfill-missing", action="store_true",
        help="Integra solo date e compagnia mancanti nei sinistri esistenti, preservando gli stati.",
    )
    parser.add_argument(
        "--sync", action="store_true",
        help="Inserisce pratiche nuove e aggiorna solo stati sorgente più recenti, senza sovrascrivere scelte PerX.",
    )
    parser.add_argument(
        "--validate", action="store_true",
        help="Con --sync verifica le scritture in transazioni annullate, senza salvare i dati.",
    )
    args = parser.parse_args()
    path = Path(args.source)
    if not path.is_file():
        raise SystemExit(f"File non trovato: {path}")
    mapped = load_mapped(path, TENANT_ID)
    print(json.dumps(summarize(mapped), ensure_ascii=False, indent=2))
    if args.sync:
        tenant_id, preview = asyncio.run(sync_preview(mapped))
        if tenant_id != TENANT_ID:
            raise SystemExit("L'ID del tenant non coincide: non procedo con gli ID deterministici.")
        print(json.dumps(preview, ensure_ascii=False))
    if args.validate:
        if not args.sync or args.apply:
            raise SystemExit("--validate richiede --sync e non può essere combinato con --apply.")
        inserted = asyncio.run(apply(mapped, tenant_id, only_new=True, validate=True))
        updated = asyncio.run(sync_newer_states(mapped, tenant_id, validate=True))
        asyncio.run(backfill_missing(mapped, validate=True))
        print(f"Validazione annullata: {inserted} pratiche e {updated} stati verificati, nessuna scrittura salvata.")
        return
    if not args.apply:
        print("Prova a vuoto: nessuna scrittura. I documenti restano nella cartella locale.")
        return
    if args.sync:
        inserted = asyncio.run(apply(mapped, tenant_id, only_new=True))
        updated = asyncio.run(sync_newer_states(mapped, tenant_id))
        asyncio.run(backfill_missing(mapped))
        print(f"Sincronizzazione: {inserted} pratiche nuove, {updated} stati aggiornati, date mancanti integrate.")
    elif args.backfill_missing:
        asyncio.run(backfill_missing(mapped))
        print("Date e compagnie mancanti integrate. Stati e dati già presenti sono invariati.")
    else:
        asyncio.run(apply(mapped, TENANT_ID))
        print("Import scritto sul tenant chiari. I file del dossier non sono stati copiati.")


if __name__ == "__main__":
    main()
