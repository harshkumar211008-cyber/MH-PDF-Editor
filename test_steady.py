"""Saving must not disturb the open document, and random edits must always undo, redo and save cleanly."""
import hashlib
import random
import time
import unittest

import pymupdf as pdf

import links
import objects
import operations
from document import write_copy
from test_easy import EasyTests


def look(doc):
    return [hashlib.md5(page.get_pixmap(dpi=40).samples).hexdigest() for page in doc]


class SteadyTests(EasyTests):
    def busy(self, rotation=0):
        """A file with unused parts, a field, a mark and a link, so that saving has something to clean up."""
        with pdf.open() as doc:
            page = doc.new_page()
            for n in range(5):
                doc.update_object(doc.get_new_xref(), f"<</Unused {n}>>")
            page.insert_text((60, 60), "Name and address")
            field = pdf.Widget()
            field.field_type, field.field_name, field.rect = pdf.PDF_WIDGET_TYPE_TEXT, "name", pdf.Rect(60, 330, 200, 350)
            page.add_widget(field)
            meta, box = objects.shape("Box", [(60, 100), (160, 160)], (1, 0, 0), 2)
            objects.add(doc, doc[0], meta, box)
            meta, box = objects.shape("Oval", [(260, 100), (360, 160)], (0, 0, 1), 2)
            objects.add(doc, doc[0], meta, box)
            links.add(doc, 0, [(60, 400, 160, 420)], "https://example.com")
            doc[0].set_rotation(rotation)
            doc.save(self.root/"busy.pdf")
        self.w.open_path(self.root/"busy.pdf")

    def test_items_still_work_right_after_saving(self):
        self.busy()
        doc, canvas = self.w.doc, self.w.canvas
        self.w.change(lambda: objects.place(doc.pdf, doc.pdf[0], canvas.details(0)["items"][0][0], (260, 110, 360, 170)))
        canvas.details(0)
        chosen = next(i for i in canvas.details(0)["items"] if i[3] == "Box")
        canvas.choose(0, chosen[0])
        self.assertTrue(self.w.save())
        self.assertEqual(canvas.selected_item()[3], "Box", "the same item must stay selected")
        field, = canvas.details(0)["fields"]
        canvas.fill(0, field)
        canvas.editor.setPlainText("Asha")
        self.assertTrue(canvas.finish_text())
        self.assertEqual(next(self.w.doc.page.widgets()).field_value, "Asha")
        canvas.choose(0, next(i for i in canvas.details(0)["items"] if i[3] == "Box")[0])
        self.assertTrue(self.w.save())
        self.w.delete_item()
        self.assertEqual([i[3] for i in objects.listing(self.w.doc.pdf, self.w.doc.page)], ["Oval"])
        self.w.remove_link(0, canvas.details(0)["links"][0][1])
        self.assertFalse(self.w.doc.page.get_links())

    def test_writing_a_copy_leaves_the_open_file_alone(self):
        self.busy()
        doc = self.w.doc.pdf
        page = doc[0]
        numbers = lambda: (doc.xref_length(), [w.xref for w in page.widgets()], [i[0] for i in objects.listing(doc, page)])
        before = numbers()
        write_copy(doc, self.root/"copy.pdf")
        write_copy(doc, self.root/"locked.pdf", "secret12")
        self.assertEqual(before, numbers())

    def test_random_edits_undo_redo_and_save(self):
        chance = random.Random(11)
        end = time.monotonic()+12
        for number in range(12):
            if time.monotonic() > end:
                break
            self.busy(90*(number % 4))
            w = self.w
            self.assertEqual(w.path.name, "busy.pdf")
            start, done = look(w.doc.pdf), []

            def mark():
                kind = chance.choice(("Box", "Oval", "Arrow", "Whiteout"))
                x, y = chance.uniform(5, 300), chance.uniform(5, 400)
                meta, box = objects.shape(kind, [(x, y), (x+90, y+50)], (1, 0, 0), 3)
                w.add_item(chance.randrange(len(w.doc.pdf)), meta, box)

            def with_item(action):
                index = chance.randrange(len(w.doc.pdf))
                found = [i for i in w.canvas.details(index)["items"] if i[2]]
                if found:
                    w.go(index)
                    w.canvas.choose(index, chance.choice(found)[0])
                    action(index, w.canvas.selected_item())

            steps = {
                "mark": mark,
                "move": lambda: with_item(lambda i, x: w.change(lambda: objects.place(w.doc.pdf, w.doc.pdf[i], x[0], x[1]+(9, 7, 20, 7)))),
                "copy": lambda: with_item(lambda i, x: w.duplicate_item()),
                "delete": lambda: with_item(lambda i, x: w.delete_item()),
                "blank": lambda: w.change(w.doc.insert_blank, True),
                "rotate": w.rotate,
                "link": lambda: w.change(lambda: links.add(w.doc.pdf, 0, [(50, 50, 90, 70)], 0)),
                "pages": lambda: w.change(lambda: operations.rearrange(w.doc, list(range(len(w.doc.pdf)))[::-1], {}), True),
                "save": lambda: w.save(),
                "undo": w.undo.click, "redo": w.redo.click}
            for _ in range(22):
                name = chance.choice(list(steps))
                done.append(name)
                with self.subTest(number, steps=done[-6:]):
                    before = look(w.doc.pdf)
                    steps[name]()
                    if name == "save":
                        self.assertEqual(look(w.doc.pdf), before)
                        with pdf.open(w.path) as saved:
                            self.assertEqual(look(saved), before)
                            self.assertFalse(saved.is_repaired)
            while w.undo.isEnabled():
                w.undo.click()
            self.assertEqual(look(w.doc.pdf), start)
            w.close_session(w.current, True)
            (self.root/"busy.pdf").unlink()


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(SteadyTests):
        setattr(SteadyTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
