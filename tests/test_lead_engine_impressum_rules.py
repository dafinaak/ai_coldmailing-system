"""Reading an Impressum with rules (phase 4, step 4, 21.12.2026).

Every case of Dafina's rule of 26.11.2026 (AGENTS.md, "Kush merret nga
Impressum-i") has an invented page here, as the plan asks
(docs/lead-engine-faza4-plan-2026-12-21.md, step 4). Every firm, person,
address and number is invented.
"""
import json

import pytest

from lead_engine import impressum_rules as rules
from lead_engine.impressum_rules import read


def page(*blocks, head="<h1>Impressum</h1><p>Angaben gemäß § 5 DDG</p>"):
    return ("<html><head><title>Impressum</title></head><body>"
            + head + "".join(blocks) + "</body></html>")


GMBH = "<p>Beispiel Systemhaus GmbH<br>Lindenstraße 5<br>30159 Hannover</p>"
REGISTER = ("<h2>Registereintrag</h2><p>Registergericht: Amtsgericht "
            "Hannover<br>Registernummer: HRB 123456</p>")


def heads(reading):
    return [(p.full_name, p.group) for p in reading.persons]


def left(reading):
    return {(item.name, item.reason) for item in reading.left_out}


# ------------------------------------------------------------ who is taken

def test_a_gmbh_with_its_managing_directors():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß, "
                              "Dr. Anna-Lena Beispiel</p>", REGISTER))
    assert heads(reading) == [("Jörg Weiß", "managing_director"),
                              ("Dr. Anna-Lena Beispiel", "managing_director")]
    anna = reading.persons[1]
    assert (anna.first_name, anna.last_name, anna.title, anna.name_key) == (
        "Anna-Lena", "Beispiel", "Dr.", "anna-lena beispiel")
    assert reading.sure


def test_names_under_a_role_heading():
    reading = read(page(GMBH, "<p><strong>Vertreten durch:</strong><br>"
                              "Jörg Weiß<br>Anna Beispiel</p>",
                        "<h2>Kontakt</h2><p>Telefon: 0511 123456</p>"))
    assert heads(reading) == [("Jörg Weiß", "representative"),
                              ("Anna Beispiel", "representative")]
    assert {p.how for p in reading.persons} == {"label_above"}


def test_a_role_in_a_table():
    reading = read(page(GMBH, "<table><tr><td>Geschäftsführerin:</td>"
                              "<td>Petra Beispiel</td></tr></table>"))
    assert heads(reading) == [("Petra Beispiel", "managing_director")]


def test_represented_by_the_managing_director_in_a_sentence():
    reading = read(page(GMBH, "<p>Die Beispiel Systemhaus GmbH wird "
                              "vertreten durch ihren Geschäftsführer Herrn "
                              "Dipl.-Ing. Karl Beispiel.</p>"))
    assert heads(reading) == [("Dipl.-Ing. Karl Beispiel",
                               "managing_director")]
    assert reading.persons[0].title == "Dipl.-Ing."


def test_the_name_before_its_role():
    reading = read(page(GMBH, "<p>Jörg Weiß (Geschäftsführer)<br>"
                              "Anna Beispiel, Geschäftsführerin</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director"),
                              ("Anna Beispiel", "managing_director")]
    assert {p.how for p in reading.persons} == {"name_before_role"}


def test_the_name_above_its_role():
    reading = read(page(GMBH, "<p>Jörg Weiß</p><p>Geschäftsführer</p>",
                        "<p>Telefon: 0511 123456</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert reading.persons[0].how == "name_above_role"


def test_two_roles_of_one_person_keep_the_higher():
    reading = read(page(GMBH, "<p>Inhaber und Geschäftsführer: Jörg Weiß"
                              "</p><p>Vertreten durch: Jörg Weiß</p>"))
    assert heads(reading) == [("Jörg Weiß", "owner")]


def test_a_gmbh_und_co_kg_takes_the_director_of_its_general_partner():
    reading = read(page(
        "<p>Beispiel Netzwerk GmbH &amp; Co. KG<br>Am Markt 7<br>"
        "30449 Hannover</p>",
        "<p>Persönlich haftende Gesellschafterin:<br>Beispiel Verwaltungs "
        "GmbH, diese vertreten durch den Geschäftsführer Karl-Heinz von der "
        "Beispiel</p><p>Amtsgericht Hannover HRA 98765</p>"))
    assert reading.legal_form == "GmbH & Co. KG"
    assert reading.legal_name.value == "Beispiel Netzwerk GmbH & Co. KG"
    assert heads(reading) == [("Karl-Heinz von der Beispiel",
                               "managing_director")]
    person = reading.persons[0]
    assert (person.first_name, person.last_name) == ("Karl-Heinz",
                                                     "von der Beispiel")
    assert reading.sure


def test_a_firm_of_one_person_without_the_word_inhaber():
    reading = read(page("<p>Lukas Beispielmann<br>IT-Service Beispielmann"
                        "<br>Lindenweg 3<br>31134 Hildesheim</p>",
                        "<p>Telefon: 05121 98765</p>"))
    assert reading.legal_form is None
    assert heads(reading) == [("Lukas Beispielmann", "owner")]
    assert reading.persons[0].role == ""
    assert reading.persons[0].how == "one_person_owner"
    assert reading.sure


def test_an_e_k_is_a_firm_of_one_person():
    reading = read(page("<p>IT Beispielmann e.K.<br>Lukas Beispielmann<br>"
                        "Lindenweg 3<br>31134 Hildesheim</p>",
                        "<p>Amtsgericht Hildesheim HRA 4711</p>"))
    assert reading.legal_form == "e.K."
    assert heads(reading) == [("Lukas Beispielmann", "owner")]


def test_inh_in_the_firms_line():
    reading = read(page("<p>IT Beispielmann, Inh. Lukas Beispielmann<br>"
                        "Lindenweg 3<br>31134 Hildesheim</p>"))
    assert heads(reading) == [("Lukas Beispielmann", "owner")]
    assert reading.persons[0].role == "Inh."


def test_the_person_responsible_is_the_owner_of_a_firm_of_one_person():
    reading = read(page(
        "<p>IT-Service Beispielmann<br>Lindenweg 3<br>31134 Hildesheim</p>",
        "<p>Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV:<br>"
        "Lukas Beispielmann<br>Lindenweg 3, 31134 Hildesheim</p>"))
    assert heads(reading) == [("Lukas Beispielmann", "owner")]
    assert reading.persons[0].role.startswith("Verantwortlich für den Inhalt")
    assert reading.persons[0].how == "content_one_person"
    assert reading.sure


def test_the_person_responsible_is_not_taken_at_a_gmbh():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Verantwortlich für den Inhalt nach § 18 Abs. 2 "
                        "MStV: Anna Redakteurin-Beispiel</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert ("Anna Redakteurin-Beispiel", rules.CONTENT_AT_FIRM) in left(
        reading)


def test_only_the_person_responsible_at_a_gmbh_leaves_it_unsure():
    reading = read(page(GMBH, "<p>V.i.S.d.P.: Anna Beispiel</p>"))
    assert reading.persons == []
    assert rules.NO_HEAD in reading.unsure


@pytest.mark.parametrize("line, reason", [
    ("Prokurist: Hans Beispiel", "prokurist"),
    ("Prokura: Hans Beispiel", "prokurist"),
    ("Vorsitzender des Aufsichtsrats: Hans Beispiel", "supervisory"),
    ("Ansprechpartner: Hans Beispiel", "contact"),
    ("Datenschutzbeauftragter: Hans Beispiel", "contact"),
])
def test_who_is_not_at_the_head_is_left_out(line, reason):
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        f"<p>{line}</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert ("Hans Beispiel", reason) in left(reading)


@pytest.mark.parametrize("line", [
    "Webdesign: Frank Pixel",
    "Konzept &amp; Design: Frank Pixel",
    "Fotos: Frank Pixel",
    "Technische Umsetzung: Frank Pixel",
    "Bildnachweis: Frank Pixel, Adobe Stock",
])
def test_names_in_parts_about_others_are_not_read(line):
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        f"<p>{line}</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert "Frank Pixel" not in {item.name for item in reading.left_out}


def test_a_firm_named_webdesign_is_not_a_part_about_others():
    reading = read(page("<p>Webdesign Beispielmann<br>Lukas Beispielmann<br>"
                        "Lindenweg 3<br>31134 Hildesheim</p>"))
    assert heads(reading) == [("Lukas Beispielmann", "owner")]


def test_a_contact_person_of_a_firm_of_one_person_is_not_its_owner():
    reading = read(page("<p>IT-Service Beispielmann</p>"
                        "<p>Erika Beispiel</p><p>Ansprechpartnerin</p>"
                        "<p>Lindenweg 3<br>31134 Hildesheim</p>"))
    assert reading.persons == []
    assert ("Erika Beispiel", "contact") in left(reading)
    assert rules.NO_HEAD in reading.unsure


def test_a_customer_quote_is_not_the_head_of_the_firm():
    # The ihre-helden.de case of the old chain: a "Geschäftsführer" in a
    # customer quote is a customer.
    reading = read(page(
        GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
        '<div class="elementor-testimonial-wrapper"><p>"Sehr gute Arbeit!"'
        '</p><p>Peter Kunde, Geschäftsführer der Kunde GmbH</p></div>'))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]


def test_what_follows_the_legal_part_is_not_read():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<h2>Haftung für Inhalte</h2><p>Geschäftsführer: "
                        "Peter Fremd</p><h2>Datenschutzerklärung</h2>"
                        "<p>Telefon: 0511 999999</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert reading.phones == []


def test_a_menu_above_the_impressum_cuts_nothing_off():
    reading = read(
        '<div class="menu"><p>Start</p><p>Datenschutz</p><p>Impressum</p>'
        "</div>" + GMBH + "<p>Geschäftsführer: Jörg Weiß</p>", )
    assert heads(reading) == [("Jörg Weiß", "managing_director")]


def test_a_firms_name_is_not_a_person():
    # The "VR Immobilien & Service" case of the old chain.
    reading = read(page(GMBH, "<p>Geschäftsführer: VR Immobilien &amp; "
                              "Service GmbH</p>"))
    assert reading.persons == []
    assert rules.A_FIRM in {item.reason for item in reading.left_out}


def test_a_first_name_written_short_is_left_out():
    # The "G. Hellberg" case of the old chain.
    reading = read(page(GMBH, "<p>Geschäftsführer: G. Hellberg</p>"))
    assert reading.persons == []
    assert ("G. Hellberg", rules.ABBREVIATED) in left(reading)
    assert rules.NO_HEAD in reading.unsure


def test_the_partners_of_a_gbr_lead_it():
    reading = read(page("<p>Beispiel &amp; Muster GbR<br>Lindenweg 3<br>"
                        "31134 Hildesheim</p>",
                        "<p>Gesellschafter: Lukas Beispiel, Erika Muster</p>"))
    assert heads(reading) == [("Lukas Beispiel", "partner"),
                              ("Erika Muster", "partner")]


def test_the_shareholders_of_a_gmbh_do_not_lead_it():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Gesellschafter: Hans Beispiel</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert ("Hans Beispiel", rules.SHAREHOLDER) in left(reading)


def test_the_managing_shareholder_of_a_gmbh_leads_it():
    reading = read(page(GMBH, "<p>Geschäftsführende Gesellschafterin: "
                              "Anna Beispiel</p>"))
    assert heads(reading) == [("Anna Beispiel", "managing_director")]


def test_the_partners_of_a_partnerschaftsgesellschaft_lead_it():
    reading = read(page("<p>Beispiel &amp; Partner Steuerberater PartG mbB"
                        "<br>Lindenweg 3<br>31134 Hildesheim</p>",
                        "<p>Partner: Dr. Lukas Beispiel, Erika Muster</p>",
                        "<p>Partnerschaftsregister: Amtsgericht Hannover "
                        "PR 1234</p>"))
    assert reading.legal_form == "PartG mbB"
    assert heads(reading) == [("Dr. Lukas Beispiel", "partner"),
                              ("Erika Muster", "partner")]
    assert reading.register_number.value == "PR 1234"


def test_the_board_of_an_ag_leads_it_and_its_supervisory_board_does_not():
    reading = read(page("<p>Beispiel Software AG<br>Lindenweg 3<br>"
                        "31134 Hildesheim</p>",
                        "<p>Vorstand: Dr. Lukas Beispiel (Vorsitzender), "
                        "Erika Muster</p><p>Aufsichtsratsvorsitzender: "
                        "Hans Aufsicht</p>", REGISTER))
    assert reading.legal_form == "AG"
    assert heads(reading) == [("Dr. Lukas Beispiel", "board"),
                              ("Erika Muster", "board")]
    assert ("Hans Aufsicht", "supervisory") in left(reading)


def test_a_prokurist_in_brackets_after_a_managing_director():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß, Erika Muster "
                              "(Prokuristin)</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert ("Erika Muster", "prokurist") in left(reading)


def test_a_role_after_a_comma_is_a_new_label():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß, Prokurist: "
                              "Erika Muster</p>"))
    assert heads(reading) == [("Jörg Weiß", "managing_director")]
    assert ("Erika Muster", "prokurist") in left(reading)


# ----------------------------------------------------------------- unsure

def test_a_template_name_is_unsure():
    reading = read(page(GMBH, "<p>Geschäftsführer: Max Mustermann</p>"))
    assert reading.persons == []
    assert rules.PLACEHOLDER in reading.unsure


def test_a_gmbh_without_a_head_is_unsure():
    reading = read(page(GMBH, REGISTER, "<p>Telefon: 0511 123456</p>"))
    assert reading.persons == []
    assert reading.unsure == [rules.NO_HEAD]
    assert not reading.sure


def test_two_firms_on_one_page_are_unsure():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Andere Beispiel Consulting GmbH<br>"
                        "Geschäftsführer: Peter Anders</p>"))
    assert rules.SEVERAL_FIRMS in reading.unsure


def test_an_insurer_is_not_a_second_firm():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<h3>Berufshaftpflichtversicherung</h3>"
                        "<p>Beispiel Versicherung AG<br>Versicherungsweg 1<br>"
                        "80331 München</p>"))
    assert reading.sure
    assert reading.postcode.value == "30159"


def test_two_possible_owners_of_a_firm_of_one_person_are_unsure():
    reading = read(page("<p>Lukas Beispiel<br>Erika Muster<br>Lindenweg 3"
                        "<br>31134 Hildesheim</p>"))
    assert reading.persons == []
    assert rules.SEVERAL_OWNERS in reading.unsure


def test_a_person_responsible_with_another_postcode_is_unsure():
    reading = read(page(
        "<p>IT-Service Beispielmann<br>Lindenweg 3<br>31134 Hildesheim</p>",
        "<p>Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV:<br>"
        "Lukas Beispielmann<br>Bergstraße 9, 80331 München</p>"))
    assert rules.OTHER_ADDRESS in reading.unsure


def test_a_role_between_two_names_is_unsure():
    reading = read(page(GMBH, "<p>Jörg Weiß</p><p>Geschäftsführer</p>"
                              "<p>Anna Beispiel</p>"))
    assert rules.ROLE_BETWEEN_NAMES in reading.unsure


def test_a_page_without_text_is_unsure():
    reading = read('<html><body><div id="app"></div>'
                   "<script>render()</script></body></html>")
    assert rules.SHORT in reading.unsure
    assert rules.NOT_IMPRESSUM in reading.unsure


# ---------------------------------------------------- the firm's own data

def test_the_register_and_the_address():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        REGISTER))
    assert reading.legal_name.value == "Beispiel Systemhaus GmbH"
    assert reading.register_court.value == "Amtsgericht Hannover"
    assert reading.register_number.value == "HRB 123456"
    assert (reading.street.value, reading.postcode.value,
            reading.city.value) == ("Lindenstraße 5", "30159", "Hannover")


@pytest.mark.parametrize("line, court, number", [
    ("Handelsregister: Amtsgericht Frankfurt am Main, HRB 54321",
     "Amtsgericht Frankfurt am Main", "HRB 54321"),
    ("Eingetragen im Handelsregister des Amtsgerichts Hannover unter "
     "HRB 12345", "Amtsgericht Hannover", "HRB 12345"),
    ("Registergericht: AG München HRB 98765", "Amtsgericht München",
     "HRB 98765"),
    ("Amtsgericht Berlin (Charlottenburg) HRB 123456 B",
     "Amtsgericht Berlin (Charlottenburg)", "HRB 123456 B"),
])
def test_the_register_as_firms_write_it(line, court, number):
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        f"<p>{line}</p>"))
    assert reading.register_court.value == court
    assert reading.register_number.value == number


def test_an_address_on_one_line_with_a_country_mark():
    reading = read(page("<p>Beispiel Systemhaus GmbH, Lindenstraße 5, "
                        "D-30159 Hannover, Deutschland</p>",
                        "<p>Geschäftsführer: Jörg Weiß</p>"))
    assert (reading.street.value, reading.postcode.value,
            reading.city.value) == ("Lindenstraße 5", "30159", "Hannover")


def test_a_register_number_is_not_a_postcode():
    reading = read(page("<p>Beispiel Systemhaus GmbH</p>",
                        "<p>Amtsgericht Hannover HRB 12345 Hannover</p>",
                        "<p>Geschäftsführer: Jörg Weiß</p>"))
    assert reading.postcode is None


def test_every_value_keeps_its_line():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        REGISTER, "<p>Telefon: 0511 123456</p>"))
    for found in (reading.legal_name, reading.register_court,
                  reading.register_number, reading.postcode,
                  *reading.phones):
        assert found.value.split()[-1] in found.text
    assert "Jörg Weiß" in reading.persons[0].text
    assert reading.persons[0].line >= 0


@pytest.mark.parametrize("text, form", [
    ("Beispiel GmbH", "GmbH"),
    ("Beispiel GMBH", "GmbH"),
    ("Beispiel Gesellschaft mit beschränkter Haftung", "GmbH"),
    ("Beispiel gGmbH", "gGmbH"),
    ("Beispiel GmbH & Co. KG", "GmbH & Co. KG"),
    ("Beispiel GmbH & Co KG", "GmbH & Co. KG"),
    ("Beispiel UG (haftungsbeschränkt)", "UG (haftungsbeschränkt)"),
    ("Beispiel UG (haftungsbeschränkt) & Co. KG",
     "UG (haftungsbeschränkt) & Co. KG"),
    ("Beispiel AG", "AG"),
    ("Beispiel SE", "SE"),
    ("Beispiel KG", "KG"),
    ("Beispiel OHG", "OHG"),
    ("Beispiel GbR", "GbR"),
    ("Beispiel PartG mbB", "PartG mbB"),
    ("Beispiel e.K.", "e.K."),
    ("Beispiel e. Kfm.", "e.K."),
    ("Beispiel eG", "eG"),
    ("Beispiel e.V.", "e.V."),
    ("Beispiel Ltd.", "Ltd."),
    ("Beispiel IT-Service", None),
    ("Erdgeschoss EG links", None),
])
def test_legal_forms(text, form):
    assert rules.legal_form(text) == form


# ---------------------------------------------------------- phones, mails

def test_the_phone_but_not_the_fax_and_not_a_private_number():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Telefon: +49 (0) 511 123456-0, Fax: 0511 "
                        "123456-99</p><p>Mobil (privat): 0170 1234567</p>"))
    assert [p.value for p in reading.phones] == ["+49 (0) 511 123456-0"]


def test_a_number_behind_a_tel_link_is_a_phone():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        '<p><a href="tel:+495111234567">Rufen Sie an</a>'
                        "</p>"))
    assert [p.value for p in reading.phones] == ["+495111234567"]


def test_generic_and_personal_addresses():
    reading = read(page(
        GMBH, "<p>Geschäftsführer: Jörg Weiß, Anna Beispiel</p>",
        "<p>E-Mail: info(at)beispiel-systemhaus.de</p>",
        '<p><a href="mailto:joerg.weiss@beispiel-systemhaus.de">Schreiben '
        "Sie uns</a></p><p>mitarbeiter.x@beispiel-systemhaus.de</p>"),
        domain="www.Beispiel-Systemhaus.de")
    found = {m.address: (m.kind, m.person_key, m.pattern, m.same_domain)
             for m in reading.emails}
    assert found == {
        "info@beispiel-systemhaus.de": ("generic", None, None, True),
        "joerg.weiss@beispiel-systemhaus.de": (
            "personal", "jörg weiss", "first.last", True),
        "mitarbeiter.x@beispiel-systemhaus.de": (
            "personal", None, None, True),
    }


def test_a_first_name_mailbox_belongs_to_a_head_only_when_it_is_clear():
    one = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                    "<p>E-Mail: joerg@beispiel-systemhaus.de</p>"))
    assert one.emails[0].person_key == "jörg weiss"
    two = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß, Anna Weiß</p>",
                    "<p>E-Mail: weiss@beispiel-systemhaus.de</p>"))
    assert two.emails[0].person_key is None


def test_an_address_hidden_by_cloudflare_is_read():
    hidden = "".join(f"{byte ^ 0x42:02x}" for byte in
                     b"info@beispiel-systemhaus.de")
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        f'<p>E-Mail: <span class="__cf_email__" '
                        f'data-cfemail="42{hidden}">[email protected]</span>'
                        "</p>"))
    assert [m.address for m in reading.emails] == [
        "info@beispiel-systemhaus.de"]


def test_a_private_address_is_not_taken():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>E-Mail (privat): joerg.weiss@example.de</p>"))
    assert reading.emails == []


def test_addresses_in_parts_about_others_are_not_taken():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Webdesign: Pixel Agentur, info@pixel-agentur.de"
                        "</p>"))
    assert reading.emails == []


@pytest.mark.parametrize("local, generic", [
    ("info", True), ("kontakt", True), ("info.hannover", True),
    ("service24", True), ("geschaeftsfuehrung", True), ("datenschutz", True),
    ("joerg.weiss", False), ("mario", False), ("j.weiss", False),
    ("posteingang.weiss", False),
])
def test_generic_mailboxes(local, generic):
    assert rules.is_generic(local) is generic


def test_every_mailbox_the_old_chain_calls_generic_is_generic_here():
    from pipeline.campaign_eligibility import GENERIC_LOCALPARTS
    assert GENERIC_LOCALPARTS <= rules.GENERIC


def test_every_word_the_old_chain_knows_as_a_firm_is_known_here():
    from pipeline.sources.impressum import FIRMEN_WOERTER
    assert FIRMEN_WOERTER <= rules._FIRM_WORDS


# ------------------------------------------------------------------ result

def test_the_reading_goes_into_json_whole():
    reading = read(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                        "<p>Prokurist: Hans Beispiel</p>", REGISTER))
    raw = json.loads(json.dumps(reading.raw()))
    assert raw["rules_version"] == rules.RULES_VERSION
    assert raw["persons"][0]["full_name"] == "Jörg Weiß"
    assert raw["left_out"][0]["reason"] == "prokurist"
    assert raw["register_number"]["value"] == "HRB 123456"


def test_the_legal_text_for_the_ai_leaves_out_what_follows():
    text = rules.legal_text(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                                 "<h2>Haftung für Inhalte</h2><p>Lange "
                                 "Erklärung</p>"))
    assert "Geschäftsführer: Jörg Weiß" in text
    assert "Lange Erklärung" not in text


def test_the_legal_text_for_the_ai_leaves_out_the_web_design():
    text = rules.legal_text(page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                                 "<p>Webdesign: Max Webber</p>", REGISTER))
    assert "Jörg Weiß" in text and "Max Webber" not in text


# ------------------------------------------- a head another reader found
#
# Step 6: the AI's answer goes through the rules' checks
# (rules.check_head). Every name here is invented.

PROKURIST_PAGE = page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                      "<p>Prokurist: Hans Beispiel</p>", REGISTER)


def checked(html, first, last, role):
    reading = read(html)
    return rules.check_head(reading, rules.legal_lines(html), first, last,
                            role)


def test_a_head_the_page_writes_is_taken_as_the_page_writes_it():
    person, left_out = checked(PROKURIST_PAGE, "Joerg", "Weiss",
                               "Geschaeftsfuehrer")
    assert left_out is None
    assert (person.full_name, person.group, person.how) == (
        "Jörg Weiß", "managing_director", "ai")
    assert person.name_key == "jörg weiss"
    assert "Jörg Weiß" in person.text


def test_a_name_the_page_does_not_write_is_left_out():
    person, left_out = checked(PROKURIST_PAGE, "Peter", "Erfunden",
                               "Geschäftsführer")
    assert person is None
    assert (left_out.name, left_out.reason, left_out.line) == (
        "Peter Erfunden", rules.NOT_ON_PAGE, -1)


def test_a_role_the_page_does_not_write_next_to_the_name_is_left_out():
    person, left_out = checked(PROKURIST_PAGE, "Jörg", "Weiß", "Vorstand")
    assert person is None and left_out.reason == rules.ROLE_NOT_ON_PAGE


def test_no_prokurist_becomes_a_head_by_the_ai():
    # The role stands one line above, but the rules read him as Prokurist.
    person, left_out = checked(PROKURIST_PAGE, "Hans", "Beispiel",
                               "Geschäftsführer")
    assert person is None and left_out.reason == rules.OTHER_ROLE
    person, left_out = checked(PROKURIST_PAGE, "Hans", "Beispiel",
                               "Prokurist")
    assert person is None and left_out.reason == "prokurist"


def test_a_short_first_name_and_a_firm_are_left_out():
    html = page(GMBH, "<p>Geschäftsführer: J. Weiß</p>", REGISTER)
    _, left_out = checked(html, "J.", "Weiß", "Geschäftsführer")
    assert left_out.reason == rules.ABBREVIATED
    _, left_out = checked(PROKURIST_PAGE, "Beispiel", "Systemhaus GmbH",
                          None)
    assert left_out.reason == rules.A_FIRM


def test_the_name_written_last_first_and_with_its_title():
    html = page(GMBH, "<p>Geschäftsführer: Weiß, Jörg</p>",
                "<p>Vorstand: Prof. Dr. Anna Beispiel</p>", REGISTER)
    person, _ = checked(html, "Jörg", "Weiß", "Geschäftsführer")
    assert person.full_name == "Jörg Weiß"
    person, _ = checked(html, "Anna", "Beispiel", "Vorstand")
    assert (person.full_name, person.title, person.first_name) == (
        "Prof. Dr. Anna Beispiel", "Prof. Dr.", "Anna")


def test_a_role_over_a_list_of_names_and_a_role_of_two_parts():
    html = page(GMBH, "<p>Geschäftsführer:</p>", "<p>Jörg Weiß</p>",
                "<p>Anna Beispiel</p>", "<p>Lukas Muster</p>", REGISTER)
    person, _ = checked(html, "Lukas", "Muster", "Geschäftsführer")
    assert person.group == "managing_director"
    html = page(GMBH, "<p>Inhaber &amp; Geschäftsführer: Jörg Weiß</p>",
                REGISTER)
    person, _ = checked(html, "Jörg", "Weiß", "Inhaber und Geschäftsführer")
    assert person.group == "owner"


def test_a_name_written_twice_is_checked_where_its_role_stands():
    html = page(GMBH, "<p>Verantwortlich nach § 18 MStV: Jörg Weiß</p>",
                "<p>Telefon: 0511 123456</p>", "<p>Fax: 0511 123457</p>",
                "<p>E-Mail: info@beispiel.de</p>",
                "<p>Internet: www.beispiel.de</p>",
                "<p>Geschäftsführer: Jörg Weiß</p>", REGISTER)
    person, _ = checked(html, "Jörg", "Weiß", "Geschäftsführer")
    assert person.group == "managing_director"
    assert person.text == "Geschäftsführer: Jörg Weiß"


def test_without_a_role_only_a_firm_of_one_person_has_an_owner():
    one = page("<p>Lukas Beispiel<br>Erika Muster<br>Lindenweg 3"
               "<br>31134 Hildesheim</p>")
    person, _ = checked(one, "Lukas", "Beispiel", None)
    assert (person.group, person.role) == ("owner", "")
    _, left_out = checked(PROKURIST_PAGE, "Jörg", "Weiß", None)
    assert left_out.reason == rules.NOT_AT_HEAD


def test_a_name_only_in_the_web_design_part_is_not_on_the_page():
    html = page(GMBH, "<p>Geschäftsführer: Jörg Weiß</p>",
                "<p>Webdesign: Max Webber</p>", REGISTER)
    _, left_out = checked(html, "Max", "Webber", None)
    assert left_out.reason == rules.NOT_ON_PAGE


def test_the_mails_go_again_to_the_heads_another_reader_found():
    html = page(GMBH, "<p>Ansprechpartner: Jörg Weiß</p>",
                "<p>E-Mail: joerg.weiss@beispiel.de</p>", REGISTER)
    reading = read(html, "beispiel.de")
    assert reading.persons == []
    person = rules.Person("Jörg Weiß", "jörg weiss", "Jörg", "Weiß", None,
                          "Geschäftsführer", "managing_director", "ai", 3,
                          "")
    (mail,) = rules.assign_mails(reading.emails, [person])
    assert (mail.person_key, mail.pattern) == ("jörg weiss", "first.last")
