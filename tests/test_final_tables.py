from backend.app.services import line_item_extraction_service as a
from backend.app.services import procurement_extraction_service as p
from backend.app.services.table_structure import infer_header


def row(texts, y=40, page=1):
    return a.Row(page,[a.Word(x,y,x+len(t)*4,y+10,t) for x,t in zip((40,200,300,400,500),texts)])


def test_unknown_amount_requires_unique_arithmetic_evidence():
    head=row(['Description','Qty','Price','Value'])
    body=[row(['Article A','2','3.50','7.00'],60),row(['Article B','3','2.00','6.00'],80)]
    columns=infer_header(head,body,a.classify_header_cell,{'description','amount'})
    assert [c.kind for c in columns]==['description','quantity','unit_price','amount']
    assert columns[0].inference['evidence_rows']
    engine=a.Extraction()
    engine.scan([(1,[head,*body])])
    result=engine.result(1,[])
    assert result['requires_review']
    assert all(line['confidence']=='low' and 'inferred_header' in line['issues'] for line in result['lines'])
    bad=[body[0],row(['Article B','3','2.00','99.00'],80)]
    assert infer_header(head,bad,a.classify_header_cell,{'description','amount'}) is None


def test_composed_lexical_header_and_printed_totals():
    assert a.classify_header_cell('Goods description')[0]=='description'
    assert a.SUBTOTAL_LABEL.fullmatch('montant total ht')
    assert not a.SUBTOTAL_LABEL.fullmatch('total amount')  # HT/TTC non déductible du seul libellé.


def test_unknown_quantity_is_typed_by_printed_relation():
    head=row(['Description','Volume billed','Price','Amount'])
    body=[row(['Article A','2','3.50','7.00'],60),row(['Article B','3','2.00','6.00'],80)]
    columns=infer_header(head,body,a.classify_header_cell,{'description','amount'})
    assert [c.kind for c in columns]==['description','quantity','unit_price','amount']


def test_delivery_footer_without_quantity_is_never_an_item():
    extraction=p.ProcurementExtraction(p.DELIVERY_NOTE)
    extraction.scan([(1,[row(['Reference','Description','Qty']),row(['A1','Article','2'],60),row(['Copie du transporteur'],100)])])
    assert len(extraction.lines)==1


def test_invoice_continuation_without_header_keeps_page_evidence():
    extraction=a.Extraction()
    extraction.scan([(1,[row(['Description','Qty','Price','Amount']),row(['Article A','2','3','6'],60)]),
                     (2,[row(['Article B','4','2','8'],60,page=2)])])
    assert len(extraction.lines)==2
    assert extraction.lines[-1]['row'].page==2
