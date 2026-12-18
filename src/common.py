"""Shared paths, text normalisation and the diff every step uses.

Nothing here calls a model. Every decision is a rule in this file.
"""
import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "Contract Templates for AI Project"
CONTRACTS = ROOT / "Redacted V2"
OUT = ROOT / "output"                # report.html
TABLES = OUT / "tables"              # the CSVs a person opens
DATA = OUT / "intermediate"          # what one step hands to the next
LLM_LOGS = OUT / "llm_logs"          # AI-judged steps: manifests, transcripts, session records
LLM_WS = OUT / "llm_ws"              # AI-judged steps: what each session saw and wrote
for _d in (TABLES, DATA):
    _d.mkdir(parents=True, exist_ok=True)

# File-name tokens that do not tell two drafts apart. Some file names carry an
# abbreviation the anonymiser left in; it belongs to the data, so it is read from
# a local file that is not in the repository (one token per line, # for comments).
_NAME_TOKENS_FILE = ROOT / "filename_tokens.local.txt"
NAME_TOKENS = [t.strip() for t in _NAME_TOKENS_FILE.read_text(encoding="utf-8").splitlines()
               if t.strip() and not t.lstrip().startswith("#")] if _NAME_TOKENS_FILE.is_file() else []

# --------------------------------------------------------------------------
# Bracketed tokens
# --------------------------------------------------------------------------
# The anonymiser replaced names, places and money with bracketed tokens, and it
# did so inconsistently: two copies of the same draft can read "[ENTITY 3]" in
# one and the real abbreviation in the other. A difference that touches such a
# token is therefore anonymisation noise, not a change to the contract.
BRACKET = re.compile(r"\[[^\[\]]{1,90}\]")
_REDACT_WORD = re.compile(r"removed|redacted", re.I)
_UPPER_ONLY = re.compile(r"^\[[A-Z0-9 #&/\-–.,'()]{2,60}\]$")


def is_redaction(tok: str) -> bool:
    """`[ENTITY 3]`, `[FINANCIAL AMOUNT REMOVED]`, `[LOCATION REDACTED]`, `[GENERIC]`."""
    if not (tok.startswith("[") and tok.endswith("]")):
        return False
    return bool(_REDACT_WORD.search(tok) or _UPPER_ONLY.match(tok))


def is_placeholder(tok: str) -> bool:
    """A template blank to fill in: `[Enter Specific Date]`, `[Insert Vendor Legal Name]`."""
    return tok.startswith("[") and tok.endswith("]") and not is_redaction(tok)


def is_instruction(text: str) -> bool:
    """A drafting note in a template: `[USE THE FOLLOWING PARAGRAPH IF ...]`."""
    t = text.strip().rstrip(". ")
    if not (t.startswith("[") and t.endswith("]")):
        return False
    letters = [c for c in t if c.isalpha()]
    if len(t.split()) < 6 or not letters:
        return False
    return sum(c.isupper() for c in letters) / len(letters) > 0.7


# --------------------------------------------------------------------------
# Normalisation and tokens
# --------------------------------------------------------------------------
_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'",
                         "\u00a0": " ", "\u2013": "-", "\u2014": "-", "\u2011": "-"})
_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"\[[^\[\]]{1,90}\]|[A-Za-z0-9]+(?:[’'.,/-][A-Za-z0-9]+)*|[^\sA-Za-z0-9]")


def norm(text: str) -> str:
    return _WS.sub(" ", text.translate(_QUOTES)).strip()


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(norm(text))


def masked(text: str) -> str:
    """Paragraph text with every redaction token collapsed, for hashing."""
    return BRACKET.sub(lambda m: "[R]" if is_redaction(m.group()) else m.group(), norm(text)).lower()


def is_word(tok: str) -> bool:
    return tok[0].isalnum()


# --------------------------------------------------------------------------
# Anonymisation lexicon
# --------------------------------------------------------------------------
# Not every anonymised value is bracketed: one copy of a draft says "UHA" where
# another says "Entity C", or lists real sites where another says "Location".
# Step 1 learns these substitutions from files that are copies of one draft and
# writes them to output/anonymisation_lexicon.json; every later diff treats them
# as noise, like a bracketed token. Two phrases that were each swapped for the same
# third phrase ("UHA"~"Entity C"~"[ENTITY 4]") are noise for each other too.
LEX_PAIRS: set = set()     # (a, b) phrases, lower case, both directions
LEX_CLASS: dict = {}       # phrase -> class: phrases linked through a shared counterpart
LEXICON_FILE = DATA / "anonymisation_lexicon.json"


def _linkable(term: str) -> bool:
    """Bare numbers and one- or two-letter tokens ("3", "c") are too common to chain through."""
    return bool(term) and not (" " not in term and (len(term) <= 2 or term.isdigit()))


def set_lexicon(pairs):
    LEX_PAIRS.clear(); LEX_CLASS.clear()
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    for a, b in pairs:
        LEX_PAIRS.add((a, b)); LEX_PAIRS.add((b, a))
        if _linkable(a) and _linkable(b):
            parent[find(a)] = find(b)
    for t in list(parent):
        LEX_CLASS[t] = find(t)


def load_lexicon():
    import json
    if LEXICON_FILE.exists():
        set_lexicon(tuple(p) for p in json.loads(LEXICON_FILE.read_text(encoding="utf-8"))["pairs"])


# --------------------------------------------------------------------------
# Diff
# --------------------------------------------------------------------------
@dataclass
class Hunk:
    kind: str           # text | redaction | placeholder | punct | case | term_sub
    a: list[str]
    b: list[str]


@dataclass
class Diff:
    hunks: list[Hunk] = field(default_factory=list)
    ops: list[tuple] = field(default_factory=list)   # (tag, a_tokens, b_tokens, kind) for rendering

    def count(self, kind="text"):
        return sum(1 for h in self.hunks if h.kind == kind)

    @property
    def changed(self) -> bool:
        return self.count("text") > 0

    @property
    def words_added(self):
        return sum(sum(map(is_word, h.b)) for h in self.hunks if h.kind == "text")

    @property
    def words_deleted(self):
        return sum(sum(map(is_word, h.a)) for h in self.hunks if h.kind == "text")


# The templates are not anonymised; the drafts are. A template that names the real party
# therefore always "differs" from a draft. Tokens that name it:
_IDENT = re.compile(r"stanford|packard|lucile|pasteur|@|https?:|www\.", re.I)
# ... and the plain words the anonymiser writes in their place ("Entity Email Address",
# "List of Additional Entities", "Vendor Name"):
_GENERIC = {"entity", "entities", "entity's", "additional", "vendor", "vendor's", "email", "address", "website",
            "name", "contact", "person", "mailing", "city", "state", "zip", "code", "phone", "number", "location",
            "department", "title", "list", "of", "poc", "attn", "company", "street", "legal"}
_GENERIC_ANCHOR = {"entity", "entities", "vendor", "location", "website", "email"}
WORDS_PER_REDACTION = 6     # a difference is anonymisation noise if it holds at most this many
                            # other words per anonymised token; a longer one is a rewrite


def _is_anon(tok: str) -> bool:
    return is_redaction(tok) or bool(_IDENT.search(tok))


def _generic_phrase(toks: list[str]) -> bool:
    w = [t.lower() for t in toks if is_word(t)]
    return len(w) >= 2 and all(t in _GENERIC for t in w) and any(t in _GENERIC_ANCHOR for t in w)


def classify(a: list[str], b: list[str], term_subs=frozenset()) -> str:
    """What kind of difference is a→b? Only `text` counts as a change to the contract."""
    anon = sum(map(_is_anon, a + b))
    words = sum(1 for t in a + b if is_word(t) and not _is_anon(t))
    if anon and words <= WORDS_PER_REDACTION * anon:
        return "redaction"
    for side in (a, b):               # one side is nothing but "[… REMOVED]": the other side is what was removed
        if side and all(is_redaction(t) or not is_word(t) for t in side) and any(is_redaction(t) for t in side):
            return "redaction"
    pa, pb = " ".join(a).lower(), " ".join(b).lower()
    if (pa, pb) in LEX_PAIRS or (pa in LEX_CLASS and LEX_CLASS.get(pa) == LEX_CLASS.get(pb)):
        return "redaction"            # a substitution the anonymiser is known to make
    if a and b and (_generic_phrase(a) or _generic_phrase(b)) and words <= 2 * WORDS_PER_REDACTION:
        return "redaction"            # a real value on one side, the anonymiser's label on the other
    if any(is_placeholder(t) for t in a) and words <= 2 * WORDS_PER_REDACTION * sum(map(is_placeholder, a)):
        return "placeholder"          # a template blank was filled in
    if (pa, pb) in term_subs:
        return "term_sub"             # e.g. Vendor→Contractor everywhere in this document
    if pa == pb:
        return "case"                 # capitalisation only
    if not any(is_word(t) for t in a + b):
        return "punct"
    return "text"


def diff(a_text: str, b_text: str, term_subs=frozenset()) -> Diff:
    a, b = tokens(a_text), tokens(b_text)
    out = Diff()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out.ops.append(("equal", a[i1:i2], b[j1:j2], ""))
            continue
        kind = classify(a[i1:i2], b[j1:j2], term_subs)
        out.hunks.append(Hunk(kind, a[i1:i2], b[j1:j2]))
        out.ops.append((tag, a[i1:i2], b[j1:j2], kind))
    return out


def ratio(a: list[str], b: list[str]) -> float:
    """Similarity of two token lists in [0, 1], with a cheap set test first."""
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    if len(sa & sb) / min(len(sa), len(sb)) < 0.3:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.quick_ratio() < 0.3:
        return 0.0
    return sm.ratio()


def detok(toks: list[str]) -> str:
    """Tokens back to readable text."""
    out = ""
    for t in toks:
        if out and not (t in ",.;:)]%?!" or out[-1] in "([$" or t in ("'s",)):
            out += " "
        out += t
    return out


# --------------------------------------------------------------------------
# Whole-document diff (paragraph level first, then tokens inside changed blocks)
# --------------------------------------------------------------------------
@dataclass
class DocDiff:
    text_hunks: int = 0
    words_added: int = 0
    words_deleted: int = 0
    blocks_changed: int = 0          # paragraph blocks holding at least one text hunk
    noise_hunks: int = 0             # redaction / placeholder / punctuation only

    @property
    def changed(self):
        return self.text_hunks > 0


def doc_hunks(a_paras: list[str], b_paras: list[str]):
    """Yield (block number, Hunk) for every difference between two documents."""
    am, bm = [masked(p) for p in a_paras], [masked(p) for p in b_paras]
    ops = difflib.SequenceMatcher(None, am, bm, autojunk=False).get_opcodes()
    for n, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag != "equal":
            for h in diff("\n".join(a_paras[i1:i2]), "\n".join(b_paras[j1:j2])).hunks:
                yield n, h


def doc_diff(a_paras: list[str], b_paras: list[str]) -> DocDiff:
    """Compare two documents given as lists of normalised paragraph strings."""
    out, blocks = DocDiff(), set()
    for n, h in doc_hunks(a_paras, b_paras):
        if h.kind != "text":
            out.noise_hunks += 1
            continue
        out.text_hunks += 1
        out.words_added += sum(map(is_word, h.b))
        out.words_deleted += sum(map(is_word, h.a))
        blocks.add(n)
    out.blocks_changed = len(blocks)
    return out

load_lexicon()
