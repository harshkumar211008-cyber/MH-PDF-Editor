"""Hindi and similar text: find it, copy it, change it again and keep it in every copy."""
from html import escape
from zipfile import ZipFile
import unittest

import pymupdf as pdf
from PySide6.QtTest import QTest

import archive
import convert
import headers
import joined
import paragraphs
from test_easy import EasyTests

TEXTS = ["नमस्ते दुनिया, यह परीक्षण है Plain words और हिन्दी पाठ", "कृपया १२३ रुपये (₹500) दें। धन्यवाद!",
         "धर्म कर्म वर्ष कार्यालय प्रार्थना राष्ट्रपति विद्यार्थी शक्ति ज्ञान क्षेत्र श्री ऑर्डर किर्ति",
         "डॉ. मूर्ति ने प्रमाण-पत्र (निःशुल्क) २५/१२/२०२६ को माँगा", "வணக்கம் உலகம் கொண்டு கோயில்", "শুভ সকাল বন্ধু প্রিয় কর্ম",
         "ક્ષમા કરો", "క్షమించండి మిత్రమా", "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ", "ನಮಸ್ಕಾರ ಸ್ನೇಹಿತ", "ശുഭദിനം നന്ദി", "ଧନ୍ୟବାଦ ବନ୍ଧୁ"]
CSS = "body{font-size:18px}"


def page_with(text, turn=0, mark=True):
    doc = pdf.open()
    page = doc.new_page(width=620, height=620)
    page.set_rotation(turn)
    page.insert_text(pdf.Point(60, 300)*page.derotation_matrix, "Stay here", rotate=turn)
    area = pdf.Rect(30, 60, 580, 260)*page.derotation_matrix
    if mark:
        joined.insert(page, area, escape(text), text, css=CSS, rotate=turn)
    else:
        page.insert_htmlbox(area, escape(text), css=CSS, rotate=turn)
    return pdf.open("pdf", doc.tobytes())


def seen(page):
    return [i["text"] for i in paragraphs.items(page)]


class HindiTests(EasyTests):
    def test_words_can_be_found_and_look_the_same(self):
        for text in TEXTS:
            with self.subTest(text), page_with(text) as doc, page_with(text, mark=False) as plain:
                self.assertEqual(" ".join(doc[0].get_text().replace("Stay here", "").split()), text)
                for a, b in zip(text.split(), text.split()[1:]):
                    self.assertTrue(doc[0].search_for(f"{a} {b}"), f"{a} {b}")
                one, two = (d[0].get_pixmap(dpi=120).samples for d in (doc, plain))
                self.assertLessEqual(max(abs(a-b) for a, b in zip(one, two)), 3)

    def test_changed_text_can_be_changed_again(self):
        for turn in (0, 90):
            for text in TEXTS:
                with self.subTest(text, turn=turn):
                    doc = page_with(text, turn)
                    for word in (text.split()[0], "End"):
                        old = next(i for i in paragraphs.items(doc[0]) if "Stay" not in i["text"])
                        new = old["text"]+" "+word
                        paragraphs.rewrite(doc, doc[0], old, new)
                        doc = pdf.open("pdf", doc.tobytes(garbage=3))
                        self.assertIn("Stay here", seen(doc[0]))
                        self.assertIn(new, " ".join(t for t in seen(doc[0]) if t != "Stay here"))

    def test_word_leaves_out_spaces(self):
        text = "सेवा में प्रधानाचार्य महोदय कार्यालय"
        with page_with(text) as doc:
            form = next(x[0] for x in doc[0].get_xobjects() if b" Tf" in doc.xref_stream(x[0]))
            data = doc.xref_stream(form)
            self.assertEqual(data.count(b"[<0001>]TJ"), 4)
            doc.update_stream(form, data.replace(b"[<0001>]TJ", b""))
            self.assertIn(text, seen(doc[0]))
            old = next(i for i in paragraphs.items(doc[0]) if i["text"] == text)
            paragraphs.rewrite(doc, doc[0], old, text+" नया")
            self.assertIn(text+" नया", seen(doc[0]))

    def test_letters_the_reader_repeats_are_dropped(self):
        def letters(text, *flat):
            return [dict(c=c, x=0 if n in flat else n*9, x0=n*9, x1=n*9+(0 if n in flat else 9)) for n, c in enumerate(text)]
        said = lambda chars: "".join(c["c"] for c in paragraphs.once(chars))
        self.assertEqual(said(letters("हस्तााक्षर", 4)), "हस्ताक्षर")
        self.assertEqual(said(letters("दुनियाया", 6, 7)), "दुनिया")
        for text in ("काका", "मामा", "महत्त्व", "ममता", "aa"):
            self.assertEqual(said(letters(text)), text)

    def test_archive_copy_keeps_the_words(self):
        with pdf.open() as doc:
            for text in TEXTS:
                with page_with(text) as one:
                    doc.insert_pdf(one)
            self.assertEqual(archive.make(doc, self.root/"a.pdf", "a"), [])
            with pdf.open(self.root/"a.pdf") as copy:
                for text, page in zip(TEXTS, copy):
                    self.assertEqual(set(text.split())-set(page.get_text().split()), set())

    @unittest.skipUnless(convert.edge_path(), "Microsoft Edge is not installed")
    def test_text_file_keeps_the_words(self):
        path = self.root/"letter.txt"
        path.write_text("सेवा में, प्रधानाचार्य महोदय\nकृपया प्रमाणपत्र दें। धन्यवाद!", encoding="utf-8")
        with convert.to_pdf(path, self.root) as doc:
            self.assertEqual(seen(doc[0]), path.read_text(encoding="utf-8").split("\n"))
            self.assertAlmostEqual(doc[0].rect.width, 595, delta=2)

    @unittest.skipUnless(convert.edge_path(), "Microsoft Edge is not installed")
    def test_exports_and_search_have_no_repeated_letters(self):
        path = self.root/"page.html"
        path.write_text("<meta charset=utf-8><p style='font-family:Nirmala UI;font-size:16pt'>Roll 125 and हस्ताक्षर यहाँ</p>", encoding="utf-8")
        with convert.to_pdf(path, self.root) as doc:
            self.assertIn("ाा", doc[0].get_text(), "the reader no longer repeats letters, so this test needs another word")
            convert.export_html(doc, [0], self.root/"a.html", "a")
            convert.export_markdown(doc, [0], self.root/"a.md")
            convert.export_word(doc, [0], self.root/"a.docx")
            doc.save(self.root/"edge.pdf")
        with ZipFile(self.root/"a.docx") as word:
            texts = [word.read("word/document.xml").decode()]+[(self.root/n).read_text(encoding="utf-8") for n in ("a.html", "a.md")]
        self.w.open_path(self.root/"edge.pdf")
        texts.append(" ".join(w[1] for w in self.w.canvas.details(0)["words"]))
        for text in texts:
            self.assertIn("हस्ताक्षर", text)
            self.assertNotIn("ाा", text)
        for words, boxes in (("हस्ताक्षर", 1), ("and हस्ताक्षर यहाँ", 3), ("मौसम", 0)):
            page = self.w.doc.page
            self.assertEqual(len(page.search_for(words) or joined.find(page, words)), boxes)

    def test_header_can_be_found(self):
        with page_with("Body") as doc:
            headers.apply(doc, {**headers.DEFAULT, "texts": {"top center": "कार्यालय शिक्षा विभाग"}}, "Report")
            self.assertTrue(doc[0].search_for("कार्यालय शिक्षा"))

    def test_typing_in_the_window(self):
        with page_with("शिक्षा मंत्रालय भारत") as doc:
            doc.save(self.root/"h.pdf")
        self.w.open_path(self.root/"h.pdf")
        QTest.qWait(50)
        page = self.w.doc.page
        item = next(i for i in paragraphs.items(page) if "Stay" not in i["text"])
        self.assertTrue(self.w.change(lambda: paragraphs.rewrite(self.w.doc.pdf, self.w.doc.page, item, "शिक्षा मंत्रालय राज्य")))
        self.assertIn("शिक्षा मंत्रालय राज्य", seen(self.w.doc.page))
        self.w.undo.click()
        self.assertIn("शिक्षा मंत्रालय भारत", seen(self.w.doc.page))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(HindiTests):
        setattr(HindiTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
