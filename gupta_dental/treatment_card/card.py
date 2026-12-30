"""The clinic's printed treatment card (Date, Work Done, Rs., Remarks and Gujarati advice) as a filled PDF.

make_pdf(patient) takes the same dictionary that gupta_dental.api.patient.get returns.
It uses WeasyPrint, which Frappe 16 already installs. Nothing is fetched from the internet.
"""

import textwrap
from datetime import date, datetime
from html import escape
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
ROWS = 11  # lines on one printed card

AFTER_EXTRACTION = [
    "દાંતકે દાઢ પડાવ્યા પછી ઘા માં દબાવેલું રૂ અડધો કલાક સુધી દબાવી રાખવું પછી કાઢી નાખવું.  ત્યાર બાદ નવું રૂ મુકવું નહી.",
    "ઘા માં વારંવાર જીભ,આંગળી,રૂમાલ લગાવવો નહી કે વારંવાર થુકવું નહીં.",
    "પાણીના કોગળા ઓછામાં ઓછા દસ કલાક સુધી કરવા નહીં.",
    "એક કલાક પછી ઠંડા ચા-દૂધ,કોફી,જ્યુસ,આઈસ્ક્રિમ વગેરે લઈ શકાય.",
    "ખોરાકમાં ખીચડી દૂધ-ભાત ઠંડો નરમ કે પોચો ખોરાક લઈ શકાય",
    "બીડી,સિગારેટ,મસાલો,તમાકુ,દારૂ ચોવીસ કલાક સુધી ન લેવા.",
    "સોજો આવ્યો હોય તેમ લાગે તો ગાલ ઉપર બહારથી બરફ લગાવવો.",
    "ઘા માંથી થોડુ લોહી ૨૪ કલાક સુધી આવે તો ચિંતા કરવી નહીં.વધારે લોહી આવે તો તાત્કાલીક ડોક્ટરનો સંપર્ક સાધવો.",
    "ટાંકા લીધા હોય તો અઠવાડીયા પછી કઢાવી જવા.",
    "દવાઓ નિયમીત પુરી કરવી.",
]
ROOT_CANAL = [
    "દાંતમાં ભરાવેલ ડ્રેસીંગને રૂ નીકાળવું નહી.",
    "બીડી,સિગારેટ,મસાલો,તમાકુ,દારૂ ન લેવા.",
    "દવાઓ નિયમીત લેવી.",
]
TAKE_CARE = [
    "સવારે અને રાત્રે સૂતા પહેલા અવશ્ય બ્રશ કરો. (આમ ન કરવાથી ખોરાકના ચોંટેલા કણોને લીધે રાત્રી દરમ્યાન બેક્ટેરીયાની અસરથી પેઢાના રોગો તેમજ દાંતનો સડો થઈ શકે છે.)",
    "દાંત સાફ કરાવવાથી દાંત પાતળા કે ઢીલા થઈ જતા નથી.(જો અલટ્રાસોનિક મશીન વડે કરવામાં આવે તો)\nસડી ગયેલા દાંતને મૂળની સારવાર વડે બચાવી શકાય છે. - દાંત કઢાવવાની જરૂર નથી.",
    "દાંતમાં દુખાવો થયો હોય તો મીઠાના પાણીના કોગળા ન કરવા (આમ કરવાથી સોજો આવી શકે છે.)",
    "બ્રશ કરતી વખતે ઉપરના દાંત માટે ઉપરથી નીચે તરફ (પેઢાની દાંત તરફ) અને નીચેના દાંત માટે નીચેથી ઉપરની તરફ બ્રશ કરવું.",
    "દર છ મહિને દાંતના ડોક્ટરની મુલાકાત લેવી.",
]
FOOTER = "દાંત-દાઢ કઢાવેલ જગ્યાએ નવો દાંત-દાઢ બેસાડવાથી (ફીટકરવાથી)\nઆજુબાજુ તથા ઉપરના દાંત-દાઢ માં જગ્યા થતી અટકાવી શકાય છે."

TOOTH = (
    '<svg class="{0}" viewBox="0 0 24 24"><path d="M12 5.4C10.3 4.2 8.8 3 6.9 3 4.2 3 2.8 5.3 3 8.1c.2 2.8 1.6 4.3 2.2 6.9'
    '.5 2.4.6 6 2.4 6 2 0 1.6-6 4.4-6s2.4 6 4.4 6c1.8 0 1.9-3.6 2.4-6 .6-2.6 2-4.1 2.2-6.9C21.2 5.3 19.8 3 17.1 3'
    ' 15.6 3 14.6 3.6 13.2 4.5M9 5.2c1.4.9 2.7 1.5 4.6 1.5" fill="none" stroke="{1}" stroke-width="{2}" stroke-linecap="round"/></svg>'
)

CSS = """
@page { size: A4; margin: 0 }
* { box-sizing: border-box; margin: 0; padding: 0 }
body { font: 500 10.3pt/1.3 CardGu, CardLa; color: #231f20 }
.page { position: relative; width: 210mm; height: 296.5mm; break-after: page }
.page:last-child { break-after: auto }
.frame { position: absolute; left: 7mm; right: 7mm; top: 6mm; bottom: 9mm; border: .7mm solid #231f20; padding: 1.7mm }
table { width: 100%; border-collapse: collapse; table-layout: fixed }
th { background: #2b2323; color: #fff; font-weight: 700; font-size: 13pt; height: 8.4mm; text-align: center; border-right: .35mm solid #fff }
th:last-child { border-right: 0 }
td { font-family: CardLa, CardGu; height: 10.7mm; border-right: .35mm solid #231f20; border-bottom: .35mm solid #231f20; padding: 0 1.6mm; vertical-align: middle; font-size: 8.6pt; line-height: 1.22; overflow: hidden }
td:last-child { border-right: 0 }
tr:last-child td { border-bottom: 0 }
td.c, td.n { text-align: center; font-size: 9.6pt } td.n { font-weight: 700 }
h2 { background: #2b2323; color: #fff; font-size: 11.5pt; font-weight: 700; text-align: center; height: 7.4mm; line-height: 7mm }
h2 svg { width: 6mm; height: 6mm; vertical-align: -1.4mm; margin: 0 4mm }
p { position: relative; padding-left: 6.4mm; margin: .8mm 0; font-weight: 700; white-space: pre-line }
p svg { position: absolute; left: 1.2mm; top: .4mm; width: 3.4mm; height: 3.4mm }
.list { padding: .9mm 0 1mm } .wide p { padding-left: 9.5mm; font-size: 10.4pt }
.two { position: relative } .two p:nth-child(2) { position: absolute; left: 111mm; top: .9mm; margin-top: .8mm }
.pill { width: 118mm; margin: 1.2mm auto 0; background: #231f20; color: #fff; border-radius: 6.5mm; padding: 1.6mm 5.5mm; font-weight: 700; white-space: pre-line; font-size: 10.2pt }
.who { position: absolute; left: 7mm; right: 7mm; bottom: 3mm; font-size: 8.5pt; display: flex; justify-content: space-between }
"""


def _font_css():
    """Noto Sans Gujarati in two parts. Each part has its own name, or the PDF mixes up their letters."""
    out = []
    for weight in (500, 700):
        for family, part in (("CardLa", "latin"), ("CardGu", "gujarati")):
            file = (FONTS / f"card-{part}-{weight}.ttf").as_uri()
            out.append(f"@font-face {{ font-family: {family}; font-weight: {weight}; src: url('{file}') }}")
    return "".join(out)


def _amount(value):
    """123456.5 -> 1,23,456.50"""
    value = round(float(value or 0), 2)
    whole, cents = f"{value:.2f}".split(".")
    sign, whole = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], head[-2:] + "," + tail
    return sign + tail + ("" if cents == "00" else "." + cents)


def _date(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%d-%m-%Y")
    text = str(value or "")[:10]
    return "-".join(reversed(text.split("-"))) if len(text) == 10 else text


def _pieces(parts, room, joiner):
    """Join parts into texts that fit one table line. Nothing is cut off; the rest goes to the next line."""
    out, now = [], ""
    for part in parts:
        for bit in textwrap.wrap(part, room) or [""]:
            if now and len(now) + len(joiner) + len(bit) > room:
                out.append(now)
                now = bit
            else:
                now = now + joiner + bit if now else bit
    return out + [now] if now else out


def card_rows(patient):
    """One entry per visit, oldest first. A long visit continues on the next line."""
    rows = []
    for v in sorted(patient.get("visits") or [], key=lambda x: str(x.get("visit_date") or "")):
        work = []
        for t in patient.get("visit_treatments") or []:
            if str(t.get("visit_no")) == str(v.get("visit_no")):
                teeth = str(t.get("tooth_no") or "").strip()
                work.append(str(t.get("treatment") or "") + (f" ({teeth})" if teeth else ""))
        due = round(float(v.get("balance") or 0), 2)
        notes = [str(v.get("notes") or "").strip()] if v.get("notes") else []
        remarks = notes + ([f"Due {_amount(due)}"] if due > 0 else [])
        left = _pieces(work or ["Visit"], 105, ", ")
        right = _pieces(remarks, 48, ", ")
        for i in range(max(len(left), len(right), 1)):
            rows.append((
                _date(v.get("visit_date")) if i == 0 else "",
                left[i] if i < len(left) else "",
                _amount(v.get("net_amount")) if i == 0 else "",
                right[i] if i < len(right) else "",
            ))
    return rows


def card_html(patient):
    rows = card_rows(patient)
    pages = [rows[i:i + ROWS] for i in range(0, len(rows), ROWS)] or [[]]

    def heading(text):
        tooth = TOOTH.format("", "#fff", 1.5)
        return f"<h2>{tooth}{text}{tooth}</h2>"

    from itertools import count

    identifiers = count()

    def advice(lines):
        icon = TOOTH.format("", "#6f6a6a", 1.7).replace("<svg ", '<svg id="advice-{}" ')
        return "".join(f"<p>{icon.format(next(identifiers))}{line}</p>" for line in lines)

    out = []
    for n, page in enumerate(pages, 1):
        cells = "".join(
            f'<tr><td class="c">{escape(d)}</td><td>{escape(w)}</td><td class="n">{escape(a)}</td><td>{escape(r)}</td></tr>'
            for d, w, a, r in page + [("", "", "", "")] * (ROWS - len(page))
        )
        who = escape(" · ".join(str(x) for x in (patient.get("full_name"), patient.get("name")) if x))
        count = f"Page {n} of {len(pages)}" if len(pages) > 1 else ""
        out.append(
            f'<div class="page"><div class="frame"><table><colgroup><col style="width:17.5%"><col style="width:44%">'
            f'<col style="width:18.6%"><col style="width:19.9%"></colgroup><tr><th>Date</th><th>Work Done</th><th>Rs.</th><th>Remarks</th></tr>{cells}</table>'
            f'{heading("દાંત પડાવ્યા પછીની સુચનાઓ")}<div class="list">{advice(AFTER_EXTRACTION)}</div>'
            f'{heading("મૂળની સારવાર દરમ્યાન")}<div class="list wide two">{advice(ROOT_CANAL)}</div>'
            f'{heading("ધ્યાન રાખો")}<div class="list wide">{advice(TAKE_CARE)}</div>'
            f'<div class="pill">{FOOTER}</div></div><div class="who"><span>{who}</span><span>{count}</span></div></div>'
        )
    return f"<!doctype html><html lang='gu'><head><meta charset='utf-8'><title>Treatment card</title><style>{_font_css()}{CSS}</style></head><body>{''.join(out)}</body></html>"


def make_pdf(patient):
    from weasyprint import HTML

    from .checkboxes import interactive_pdf

    return interactive_pdf(HTML(string=card_html(patient)).render())
