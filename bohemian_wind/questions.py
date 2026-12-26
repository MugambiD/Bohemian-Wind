"""How Ask Bohemian reads a question: one list of the kinds of question it can answer, each with its words.

No language model is used here. A question is read by whole words: "gap" is not found inside another word. Every kind
whose words stand in the question is a candidate. Where one kind is plainly meant (its words hold the other's, or it
is the narrower of the two), it is taken. Where two remain, the reader does not guess: it asks which one was meant,
because a sound figure under the wrong question is the one harmful answer.

A question that only follows the one before ("And T12?") is read with it. What came before is handed in by the panel,
which keeps it in memory while it is open; nothing is written.

    bohemian-wind ask --score QUESTIONS.csv [--sheet SCORES.csv]

scores a file of questions with their right kinds, by kind and by language. Columns: group, language, before,
question, right, turbines. right: a kind; "a|b" where either will do; "a+b" where the reader ought to ask; "none";
"not_for_banks" or "no_verdict" where it ought to refuse.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

TURBINE = re.compile(r"\b(T\d{1,3})\b", re.I)
MEANT = ("p50", "p75", "p90", "capacity factor", "wake", "shear", "turbulence", "weibull", "recovery", "long-term", "setback", "flicker", "roughness", "complex terrain")


def words(*phrases: str) -> str:
    """A pattern that finds any of the phrases as whole words. "curtail*" stands for every word that begins so; a plain
    word also stands for its plural."""
    out = []
    for p in phrases:
        bits = [re.escape(b[:-1]) + r"[\w-]*" if b.endswith("*") else re.escape(b) for b in p.split()]
        last = p.split()[-1]
        out.append(r"\s+".join(bits) + ("" if last.endswith(("*", "s")) or not last[-1].isalpha() else "(?:s|es)?"))
    return r"(?<![\w-])(?:" + "|".join(sorted(out, key=len, reverse=True)) + r")(?![\w])"


@dataclass(frozen=True)
class Kind:
    key: str
    name: str                                 # as it stands on a button: "Did you mean …?"
    says: str                                 # one line: what the kind is for
    find: str                                 # its words
    weak: str = ""                            # words that count only when no other kind has any
    beats: tuple = ()                         # broader kinds that this one is a case of
    _on: dict = field(default_factory=dict, compare=False, repr=False)

    def spans(self, q: str, weak: bool = False) -> list:
        p = self.weak if weak else self.find
        if not p:
            return []
        if p not in self._on:
            self._on[p] = re.compile(p, re.I)
        return [m.span() for m in self._on[p].finditer(q) if m.end() > m.start()]


_MEANT = "|".join(re.escape(k) for k in MEANT).replace(r"long\-term", "long[- ]term")
_HOUSE = r"(?:homes?|houses?|famil(?:y|ies)|neighbours?|people(?! will)|buildings?|villages?|dwellings?)"
_ENTRY = r"(?:restrictions?|constraints?|buffers?|setbacks?|corridors?|(?:register )?entr(?:y|ies)|exclusions?)"
_TAKES = r"(?:lands?|ground|areas?|km2|hectares?|share of the site|of the site is left|by itself|one by one|only this one|only one|all together|put together|come back|most|costs?|takes? the|taken|take it alone|win back|eat up)"
_EVERY = tuple("wind_speed wind_direction air seasons mast long_term wind_map turbines homes flicker cost land topic standing good_site reports remove turbine_low missing model_best "
               "representative energy noise parcels uncertainty losses wakes data_quality restrictions restrictions_land".split())

KINDS = (
    Kind("which_tool", "which tool does it", "Which of the program's tools does a job.",
         words("which tool", "what tool", "is there a tool", "tool for", "tool to", "which button", "which menu", "which screen", "which module", "windpro", "windographer", "wasp", "windsim", "windfarmer") + r"|\b(?:how (?:do|can) (?:i|we)|where do (?:i|we))\b|\bcan (?:this|the) program\b", beats=tuple(k for k in _EVERY if k != "reports")),
    Kind("meaning", "what a word means", "What a word of wind energy means.",
         rf"\bwhat (?:does|do) (?:the |a |an )?.*\b(?:mean|stand for)\b|\b(?:explain|define|meaning of|definition of)\b|\bwhat(?:'?s| is| are) (?:a |an )?(?:{_MEANT})\??\s*$(?<!p50\?)(?<!p90\?)(?<!p75\?)(?<!p50)(?<!p90)(?<!p75)", beats=_EVERY),
    Kind("standing", "what is up to date", "What has been run, when, and what is out of date.",
         r"\bup[- ]to[- ]date\b|\bout[- ]of[- ]date\b|\bstale\b|\bwhat (?:has|have) (?:been |i |we )*(?:been )?run\b|\bwhen (?:was|did) .*\b(?:run|ran)\b|\bhow far (?:am i|are we|is the project)\b"
         r"|\bwhen (?:was|did|were) .*\b(?:calculated|computed|worked out)\b|\blast (?:run|calculat\w+|computed)\b|\bstill (?:valid|current)\b|\b(?:run|calculate|compute)\b.*\bagain\b|\bre-?run\b|\b(?:results?|figures?|runs?|maps?) .*\b(?:date from|before that|older|from before)\b", beats=_EVERY),
    Kind("reports", "the reports", "Which reports can be written now, and where.",
         r"\b(?:make|create|write|get|print|export|download|produce)\b.*\breports?\b|\bwhich reports?\b|\bwhere (?:is|are) .*\breports?\b|\bprint (?:something|it|this)\b|\b(?:pdf|word file|documents?)\b(?=.*\b(?:get|write|make|create|send|end up)\b)|\b(?:get|write|make|create|send)\b(?=.*\b(?:pdf|word file|documents?)\b)", beats=("which_tool",)),
    Kind("good_site", "whether this is a good site", "Whether the site is good: no verdict, but what was found and what is open.",
         r"\b(?:good|bad|suitable|worth|viable|promising|any good)\b.*\b(?:site|place|location|project|spot)\b|\bdecent (?:spot|site|place)\b|\bwindy enough\b|\b(?:site|place|location|project)\b.*\b(?:any good|good|bad|suitable|worth|viable|promising)\b|\bshould (?:i|we) build\b|\b(?:good|decent|enough) wind\b(?=.*\b(?:here|or not)\b)",
         beats=("wind_speed", "energy")),
    Kind("remove", "what if a turbine is removed", "What the project would be without one or more turbines.",
         r"\bwhat if (?:i|we) (?:remove|drop|take out|leave out)\b|\b(?:remove|removing|without|drop|take out|taking out|taken out|leave out|delete|deleted)\b(?=.*\b(?:T\d{1,3}|turbines?|it|them)\b)"
         r"|\bT\d{1,3}\b(?=.*\b(?:never|not|isn't|aren't|wasn't)\b.*\b(?:built|there|allowed)\b)|\bfewer turbines\b", beats=("noise", "homes", "turbines", "energy", "turbine_low", "restrictions_land")),
    Kind("turbine_low", "why a turbine yields less", "Why a turbine gives less energy than the others.",
         words("producing less", "produce less", "produces less", "makes less", "worst turbine", "least energy", "lowest turbine", "underperform*", "yields less")
         + r"|\bwhy (?:is|does|do) (?:T\d{1,3}|(?:this|that) (?:one|turbine)|it)\b|\b(?:lowest|worst|weakest|least|poorest|weak|weaker)\b(?=.*\b(?:turbines?|T\d{1,3})\b)|\b(?:turbines?|T\d{1,3})\b(?=.*\b(?:lowest|worst|weakest|least|poorest|weak|weaker)\b)", beats=("turbines", "energy", "wind_map")),
    Kind("model_best", "which model came closest", "Which model came closest to what was measured.",
         words("did best", "best model", "most accurate", "validated") + r"|\bwhich (?:\w+ ){0,3}models?\b(?! of)|\b(?:cfd|models?)\b(?=.*\b(?:beat|closest|nearest|smallest error|least error|best)\b)", beats=("wakes", "mast", "representative", "wind_map", "homes")),
    Kind("restrictions_land", "the land the restrictions take", "The land each restriction takes: by itself, only this one, all together.",
         rf"\b{_ENTRY}\b(?=.*\b{_TAKES}\b)|\b{_TAKES}\b(?=.*\b{_ENTRY}\b)",
         beats=("restrictions", "land", "cost", "energy", "parcels")),
    Kind("restrictions", "the restrictions register", "The entries of the restrictions register: how many, which are active, disputed or not known.",
         words("restriction", "restrictions register", "the register", "register entry", "register entries", "distances we have to keep", "constraint")
         + r"|\b(?:constraints?|exclusions?|rules?|buffers?|setbacks?)\b(?=.*\b(?:disputed|contested|in force|active|not known|recorded|register)\b)", beats=("land", "topic", "noise", "homes", "energy", "missing")),
    Kind("uncertainty", "what makes the energy uncertain", "What makes the energy figure uncertain, largest first.",
         words("uncertain*", "how sure", "p75", "exceedance", "sigma", "limits my", "confidence", "error bar", "margin of error", "source of doubt", "how far out", "how far off")
         + r"|\bp50\b.*\band (?:the )?p[79][05]\b|\bp[79][05]\b(?=.*\b(?:lower|low|gap|difference|far below)\b)", beats=("energy", "missing", "turbine_low")),
    Kind("losses", "the losses", "The losses assumed or worked out, one by one.",
         words("losses", "other loss", "availability", "curtail*", "energy is lost", "gross to net", "gross and net", "from gross", "downtime", "electrical loss", "knock off", "knocked off"), beats=("energy",)),
    Kind("wakes", "the wakes", "What the turbines take from each other, and what is not in that figure.",
         words("wake", "neighbouring wind farm", "neighboring wind farm", "neighbouring farm", "other wind farm", "another wind farm", "operating wind farm", "existing wind farm",
               "steal*", "shade each other", "in front of it", "from each other"), beats=("energy", "turbines", "data_quality")),
    Kind("data_quality", "how good the wind data are", "How much of the wind data is there and passed the checks.",
         words("wind data", "data quality", "recovery", "my data", "mast data", "record good", "sensor", "anemometer")
         + r"|\b(?:gaps?|holes?|missing|complete|trust|rel(?:y|ied) on|reliable|faulty|broken)\b(?=.*\b(?:mast|records?|data|measurements?|cups?|vanes?)\b)|\b(?:mast|records?|data|measurements?|cups?|vanes?)\b(?=.*\b(?:gaps?|holes?|complete|trust|rel(?:y|ied) on|reliable|faulty|broken)\b)",
         beats=("mast", "missing", "wind_speed", "energy")),
    Kind("representative", "whether the mast stands for the site", "How well the mast stands for ground it does not measure.",
         words("representative", "stand for", "stands for", "speak for", "speaks for", "mast cover", "mast covers", "one mast enough", "single mast enough")
         + r"|\bmast\b(?=.*\b(?:whole|entire|rest of the|all of the|far end of the)\b)", beats=("mast", "land")),
    Kind("parcels", "which land matters most", "Which owner's land matters most to the layout.",
         words("parcel", "land first", "landowner", "land owner", "which owner", "owner leaves", "signature", "sign first") + r"|\bowners?\b(?=.*\b(?:pull\w* out|leaves?|refus\w+|sign\w*|says no|walks? away)\b)", beats=("land", "missing", "remove", "topic", "restrictions_land")),
    Kind("cost", "costs", "Costs: the program has no prices of its own, only yours.",
         words("cost", "price", "expensive", "how much money", "lcoe", "capex", "opex"), beats=("energy",)),
    Kind("long_term", "the long-term correction", "Whether and how the measurement was set against many years.",
         r"\blong[- ]?term\b|\bcorrection factor\b|\breference\b.*\b(?:follow|match|agree|correlat\w+)\b|\breference (?:data\w*|station|series|year)\b|\bmcp\b|\bera ?5\b|\bmerra\b|\breanalysis\b|\b(?:last|past) (?:twenty|ten|thirty|\d\d)\b|\b(?:strong|weak|windy|calm|typical|normal|good|bad) (?:one|year)\b(?=.*\b(?:years?|measured|usual|normal|compared)\b)|\bnormal year\b|\b(?:decades?|\d\d years)\b", beats=("wind_speed", "energy")),
    Kind("flicker", "shadow flicker", "The shadow of the blades on homes.", words("flicker", "shadow", "strobe*") + r"|\bsun\b(?=.*\b(?:blades?|behind|low|window)\b)", beats=("homes", "turbines")),
    Kind("noise", "noise at homes", "The noise level at the mapped homes.",
         words("noise", "noisy", "loud", "homes over", "home over") + r"|\bdecibels?\b|\bdb\b(?!\w)|\bdb\s?\(?a\)?(?!\w)|\bhear\b(?=.*\b(?:them|it|turbines?|blades?|night)\b)|\bwhich homes\b(?=.*\b(?:above|over|level)\b)", beats=("homes", "turbines", "energy")),
    Kind("wind_direction", "where the wind comes from", "Where the wind comes from.",
         r"\b(?:which|what|from which) (?:direction|side)\b|\bdirections?\b|\bprevailing\b|\bwind rose\b|\bwhere does the wind (?:usually |mostly )?(?:come|blow)\b", beats=("wind_speed", "representative")),
    Kind("seasons", "the windiest months", "Which months are windy and which are calm.",
         r"\b(?:windiest|calmest|best|worst|which) (?:month|season)\b|\bseason(?:s|al)?\b|\bmonthly\b|\bmonths? (?:is|are) (?:the )?(?:windiest|calmest)\b|\b(?:windy|calm\w*|windiest|quiet\w*|low[- ]wind|best|worst) months?\b"
         r"|\b(?:january|february|april|june|july|august|september|october|november|december)\b|\bin (?:march|may)\b|\b(?:part|time) of the year\b|\b(?:summer|winter|rainy|dry season|monsoon)\b", beats=("wind_speed", "wind_map")),
    Kind("air", "shear, turbulence and air density", "Shear, turbulence, gusts, air density and the Weibull figures.",
         r"\bshear\b|\bturbulen\w+\b|\bgusts?\b|\bair densit\w+\b|\bweibull\b|\bwith height\b|\bwind profile\b|\bhigher up\b|\bthin air\b|\bair is thin\b", beats=("wind_speed", "wind_map")),
    Kind("wind_map", "the wind across the site", "Where on the site the wind is strongest, and how high the ground is.",
         r"\bwindiest (?:spot|place|part|area|point|turbine|position)\b|\bwind map\b|\bwhere (?:on the site )?is (?:the )?(?:best|most|strongest) wind\b|\bwhere .*\bwinds? (?:is |are )?(?:the )?(?:best|strongest)\b|\belevation\b|\baltitude\b"
         r"|\babove sea level\b|\bhow high is the (?:site|ground|land)\b|\bwhich (?:part|corner|end|area|spot|ridge|hill) .*\bwind\w*\b|\bwhere .*\bwindiest\b|\bbest wind\b|\bwhere (?:does|is) it (?:blow|windiest|windy)\w*\b.*", beats=("wind_speed", "land", "wind_direction")),
    Kind("wind_speed", "the mean wind speed", "The mean wind speed that was measured, and at which height.",
         r"\b(?:mean|average|avg|typical|annual|measured)\b.*\bwind(?: ?speeds?)?\b|\bwind ?speeds?\b|\bhow (?:windy|strong|fast)\b|\bhow much wind\b|\bwhat is the wind\b(?=\s*(?:\?|$|at\b|like\b|here\b))", beats=("energy", "turbines", "mast")),
    Kind("mast", "the measurement", "How long, how high and when the wind was measured.",
         r"\bhow (?:long|many (?:months|years|days)) .*\b(?:measur\w+|data|mast|record\w*|campaign)\b|\bhow (?:tall|high) is (?:the|my) mast\b|\bmast(?:'s)? height\b|\bwhat height\b.*\bmeasur\w+\b|\bwhen (?:was|were|did) .*\bmeasur\w+\b"
         r"|\bperiod\b.*\b(?:data|measur\w+)\b|\b(?:mast|tower)\b(?=.*\b(?:how tall|how high|run long|long enough|months|run)\b)|\bhow (?:tall|high|long|many months)\b(?=.*\b(?:mast|met tower)\b)", beats=("seasons", "standing", "wind_map")),
    Kind("homes", "the nearest homes", "How far the nearest home is, and how many were screened.",
         rf"\b(?:nearest|closest|how (?:close|far|many)).*\b{_HOUSE}\b|\bdistance (?:to|from) .*\b(?:homes?|houses?)\b", beats=("turbines", "energy")),
    Kind("land", "the land left for turbines", "How much land there is, and how much is left for turbines.",
         r"\bhow (?:much|big|large) .*\b(?:land|area|space|ground|site)\b|\bland (?:is )?left\b|\bbuildable\b|\bsize of the (?:site|area|land)\b|\bhow many (?:hectares|km2|acres|square)\b|\b(?:land|ground|space|room|hectares|km2)\b(?=.*\b(?:left|free|available|still use)\b)", beats=("energy", "missing")),
    Kind("topic", "the grid, wildlife, airports and rights", "What the project holds on the grid, protected areas, wildlife, heritage, aviation and land rights.",
         words("grid", "substation", "transmission", "protected area", "protected zone", "national park", "reserve", "bird", "bat", "wildlife", "heritage", "grave", "shrine", "airport", "airfield", "aviation", "radar", "telecom*", "who owns", "land right"), beats=("missing", "homes")),
    Kind("turbines", "the turbines of the layout", "How many turbines, of which type and size, how far apart, and their capacity factor.",
         r"\bhow many turbines\b|\bnumber of turbines\b|\bcapacity factor\b|\bfull[- ]load hours?\b|\b(?:which|what) (?:type of |kind of |size of )?turbines?\b(?!.*\b(?:less|lowest|worst|least|loud\w*|near\w*|manufacturers?|warrant\w+|suppliers?|buy)\b)|\bmodel of turbines?\b|\bhow many (?:megawatts|mw)\b|\bhub height\b|\brotor\b|\bhow far apart\b"
         r"|\bspacing\b|\bhow (?:big|tall|large) are the turbines\b", beats=("energy",)),
    Kind("missing", "what is still open", "What is open or missing, and the next investigation with its reason.",
         words("missing", "what next", "next step", "what should i do", "what should i do next", "open point", "still open", "left to do", "to be done", "still to do")
         + r"|\b(?:do|does) .*\bstill not (?:have|know)\b|\bstill (?:need|lack)\b|\b(?:lacking|unfinished|incomplete|not finished)\b|\bnot (?:done|have) yet\b", weak=words("gap", "risk", "problem", "investigat*")),
    Kind("energy", "the energy of the layout", "The energy of the layout in a year.",
         words("p50", "p90", "gwh", "mwh", "energy yield", "how much energy"), weak=words("energy", "capacity", "production", "produce"), beats=()),
)
BY_KEY = {k.key: k for k in KINDS}
FOLLOWS = re.compile(r"^\s*(?:and|or|what about|how about|also|then|now|same(?: question| thing| again)?|ok(?:ay)?)\b", re.I)
POINTS_BACK = re.compile(r"\b(?:it|that one|this one|them|they|those|that turbine|this turbine)\b", re.I)
OF_A_TURBINE = ("turbine_low", "remove")       # the kinds that speak of a turbine by name


@dataclass
class Reading:
    kind: str | None = None                   # the kind, when one is plainly meant
    either: tuple = ()                        # two kinds that fit equally: to be asked
    turbines: tuple = ()                      # named in the question, or carried over from the one before
    follows: bool = False                     # read with the question before


SAME = {"electricity": "energy", "machine": "turbine", "machines": "turbines", "wtg": "turbine", "wtgs": "turbines", "windmill": "turbine", "windmills": "turbines", "wich": "which", "ha": "hectares", "neighbour's": "neighbouring", "entrys": "entries"}
SPELT = ("turbine turbines measurement measurements anemometer sensor sensors direction average uncertainty uncertain landowner landowners restriction restrictions flicker capacity availability curtailment "
         "representative neighbouring turbulence density windiest calmest nearest closest strongest elevation prevailing spacing transmission substation protected wildlife heritage airport recovery "
         "compliant compliance approved approval permitted regulation regulations authority register disputed correction reference losses producing missing superseded investigate").split()


def _near(a: str, b: str) -> bool:
    """One letter wrong, missing, too many, or two next to each other changed round."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


def spelt(q: str) -> str:
    """The question with a few other words for the same thing, and one slip of the keys in a long word, put right."""
    def one(m):
        w = m.group(0).lower()
        if w in SAME:
            return SAME[w]
        if len(w) < 6 or w in SPELT or any(w == x + e for x in SPELT for e in ("s", "ly")):
            return m.group(0)
        got = [x for x in SPELT if _near(w, x)]
        return got[0] if len(got) == 1 else m.group(0)
    return re.sub(r"[A-Za-z']+", one, re.sub(r"\bwind park", "wind farm", q, flags=re.I))


def _a_tool_fits(q: str) -> bool:
    from .ai import find_tool  # noqa: PLC0415
    return bool(find_tool.rank(q))


def candidates(q: str) -> list:
    """The kinds whose words stand in the question and that no other found kind stands above, in the order of the list."""
    q = spelt(q)
    found = {k.key: k.spans(q) for k in KINDS}
    found = {k: s for k, s in found.items() if s}
    if "which_tool" in found and not re.search(r"\btool\b", q, re.I) and not _a_tool_fits(q):
        del found["which_tool"]                                  # "How do I …" of something no tool does
    if not found:
        found = {k.key: s for k in KINDS if (s := k.spans(q, weak=True))}
    order = list(BY_KEY)
    beaten = {b for k in found for b in BY_KEY[k].beats if b != k and not (k in BY_KEY[b].beats and b in found and order.index(b) < order.index(k))}      # where two stand above each other, the earlier in the list
    left = [k for k in found if k not in beaten]
    inside = lambda a, b: all(any(x <= s and e <= y and (y - x) > (e - s) for x, y in found[b]) for s, e in found[a])      # noqa: E731
    return [k for k in left if not any(o != k and inside(k, o) for o in left)]


def read(q: str, before: dict | None = None) -> Reading:
    """What a question asks. before: {"kind", "turbines"} of the question before, while the panel is open."""
    named = tuple(dict.fromkeys(f"T{int(t[1:]):02d}" for t in TURBINE.findall(q)))          # "t4" is T04, as layouts name it
    was, had = (before or {}).get("kind"), tuple((before or {}).get("turbines") or ())
    if was in ("restrictions", "restrictions_land") and (POINTS_BACK.search(q) or FOLLOWS.search(q)):
        if re.search(r"\b(?:land|area|ground|takes?|together|alone|by itself)\b", q, re.I):
            return Reading("restrictions_land", (), named, True)
        if re.search(r"\b(?:disputed|contested|active|not known|unknown|superseded|agreed)\b", q, re.I):
            return Reading("restrictions", (), named, True)
    if had and not named and was in OF_A_TURBINE and re.search(r"\btake (?:it|them) out\b|\bwithout (?:it|them)\b", q, re.I):
        return Reading("remove", (), had, True)
    got = candidates(q)
    if got:
        back = not named and had and got[0] in OF_A_TURBINE and bool(POINTS_BACK.search(q))
        turbines = had if back else named
        return Reading(got[0], (), turbines, bool(back)) if len(got) == 1 else Reading(None, tuple(got[:2]), turbines)
    if named and re.search(r"\bhold\w* (?:it|them) back\b", q, re.I):
        return Reading("turbine_low", (), named, False)
    if was in BY_KEY and FOLLOWS.search(q) and named:
        rest = re.sub(r"[^\w]|\b(?:and|or|what|how|about|also|then|now|for|the|turbine|same|question|thing|again|ok|okay|please|with)\b", "", TURBINE.sub("", q), flags=re.I)
        if not rest:                                                       # nothing in it but the name of a turbine
            return Reading(was, (), named, True) if was in OF_A_TURBINE else Reading(None, OF_A_TURBINE, named, True)
    return Reading(None, (), named)


# ---------- the score ----------

RIGHT, ASKED, OTHER, UNKNOWN, ONE_OF_TWO = "right", "asked back, with the right one among the two", "answered as another kind", "not recognised", "answered one of two without asking"
OUTCOMES = (RIGHT, ASKED, ONE_OF_TWO, UNKNOWN, OTHER)


def outcome(right: str, got: str, either=()) -> str:
    """right: as in the file. got: a kind, "none", "not_for_banks" or "no_verdict"; either: the two that were asked back."""
    if "+" in right:
        two = set(right.split("+"))
        return RIGHT if set(either) == two else ASKED if set(either) & two else ONE_OF_TWO if got in two else UNKNOWN if got == "none" and not either else OTHER
    ways = right.split("|")
    if either:
        return ASKED if set(either) & set(ways) else OTHER
    return RIGHT if got in ways else UNKNOWN if got == "none" else OTHER


def score(path, reader=None) -> dict:
    """The score of a reader on a file of questions. reader(question, before) -> (kind or "none" …, the two asked back, turbines)."""
    if reader is None:
        from .assistant import read_only as reader  # noqa: PLC0415
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            before = None
            if (r.get("before") or "").strip():
                k, _, t = reader(r["before"], None)
                before = {"kind": k, "turbines": list(t)}
            got, either, turbines = reader(r["question"], before)
            out = outcome(r["right"], got, either)
            wanted = tuple(x for x in (r.get("turbines") or "").split() if x)
            if out == RIGHT and wanted and got in BY_KEY and tuple(turbines) != wanted:
                out = OTHER                                            # the right kind for the wrong turbine
            rows.append({**r, "read_as": " or ".join(either) if either else got, "read_turbines": " ".join(turbines), "outcome": out})
    table = lambda key: {g: Counter(r["outcome"] for r in rows if r[key] == g) for g in dict.fromkeys(r[key] for r in rows)}      # noqa: E731
    return {"rows": rows, "all": Counter(r["outcome"] for r in rows), "by_group": table("group"), "by_language": table("language"), "by_kind": table("right")}


def write_sheet(got: dict, path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["group", "language", "before", "question", "right", "turbines", "read_as", "read_turbines", "outcome"])
        for r in got["rows"]:
            w.writerow([r.get(k, "") for k in ("group", "language", "before", "question", "right", "turbines", "read_as", "read_turbines", "outcome")])


def score_text(got: dict, name: str = "") -> str:
    n = sum(got["all"].values())
    lines = [f"{n} questions" + (f" of {name}" if name else "") + ": " + ", ".join(f"{got['all'][o]} {o}" for o in OUTCOMES if got["all"][o])]
    for title, key in (("By language", "by_language"), ("By group", "by_group"), ("By kind", "by_kind")):
        lines += ["", title]
        lines += [f"  {g}: {c[RIGHT]} of {sum(c.values())} right" + "".join(f", {c[o]} {o}" for o in OUTCOMES[1:] if c[o]) for g, c in got[key].items()]
    wrong = [r for r in got["rows"] if r["outcome"] in (OTHER, UNKNOWN)]
    if wrong:
        lines += ["", "Not right"] + [f"  {r['question']}  (right: {r['right']}; read as: {r['read_as']})" for r in wrong]
    return "\n".join(lines)


def main(argv, say=print) -> int:
    args = list(argv)
    sheet = None
    if "--sheet" in args:
        i = args.index("--sheet")
        sheet = args[i + 1] if i + 1 < len(args) else None
        del args[i:i + 2]
    if len(args) != 1:
        say("Usage: bohemian-wind ask --score QUESTIONS.csv [--sheet SCORES.csv]")
        return 2
    if not Path(args[0]).is_file():
        say(f"No file of questions at {args[0]}.")
        return 2
    got = score(args[0])
    say(score_text(got, Path(args[0]).name))
    if sheet:
        write_sheet(got, sheet)
        say(f"\nEach question with its reading: {sheet}")
    return 0
