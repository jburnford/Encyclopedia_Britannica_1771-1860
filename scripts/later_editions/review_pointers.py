"""Reviewed notes for topics that the 8th ed. turned into a pointer and that have no
11th ed. entry under the same name.  Run from the site folder; writes the file read by
build_wiki.py --later-review.  Every target must exist in the 11th and its headword or
text must contain the evidence pattern, otherwise the script stops.
  own = the 11th has an entry for this subject under another name
  in  = no entry of its own; covered inside the named article
usage: review_pointers.py LINEAGES LATER_DIR OUT.json"""
import glob, json, re, sys, unicodedata

OWN = """ABBEYBOYLE BOYLE Roscommon
ABELLINUM AVELLINO Abellinum
ADELME ALDHELM Malmesbury
ADRAZZO AJACCIO Corsica
AILESURY AYLESBURY Buckingham
ALIMENTARY ALIMENTARY_CANAL canal
ALMAZARRON MAZARRÓN Murcia
ALTORF ALTDORF \\bUri\\b
ALZIRA ALCIRA Valencia
AMBRESBURY AMESBURY Wilts
ARMILLARY ARMILLA armillary
BALLENDEN BELLENDEN_(BALLANTYNE_or_BANNATYNE),_JOHN Boece
BALSOVER BOLSOVER Derby
CAFFA THEODOSIA Kaffa
CARNAUL KURNOOL Madras
CERIGO CYTHERA Cerigo
CORVORANT CORMORANT Phalacrocorax|bird
COULAN QUILON Travancore
CYDER CIDER apple
DIADEM CROWN_and_CORONET diadem
DREDGING DREDGE_AND_DREDGING dredg
ESQUIMAUX ESKIMO Eskimo
FISHING FISHERIES fish
GLENDALAGH GLENDALOUGH,_VALE_OF Wicklow
GOTHARD ST_GOTTHARD_PASS pass
ILERDA LÉRIDA Ilerda
INSECTS HEXAPODA insect
JUDEA JUDAEA Judaea|Palestine
LACEDEMON LACEDAEMON Sparta
LEANDER HERO_AND_LEANDER Leander
LIBANUS LEBANON Syria
LORDS PARLIAMENT House_of_Lords
MOGULS MOGUL Mogul|Mongol
NANGASAKI NAGASAKI Japan
NERVES NERVE nerve
OTAHEITE TAHITI Society
PAPPUS PAPPUS_OF_ALEXANDRIA geomet
PHAEBUS PHOEBUS Apollo
PLAYHOUSE THEATRE playhouse
POTASH POTASSIUM potash
POULTRY POULTRY_AND_POULTRY-FARMING poultry
PREDICATE PREDICATION predicat
QUEUE QUEUE_or_CUE tail
REFLECTION REFLECTION_OF_LIGHT reflect
ROSICRUCIANS ROSICRUCIANISM Rosicruc
SALOP SHROPSHIRE Salop
SIGNALS SIGNAL naval|navy
SIWAH SIWA oasis
SLESWICK SCHLESWIG Schlei|Prussia
SODA SODIUM soda
SODOM SODOM_AND_GOMORRAH Dead_Sea
SOUDAN SUDAN Sahara
SPECIFIC DENSITY specific_gravity
SUPPER EUCHARIST Lord.s_Supper
TESTAMENT WILL testat|testament
THEOSOPHISTS THEOSOPHY theosoph
TINTERN TINTERN_ABBEY Wye|Monmouth
TORIES WHIG_AND_TORY Tories
TRANSMIGRATION METEMPSYCHOSIS transmigration
TROUBADOURS TROUBADOUR troubadour
TYROL TIROL Austria
VALETTA VALLETTA Malta
ZETLAND SHETLAND Zetland"""
IN = """ADVOWEE ADVOWSON advow
BRIDGETOWN BARBADOS Bridgetown
BULAC CAIRO Bulak
CALIPPIC CALENDAR Calippic|Callippic|Calippus|Callippus
CAMROOP ASSAM Kamrup
CLYTEMNESTRA AGAMEMNON Clytaemnestra
COCCOLITE DIOPSIDE coccolite
COMBAT DUEL judicial_combat|trial_by_combat|wager_of_battle
CONSCIOUSNESS PSYCHOLOGY consciousness
CORYZA CATARRH coryza
DOMINANT HARMONY dominant
FIN ICHTHYOLOGY \\bfins?\\b
FRACTURE BONE fracture
FUNDAMENTAL HARMONY fundamental_bass
GARDENING HORTICULTURE garden
GENDER GRAMMAR gender
GERMINATION PLANTS germination
GRAFTING HORTICULTURE grafting
HELLAS GREECE Hellas
HISPANIA SPAIN Hispania
IDES CALENDAR \\bides\\b
INLAND CANAL inland_navigation|inland_waterways
JUDAS MACCABEES Judas
MORESQUE ARABESQUE Moresque
NEREIDS NEREUS Nereids
NIPHON JAPAN Nippon|Hondo
NORTHWEST POLAR_REGIONS north-?_?west_passage
PASIPHAE MINOS Pasiphae
PASSANT HERALDRY passant
PERPENDICULAR GEOMETRY perpendicular
PETALISM OSTRACISM petalism
PICTS SCOTLAND Picts
PICTURE PAINTING picture
PINCHBECK BRASS pinchbeck
POLEMARCHUS ARCHON polemarch
POLICY INSURANCE policy
POLITICAL STATISTICS political_arithmetic
POLLEN POLLINATION pollen
PREPOSITION GRAMMAR preposition
PRETERITE GRAMMAR preterite
PRONOUN GRAMMAR pronoun
PROPONTIS MARMORA,_SEA_OF Propontis
PUTREFACTION FERMENTATION putrefaction
PYTHIA DELPHI Pythia
QUADRATIC ALGEBRA quadratic
QUARTERING HERALDRY quartering
RAMPANT HERALDRY rampant
RATIO GEOMETRY ratio
RECKONING NAVIGATION dead_reckoning
REDEMPTION THEOLOGY redemption
REGARDANT HERALDRY regardant
SAILING NAVIGATION sailing
SECANT GEOMETRY secant
SECUTORES GLADIATORS secutor
SEMICOLON PUNCTUATION semicolon
SINISTER HERALDRY sinister
SMELTING IRON_AND_STEEL smelting
SPONDEE VERSE spondee
TANNING LEATHER tanning
TAWING LEATHER tawing|tawed
TENSE GRAMMAR \\btenses?\\b
VELLUM PARCHMENT vellum
VERT HERALDRY \\bvert\\b
VERULAM BACON,_FRANCIS Verulam
VIADUCT BRIDGES viaduct
VOCATIVE GRAMMAR vocative
VOLUME BOOK volumen
YELL SHETLAND \\bYell\\b"""
# covered elsewhere under two headings
ALSO = {"NORTHWEST": ("NORTH-WEST TERRITORIES", "Canada")}
SKIP = {"COMMENDAM": "Benefice never mentions it; only passing uses elsewhere",
        "CONFUSION": "one passing mention in Tongues, Gift of; nothing substantial",
        "CONTINUED": "Music does not treat it; brief uses in Harmony only",
        "COUCHE": "heraldic sense not certain in the 11th's text",
        "EARTHS": "old chemical class; no single successor article",
        "ELECTIVE": "phrase absent from the 11th",
        "INCOMBUSTIBLE": "Amianthus does not mention the cloth",
        "DEGREES": "Universities mentions degrees but does not treat them as a subject",
        "DISEASE": "spread over Pathology, Medicine and many disease articles",
        "POSSESSIVE": "one passing mention in Grammar",
        "PROPOSITION": "the 11th's nearest treatment (geometry or logic) is a judgement call",
        "QUINDECIMVIRI": "Decemviri does not mention it",
        "SEJANT": "absent from Heraldry",
        "SLUICE": "Navigation does not treat it; Hydraulics is about flow",
        "SOPHISM": "Fallacy: to be judged with the index",
        "THEURGY": "word absent from Mysticism",
        }
MATCHES = {"ED11_ed11_v16_L-LORDJOHN_ed11v16.jsonl:580":
           {"to": "EB.16_ed8_v13_Jonah-MAG_193916150.jsonl:526", "status": "reviewed",
            "why": "8th and 11th both treat the manufacture (tanning 115 and 175 times); 7th is trade statistics"}}

def plain(s):
    s = s.replace("Æ", "AE").replace("æ", "ae").replace("Œ", "OE").replace("œ", "oe")
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))

def main(lineages, later_dir, out):
    arts = {}
    for f in sorted(glob.glob(later_dir + "/*.jsonl")):
        for i, l in enumerate(open(f)):
            a = json.loads(l)
            if a["type"] == "article":
                arts.setdefault(a["headword"], []).append((f"{f.split('/')[-1]}:{i}", a))
    rows = {r["key"]: r for r in map(json.loads, open(lineages))}
    todo = {k: e["target"] for k, r in rows.items() if "ED11" not in r["editions_present"]
            for e in r["events"] if e["event"] == "BECOMES_REDIRECT" and e["eb"] == "EB.16"
            and "ED11" in rows.get(e["target"], {}).get("editions_present", [])}
    def find(key, head, ev):
        rx = re.compile(ev.replace("_", " "), re.I)
        hits = [(len(rx.findall(plain(a["body_text"]))) , ref, a) for ref, a in arts.get(head, [])
                if rx.search(plain(a["body_text"])) or rx.search(plain(a["headword"]))]
        if not hits:
            bad.append((key, head, ev, len(arts.get(head, [])))); return None
        n, ref, a = max(hits, key=lambda h: (h[0], h[2]["char_count"]))
        return {"headword": head, "ref": ref, "vol": int(a["volume_num"]), "page": a["printed_page_start"],
                "mentions": n, "chars": a["char_count"]}
    bad, notes = [], {}
    for kind, block in (("own", OWN), ("in", IN)):
        for line in block.splitlines():
            key, head, ev = line.split(" ", 2)
            assert key not in notes, key
            t = [find(key, head.replace("_", " "), ev)]
            if key in ALSO:
                t.append(find(key, *ALSO[key]))
            notes[key] = {"kind": kind, "to": t, "eighth_pointed_to": todo.get(key)}
    notes["LORDS"]["kind"] = "in"
    miss = sorted(set(todo) - set(notes) - set(SKIP)); extra = sorted(set(notes) - set(todo))
    print("pointers", len(todo), "notes", len(notes), "left out", len(set(SKIP) & set(todo)))
    print("no evidence:", bad); print("unlisted:", miss); print("not in the 147:", extra)
    if bad or miss or extra:
        sys.exit("STOPPED: nothing written")
    json.dump({"pointers": notes, "matches": MATCHES, "left_out": {k: v for k, v in SKIP.items() if k in todo}},
              open(out, "w"), indent=1, ensure_ascii=False)
    print("changed target:", sum(1 for k, n in notes.items() if n["to"][0]["headword"] and re.sub("[^A-Z]", "", plain(n["to"][0]["headword"]).upper()) != n["eighth_pointed_to"]))
    for k, n in notes.items():
        print(n["kind"], k, "->", " + ".join(f'{t["headword"]} v{t["vol"]} p{t["page"]} x{t["mentions"]}' for t in n["to"]))

main(*sys.argv[1:])
