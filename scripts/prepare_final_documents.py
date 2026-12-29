"""Données natives ciblées pour la copie PostgreSQL FINAL.DOC, sans OCR."""
import json
import os
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
import pymupdf
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from backend.app.models import Document, Invoice, ExtractionResult


def main():
    root=Path(os.environ['LOCALAPPDATA'])
    target=root/'VeriFlowX-FinalDoc'/'fixtures'; target.mkdir(parents=True,exist_ok=True)
    source=root/'VeriFlowX-P4'/'fixtures'
    for file in source.iterdir():
        if file.is_file(): shutil.copy2(file,target/file.name)
    old=(source/'invoice-number.txt').read_text().strip()
    number='F2026D'+uuid4().hex[:8].upper()
    historical_number='HIST'+uuid4().hex[:10].upper()
    with pymupdf.open(source/'facture-e2e.pdf') as pdf:
        for page in pdf:
            boxes=page.search_for(old)
            for box in boxes: page.add_redact_annot(box,fill=(1,1,1))
            page.apply_redactions()
            for box in boxes: page.insert_text((box.x0,box.y1-2),number,fontsize=10)
        pdf.save(target/'facture-e2e.pdf')
    (target/'invoice-number.txt').write_text(number)
    (target/'search-number.txt').write_text(historical_number)
    engine=create_engine('postgresql+psycopg://runner@127.0.0.1:55460/veriflow_final_doc_local')
    with Session(engine) as db,db.begin():
        assert db.scalar(text('select current_database()'))=='veriflow_final_doc_local'
        original=db.scalar(select(Document).join(Invoice,Invoice.document_id==Document.id).order_by(Document.id))
        item=Document(filename=original.filename,document_type='invoice',supplier='Fournisseur historique',status='analyzed')
        db.add(item);db.flush()
        db.add(Invoice(document_id=item.id,invoice_number=historical_number,total_ttc=144,currency='EUR',validation_status='pending',requires_review=True))
        db.add(ExtractionResult(document_id=item.id,extraction_method='historical',extracted_text='Facture historique conservée, Total TTC 144 EUR',extracted_fields={'total_ttc':'144.00'},warnings=[],ocr_run=None))
        historical=item.id
        # Deux pièces natives neuves par exécution : le test d'approbation ne dépend pas d'une campagne antérieure.
        for _ in range(2):
            ref='F2026E'+uuid4().hex[:8].upper()
            name=uuid4().hex+'.pdf'
            printed=['FACTURE','Fournisseur : Synthetix Fournitures P2','Client : Atelier Test',
                     'Numero de facture : '+ref,'Date de facture : 14/03/2026',
                     'Total HT : 120.00 EUR','TVA : 24.00 EUR','Total TTC : 144.00 EUR']
            with pymupdf.open() as pdf:
                page=pdf.new_page()
                for index,line in enumerate(printed): page.insert_text((60,80+index*30),line)
                pdf.save(root/'VeriFlowX-P3'/'uploads'/name)
            doc=Document(filename=name,document_type='invoice',supplier='Synthetix Fournitures P2',status='analyzed')
            db.add(doc);db.flush()
            db.add(Invoice(document_id=doc.id,invoice_number=ref,invoice_date=date(2026,3,14),supplier_name='Synthetix Fournitures P2',customer_name='Atelier Test',subtotal_ht=Decimal('120.00'),vat_amount=Decimal('24.00'),total_ttc=Decimal('144.00'),currency='EUR',validation_status='pending',requires_review=False))
            db.add(ExtractionResult(document_id=doc.id,extraction_method='pymupdf',extracted_text='\n'.join(printed),extracted_fields={'amounts_consistent':True},warnings=[]))
    users=json.loads((root/'VeriFlowX-P5'/'e2e-users.json').read_text(encoding='utf-8'))
    config={'base_url':'http://127.0.0.1:18081','accounts':users,'documents':{'historical':historical,'scan':historical,'pages':historical,'lines':historical,'gap':historical}}
    (target.parent/'p7-targeted.json').write_text(json.dumps(config),encoding='utf-8')
    print('Données natives préparées; historique par ID:',historical)


if __name__=='__main__': main()
