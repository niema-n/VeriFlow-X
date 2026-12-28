"""Agrégats du tableau de bord calculés PAR PostgreSQL : une requête par point d'accès, aucune ligne rapatriée.

Les règles sont celles de `dashboard_summary` / `dashboard_service` (implémentations Python, utilisées sous SQLite et
comme référence : `tests/test_dashboard_pg.py` compare les deux résultats sur les mêmes données). La mise en forme
(tris, arrondis, regroupement par mois) reste commune et faite en Python sur des résultats de taille bornée.
"""

from sqlalchemy import text

from backend.app.core import money

INCONSISTENT = "Incohérence : HT + TVA différent du TTC."
NO_DETAIL = "L'extraction demande une revue sans détail des anomalies."
LEGAL = r"\y(sarl|sa|sas|ltd|llc|inc|gmbh|plc|pty|limited|co|company|ste|societe)\y"


def _key(column: str) -> str:
    """Même normalisation que `supplier_key` : sans accents, en minuscules, sans forme juridique."""
    folded = f"lower(regexp_replace(normalize(coalesce({column}, ''), NFD), '[\\u0300-\\u036f]', '', 'g'))"
    words = f"regexp_replace({folded}, '[^a-z0-9]+', ' ', 'g')"
    return f"btrim(regexp_replace(regexp_replace({words}, '{LEGAL}', ' ', 'g'), '\\s+', ' ', 'g'))"


def _strings(expression: str) -> str:
    return (f"(select jsonb_array_elements_text({expression}) "
            f"where jsonb_typeof({expression}) = 'array')")


# Une ligne par document : facture, provenance et nombre d'anomalies ouvertes (doublons calculés ensuite, sur le périmètre).
FACTS = f"""
latest as (
  select distinct on (document_id) document_id, warnings::jsonb as warnings, extracted_fields::jsonb as fields
  from extraction_results where run_kind = 'analysis' order by document_id, id desc),
corrected as (select distinct invoice_id from invoice_corrections),
-- factures corrigées : avertissements non levés par une correction (mêmes règles que l'approbation)
source as (
  select i.id as invoice_id, s.created_at, s.warnings::jsonb as warnings, s.extracted_fields::jsonb as fields
  from invoices i join corrected c on c.invoice_id = i.id
  join lateral (select * from extraction_results e where e.document_id = i.document_id and e.run_kind = 'analysis'
                order by e.created_at desc, e.id desc limit 1) s on true),
stored as (
  select source.invoice_id, w.message from source
  cross join lateral ({_strings("source.warnings")} union select jsonb_array_elements_text(source.fields -> 'warnings')
                      where jsonb_typeof(source.fields -> 'warnings') = 'array') w(message)
  where btrim(w.message) <> ''),
fixed as (
  select distinct on (c.invoice_id, c.field_name) c.invoice_id, c.field_name, c.new_value
  from invoice_corrections c join source s on s.invoice_id = c.invoice_id and c.corrected_at >= s.created_at
  order by c.invoice_id, c.field_name, c.corrected_at desc, c.id desc),
resolved as (  -- champs corrigés dont la valeur est toujours en base, un tableau par facture
  select f.invoice_id, array_agg(f.field_name::text) as names from fixed f join invoices i on i.id = f.invoice_id
  where f.field_name in ('invoice_number', 'invoice_date', 'supplier_name', 'customer_name', 'subtotal_ht',
                         'vat_amount', 'total_ttc', 'currency')
    and f.new_value is not distinct from (to_jsonb(i) ->> f.field_name)
  group by f.invoice_id),
open_corrected as (
  select s.invoice_id, s.message from stored s left join resolved r on r.invoice_id = s.invoice_id
  -- l'incohérence lue n'est levée que si les trois montants sont en base (donc revérifiables)
  where (s.message <> :inconsistent or exists(select 1 from invoices x where x.id = s.invoice_id
          and (x.subtotal_ht is null or x.vat_amount is null or x.total_ttc is null)))
    and not (s.message like 'Champ ambigu ou invalide : %' and coalesce(case
          rtrim(substr(s.message, length('Champ ambigu ou invalide : ') + 1), '.')
          when 'supplier' then 'supplier_name' when 'customer' then 'customer_name'
          else rtrim(substr(s.message, length('Champ ambigu ou invalide : ') + 1), '.') end = any(r.names), false))
    and not (s.message like 'Champs non détectés ou non fiables : %'
        and rtrim(substr(s.message, length('Champs non détectés ou non fiables : ') + 1), '.') <> ''
        and not exists(
          select 1 from unnest(string_to_array(
              rtrim(substr(s.message, length('Champs non détectés ou non fiables : ') + 1), '.'), ',')) n
          where not coalesce(case btrim(n) when 'supplier' then 'supplier_name' when 'customer' then 'customer_name'
                             else btrim(n) end = any(r.names), false)))
  union
  select s.invoice_id, :no_detail from source s
  where not exists(select 1 from stored x where x.invoice_id = s.invoice_id) and s.fields ->> 'requires_review' = 'true'
  union
  select i.id, :inconsistent from invoices i join corrected c on c.invoice_id = i.id
  where i.subtotal_ht >= 0 and i.vat_amount >= 0 and i.total_ttc >= 0 and i.subtotal_ht + i.vat_amount <> i.total_ttc),
accepted as (  -- acceptations encore en vigueur (mêmes règles que anomaly_service.in_force)
  select a.invoice_id, a.message from anomaly_acceptances a join invoices i on i.id = a.invoice_id
  where a.extraction_id = (select max(e.id) from extraction_results e
                           where e.document_id = i.document_id and e.run_kind = 'analysis')
    and not exists(select 1 from invoice_corrections c where c.invoice_id = a.invoice_id
                   and c.field_name in ('subtotal_ht', 'vat_amount', 'total_ttc', 'currency')
                   and c.corrected_at > a.accepted_at)),
raw_open as (
  select invoice_id, message from open_corrected
  union all
  select i.id, w.message from invoices i join latest l on l.document_id = i.document_id
  cross join lateral {_strings("l.warnings")} w(message)
  where not exists(select 1 from corrected c where c.invoice_id = i.id)),
-- même regroupement que `merge_root_causes` : un total incohérent explique le rejet des trois montants
flags as (select invoice_id, bool_or(message = :inconsistent) as inconsistent from raw_open group by invoice_id),
open as (
  select invoice_id, message from (
    select r.invoice_id, case
        when f.inconsistent and r.message in ('Champ ambigu ou invalide : subtotal_ht.',
             'Champ ambigu ou invalide : vat_amount.', 'Champ ambigu ou invalide : total_ttc.') then null
        when f.inconsistent and r.message like 'Champs non détectés ou non fiables : %' then (
             select 'Champs non détectés ou non fiables : ' || string_agg(btrim(n), ', ' order by position) || '.'
             from unnest(string_to_array(rtrim(substr(r.message, length('Champs non détectés ou non fiables : ') + 1), '.'), ','))
                  with ordinality u(n, position)
             where btrim(n) not in ('subtotal_ht', 'vat_amount', 'total_ttc'))
        else r.message end as message
    from raw_open r join flags f on f.invoice_id = r.invoice_id) merged
  where message is not null
    and not exists(select 1 from accepted x where x.invoice_id = merged.invoice_id and x.message = merged.message)),
confirmed as (  -- dernière décision humaine sur le fournisseur
  select distinct on (invoice_id) invoice_id, new_value from invoice_corrections where field_name = 'supplier_name'
  order by invoice_id, id desc),
per_invoice as (
  select invoice_id, count(*) filter (where message ~* '(montant|total|tva|incoh)') as financial,
         count(*) filter (where message !~* '(montant|total|tva|incoh)') as other,
         string_agg(message, E'\\n') as messages from open group by invoice_id),
-- clé de comparaison calculée une fois par nom distinct (les expressions régulières dominaient le temps de calcul)
names as materialized (
  select name, {_key("name")} as key from (select supplier as name from documents
                                          union select supplier_name from invoices) x where name is not null),
facts as materialized (
  select d.id, ((d.created_at - make_interval(mins => :offset)) at time zone 'UTC')::date as day, d.supplier,
    d.document_type as type, i.id is not null as invoiced, i.invoice_number as number, i.supplier_name as read_supplier,
    i.total_ttc as total, i.currency, i.validation_status as status, i.requires_review as review,
    case when i.id is not null then coalesce(l.fields -> 'verification' ->> 'text_source', 'unknown') end as source,
    (select string_agg(engine, ' + ' order by engine collate "C") from (
        select distinct coalesce(nullif(p ->> 'ocr_engine', ''), p ->> 'method') as engine
        from jsonb_array_elements(case when jsonb_typeof(l.fields -> 'provenance' -> 'pages') = 'array'
                                       then l.fields -> 'provenance' -> 'pages' else '[]'::jsonb end) p
        where i.id is not null and coalesce(p ->> 'method', '') <> 'pymupdf') e) as engines,
    coalesce(n.financial, 0)
      + (i.id is not null and c.invoice_id is null
         and l.fields ->> 'amounts_consistent' = 'false' and coalesce(n.financial, 0) = 0
         and not exists(select 1 from accepted x where x.invoice_id = i.id
                        and x.message ~* '(montant|total|tva|incoh)'))::int as financial,
    coalesce(n.other, 0) + coalesce((
        select count(*) from (values ('invoice_number', i.invoice_number), ('invoice_date', i.invoice_date::text),
              ('supplier', i.supplier_name), ('total_ttc', i.total_ttc::text), ('currency', i.currency)) m(name, value)
        where i.id is not null and m.value is null
          and not coalesce(l.fields -> 'verification' -> 'withheld' ? m.name, false)
          and position(m.name in coalesce(n.messages, '')) = 0), 0)
      + coalesce((i.supplier_name is not null and (h.invoice_id is null or h.new_value is distinct from i.supplier_name)
                  and a.key <> '' and b.key <> '' and a.key <> b.key
                  and position(a.key in b.key) = 0 and position(b.key in a.key) = 0)::int, 0) as field,
    (i.id is null and d.document_type = 'invoice')::int as unanalysed
  from documents d
  left join invoices i on i.document_id = d.id
  left join latest l on l.document_id = d.id
  left join per_invoice n on n.invoice_id = i.id
  left join corrected c on c.invoice_id = i.id
  left join names a on a.name = d.supplier
  left join names b on b.name = i.supplier_name
  left join confirmed h on h.invoice_id = i.id)
"""

FILTERED = """
  select * from facts where (cast(:supplier as text) is null or supplier = :supplier)
    and (cast(:document_type as text) is null or type = :document_type)
    and (cast(:currency as text) is null or currency = :currency)
    and (cast(:status as text) is null or status = :status)
    and (cast(:source as text) is null or source = :source)
"""


def _minor_factor() -> str:
    """Facteur vers la plus petite unité de la devise de la ligne (100 pour EUR, 1000 pour TND, 1 pour JPY)."""
    cases = []
    for units in sorted(set(money.MINOR_UNITS.values()) - {money.DEFAULT_MINOR_UNITS}):
        codes = ", ".join(f"'{code}'" for code, places in money.MINOR_UNITS.items() if places == units)
        cases.append(f"when currency in ({codes}) then {10 ** units}")
    return f"(case {' '.join(cases)} else {10 ** money.DEFAULT_MINOR_UNITS} end)"


MINOR_FACTOR = _minor_factor()


def _aggregate(name: str) -> str:
    """Objet JSON d'indicateurs pour l'ensemble « name » (période courante ou précédente)."""
    cents = lambda where: (f"(select coalesce(json_object_agg(currency, c), '{{}}') from (select currency, "
                           f"(sum(total) * {MINOR_FACTOR})::bigint as c from {name} where invoiced and total is not null "
                           f"and coalesce(currency, '') <> '' {where} group by currency) x)")
    tally = lambda column, where="true": (f"(select coalesce(json_object_agg(k, n), '{{}}') from (select {column} as k, "
                                          f"count(*) as n from {name} where {where} group by 1) x)")
    return f"""json_build_object(
  'documents', (select count(*) from {name}),
  'by_type', {tally("type")},
  'invoices', (select count(*) from {name} where invoiced),
  'statuses', {tally("status", "invoiced")},
  'needs_correction', (select count(*) from {name} where status = 'pending' and review),
  'awaiting_approval', (select count(*) from {name} where status = 'pending' and not review),
  'kinds', (select json_build_object('financial', coalesce(sum(financial), 0), 'field', coalesce(sum(field), 0),
                                     'unanalysed', coalesce(sum(unanalysed), 0),
                                     'duplicate', count(*) filter (where duplicated)) from {name}),
  'top_suppliers', (select coalesce(json_agg(json_build_object('name', supplier, 'value', n)), '[]') from (
      select supplier, sum(financial + field + unanalysed + duplicated::int) as n from {name} where supplier <> 'Fournisseur à confirmer' group by supplier
      having sum(financial + field + unanalysed + duplicated::int) > 0 order by n desc, supplier collate "C" limit 5) x),
  'billed', {cents("")}, 'approved', {cents("and status = 'approved'")}, 'pending', {cents("and status = 'pending'")},
  'without_amount', (select count(*) from {name} where invoiced and (total is null or coalesce(currency, '') = '')),
  'matching', (select json_build_object(
      'by_status', coalesce((select json_object_agg(status, n) from (
          select status, count(*) as n from latest_matching where invoice_document_id in (select id from {name})
          group by status) x), '{{}}'),
      'total', coalesce(sum(lines_total), 0), 'matched', coalesce(sum(lines_matched), 0),
      'discrepancy', coalesce(sum(lines_discrepancy), 0))
    from latest_matching where invoice_document_id in (select id from {name})),
  'text_sources', {tally("source", "invoiced")},
  'ocr_engines', {tally("coalesce(engines, 'non enregistré')", "invoiced and source <> 'native'")})"""


def _scoped(name: str, start: str, end: str) -> str:
    return f"""{name} as materialized (
  select p.*, (coalesce(p.read_supplier, '') <> '' and coalesce(p.number, '') <> '' and count(*) over (
      partition by lower(btrim(p.read_supplier)), lower(btrim(p.number)), p.total) > 1) as duplicated
  from ({FILTERED}) p
  where (cast({start} as date) is null or day >= cast({start} as date))
    and (cast({end} as date) is null or day <= cast({end} as date)))"""


SUMMARY = text(f"""
with {FACTS},
{_scoped("current", ":date_from", ":date_to")},
{_scoped("previous", ":previous_from", ":previous_to")},
latest_matching as (
  select * from (select distinct on (invoice_document_id) * from matching_runs
                 order by invoice_document_id, id desc) as last_run
  where decision is distinct from 'cancelled')
select json_build_object(
  'current', {_aggregate("current")},
  'previous', case when cast(:previous_from as date) is not null and exists(select 1 from previous)
                   then {_aggregate("previous")} end,
  'daily', (select coalesce(json_agg(json_build_object('day', n.day, 'documents', n.n,
                                                       'amounts', coalesce(a.amounts, '{{}}'))), '[]')
      from (select day, count(*) as n from current group by day) n
      left join (select day, json_object_agg(currency, cents) as amounts from (
                   select day, currency, (sum(total) * {MINOR_FACTOR})::bigint as cents from current
                   where invoiced and total is not null and coalesce(currency, '') <> '' group by day, currency) x
                 group by day) a on a.day = n.day),
  'suppliers', (select coalesce(json_agg(s order by s collate "C"), '[]') from (select distinct supplier s from facts where supplier <> 'Fournisseur à confirmer') x),
  'currencies', (select coalesce(json_agg(c order by c collate "C"), '[]')
                 from (select distinct currency c from facts where coalesce(currency, '') <> '') x))
""")

PROCESSING = text("""
with latest as (
  select distinct on (document_id) id, document_id, ocr_run::jsonb as run, extracted_fields::jsonb as fields
  from extraction_results where run_kind = 'analysis' order by document_id, id desc),
scope as materialized (
  select d.id, d.created_at from documents d
  left join invoices i on i.document_id = d.id
  left join latest l on l.document_id = d.id
  where (cast(:start as timestamptz) is null or d.created_at >= cast(:start as timestamptz))
    and (cast(:end as timestamptz) is null or d.created_at < cast(:end as timestamptz))
    and (cast(:supplier as text) is null or d.supplier = :supplier)
    and (cast(:document_type as text) is null or d.document_type = :document_type)
    and (cast(:currency as text) is null or i.currency = :currency)
    and (cast(:status as text) is null or i.validation_status = :status)
    and (cast(:source as text) is null
         or coalesce(l.fields -> 'verification' ->> 'text_source', 'unknown') = :source)),
analysed as materialized (  -- dernière analyse des factures du périmètre
  select (l.run ->> 'duration_ms')::numeric as duration,
    (select count(*) from unnest(array['invoice_number','invoice_date','supplier','customer','subtotal_ht',
        'vat_amount','total_ttc','currency']) k where l.fields ->> k is not null) as present,
    l.run -> 'pages' as pages
  from latest l join scope s on s.id = l.document_id join invoices i on i.document_id = l.document_id),
runs as (
  select id, document_id, run from latest
  union all
  select id, document_id, ocr_run::jsonb from extraction_results where run_kind = 'reextraction'),
pure as materialized (  -- exécutions lues par un seul moteur ; la plus récente par document et moteur
  select distinct on (r.document_id, e.engine) r.document_id, e.engine, (r.run ->> 'duration_ms')::numeric as duration,
    e.score
  from runs r join scope s on s.id = r.document_id
  cross join lateral (
      select min(p ->> 'engine') as engine, avg((p ->> 'mean_score')::numeric) as score,
             count(*) as pages, count(p ->> 'engine') as named, count(distinct p ->> 'engine') as kinds
      from jsonb_array_elements(case when jsonb_typeof(r.run -> 'pages') = 'array' then r.run -> 'pages'
                                     else '[]'::jsonb end) p) e
  where r.run ->> 'status' = 'succeeded' and r.run ->> 'duration_ms' is not null and e.kinds = 1
    and e.named = e.pages and e.engine in ('tesseract', 'easyocr')
  order by r.document_id, e.engine, r.id desc),
both_engines as (select document_id from pure group by document_id having count(distinct engine) = 2),
refused as (
  select b.id, count(*) filter (where e ? 'error') as n from ingestion_batches b
  left join lateral jsonb_array_elements(b.manifest::jsonb) e on true
  where (cast(:start as timestamptz) is null or b.created_at >= cast(:start as timestamptz))
    and (cast(:end as timestamptz) is null or b.created_at < cast(:end as timestamptz))
  group by b.id),
recent as (
  select b.id, b.created_at, b.manifest::jsonb as manifest, r.n as refused from ingestion_batches b
  join refused r on r.id = b.id order by b.created_at desc limit 5),
events as (
  select created_at as at, 'import' as kind, id as document_id, null::text as detail from scope
  union all
  select v.decided_at, v.new_status, i.document_id, null from invoice_validation_events v
    join invoices i on i.id = v.invoice_id join scope s on s.id = i.document_id
  union all
  select c.corrected_at, 'correction', i.document_id, c.field_name from invoice_corrections c
    join invoices i on i.id = c.invoice_id join scope s on s.id = i.document_id
  union all
  select e.created_at, 'lines_' || e.action, r.document_id, null from line_review_events e
    join line_reviews r on r.id = e.review_id join scope s on s.id = r.document_id
    where e.action in ('corrected', 'added', 'validated'))
select json_build_object(
  'documents_in_scope', (select count(*) from scope),
  'jobs', (select coalesce(json_object_agg(status, n), '{}') from (
      select j.status, count(*) n from ingestion_jobs j join scope s on s.id = j.document_id group by 1) x),
  'rejected', (select coalesce(sum(n), 0) from refused),
  'batches', (select coalesce(json_agg(json_build_object('id', r.id, 'created_at', r.created_at,
        'total', jsonb_array_length(r.manifest), 'label', left(coalesce(r.manifest -> 0 ->> 'name', ''), 80),
        'succeeded', (select count(*) from ingestion_jobs j where j.batch_id = r.id and j.status = 'succeeded'),
        'failed', (select count(*) from ingestion_jobs j where j.batch_id = r.id and j.status = 'failed') + r.refused,
        'in_progress', (select count(*) from ingestion_jobs j where j.batch_id = r.id
                        and j.status in ('pending', 'running'))) order by r.created_at desc), '[]') from recent r),
  'durations', (select json_build_object('count', count(duration), 'mean', avg(duration),
        'median', percentile_cont(0.5) within group (order by duration),
        'p95', percentile_disc(0.95) within group (order by duration)) from analysed),
  'completeness', (select json_build_object('invoices', count(*), 'complete', count(*) filter (where present = 8),
        'partial', count(*) filter (where present > 0 and present < 8), 'empty', count(*) filter (where present = 0),
        'mean', avg(present)) from analysed),
  'confidence', (select json_build_object('pages', count(*), 'mean', avg((p ->> 'mean_score')::numeric))
        from analysed a cross join lateral jsonb_array_elements(
          case when jsonb_typeof(a.pages) = 'array' then a.pages else '[]'::jsonb end) p
        where p ->> 'mean_score' is not null),
  'engines', (select coalesce(json_agg(x), '[]') from (
      select engine, count(*) as documents, percentile_cont(0.5) within group (order by duration) as median,
        avg(score) as score,
        count(*) filter (where document_id in (select document_id from both_engines)) as common_documents,
        percentile_cont(0.5) within group (order by duration)
          filter (where document_id in (select document_id from both_engines)) as common_median,
        avg(score) filter (where document_id in (select document_id from both_engines)) as common_score
      from pure group by engine) x),
  'comparable', (select count(*) from both_engines),
  'lines_validated', (select count(*) from line_reviews r join scope s on s.id = r.document_id
                      where r.status = 'validated'),
  'events', (select coalesce(json_agg(x order by x.at desc), '[]') from (
      select * from events order by at desc limit 12) x))
""")

# La compilation à la volée coûte plusieurs secondes sur ces requêtes pour aucun gain mesuré.
SETTINGS = text("set local jit = off")

SUMMARY_PARAMETERS = {"inconsistent": INCONSISTENT, "no_detail": NO_DETAIL}
