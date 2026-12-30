from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject as N, NumberObject,
    RectangleObject, TextStringObject,
)

def interactive_pdf(document):
    writer = PdfWriter(clone_from=BytesIO(document.write_pdf()))
    add_checkboxes(writer, document.pages)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def icon_centres(layout):
    # WeasyPrint anchors use CSS pixels. PDF coordinates use points.
    for name, bounds in layout.anchors.items():
        if name.startswith("advice-"):
            left, top, right, bottom = bounds
            yield (left + right) * 0.375, (top + bottom) * 0.375


def appearance(writer, commands):
    stream = DecodedStreamObject()
    stream.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"),
                   N("/BBox"): RectangleObject([0, 0, 14, 14]), N("/Resources"): DictionaryObject()})
    stream.set_data(commands)
    return writer._add_object(stream)


def add_checkboxes(writer, layouts):
    states = DictionaryObject({
        N("/Off"): appearance(writer, b"q Q"),
        N("/Yes"): appearance(writer, b"q 0 .28 .18 RG 2 w 1 J 1 j 2 7 m 6 3 l 13 13 l S Q"),
    })
    fields = ArrayObject()
    for page_no, page in enumerate(writer.pages, 1):
        annotations = ArrayObject()
        page[N("/Annots")] = annotations
        for index, (x, top) in enumerate(icon_centres(layouts[page_no - 1]), 1):
            y = float(page.mediabox.height) - top
            label = TextStringObject(f"Advice {page_no}.{index}")
            widget = DictionaryObject({
                N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N("/Btn"),
                N("/T"): label, N("/TU"): label, N("/F"): NumberObject(4), N("/P"): page.indirect_reference,
                N("/Rect"): RectangleObject([x-7, y-7, x+7, y+7]),
                N("/V"): N("/Off"), N("/AS"): N("/Off"), N("/AP"): DictionaryObject({N("/N"): states}),
            })
            ref = writer._add_object(widget)
            annotations.append(ref)
            fields.append(ref)
    writer.root_object[N("/AcroForm")] = writer._add_object(DictionaryObject({N("/Fields"): fields}))
