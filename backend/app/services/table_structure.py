"""Inférence prudente d'une seule colonne inconnue à partir des lignes imprimées."""
import re
from decimal import Decimal


def infer_header(row, following, classify, required):
    from backend.app.services import line_item_extraction_service as a
    cells = a.header_cells(row, classify)
    kinds = [classify(c.text)[0] for c in cells]
    if kinds.count(None) != 1 or len(set(k for k in kinds if k)) < 2:
        return None
    known = {k for k in kinds if k}
    probes = [r for r in following[:4] if not a.is_total_label(a.normalize(a.split_label_value(r)[0]))]
    if len(probes) < 2: return None
    candidates = []
    for candidate in ('description', 'reference', 'quantity', 'unit_price', 'amount'):
        if candidate in known or not required <= (known | {candidate}): continue
        columns = [a.Column(k or candidate,c.x0,c.x1,classify(c.text)[1],classify(c.text)[2]) for k,c in zip(kinds,cells)]
        if len({c.kind for c in columns}) != len(columns): continue
        typed = [(r,a.assign(r,columns)) for r in probes]
        numeric_known = known & set(a.NUMERIC_COLUMNS + ('delivered_quantity','ordered_quantity'))
        typed = [(r,v) for r,v in typed if sum(a.parse_cell(v.get(k,'')).number is not None and not a.parse_cell(v.get(k,'')).extra for k in numeric_known) >= min(2,len(numeric_known))]
        if len(typed) < 2 or not numeric_known:
            continue
        values = [v for _,v in typed]
        if candidate == 'description':
            valid = 'reference' in known and all(re.search(r'[A-Za-zÀ-ÿ]{3}',v[candidate]) for v in values)
        elif candidate == 'reference':
            valid = 'description' in known and all(re.fullmatch(r'(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9._/-]+',v[candidate]) for v in values)
        else:
            valid = ({'quantity','unit_price','amount'} - {candidate}) <= known
            for v in values:
                parsed = [a.parse_cell(v.get(k,'')) for k in ('quantity','unit_price','amount')]
                if any(p.number is None or p.extra for p in parsed):
                    valid = False
                    break
                nums = [p.number for p in parsed]
                readings = [a.resolve(n,a.number_format(nums)) for n in nums]
                valid = valid and all(n.valid and n.value is not None for n in readings)
                if valid:
                    q,p,total = [n.value for n in readings]
                    valid = abs(q*p-total) <= Decimal('0.000001')
                if not valid: break
        if valid: candidates.append((columns,[r for r,_ in typed]))
    if len(candidates) != 1: return None
    columns,evidence = candidates[0]
    for column in columns:
        column.inference = {'header':row.text,'page':row.page,'evidence_rows':[r.source() for r in evidence], 'rule':'unique_role_geometry_values'}
    return columns
