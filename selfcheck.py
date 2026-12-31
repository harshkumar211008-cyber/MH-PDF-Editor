"""Exercise the packaged UI and PDF engine in a private temporary directory."""
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt,QPointF
from PySide6.QtGui import QImage,QPainter
import pymupdf as pdf

from document import segments,draw,write_text,open_pdf,page_range
from widgets import ASSETS, Pad


def check(app,window):
    def fail(error):
        raise error
    window.error = fail
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    app.processEvents()
    assert not window.grab().isNull()
    with TemporaryDirectory(prefix="MH-PDF-test-") as directory:
        root = Path(directory)
        window.blank()
        model = window.doc
        assert model.dirty
        def add(text,y):
            window.change(lambda:write_text(model.page,(45,y),None,text,16,"Helvetica",False,False,(0,0,0)))
        add("Original",55)
        add("Keep this text",75)
        window.select("Edit")
        span = next(segments(model.page))
        window.change(lambda:write_text(model.page,None,span,"Replaced",16,"Helvetica",True,False,(.1,.2,.8)))
        assert "Original" not in model.page.get_text()
        assert "Keep this text" in model.page.get_text()
        window.travel()
        assert "Original" in model.page.get_text()
        window.travel(True)
        assert "Replaced" in model.page.get_text()
        add("₹ 250",110)
        assert "₹" in model.page.get_text()
        pad = Pad()
        pad.strokes = [[QPointF(50,50),QPointF(90,80),QPointF(100,40)]]
        sign = pad.export()
        for j,mode in enumerate(["Highlight","Box","Line","Draw","Whiteout","Sign","Image"]):
            y = 150 + j*45
            window.change(lambda:draw(model.page,mode,[(40,y),(190,y+32)],(.2,.4,1),2,sign))
        window.change(model.duplicate,True)
        window.rotate()
        assert model.page.rotation==90
        window.change(model.insert_blank,True)
        assert len(model.pdf)==3
        window.change(lambda:model.move(-1),True)
        assert model.index==1 and not model.page.get_text()
        window.delete_page()
        assert len(model.pdf)==2 and model.page.rotation==90
        window.destination = lambda _:str(root/"output.pdf")
        assert window.save()
        assert not model.dirty
        # Only the signature is taken from a photo, and the print page writes every page.
        from printing import PrintDialog,TO_FILE
        from photo_dialog import PhotoDialog
        photo = QImage(900,600,QImage.Format.Format_RGB32)
        photo.fill(Qt.GlobalColor.white)
        painter = QPainter(photo)
        painter.drawImage(300,200,QImage.fromData(sign).scaledToWidth(200))
        painter.end()
        photo.save(str(root/"photo.png"))
        dialog = PhotoDialog(window,root/"photo.png","signature")
        assert dialog.result_data and QImage.fromData(dialog.result_data).width()<260
        dialog.deleteLater()
        dialog = PrintDialog(window)
        dialog.printer.setCurrentIndex(dialog.printer.findText(TO_FILE))
        dialog.refresh()
        assert dialog.run(str(root/"print.pdf"))
        dialog.deleteLater()
        with open_pdf(root/"print.pdf") as printed:
            assert len(printed)==2
        model.extract(page_range("2",2),root/"extracted.pdf")
        with open_pdf(root/"extracted.pdf") as part:
            assert len(part)==1 and part[0].rotation==90
        window.open_path(root/"output.pdf")
        window.select("Draw")
        app.processEvents()
        assert not window.canvas.pix.isNull()
        assert window.doc.page.get_images() and "Replaced" in window.doc.page.get_text()
        window.combine([root/"extracted.pdf"])
        assert len(window.doc.pdf)==3
        (root/"test.png").write_bytes(sign)
        window.combine([root/"test.png"],images=True)
        assert len(window.doc.pdf)==4 and window.doc.page.get_images()
        assert window.save()
        window.destination = lambda _:str(root/"protected.pdf")
        assert window.save("example-123")
        with pdf.open(root/"protected.pdf") as locked:
            assert locked.needs_pass and locked.authenticate("example-123")
        with open_pdf(root/"protected.pdf","example-123") as unlocked:
            assert len(unlocked)==4
        out = window.doc.export(root,"sample",[0,1,2,3],"pdf",group=2)
        assert len(list(out.glob("*.pdf")))==2
        with open_pdf(next(out.glob("*.pdf")),"example-123") as part:
            assert len(part)==2
        for kind in ("txt","jpg","png"):
            out = window.doc.export(root,"sample",[0],kind,dpi=72)
            assert next(out.glob("*."+kind)).stat().st_size>0
        from operations import recognize
        from zipfile import ZipFile
        with pdf.open() as test:
            test.new_page().insert_text((60,100),"Invoice total",fontsize=29)
            scanned = test.new_page()
            scanned.insert_image(scanned.rect,stream=test[0].get_pixmap().tobytes())
            image = scanned.get_pixmap().samples
            assert recognize(scanned,"eng")
            assert scanned.get_pixmap().samples==image and scanned.search_for("Invoice")
            import paragraphs
            line = next(i for i in paragraphs.items(scanned) if "Invoice" in i["text"])
            assert paragraphs.scan_look(scanned,line)["words"][0]["font"]
            import lettering
            hindi = test.new_page(width=300,height=100)
            lettering.print_words(hindi,[(30,60,"आशा","nirmala",14,0),(70,60,"वर्मा","nirmala",14,0)])
            image = hindi.get_pixmap(dpi=250).tobytes("png")
            photo = test.new_page(width=300,height=100)
            photo.insert_image(photo.rect,stream=image)
            assert recognize(photo,"hin+eng")
            line = next(i for i in paragraphs.items(photo) if "आशा" in i["text"])
            paragraphs.rewrite(test,photo,line,line["text"].replace("आशा","रवि"))
            assert "रवि" in photo.get_text() and "आशा" not in photo.get_text()
            # Reading in a separate process, as the window does.
            import reading, time
            blank = test.new_page(width=300,height=100)
            blank.insert_image(blank.rect,stream=image)
            data,area,dpi = reading.picture(blank)
            readers,layers,start = reading.Readers([(0,data,dpi)],"hin+eng",upright=True),{},time.time()
            while not readers.done and time.time()-start<60:
                layers.update(readers.poll())
                time.sleep(.05)
            import ocr_review
            small, lower = ocr_review.smaller(data, dpi, layers[0])
            alternate = reading.read(small, "hin+eng", lower)
            assert lower < dpi and ocr_review.words(alternate, area)
            assert not list(ocr_review.differences(layers[0], layers[0], area))
            assert reading.place(blank,layers[0],area) and "वर्मा" in blank.get_text()
            # A page lying on its side is found and would be turned upright.
            letter = test.new_page(width=595,height=842)
            for n,line in enumerate(["Please find the copy of the bill for the month of May.",
                                     "The amount is to be paid by the end of this month at the office.",
                                     "Thank you for your help with this and all the other work."]):
                letter.insert_text((60,90+n*24),line,fontsize=12)
            data,area,dpi = reading.picture(letter)
            assert reading.facing(reading.turned(data,90),"eng",dpi)==270
            import attachments
            attachments.add(test,"list.csv",b"Name,Code\n")
            found = attachments.listed(test)
            assert found[-1].name=="list.csv" and attachments.content(test,found[-1])==b"Name,Code\n"
            attachments.remove(test,found[-1])
        # The Windows voice starts and reports its words (silently).
        import speech
        assert speech.WINRT.is_file() and speech.SCRIPT.is_file()
        assert speech.WINRT.with_name("passages.ps1").is_file()
        speaker,heard,ended = speech.Speaker(silent=True),[],[]
        speaker.said.connect(heard.append)
        speaker.finished.connect(lambda:ended.append(True))
        speaker.start("Ready to read")
        start = time.time()
        while not ended and time.time()-start<30:
            app.processEvents()
            time.sleep(.02)
        assert ended and heard==[0,6,9], heard
        out = window.doc.export(root,"sample",[0],"docx")
        with ZipFile(next(out.glob("*.docx"))) as word:
            assert b"Replaced" in word.read("word/document.xml")
        import convert
        (root/"list.csv").write_text("Name,Code\nAsha,00123\n",encoding="utf-8")
        with convert.to_pdf(root/"list.csv",root) as made:
            assert "00123" in made[0].get_text()
        if convert.edge_path():
            (root/"page.html").write_text("<p>Web page</p>",encoding="utf-8")
            with convert.to_pdf(root/"page.html",root) as made:
                assert "Web page" in made[0].get_text().replace("\xa0"," ")
        if convert.office_ready("word-pdf"):
            with convert.to_pdf(next(out.glob("*.docx")),root) as made:
                assert "Replaced" in made[0].get_text()
        from operations import create_field
        from review import comments,update_comment
        model=window.doc
        model.change(lambda:create_field(model.page,pdf.Rect(30,50,230,90),"Text field","Smoke test"))
        assert any(field.field_name=="Smoke test" for field in model.page.widgets())
        model.change(lambda:model.page.add_text_annot((40,120),"Review sample"))
        note=next(item for item in comments(model.pdf) if item.text=="Review sample")
        model.change(lambda:update_comment(model.pdf,note.page,note.xref,"Reviewed"))
        assert any(item.text=="Reviewed" for item in comments(model.pdf))
        from desktop_workflow import ToolSearch
        tools=ToolSearch(window,window.command_catalog())
        tools.query.setText("OCR")
        assert tools.result.count()==1
        tools.query.setText("Draw")
        tools.select()
        tools.chosen.action()
        assert window.canvas.tool=="Draw"
        assert window.save()
        from table_export import export_tables
        with pdf.open() as table_doc:
            table_page=table_doc.new_page()
            for x in (40,220,400):
                table_page.draw_line((x,60),(x,180))
            for y in (60,100,140,180):
                table_page.draw_line((40,y),(400,y))
            for row,values in enumerate([["Name","Code"],["Sample","00123"],["Total","2500"]]):
                for col,value in enumerate(values):
                    table_page.insert_text((48+col*180,85+row*40),value,fontsize=11)
            assert export_tables(table_doc,[0],root/"tables.xlsx")==1
            with ZipFile(root/"tables.xlsx") as book:
                assert b"00123" in book.read("xl/worksheets/sheet1.xml")
        from operations import make_document,change_field
        from bookmark_tools import rename_bookmark,remove_branch
        with make_document("A5",True,2,"Grid",(.98,.96,.90)) as design:
            page=design[0]
            reference=create_field(page,pdf.Rect(30,60,230,100),"Text field","Design field")
            change_field(page,reference,pdf.Rect(45,80,280,120),"Updated label",12.5,True,"Cour")
            widget=page.load_widget(reference)
            assert widget.field_label=="Updated label" and widget.field_flags & pdf.PDF_FIELD_IS_REQUIRED
            assert widget.text_fontsize==12.5
            design.set_toc([[1,"Main",1],[2,"Details",2],[1,"Last",2]])
            rename_bookmark(design,1,"Renamed")
            remove_branch(design,0)
            assert design.get_toc()==[[1,"Last",2]]
            design.save(root/"designed.pdf")
        import headers, screenfont
        with pdf.open() as titled:
            titled.new_page().insert_text((60,200),"Body words",fontsize=14)
            headers.apply(titled,{**headers.DEFAULT,"texts":{"top right":"[file]","bottom center":"Page [page]"}},"Report")
            assert "Page 1" in titled[0].get_text() and "Report" in titled[0].get_text()
            assert headers.remove(titled) and titled[0].get_text().split()==["Body","words"]
        assert screenfont.family(code="tibo")
        import joined
        with pdf.open() as hindi:
            joined.insert(hindi.new_page(),(60,60,500,200),"प्रार्थना कार्यालय","प्रार्थना कार्यालय",css="body{font-size:18px}")
            assert hindi[0].get_text().split()==["प्रार्थना","कार्यालय"]
        import scan, scan_dialog
        from operations import compress_to
        from PySide6 import QtGui
        photo=QtGui.QImage(900,1200,QtGui.QImage.Format.Format_RGB32)
        photo.fill(QtGui.QColor(60,45,35))
        paint=QtGui.QPainter(photo)
        paint.fillRect(150,200,600,800,QtGui.QColor("white"))
        paint.end()
        assert photo.save(str(root/"photo.jpg"))
        assert scan_dialog.Photo(root/"photo.jpg").sure
        with scan.build([(root/"photo.jpg",scan.corners(photo))],scan.LOOKS[0],scan.LAYOUTS[0]) as made:
            assert len(made)==1 and made[0].get_images()
        import autoform, codes, fill_list, links, papersize, parts, photos, private, watermark
        assert codes.read_picture(pdf.Pixmap(codes.picture("https://harshkumar211008-cyber.github.io/MH-PDF-Editor/")))[0][0].endswith("/MH-PDF-Editor/")
        for filename in ("mh-logo.png","mh-logo-inverse.png","red-symbol.png","app.ico"):
            assert (ASSETS/filename).stat().st_size>0
        with pdf.open() as coded:
            coded.new_page().insert_image((60,60,160,160),stream=codes.picture("https://example.com"))
            assert codes.read(coded[0])==[("https://example.com","qrcode")]
            answer=pdf.Widget()
            answer.field_type,answer.field_name,answer.rect=pdf.PDF_WIDGET_TYPE_TEXT,"Name",pdf.Rect(60,200,200,220)
            coded[0].add_widget(answer)
            (root/"list.csv").write_text("Name\nआशा\n",encoding="utf-8")
            titles,rows=fill_list.read_table(root/"list.csv")
            filled,count,trouble=fill_list.make(coded.tobytes(),titles,rows,{"Name":0},root,"Form",0)
            assert (count,trouble,[f.name for f in filled.iterdir()])==(1,[],["आशा.pdf"])
        with pdf.open() as sized:
            sized.new_page(width=300,height=500).insert_text((50,60),"Heading",fontsize=20)
            sized[0].insert_text((50,120),"Words below the heading")
            assert papersize.fit(sized,[0],(595,842))==1 and sized[0].rect.width==595
            sized.set_toc(parts.headings(sized))
            assert parts.by_bookmarks(sized,[0])==[("Heading",[0])]
        with pdf.open() as marked:
            marked.new_page().insert_text((60,100),"Call 98765 43210 today")
            watermark.apply(marked,watermark.DEFAULT)
            assert watermark.saved(marked) and watermark.remove(marked)
            private.remove(marked,private.find(marked))
            assert "98765" not in marked[0].get_text() and "today" in marked[0].get_text()
        with pdf.open() as printed:
            sheet=printed.new_page()
            sheet.insert_text((60,100),"Name: ____________________")
            assert autoform.add(printed,[0])==(1,1,0)
        assert photos.read(photos.Path(photos.__file__).resolve().parent/"assets"/"selftest-photo.heic").width()==600
        with pdf.open() as linked:
            linked.new_page()
            links.add(linked,0,[(50,50,90,70)],links.address("example.com"))
            assert linked[0].get_links()[0]["uri"].startswith("https://example.com")
        smaller,size,_=compress_to(window.doc,10**9)
        smaller.close()
        assert size
        import archive
        with pdf.open() as plain:
            plain.new_page().insert_text((60,200),"Keep these words",fontsize=14)
            assert archive.make(plain,root/"archive.pdf","Check")==[]
        with pdf.open(root/"archive.pdf") as kept:
            assert "Keep these words" in kept[0].get_text() and "pdfaid" in kept.get_xml_metadata()
        import certificates, compare
        signer=certificates.from_file(certificates.create(root/"check.pfx","Self Test","test1234"),"test1234")
        with pdf.open() as plain:
            plain.new_page().insert_text((60,90),"Signed words")
            signed=certificates.sign(plain.tobytes(),signer,0,certificates.place(plain[0],"Bottom right"))
            assert certificates.final_status(certificates.check(signed)[0])=="good"
            assert certificates.verdict(certificates.check(signed)[0])=="unconfirmed"
            certificates.remember(root/"trusted",certificates.check(signed)[0]["der"])
            assert certificates.verdict(certificates.check(signed,folder=root/"trusted")[0])=="valid"
            certificates.windows_list()
            with pdf.open(stream=plain.tobytes()) as other:
                other[0].insert_text((60,120),"New words")
                other[0].add_text_annot((90,140), "Check this note")
                from advanced_search import AdvancedSearch, sources
                from replace_preview import candidates
                import re as regex
                assert len(list(candidates(other[0],regex.compile("Signed")))) == 1
                plain.save(root/"search-first.pdf")
                other.save(root/"search-second.pdf")
                search = AdvancedSearch(window,"Signed words")
                try:
                    search.set_files([root/"search-first.pdf",root/"search-second.pdf"])
                    for _ in range(2):
                        search.timer.stop()
                        search.step()
                    assert search.results.count()==2 and not search.issues and search.owned is None
                finally:
                    search.reject()
                    search.deleteLater()
                assert any(value == "Check this note" for _,value,_ in sources(other[0], {"Comments"}, {}))
                result=compare.compare(plain,other)
                assert result["notes"][0,0][0][2] == "Check this note"
                assert result["count"]["added"]==1 and compare.report(plain,other,"a","b",result)
        prior_count=len(window.doc.pdf)
        window.combine([ASSETS/"selftest-multipage.tiff"],images=True)
        assert len(window.doc.pdf)==prior_count+2
        assert window.save()
        from operations import flatten_forms
        flatten_forms(window.doc,root/"completed.pdf")
        with open_pdf(root/"completed.pdf",window.doc.password) as completed:
            assert not completed.is_form_pdf and len(completed)==len(window.doc.pdf)
        assert window.doc.pdf.is_form_pdf
        while window.sessions:
            session=window.sessions[0]
            session.doc.saved=session.doc.rev
            assert window.close_session(session)
        assert window.doc is None
    window.close()


