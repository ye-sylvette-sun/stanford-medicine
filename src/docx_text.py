"""Read a .docx/.dotx into an ordered list of paragraphs.

Tracked insertions are kept and tracked deletions dropped, so the text is the
document as it would read with all changes accepted. No python-docx needed:
.dotx templates are read the same way as .docx.
"""
import zipfile
from dataclasses import dataclass

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass
class Para:
    idx: int
    style: str | None
    num_id: str | None
    ilvl: str | None
    in_table: bool
    text: str
    n_ins: int = 0   # tracked insertions inside this paragraph
    n_del: int = 0   # tracked deletions inside this paragraph
    del_text: str = ""


def _text(el):
    out = []
    for node in el.iter():
        if node.tag == W + "t":
            out.append(node.text or "")
        elif node.tag == W + "tab":
            out.append("\t")
        elif node.tag in (W + "br", W + "cr"):
            out.append(" ")
    return "".join(out)


def read_paragraphs(path) -> list[Para]:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    paras = []
    for el in body.iter(W + "p"):
        ppr = el.find(W + "pPr")
        style = num_id = ilvl = None
        if ppr is not None:
            s = ppr.find(W + "pStyle")
            style = s.get(W + "val") if s is not None else None
            n = ppr.find(W + "numPr")
            if n is not None:
                a, b = n.find(W + "ilvl"), n.find(W + "numId")
                ilvl = a.get(W + "val") if a is not None else None
                num_id = b.get(W + "val") if b is not None else None
        in_table = any(a.tag == W + "tbl" for a in el.iterancestors())
        dels = list(el.iter(W + "del"))
        del_text = "".join(d.text or "" for x in dels for d in x.iter(W + "delText"))
        paras.append(Para(len(paras), style, num_id, ilvl, in_table, _text(el),
                          n_ins=len(list(el.iter(W + "ins"))), n_del=len(dels),
                          del_text=del_text))
    return paras
