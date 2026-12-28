import csv
import io
import json
import time
import zipfile
from decimal import Decimal
from xml.etree import ElementTree as ET
import pytest
from backend.app.models import InvoiceItem, MatchingRun
from backend.app.services import export_delivery as delivery
from test_exports import export_client  # noqa: F401


def test_selection_filters_history_and_failure(export_client, monkeypatch):
    c=export_client
    assert c.get('/api/v1/exports/documents?q=Test').json()['total']==1
    assert c.get('/api/v1/exports/documents?currency=USD').json()['total']==0
    assert c.get('/api/v1/exports/invoices.json?ids=101').json()['count']==1
    assert c.get('/api/v1/exports/invoices.json?ids=101').json()['generated_at']
    assert c.get('/api/v1/exports/invoices.json?ids=999').json()['count']==0
    for bad in ('ids=-1','ids=oops','currency=xxx','status=invalid','page=0'):
        assert c.get('/api/v1/exports/documents?'+bad).status_code==422
    h=c.get('/api/v1/exports/history').json()
    assert h['total']==3 and h['items'][0]['count']==0
    monkeypatch.setattr(delivery,'generate',lambda *args: (_ for _ in ()).throw(RuntimeError('private path secret')))
    assert c.get('/api/v1/exports/invoices.csv').status_code==500
    h=c.get('/api/v1/exports/history').json()['items'][0]
    assert h['outcome']=='failed' and h['error']=='RuntimeError'


def test_all_formats_preserve_lines_money_corrections_and_matching(export_client, isolated_app):
    with isolated_app['sessions'].begin() as db:
        db.add(InvoiceItem(id=990,invoice_id=501,line_number=1,description='=Électricité <été>',quantity=Decimal('1.234567'),unit_price=Decimal('10.123456'),line_total=Decimal('12.5001'),discount_percent=Decimal('2.125'),vat_rate=Decimal('20.000'),vat_amount=Decimal('2.5001')))
        db.add(MatchingRun(invoice_document_id=101,purchase_order_document_id=101,delivery_note_document_ids=[],status='discrepancy',lines_total=1,lines_matched=0,lines_discrepancy=1,requires_review=True,anomaly_codes=['test'],decision='rejected',result={'score':42}))
    data=export_client.get('/api/v1/exports/invoices.json').json()['invoices'][0]
    assert data['items'][0]['quantity']=='1.234567'
    assert data['matching_runs'][0]['decision']=='rejected'
    rows=list(csv.DictReader(io.StringIO(export_client.get('/api/v1/exports/invoices.csv').text.lstrip('\ufeff'))))
    assert json.loads(rows[0]['items_json'])==data['items']
    assert json.loads(rows[0]['validation_json'])==data['validation']
    assert json.loads(rows[0]['matching_runs_json'])==data['matching_runs']
    result=export_client.get('/api/v1/exports/invoices.xlsx')
    with zipfile.ZipFile(io.BytesIO(result.content)) as z:
        ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        for name in ('sheet1','sheet2'):
            tree=ET.fromstring(z.read('xl/worksheets/'+name+'.xml'))
            assert not tree.findall('.//m:f',ns)
            assert all(c.get('t')=='inlineStr' for c in tree.findall('.//m:c',ns))
        tree=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        cells=[[t.text or '' for t in row.findall('.//m:t',ns)] for row in tree.findall('.//m:row',ns)]
        x=dict(zip(cells[0],cells[1]))
        assert json.loads(x['items_json'])==data['items']
        assert x['total_ttc']=='80.00'
    with pytest.raises(ValueError, match='XLSX'):
        delivery.xml_row(['x'*32768],1)


def test_incomplete_multicurrency_and_empty_files(export_client, isolated_app):
    from backend.app.models import Document, Invoice
    with isolated_app['sessions'].begin() as db:
        db.add(Document(id=102, filename='Été.csv.pdf',document_type='invoice',supplier='Synthèse'))
        db.flush()
        db.add(Invoice(id=502,document_id=102,supplier_name='Été',currency='KWD',total_ttc=Decimal('1.234'),requires_review=True,validation_status='pending'))
    c=export_client
    data=c.get('/api/v1/exports/invoices.json?currency=KWD').json()
    assert data['count']==1
    assert data['invoices'][0]['fields']['total_ttc']=='1.234'
    assert data['invoices'][0]['fields']['customer'] is None
    for fmt in ('json','csv','xlsx'):
        response=c.get('/api/v1/exports/invoices.'+fmt+'?currency=JPY')
        assert response.status_code==200 and response.headers['x-export-count']=='0'
        if fmt=='json': assert response.json()['count']==0
        if fmt=='csv': assert len(list(csv.reader(io.StringIO(response.text.lstrip('\ufeff')))))==1
        if fmt=='xlsx':
            with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                assert z.read('xl/worksheets/sheet1.xml').count(b'<row ')==1


@pytest.mark.parametrize('volume',[100,1000,5000,10000])
def test_export_volume_without_truncation(isolated_app, volume):
    from backend.app.models import Document, Invoice
    with isolated_app['sessions'].begin() as db:
        db.bulk_insert_mappings(Document,[dict(id=i,filename=f'Synthèse-{i}.pdf',document_type='invoice',supplier='Synthétique') for i in range(1,volume+1)])
        db.bulk_insert_mappings(Invoice,[dict(id=i,document_id=i,invoice_number=f'EXP-{i}',supplier_name='Synthétique',currency='EUR',total_ttc=Decimal('123.45'),validation_status='pending',requires_review=True) for i in range(1,volume+1)])
    results=[]
    with isolated_app['sessions']() as db:
        for fmt in ('json','csv','xlsx'):
            start=time.perf_counter(); file,count=delivery.generate(db,{},fmt)
            file.seek(0,2); size=file.tell();file.seek(0)
            if fmt=='json': assert json.load(file)['count']==volume
            if fmt=='csv': assert len(list(csv.reader(io.TextIOWrapper(file,encoding='utf-8-sig'))))-1==volume
            if fmt=='xlsx':
                with zipfile.ZipFile(file) as z:
                    assert z.read('xl/worksheets/sheet1.xml').count(b'<row ')==volume+1
            assert count==volume
            results.append(dict(volume=volume,format=fmt,seconds=round(time.perf_counter()-start,3),bytes=size))
            file.close()
    print('EXP_PERF '+json.dumps(results))
