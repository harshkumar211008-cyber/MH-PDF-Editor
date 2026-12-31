"""Two pages side by side."""
import unittest

from PySide6.QtCore import QPointF
from PySide6.QtTest import QTest


from main import Window
from test_easy import EasyTests


class SpreadTests(EasyTests):
    def tearDown(self):
        self.w.settings.setValue("pagesAcross", "1")
        self.w.settings.setValue("pagesCover", "0")
        super().tearDown()

    def boxes(self):
        return self.w.canvas.boxes

    def test_large_mixed_layout_viewport(self):
        import pymupdf as pdf
        from PySide6.QtCore import QRectF
        path = self.root/"layout.pdf"
        with pdf.open() as doc:
            for i in range(256):
                doc.new_page(width=300+i%3*60,height=150 if i%3 else 790).set_rotation(90 if i%5==0 else 0)
            doc.save(path)
        self.w.open_path(path)
        c = self.w.canvas
        class Counted(list):
            visits = 0
            def __iter__(self):
                for b in super().__iter__():
                    self.visits += 1
                    yield b
            def __getitem__(self,i):
                self.visits += 1
                return super().__getitem__(i)
        for across,cover in ((1,False),(2,False),(2,True)):
            c.refresh(1.1,across,cover)
            boxes = c.boxes
            for y in [0,400,1200,boxes[120].bottom()+4,boxes[-1].bottom(),boxes[-1].bottom()+50]:
                area = QRectF(0,y,810,300)
                expected = [i for i,b in enumerate(boxes) if b.bottom()>=y-4 and b.top()<=y+304]
                c.boxes = Counted(boxes)
                try:
                    self.assertEqual(c.visible(area),expected)
                    self.assertLess(c.boxes.visits,40)
                finally:
                    c.boxes = boxes

    def test_pages_in_rows_of_two(self):
        self.open(pages=5)
        self.w.two_pages()
        QTest.qWait(50)
        b = self.boxes()
        self.assertEqual(len(b), 5)
        self.assertEqual(b[0].top(), b[1].top())
        self.assertGreater(b[1].left(), b[0].right())
        self.assertGreater(b[2].top(), b[0].bottom())
        self.assertEqual(b[2].left(), b[0].left())
        # A last page on its own stays in the left column.
        self.assertEqual(b[4].left(), b[0].left())
        self.assertIn("side by side", self.w.status.text())

    def test_back_to_one_at_a_time(self):
        self.open(pages=3)
        self.w.two_pages()
        self.w.two_pages()
        b = self.boxes()
        self.assertGreater(b[1].top(), b[0].bottom())
        self.assertEqual(self.w.across, 1)

    def test_fit_width_shows_both_pages(self):
        self.open(pages=4)
        self.w.resize(1300, 800)
        self.w.fit_to("width")
        self.w.two_pages()
        QTest.qWait(80)
        b = self.boxes()
        self.assertLessEqual(b[1].right() - b[0].left(), self.w.area.viewport().width())
        self.assertGreater(b[1].right() - b[0].left(), self.w.area.viewport().width() * .8)

    def test_clicks_reach_the_right_page(self):
        self.open(pages=4)
        self.w.two_pages()
        b = self.boxes()
        self.assertEqual(self.w.canvas.page_at(b[3].center()), 3)
        self.assertEqual(self.w.canvas.page_at(b[2].center()), 2)
        self.assertEqual(self.w.canvas.page_at(QPointF(b[1].right() + 5, b[1].center().y())), 1)

    def test_right_page_stays_active_while_scrolling_its_row(self):
        self.open(pages=4)
        self.w.two_pages()
        self.w.go(1)
        bar = self.w.area.verticalScrollBar()
        bar.setValue(bar.value() + 20)
        QTest.qWait(30)
        self.assertEqual(self.w.doc.index, 1)
        self.w.go(3)
        self.assertEqual(self.w.doc.index, 3)

    def test_marks_land_on_the_right_hand_page(self):
        self.open(pages=2)
        self.w.two_pages()
        point = self.w.canvas.to_widget(1, 100, 200)
        self.assertEqual(self.w.canvas.page_at(point), 1)
        spot = self.w.canvas.to_page(1, point)
        self.assertAlmostEqual(spot.x(), 100, delta=.01)
        self.assertAlmostEqual(spot.y(), 200, delta=.01)

    def test_remembered_by_a_new_window(self):
        self.w.two_pages()
        other = Window(self.w.settings, self.w.data, [], self.w.recovery)
        try:
            self.assertEqual(other.across, 2)
        finally:
            other.close()

    def test_a_single_page_file_stays_single(self):
        path = self.make(pages=1)
        self.w.two_pages()
        self.assertTrue(self.w.open_path(path))
        self.assertEqual(self.w.canvas.across, 1)

    def book(self):
        self.w.ribbon_bar.buttons("Book view")[0].click()

    def test_cover_and_even_last_page(self):
        self.open(pages=6)
        self.book()
        self.w.fit_to("width")
        QTest.qWait(50)
        b = self.boxes()
        self.assertEqual(len(b), 6)
        self.assertEqual(b[0].left(), b[2].left())
        self.assertGreater(b[0].left(), b[1].right())
        self.assertGreater(b[1].top(), b[0].bottom())
        self.assertLessEqual(b[2].right()-b[1].left(), self.w.area.viewport().width())
        self.assertEqual(b[5].left(), b[1].left())
        for i in (1, 3):
            self.assertEqual(b[i].top(), b[i+1].top())
            self.assertTrue(self.w.canvas.same_row(i, i+1))
            self.assertFalse(self.w.canvas.same_row(i-1, i))

    def test_book_navigation_and_edit(self):
        self.open(pages=5)
        self.book()
        self.w.go(2)
        bar = self.w.area.verticalScrollBar()
        bar.setValue(bar.value()+20)
        QTest.qWait(50)
        self.assertEqual(self.w.doc.index, 2)
        self.w.select("Box")
        self.drag((100, 200), (200, 260), page=2)
        self.assertEqual(len(self.items(2)), 1)
        self.assertFalse(self.items(1))
        self.assertEqual(len(self.w.doc.pdf), 5)

    def test_switch_layouts(self):
        self.open(pages=3)
        self.w.two_pages()
        self.book()
        self.assertTrue(self.w.canvas.same_row(1, 2))
        self.w.two_pages()
        self.assertTrue(self.w.canvas.same_row(0, 1))
        self.book()
        self.book()
        self.assertEqual(self.w.canvas.across, 1)
        self.assertFalse(self.w.canvas.same_row(1, 2))

    def test_book_preference_and_single_page(self):
        self.open(pages=1)
        self.book()
        self.assertEqual(self.w.canvas.across, 1)
        other = Window(self.w.settings, self.w.data, [], self.w.recovery)
        try:
            self.assertTrue(other.open_path(self.make(name="book.pdf", pages=3)))
            self.assertTrue(other.canvas.same_row(1, 2))
            self.assertFalse(other.canvas.same_row(0, 1))
        finally:
            other.close()

    def test_on_the_ribbon(self):
        self.assertTrue(self.w.ribbon_bar.buttons("Two pages"))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(SpreadTests):
        setattr(SpreadTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
