"""Phase 8, V8: the "Anrede" of the Lead Engine's lists (22.12.2026).

Plan: docs/lead-engine-faza8-plan-2026-12-21.md, approved by Dafina on
22.12.2026.

"Herr" or "Frau" only when it is known; otherwise the neutral "Vorname
Nachname", which is never wrong - "lieber neutral als falsch"
(docs/bauplan-versandstart-it-dienstleister.md, step 5). Instantly puts it
into the fixed first line "Guten Tag {{anrede}},". In this order:

1. the Impressum: "Herr"/"Frau" written before the name (person.salutation);
2. Dropcontact: the civility it gave with the address it checked;
3. the first name, by the two lists below: common women's and men's names
   among the heads of German firms, written by hand. A name used for both
   (BOTH: Andrea, Kim, Sascha ...) stays neutral;
4. any other first name: neutral.

Why not the old rule (pipeline/anrede_spalte.py): it knows 16 women's names
and reads every other name as a man's. Its lists had Dropcontact's civility
for every address; without it, on 03.09.2026, fourteen women were "Herr".
The engine's addresses mostly come without it. The old chain keeps its rule.

Why lists written by hand: the public lists of first names (those of the
cities, for example) are of the children born since 2012, not of the age of
the heads of firms.

A neutral, a missing or a doubtful Anrede says so (check): the row goes to
"Zur Kontrolle", where a person may make it "Herr" or "Frau" - the reviewed
file is what is sent (lead_engine/review.py).
"""
from __future__ import annotations

from typing import NamedTuple, Optional
import unicodedata

MAN, WOMAN = "Herr", "Frau"
BOTH_GENDERS = "both"
# What a salutation written on a page or given by Dropcontact says.
STATED = {"herr": MAN, "mr": MAN, "frau": WOMAN, "mrs": WOMAN, "ms": WOMAN}
# Whole words that show the cell holds a role or a firm, not a person - the
# old chain's (pipeline/anrede_spalte.KEIN_NAME), matched word by word.
NOT_A_NAME = frozenset({
    "präsident", "praesident", "geschäftsführer", "geschaeftsfuehrer",
    "hochschule", "gmbh", "ag", "vorstand", "inhaber", "e.k.", "kg"})


def _names(words: str) -> frozenset:
    return frozenset(words.split())


# Written without umlauts and accents (ä -> ae, é -> e), as plain() makes
# them. A name on two lists would be a mistake: a test keeps them apart.
WOMEN = _names("""
adelheid agathe agnes agnieszka alexandra alice alina amelie ana anastasia
andrina angela angelika angelina anita anja anke anna annabell annabelle
annalena anne annegret anneke anneliese annemarie annett annette annika antje
antonia ariane astrid aylin ayse baerbel barbara beata beate beatrice beatrix
bettina bianca birgit birgitta birte birthe brigitte britta buesra carina
carla carmen carola carolin carolina caroline cathrin catrin cecilia charlotte
christa christel christiane christin christina christine cindy claudia clara
constanze cora corina corinna cornelia dagmar daniela danuta daria denise
diana dilek doerte dominika doreen doris dorota dorothea dorothee edda
edeltraud edith ekaterina elena elfriede elif elisa elisabeth elise elke ella
elvira emilia emily emina emine emma erika esra esther eva evelin evelyn ewa
fabienne fatma franziska frauke frederike friederike gabi gabriela gaby
galina gerda gertrud gesa gisela gitta grit gudrun guel gundula hanna hannah
hannelore hatice heide heidemarie heidi heidrun heike helena helene helga
henriette henrike hildegard huelya ilka ilona ilse imke ina ines inga inge
ingeborg ingrid inka insa irene irina iris irmgard isabel isabell isabella
isabelle jacqueline jana janina janine jasmin jeannette jelena jennifer
jessica joanna johanna josefine josephine judith jule julia juliane justyna
jutta karen karin karina karolina katarina katarzyna katharina kathleen
kathrin katja katrin kerstin kira kirsten klara kornelia kristin kristina
larissa laura lea lena leonie liane lieselotte lina lisa ljudmila luisa luise
lydia madeleine magdalena maike malgorzata mandy manuela mareike maren
margarete margit margot maria marianne marie marina marion marisa marlene
marlies marta martha martina mechthild meike melanie melina merve michaela
milena miriam miryam monika nadine nadja natalia natalie natalja natascha
nathalie nele nicole nina nora oezlem oksana olga patricia paula peggy petra
pia ramona rebecca rebekka regina regine renate renee ricarda rita romy ronja
rosa rosemarie roswitha ruth sabina sabine sabrina sandra sara sarah saskia
selin sibel sigrid silke silvia sina sofia sofie songuel sonja sophia sophie
stefanie steffi stephanie susan susann susanne svenja svetlana swantje
swetlana sybille sylvia tamara tanja tatjana telse theresa therese tina ulla
ulrike ursula uta ute valentina vanessa vera verena veronika viktoria viola
waltraud wiebke wilma xenia yasemin yvonne zeynep zoe
""")

MEN = _names("""
achim adam adolf adrian ahmet albert albrecht alessandro alexander alexej
alfons alfred ali alois amir andre andreas andrej andrzej anselm anton antonio
armin arne arno arnold artur aurel axel bastian benedikt benjamin benno bernd
bernhard bert berthold bertram bjoern bodo boris burak burkhard can carl
carlos carsten cem christian christof christoph christopher claus clemens
conrad constantin cornelius curt daniel david denis dennis detlef detlev
diego dieter dietmar dietrich dimitri dirk dmitri dominic dominik edgar
edmund eduard egon ekkehard elias emil emre enrico erhard eric erich erik
erkan ernst erwin eugen ewald fabian fatih felix ferdinand filip florian
francesco frank franz fred frederic frederik friedhelm friedrich fritz
gabriel georg gerald gerd gerhard gernot gerrit gert gerwin giovanni giuseppe
goekhan gottfried gregor grzegorz guenter guenther guido gunnar gustav hagen
hakan hannes hans harald harm hartmut hasan hauke heiko heiner heinrich heinz
helge helmut hendrik henning henrik herbert hermann holger horst hubert
hueseyin hugo ibrahim igor ingo ismail jacek jakob james jan jannik jens
jochen joachim joerg johann johannes john jonas jonathan jose josef joseph
juan juergen julian julius jupp juri justus kaan karl karsten kaspar kemal
kevin klaus knut konrad konstantin krzysztof kurt lars lasse lennart leon
leonard leonhard levent lorenz lothar louis ludger ludwig lukas lutz magnus
maik malte manfred manuel marc marcel marco marcus marek mario mark markus
martin mathias matthias mats max maximilian mehmet meinolf michael miguel
mirko moritz murat mustafa nico niklas nikolai nikolaus nils norbert oemer
olaf ole oleg oliver omer onur orhan oskar osman otto ozan pablo paolo pascal
patrick paul pavel pawel pedro peter philip philipp phillip piotr rafael
rainer ralf ralph raphael reiner reinhard reinhold rene richard robert
roberto roland rolf roman ruben ruediger rudolf rupert samuel sebastian selim
sergej sergio serkan siegfried simon soenke stefan stefano steffen stephan
steven sven thilo thomas thorsten till tilo tim timo tobias tolga tom tomasz
torsten udo ufuk ulf ulrich uwe valentin viktor vincent volker volkan
waldemar walter werner wilfried wilhelm willi winfried wladimir wojciech
wolf wolfgang yannick yusuf
""")

# Used for women and for men - in Germany, or in the country the name comes
# from (Andrea and Simone are men in Italy): these stay neutral.
BOTH = _names("""
alex alexis alyx andrea camille charlie chris claude dana daniele deniz derya
dominique eike eli gabriele janis jean jo joan kai kay kersten kim kris lou
luca marian maxi michal michele mika nicola nikola noa robin sam sascha sigi
simone toni uli ulli umut
""")


class Anrede(NamedTuple):
    text: str        # what goes after "Guten Tag ", or "" when none
    reason: str      # why, in German: it may stand in the "Hinweis"
    check: bool      # a person should look at it


def plain(word) -> str:
    """A first name as the lists are written: small letters, ä -> ae,
    é -> e."""
    word = str(word or "").strip().casefold()
    for umlaut, letters in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        word = word.replace(umlaut, letters)
    word = unicodedata.normalize("NFKD", word)
    return "".join(letter for letter in word
                   if not unicodedata.combining(letter))


def stated(salutation) -> Optional[str]:
    """"Herr"/"Frau" from what a page wrote or Dropcontact said ("MR",
    "Frau", "Mrs." ...), or None."""
    return STATED.get(str(salutation or "").strip().strip(".").casefold())


def gender_of(first_name) -> Optional[str]:
    """MAN, WOMAN, BOTH_GENDERS - or None for a name not on the lists. Of
    several given names the first counts; a double name ("Hans-Peter",
    "Anna-Lena") is one gender only when none of its parts says another."""
    given = str(first_name or "").split()
    if not given:
        return None
    parts = [plain(part) for part in given[0].split("-") if part.strip()]
    found = set()
    for number, part in enumerate(parts):
        if part in BOTH:
            gender = BOTH_GENDERS
        elif part in WOMEN:
            gender = WOMAN
        elif part in MEN:
            gender = MAN
        elif number == 0:
            return None
        else:
            continue
        found.add(gender)
    if len(found) != 1:
        return BOTH_GENDERS if found else None
    return found.pop()


def anrede(first_name, last_name, impressum=None, civility=None) -> Anrede:
    """The Anrede of one person: the Impressum's "Herr"/"Frau" first, then
    Dropcontact's civility, then the first name - and neutral when none of
    them knows."""
    first = " ".join(str(first_name or "").split())
    last = " ".join(str(last_name or "").split())
    if not first or not last:
        return Anrede("", "kein vollständiger Name", True)
    words = {word.strip(".,").casefold() for word in f"{first} {last}".split()}
    if words & NOT_A_NAME:
        return Anrede("", "sieht nach Rolle/Firma aus, nicht nach Person",
                      True)
    by_name = gender_of(first)
    for source, said in (("Impressum", stated(impressum)),
                         ("Dropcontact", stated(civility))):
        if not said:
            continue
        if by_name in (MAN, WOMAN) and by_name != said:
            return Anrede(f"{said} {last}",
                          f"{said} laut {source}, aber der Vorname spricht "
                          f"dagegen - bitte prüfen", True)
        return Anrede(f"{said} {last}", f"{said} laut {source}", False)
    if by_name == WOMAN:
        return Anrede(f"{WOMAN} {last}", "Vorname weiblich", False)
    if by_name == MAN:
        return Anrede(f"{MAN} {last}", "Vorname männlich", False)
    if by_name == BOTH_GENDERS:
        return Anrede(f"{first} {last}",
                      "Vorname nicht eindeutig - neutral", True)
    return Anrede(f"{first} {last}", "Vorname unbekannt - neutral", True)
