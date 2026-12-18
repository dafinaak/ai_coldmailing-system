"""Lead Engine, phase 0 step 0.3 (and later 2.1): which format a known
address follows, and in which order to guess (15.12.2026).

Our history: 2,515 addresses that Dropcontact found, at 2,508 domains, so
one per firm. The format of a new firm therefore cannot come from its own
other addresses; step 0.3 asks how often a guess from the format alone is
right. These tests guard the pieces that answer it:

  names      - umlauts both ways (ü -> ue and ü -> u), ß -> ss, accents,
               titles dropped, double names (joined, hyphen, one part,
               initials): mail admins write them in all these ways;
  detection  - the simplest spelling wins, so "h.mueller" is f.last of
               "Hans"; an address that fits no pattern says so (None)
               instead of being forced into one;
  order      - learned from counts; the guess list never repeats an address;
  provider   - the mail host tells who runs the mailbox (Microsoft 365,
               Google, IONOS, Strato ...), because the test is split by it.
"""
from lead_engine import email_format as ef
from lead_engine import mail_provider as mp

PLAIN = "joined/std"


def test_umlaut_names_are_written_both_ways():
    assert [s for _, s in ef.spellings("jürgen")] == ["juergen", "jurgen"]


def test_sharp_s_and_accents():
    assert ef.spellings("strauß")[0][1] == "strauss"
    assert ef.spellings("rené")[0][1] == "rene"


def test_titles_are_dropped():
    assert ef.spellings("dr. hans")[0][1] == "hans"
    assert ef.spellings("prof. dr.-ing. eva")[0][1] == "eva"


def test_double_names_give_every_common_spelling():
    got = [s for _, s in ef.spellings("hans-peter")]
    assert got[:2] == ["hanspeter", "hans-peter"]
    assert {"hans", "peter", "hp"} <= set(got)


def test_detects_the_usual_formats():
    assert ef.detect("hans", "müller", "hans.mueller")[0] == "first.last"
    assert ef.detect("hans", "müller", "h.mueller")[0] == "f.last"
    assert ef.detect("hans", "müller", "hmueller")[0] == "flast"
    assert ef.detect("hans", "müller", "hans")[0] == "first"
    assert ef.detect("hans", "müller", "mueller")[0] == "last"
    assert ef.detect("hans", "müller", "hansmueller")[0] == "firstlast"
    assert ef.detect("hans", "müller", "mueller.hans")[0] == "last.first"


def test_detection_names_the_spelling_that_was_used():
    assert ef.detect("jürgen", "müller", "jurgen.muller") == (
        "first.last", "joined/short", "joined/short")
    assert ef.detect("hans-peter", "schmidt", "hp.schmidt") == (
        "first.last", "initials/std", PLAIN)
    assert ef.detect("hans-peter", "schmidt", "hans.schmidt") == (
        "first.last", "first/std", PLAIN)


def test_an_address_that_fits_no_pattern_is_not_forced():
    assert ef.detect("hans", "müller", "vertrieb") is None
    assert ef.detect("hans", "müller", "hm2") is None
    assert ef.detect("", "müller", "mueller") is None


def test_the_guess_list_follows_the_learned_order_without_repeats():
    order = ef.learn_order([("f.last", PLAIN, PLAIN)] * 3 + [("first.last", PLAIN, PLAIN)] * 5)
    assert order == [("first.last", PLAIN, PLAIN), ("f.last", PLAIN, PLAIN)]
    guesses = ef.candidates("anna", "berg", order + [("first.last", "hyphen/std", PLAIN)])
    assert guesses == ["anna.berg", "a.berg"]


def test_rank_is_the_position_in_the_guess_list():
    order = [("first.last", PLAIN, PLAIN), ("f.last", PLAIN, PLAIN)]
    assert ef.rank("anna", "berg", "a.berg", order) == 2
    assert ef.rank("anna", "berg", "berg", order) is None


def test_mail_provider_from_the_mx_host():
    assert mp.provider_of("firma-de.mail.protection.outlook.com.") == "Microsoft 365"
    assert mp.provider_of("aspmx.l.google.com") == "Google"
    assert mp.provider_of("smtp.google.com") == "Google"
    assert mp.provider_of("mx00.ionos.de") == "IONOS"
    assert mp.provider_of("mx01.kundenserver.de") == "IONOS"
    assert mp.provider_of("smtpin.rzone.de") == "Strato"
    assert mp.provider_of("mx.firma.de") == "other"
    assert mp.provider_of("") == "no MX"


def test_mx_hosts_are_grouped_by_their_registered_domain():
    assert mp.mx_domain("firma-de.mail.protection.outlook.com.") == "outlook.com"
    assert mp.mx_domain("mx00.ionos.de") == "ionos.de"
    assert mp.mx_domain("") == ""
