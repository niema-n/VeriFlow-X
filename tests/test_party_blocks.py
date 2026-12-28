"""Fournisseur et client sans libellé : noms fictifs, et abstention dès que le contexte ne suffit pas."""

from backend.app.services import document_analysis_service, document_representation, party_blocks
from backend.app.services.document_representation import _page, token


def page(*rows, width=1000, height=1400):
    """rows : (x, y, texte) ; une ligne de 20 unités de haut, des mots de largeur proportionnelle."""
    tokens = []
    for x, y, text in rows:
        for word in text.split():
            tokens.append(token(word, (x, y, x + 11 * len(word), y + 20), 0.95))
            x += 11 * len(word) + 8
    return [_page(1, width, height, "tesseract", tokens)]


UTILITY = [(40, 40, "Régie Autonome de Distribution du Littoral"), (40, 70, "www.radl.example"),
           (40, 100, "Centre de relation clientèle 0800 000 000"),
           (600, 220, "Karim Ouazzani"), (600, 250, "12 rue des Amandiers appartement 4"), (600, 280, "90000 Tanger"),
           (40, 500, "Consommation 120,00"), (40, 530, "Total 120,00")]


def test_recipient_block_without_label():
    found = party_blocks.customer(page(*UTILITY), None)
    assert found["value"] == "Karim Ouazzani" and found["page"] == 1 and found["value_box"][0] == 600


def test_supplier_corroborated_by_website_initials():
    found = party_blocks.supplier(page(*UTILITY), "Karim Ouazzani")
    assert found["value"] == "Régie Autonome de Distribution du Littoral" and found["value_box"][1] == 40


def test_issuer_header_alone_is_never_the_customer():
    rows = [(40, 40, "Dune Verrerie"), (40, 70, "5 avenue des Palmiers"), (40, 100, "20000 Casablanca"),
            (40, 1300, "contact@exemple.example")]
    assert party_blocks.customer(page(*rows), None) is None


def test_two_recipient_like_blocks_abstain():
    rows = [*UTILITY, (40, 300, "Salma Berrada"), (40, 330, "3 boulevard du Phare"), (40, 360, "10000 Rabat")]
    assert party_blocks.customer(page(*rows), None) is None


def test_item_rows_are_not_an_address():
    rows = [(40, 40, "Atlas Fournitures SARL"), (40, 70, "Tél 0500 000 000"),
            (40, 400, "Chaise Ergonomique Noire"), (40, 430, "Lot de 10 unités 450,00")]
    assert party_blocks.customer(page(*rows), "Atlas Fournitures SARL") is None


def test_company_with_only_an_identifier_mention_is_not_the_supplier():
    rows = [(600, 200, "Clinique Horizon SARL"), (600, 230, "8 rue du Parc"), (600, 260, "ICE 000000000000000")]
    assert party_blocks.supplier(page(*rows), None) is None


def test_block_introduced_by_a_recipient_word_is_not_the_supplier():
    rows = [(600, 200, "Facturé à"), (600, 230, "Clinique Horizon SARL"), (600, 260, "Capital social 100 000")]
    assert party_blocks.supplier(page(*rows), None) is None


def test_legal_form_alone_is_not_enough():
    assert party_blocks.supplier(page((40, 200, "Transports Vallée SARL")), None) is None


def test_two_corroborated_companies_abstain():
    rows = [(40, 40, "Menuiserie Cèdre SARL"), (40, 70, "Siège social 1 rue A"),
            (600, 40, "Verrerie Lagune SARL"), (600, 70, "Siège social 2 rue B")]
    assert party_blocks.supplier(page(*rows), None) is None


def test_public_mail_domain_never_corroborates():
    rows = [(40, 40, "Atelier Menara SARL"), (40, 700, "atelier@menara.ma")]
    assert party_blocks.supplier(page(*rows), None) is None


def test_website_alone_is_only_a_hint():
    pages = page((40, 40, "www.lagune-services.example"), (40, 400, "Total 10,00"))
    assert party_blocks.supplier(pages, None) is None
    assert party_blocks.website_hint(pages) == "lagune-services"


def test_analysis_offers_the_website_as_a_hint_and_never_stores_it():
    pages = page((40, 40, "www.lagune-services.example"), (40, 400, "Facture N° AB-2040"),
                 (40, 430, "Total TTC 120,00 MAD"))
    fields = document_analysis_service.analyze_fields(
        pages, document_representation.page_text(pages[0]), ocr_used=True)
    assert fields["supplier"] is None
    assert "lagune-services" in " ".join(fields["explanations"]["supplier"])


def test_analysis_identifies_both_parties_with_their_zone():
    pages = page(*UTILITY, (40, 420, "Facture N° AB-2040"))
    fields = document_analysis_service.analyze_fields(
        pages, document_representation.page_text(pages[0]), ocr_used=True)
    assert fields["customer"] == "Karim Ouazzani"
    assert fields["supplier"] == "Régie Autonome de Distribution du Littoral"
    for name in ("customer", "supplier"):
        assert fields["evidence"][name]["page"] == 1 and fields["evidence"][name]["value_box"]


def test_an_unlabelled_recipient_block_is_not_kept_as_supplier():
    rows = [(40, 40, "www.lagune-services.example"), (600, 260, "Clinique Horizon SARL"), (600, 290, "8 rue du Parc"),
            (600, 320, "10000 Rabat"), (40, 500, "Facture N° AB-2040"), (40, 530, "Total TTC 120,00 MAD")]
    pages = page(*rows)
    assert party_blocks.looks_like_recipient(pages, "Clinique Horizon SARL")
    fields = document_analysis_service.analyze_fields(
        pages, document_representation.page_text(pages[0]), ocr_used=True)
    assert fields["supplier"] is None


def test_a_header_with_its_own_contacts_stays_the_supplier():
    pages = page((40, 260, "Clinique Horizon SARL"), (40, 290, "8 rue du Parc"), (40, 320, "Tél 0500 000 000"),
                 (40, 1300, "www.autre-domaine.example"))
    assert not party_blocks.looks_like_recipient(pages, "Clinique Horizon SARL")


def test_garbled_label_reference_or_fragment_is_never_a_name():
    pages = page((40, 200, "Relais Horizon SARL"))
    assert party_blocks.doubtful_name(pages, "… Fournisseur : Relais Granit SARL")
    assert party_blocks.doubtful_name(pages, "ER-34398")
    assert party_blocks.doubtful_name(pages, "Granit SAR")             # forme juridique amputée : lecture coupée
    assert party_blocks.doubtful_name(pages, "Relais")                 # la suite est juste à côté
    assert not party_blocks.doubtful_name(pages, "Relais Horizon SARL")
    assert party_blocks.doubtful_name(page((40, 200, "Maison Cypres")), "Maison")   # la fin du nom est à droite
    assert party_blocks.doubtful_name(pages, "Horizon SARL")           # le début du nom est juste à gauche
    assert not party_blocks.doubtful_name(page((40, 200, "Fournisseur Horizon SARL")), "Horizon SARL")
    blocks = _page(1, 1000, 1400, "easyocr", [token("Relais", (40, 200, 106, 220), 0.9),
                                             token("Horizon SARL", (114, 200, 246, 220), 0.9)])
    assert party_blocks.doubtful_name([blocks], "Horizon SARL")
    assert not party_blocks.doubtful_name(page((40, 200, "Atelier Cèdre")), "Atelier Cèdre")


def test_an_amount_in_place_of_a_name_withholds_both_parties():
    pages = page((40, 100, "Fournisseur : Bureau Aurora"), (40, 140, "Client : TND 773,889"),
                 (40, 180, "Facture N° AB-2040"), (40, 220, "Total TTC 120,00 MAD"))
    fields = document_analysis_service.analyze_fields(
        pages, document_representation.page_text(pages[0]), ocr_used=True)
    assert fields["customer"] is None and fields["supplier"] is None
    for name in ("625.425 JPY", "4.062,73 USD", "USD 12"):
        assert party_blocks.AMOUNT_IN_NAME.search(name)
    for name in ("Route 66 SAS", "Studio 54 SARL", "3M Maroc"):
        assert not party_blocks.AMOUNT_IN_NAME.search(name)
