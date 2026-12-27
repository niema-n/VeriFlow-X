"""DASH.46 — vérification INDÉPENDANTE des anomalies, doublons et montants : SQL exécuté par PostgreSQL lui-même.

    python -m scripts.p7.verifier_dashboard_pg <conteneur_postgres> <url> <fichier_comptes> [compte]

Aucune ligne du code applicatif n'est importée : les règles sont réécrites en SQL, en lecture seule, puis comparées à
la réponse de /api/v1/dashboard/summary. Code de sortie 0 seulement si tout concorde.
"""

import json
import subprocess
import sys

import httpx

SQL = r"""
with last as (
  select distinct on (document_id) document_id, created_at, warnings::jsonb w, extracted_fields::jsonb f
  from extraction_results where run_kind = 'analysis' order by document_id, id desc),
inv as (
  select i.*, d.supplier entered, l.w, l.f, l.created_at read_at,
         exists(select 1 from invoice_corrections c where c.invoice_id = i.id) corrected
  from invoices i join documents d on d.id = i.document_id left join last l on l.document_id = i.document_id),
raw as (  -- avertissements enregistrés (ceux de l'exécution et ceux des champs), sans doublon
  select distinct inv.id invoice_id, x.message
  from inv, lateral (select jsonb_array_elements_text(coalesce(inv.w, '[]'::jsonb)) as message
                     union select jsonb_array_elements_text(coalesce(inv.f -> 'warnings', '[]'::jsonb))) x
  where not inv.corrected or btrim(x.message) <> ''),
fixed as (  -- champs corrigés après la lecture et toujours égaux à la valeur enregistrée
  select distinct c.invoice_id, c.field_name
  from invoice_corrections c join inv on inv.id = c.invoice_id
  where c.corrected_at >= inv.read_at and c.id = (select max(k.id) from invoice_corrections k
        where k.invoice_id = c.invoice_id and k.field_name = c.field_name)
    and c.new_value is not distinct from (to_jsonb(inv) ->> c.field_name)),
alias(code, field) as (values ('supplier', 'supplier_name'), ('customer', 'customer_name')),
opened as (
  select r.invoice_id, r.message from raw r join inv on inv.id = r.invoice_id where not inv.corrected
  union all
  select r.invoice_id, r.message from raw r join inv on inv.id = r.invoice_id
  where inv.corrected and r.message <> 'Incohérence : HT + TVA différent du TTC.'
    and not (r.message like 'Champ ambigu ou invalide : %' and exists(select 1 from fixed where fixed.invoice_id = inv.id
             and fixed.field_name = coalesce((select field from alias where code =
                 rtrim(split_part(r.message, ' : ', 2), '.')), rtrim(split_part(r.message, ' : ', 2), '.'))))
    and not (r.message like 'Champs non détectés ou non fiables : %' and not exists(
             select 1 from unnest(string_to_array(rtrim(split_part(r.message, ' : ', 2), '.'), ', ')) n
             where coalesce((select field from alias where code = n), n)
                   not in (select field_name from fixed where fixed.invoice_id = inv.id)))
  union all
  select id, 'Incohérence : HT + TVA différent du TTC.' from inv
  where corrected and subtotal_ht + vat_amount <> total_ttc
    and not exists(select 1 from raw r where r.invoice_id = inv.id and r.message = 'Incohérence : HT + TVA différent du TTC.'
                   and false)),
gap as (select distinct invoice_id from opened where message = 'Incohérence : HT + TVA différent du TTC.'),
open as (  -- un total incohérent : le rejet des trois montants n'est pas compté en plus
  select o.invoice_id, o.message from opened o where o.invoice_id not in (select invoice_id from gap)
  union all
  select o.invoice_id, case when o.message like 'Champs non détectés ou non fiables : %' then regexp_replace(
           regexp_replace(o.message, '(, )?(subtotal_ht|vat_amount|total_ttc)', '', 'g'), ' : , ', ' : ') else o.message end
  from opened o join gap using (invoice_id)
  where o.message !~ '^Champ ambigu ou invalide : (subtotal_ht|vat_amount|total_ttc)\.$'
    and o.message !~ '^Champs non détectés ou non fiables : (subtotal_ht|vat_amount|total_ttc)(, (subtotal_ht|vat_amount|total_ttc))*\.$'),
k as (
  select invoice_id, case when message ~* '(montant|total|tva|incoh)' then 'financial' else 'field' end kind from open
  union all
  select id, 'financial' from inv where not corrected and f ->> 'amounts_consistent' = 'false'
    and not exists(select 1 from open o where o.invoice_id = inv.id and o.message ~* '(montant|total|tva|incoh)')
  union all
  select inv.id, 'field' from inv, lateral (values
      ('invoice_number', inv.invoice_number), ('invoice_date', inv.invoice_date::text), ('supplier', inv.supplier_name),
      ('total_ttc', inv.total_ttc::text), ('currency', inv.currency)) m(name, value)
  where m.value is null and not coalesce(inv.f -> 'verification' -> 'withheld' ? m.name, false)
    and not exists(select 1 from open o where o.invoice_id = inv.id and position(m.name in o.message) > 0)
  union all
  select id, 'field' from (
    select id, supplier_name,
      btrim(regexp_replace(regexp_replace(regexp_replace(lower(translate(entered, 'ÀÂÄÉÈÊËÎÏÔÖÙÛÜÇàâäéèêëîïôöùûüç', 'AAAEEEEIIOOUUUCaaaeeeeiioouuuc')), '[^a-z0-9]+', ' ', 'g'),
        '\y(sarl|sa|sas|ltd|llc|inc|gmbh|plc|pty|limited|co|company|ste|societe)\y', ' ', 'g'), '\s+', ' ', 'g')) a,
      btrim(regexp_replace(regexp_replace(regexp_replace(lower(translate(coalesce(supplier_name, ''), 'ÀÂÄÉÈÊËÎÏÔÖÙÛÜÇàâäéèêëîïôöùûüç', 'AAAEEEEIIOOUUUCaaaeeeeiioouuuc')), '[^a-z0-9]+', ' ', 'g'),
        '\y(sarl|sa|sas|ltd|llc|inc|gmbh|plc|pty|limited|co|company|ste|societe)\y', ' ', 'g'), '\s+', ' ', 'g')) b
    from inv) s
  where not coalesce((select c.new_value is not distinct from s.supplier_name from invoice_corrections c
                      where c.invoice_id = s.id and c.field_name = 'supplier_name' order by c.id desc limit 1), false)
    and supplier_name is not null and a <> '' and b <> '' and a <> b and position(a in b) = 0 and position(b in a) = 0
  union all
  select id, 'duplicate' from (
    select id, count(*) over (partition by lower(btrim(supplier_name)), lower(btrim(invoice_number)), total_ttc) n
    from invoices where supplier_name is not null and supplier_name <> '' and invoice_number is not null and invoice_number <> '') g
  where n > 1
  union all
  select null::bigint, 'unanalysed' from documents d
  where d.document_type = 'invoice' and not exists(select 1 from invoices i where i.document_id = d.id))
select json_build_object(
  'by_kind', (select json_object_agg(kind, n) from (select kind, count(*) n from k group by kind) t),
  'total', (select count(*) from k),
  'billed', (select json_object_agg(currency, c) from (select currency, (sum(total_ttc) * 100)::bigint c from invoices
             where total_ttc is not null and currency is not null group by currency) t));
"""


def main(container, url, accounts, name="demo.operateur"):
    done = subprocess.run(["docker", "exec", "-i", container, "sh", "-c",
                           'psql -p 5441 -U $POSTGRES_USER -d $POSTGRES_DB -At -v ON_ERROR_STOP=1'],
                          input=("set default_transaction_read_only = on;\n" + SQL).encode("utf-8"),
                          capture_output=True, check=False)
    if done.returncode:
        print(done.stderr.decode("utf-8", "replace")[:600])
        return 2
    database = json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])
    with open(accounts, encoding="utf-8-sig") as handle:
        password = json.load(handle)["accounts"][name]["password"]
    with httpx.Client(base_url=url, timeout=120) as client:
        client.post("/api/v1/auth/login", json={"username": name, "password": password}).raise_for_status()
        api = client.get("/api/v1/dashboard/summary").json()
    shown = {"by_kind": {item["name"]: item["value"] for item in api["anomalies"]["by_kind"]},
             "total": api["anomalies"]["total"], "billed": api["amounts"]["billed"]}
    for key in ("by_kind", "total", "billed"):
        print(f"{key:8s} base {database[key]}\n{'':8s} API  {shown[key]}  {'OK' if database[key] == shown[key] else 'ÉCART'}")
    return 0 if database == shown else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
