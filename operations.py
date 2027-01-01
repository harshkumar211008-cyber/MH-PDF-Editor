"""PDF tools shared by the desktop workspace and the packaged self-test."""

import pymupdf as pdf
import reading
import redaction


def recognize(page, language):
    """Place only the OCR text over a scanned page, preserving its original artwork."""
    if page.get_text().strip():
        return False
    return reading.recognize(page, language)


def page_label(page, text, position, size, color, opacity=1, bold=False):
    face = "hebo" if bold else "helv"
    if not text or not text.isascii() or not text.isprintable():
        raise ValueError("Enter a single line of English text or numbers.")
    w,h = page.rect.width,page.rect.height
    length = pdf.get_text_length(text,fontname=face,fontsize=size)
    if length>w-28 or size*2>h:
        raise ValueError("The label is too wide or tall. Reduce its size or shorten the text.")
    left = 16 if "left" in position else w-length-16 if "right" in position else (w-length)/2
    baseline = h-18 if "Bottom" in position else size+14 if "Top" in position else h/2+size*.32
    point = pdf.Point(left,baseline) * page.derotation_matrix
    page.insert_text(point,text,fontsize=size,fontname=face,rotate=page.rotation,
                     fill_opacity=opacity,color=color)


def rearrange(model, order, angles):
    if not order or len(order)!=len(set(order)):
        raise ValueError("Keep at least one page and use each page only once.")
    active = model.index
    doc = model.pdf
    keep = set(order)
    positions = [i for i in range(len(doc)) if i in keep]
    for index in reversed(range(len(doc))):
        if index not in keep:
            doc.delete_page(index)
    for dest, original in enumerate(order):
        current = positions.index(original,dest)
        if current!=dest:
            doc.move_page(current,dest)
            positions.insert(dest, positions.pop(current))
        if angles.get(original):
            page = doc[dest]
            page.set_rotation((page.rotation + angles[original])%360)
    model.index = order.index(active) if active in keep else min(active,len(doc)-1)


def page_area(page, mode, box, color, width):
    rect = pdf.Rect(box) * page.derotation_matrix
    if mode=="Crop":
        if min(rect.width,rect.height)<24:
            raise ValueError("Choose a larger page area.")
        offset = page.cropbox_position
        page.set_cropbox(rect + (offset.x,offset.y,offset.x,offset.y))
    elif mode=="Redact":
        if any(page.annots(types=[pdf.PDF_ANNOT_REDACT])):
            raise ValueError("This page contains pending redactions. Resolve them before adding another.")
        page.add_redact_annot(rect,fill=(0,0,0),cross_out=False)
        if not redaction.apply(page,images=2,graphics=2):
            raise ValueError("Could not apply the redaction.")
    elif mode=="Oval":
        page.draw_oval(rect,color=color,width=width)
    elif mode in ("Underline","Strike"):
        y = box.y1 if mode=="Underline" else (box.y0+box.y1)/2
        start = pdf.Point(box.x0,y) * page.derotation_matrix
        end = pdf.Point(box.x1,y) * page.derotation_matrix
        page.draw_line(start,end,color=color,width=width)


def compress(model, path, dpi, quality):
    from document import write_copy
    with pdf.open(stream=model.pdf.tobytes(no_new_id=True),filetype="pdf") as result:
        result.rewrite_images(dpi_threshold=int(dpi*1.15),dpi_target=dpi,quality=quality)
        write_copy(result,path,model.password)


# From best to smallest: dots per inch and JPEG quality for pictures. The first step changes no picture.
STEPS = (None,(220,85),(185,80),(150,75),(130,68),(110,60),(96,52),(84,44),(72,36),(60,28),(50,22))


def compress_to(model, limit, tick=None):
    """The best looking copy of at most limit bytes: (PDF, its size, step in STEPS). It can be larger if nothing helps."""
    import protection
    options = protection.options(model.password) if model.password is not None else {}
    raw = model.pdf.tobytes(no_new_id=True)
    trials = {}
    sizes = {}
    def size(step):
        if step not in sizes:
            if tick:
                tick()
            result = trials[step] = pdf.open("pdf",raw)
            if STEPS[step]:
                dpi,quality = STEPS[step]
                result.rewrite_images(dpi_threshold=dpi+1,dpi_target=dpi,quality=quality)
            sizes[step] = len(result.tobytes(garbage=3,deflate=True,use_objstms=1,**options))
        return sizes[step]
    try:
        low,high = 0,len(STEPS)-1
        if size(0)<=limit:
            high = 0
        while low<high:
            middle = (low+high)//2
            if size(middle)<=limit:
                high = middle
            else:
                low = middle+1
        if size(low)>limit:
            low = min(sizes,key=sizes.get)
        return trials.pop(low),sizes[low],low
    finally:
        for candidate in trials.values():
            candidate.close()


def create_field(page, box, kind, name, label="", required=False, multiline=False, choices=None, fontsize=11):
    """Add an independent, interactive field to the displayed page rectangle."""
    name = name.strip()
    if not name:
        raise ValueError("Enter a field name.")
    for candidate in page.parent:
        if any(widget.field_name==name for widget in candidate.widgets()):
            raise ValueError("That field name already exists. Use a different name for an independent field.")
    rect = pdf.Rect(box).normalize()
    if min(rect.width,rect.height)<10 or not page.rect.contains(rect):
        raise ValueError("Draw a field inside the page with a width and height of at least 10 points.")
    if kind=="Checkbox":
        rect.x1 = rect.x0 + min(rect.width,rect.height)
        rect.y1 = rect.y0 + rect.width
    values = list(dict.fromkeys(value.strip() for value in choices or [] if value.strip()))
    if kind=="Drop-down" and not values:
        raise ValueError("Add at least one drop-down choice.")
    field = pdf.Widget()
    field.field_name = name
    field.field_label = label.strip() or name
    field.rect = rect * page.derotation_matrix
    types = {"Checkbox":pdf.PDF_WIDGET_TYPE_CHECKBOX,
             "Text field":pdf.PDF_WIDGET_TYPE_TEXT,"Drop-down":pdf.PDF_WIDGET_TYPE_COMBOBOX}
    if kind not in types:
        raise ValueError("Choose a supported field type.")
    field.field_type = types[kind]
    if kind=="Drop-down":
        field.choice_values = values
    field.field_value = "Off" if kind=="Checkbox" else values[0] if kind=="Drop-down" else ""
    field.border_width = 1
    field.border_color = (.35,.46,.66)
    field.fill_color = (.96,.98,1)
    field.text_color = (.06,.12,.22)
    field.text_fontsize = 0 if kind=="Checkbox" else fontsize
    field.field_flags = pdf.PDF_FIELD_IS_REQUIRED if required else 0
    if multiline and kind=="Text field":
        field.field_flags |= pdf.PDF_TX_FIELD_IS_MULTILINE
    page.add_widget(field)
    if page.rotation:
        page.parent.xref_set_key(field.xref,"MK/R",str(page.rotation))
        page.load_widget(field.xref).update()
    return field.xref

def field_owner(document,xref):
    seen=set()
    while xref not in seen:
        seen.add(xref)
        if document.xref_get_key(xref,"T")[0]!="null":
            return xref
        kind,value=document.xref_get_key(xref,"Parent")
        if kind!="xref":
            return xref
        xref=int(value.split()[0])
    raise ValueError("The form field has a circular parent relationship.")


def change_field(page,xref,box,label,fontsize,required,fontname=None):
    field=page.load_widget(xref)
    if field is None:
        raise ValueError("This form field no longer exists.")
    supported=(pdf.PDF_WIDGET_TYPE_TEXT,pdf.PDF_WIDGET_TYPE_CHECKBOX,pdf.PDF_WIDGET_TYPE_COMBOBOX)
    if field.field_type not in supported:
        raise ValueError("Choose a text field, checkbox or drop-down.")
    rect=pdf.Rect(box).normalize()
    before=field.rect*page.rotation_matrix
    moved=any(abs(first-second)>.01 for first,second in zip(rect,before))
    if moved and (min(rect.width,rect.height)<=0 or not page.rect.contains(rect)):
        raise ValueError("Position the field inside the visible page.")
    aliases={"helv":"Helv","cour":"Cour","tiro":"TiRo","zadb":"ZaDb"}
    font=aliases.get((fontname or field.text_font or "Helv").casefold(),"Helv")
    flags=field.field_flags
    flags=(flags|pdf.PDF_FIELD_IS_REQUIRED) if required else (flags&~pdf.PDF_FIELD_IS_REQUIRED)
    colors=field.text_color or (0,)
    operator={1:"g",3:"rg",4:"k"}[len(colors)]
    color_text=" ".join(str(value) for value in colors)
    appearance=f"{color_text} {operator} /{font} {fontsize} Tf"
    document=page.parent
    owner=field_owner(document,xref)
    # Update the terminal field and every widget that inherits these properties.
    widgets=[]
    for candidate in document:
        for item in candidate.widgets():
            if field_owner(document,item.xref)==owner:
                widgets.append((candidate.number,item.xref))
    for target in {owner,*[reference for _,reference in widgets]}:
        document.xref_set_key(target,"TU",pdf.get_pdf_str(label.strip() or field.field_name))
        document.xref_set_key(target,"Ff",str(flags))
        document.xref_set_key(target,"DA",pdf.get_pdf_str(appearance))
    for page_number,reference in widgets:
        candidate=document[page_number]
        widget=candidate.load_widget(reference)
        if reference==xref and moved:
            widget.rect=rect*candidate.derotation_matrix
        widget.update()

def make_document(paper="A4",landscape=False,count=1,layout="Blank",background=(1,1,1)):
    if paper not in ("A4","A5","Letter","Legal") or layout not in ("Blank","Ruled","Grid"):
        raise ValueError("Choose a paper size and page layout.")
    if not isinstance(count,int) or count<1:
        raise ValueError("Choose at least one page.")
    bounds=pdf.paper_rect(paper.lower())
    width,height=sorted((bounds.width,bounds.height))
    if landscape:
        width,height=height,width
    result=pdf.open()
    try:
        for _ in range(count):
            page=result.new_page(width=width,height=height)
            if background!=(1,1,1):
                page.draw_rect(page.rect,color=None,fill=background,overlay=False)
            if layout!="Blank":
                shape=page.new_shape()
                spacing=24 if layout=="Ruled" else 20
                y=48
                while y<height-24:
                    shape.draw_line((24,y),(width-24,y))
                    y+=spacing
                if layout=="Grid":
                    x=24
                    while x<width-24:
                        shape.draw_line((x,28),(x,height-24))
                        x+=spacing
                shape.finish(color=(.81,.85,.91),width=.45)
                shape.commit(overlay=True)
        return result
    except Exception:
        result.close()
        raise

def flatten_forms(model,path):
    from document import write_copy
    with pdf.open(stream=model.pdf.tobytes(no_new_id=True),filetype="pdf") as result:
        result.bake(annots=False,widgets=True)
        if any(field for page in result for field in page.widgets()):
            raise ValueError("The completed copy still contains editable form fields.")
        write_copy(result,path,model.password)
