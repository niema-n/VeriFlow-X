"""Qualification synthétique, uniquement dans la copie PostgreSQL dédiée EXP.FIN."""
import json
import time
from decimal import Decimal
from uuid import uuid4
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from backend.app.db.database import Base
from backend.app.models import Document, Invoice
from backend.app.services.export_delivery import generate


def main():
    url = 'postgresql+psycopg://runner@127.0.0.1:55460/veriflow_exp_fin_copy'
    engine = create_engine(url)
    schema = 'exp_perf_' + uuid4().hex
    with engine.begin() as conn:
        assert conn.scalar(text('SELECT current_database()')) == 'veriflow_exp_fin_copy'
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = engine.execution_options(schema_translate_map={None:schema})
    results = []
    try:
        Base.metadata.create_all(scoped)
        previous = 0
        for volume in (100, 1000, 5000, 10000):
            with Session(scoped) as db, db.begin():
                db.bulk_insert_mappings(Document,[dict(id=i,filename=f'Synthèse-{i}.pdf',document_type='invoice',supplier='Synthétique') for i in range(previous+1,volume+1)])
                db.bulk_insert_mappings(Invoice,[dict(id=i,document_id=i,invoice_number=f'EXP-{i}',supplier_name='Synthétique',currency='EUR',total_ttc=Decimal('123.45'),validation_status='pending',requires_review=True) for i in range(previous+1,volume+1)])
            previous = volume
            for fmt in ('json','csv','xlsx'):
                with Session(scoped) as db:
                    start=time.perf_counter()
                    file,count=generate(db,{},fmt)
                    assert count==volume
                    file.seek(0,2); size=file.tell();file.close()
                    result=dict(database='PostgreSQL isolé',volume=volume,format=fmt,count=count,seconds=round(time.perf_counter()-start,3),bytes=size)
                    results.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
        target=Path('docs/v3/EXP-performances.json')
        target.write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


if __name__=='__main__': main()
