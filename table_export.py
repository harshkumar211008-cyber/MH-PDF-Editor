"""Extract detected PDF tables into an editable Excel workbook."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from xml.etree.ElementTree import Element,SubElement,tostring
import re

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def column_name(number):
    letters=""
    while number:
        number,remainder=divmod(number-1,26)
        letters=chr(65+remainder)+letters
    return letters


def xml_bytes(element):
    return tostring(element,encoding="utf-8",xml_declaration=True)


def sheet_xml(rows):
    root=Element("worksheet",xmlns=MAIN)
    views=SubElement(root,"sheetViews")
    view=SubElement(views,"sheetView",workbookViewId="0")
    SubElement(view,"pane",ySplit="1",topLeftCell="A2",activePane="bottomLeft",state="frozen")
    widths=SubElement(root,"cols")
    columns=max(len(row) for row in rows)
    for index in range(columns):
        longest=max((len(str(row[index] or "")) for row in rows if index<len(row)),default=12)
        SubElement(widths,"col",min=str(index+1),max=str(index+1),
                   width=str(max(12,min(45,longest+3))),customWidth="1")
    data=SubElement(root,"sheetData")
    for number,row in enumerate(rows,1):
        record=SubElement(data,"row",r=str(number))
        for index,value in enumerate(row,1):
            cell=SubElement(record,"c",r=column_name(index)+str(number),t="inlineStr")
            # Keep extracted identifiers, leading zeros and formula-like text intact.
            text=SubElement(SubElement(cell,"is"),"t",{XML_SPACE:"preserve"})
            text.text=re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff]","",str(value or ""))
    SubElement(root,"autoFilter",ref=f"A1:{column_name(columns)}{len(rows)}")
    return xml_bytes(root)


def write_book(output,tables):
    """Write (sheet name, rows) pairs as an Excel workbook. Returns how many sheets were written."""
    types=Element("Types",xmlns=CONTENT)
    SubElement(types,"Default",Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    SubElement(types,"Default",Extension="xml",ContentType="application/xml")
    SubElement(types,"Override",PartName="/xl/workbook.xml",
               ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    book=Element("workbook",xmlns=MAIN)
    book.set("xmlns:r",OFFICE)
    sheets=SubElement(book,"sheets")
    relationships=Element("Relationships",xmlns=REL)
    package=Element("Relationships",xmlns=REL)
    SubElement(package,"Relationship",Id="rId1",Type=OFFICE+"/officeDocument",Target="xl/workbook.xml")
    found=0
    with ZipFile(output,"w",ZIP_DEFLATED) as archive:
        for name,rows in tables:
            found+=1
            SubElement(sheets,"sheet",name=name[:31],sheetId=str(found),
                       attrib={"{"+OFFICE+"}id":f"rId{found}"})
            SubElement(relationships,"Relationship",Id=f"rId{found}",Type=OFFICE+"/worksheet",
                       Target=f"worksheets/sheet{found}.xml")
            SubElement(types,"Override",PartName=f"/xl/worksheets/sheet{found}.xml",
                       ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            archive.writestr(f"xl/worksheets/sheet{found}.xml",sheet_xml(rows))
        archive.writestr("[Content_Types].xml",xml_bytes(types))
        archive.writestr("_rels/.rels",xml_bytes(package))
        archive.writestr("xl/workbook.xml",xml_bytes(book))
        archive.writestr("xl/_rels/workbook.xml.rels",xml_bytes(relationships))
    return found


def export_tables(document,pages,output,strategy="lines",progress=None):
    """Write to a caller-owned temporary path. Each table becomes its own sheet."""
    if strategy not in ("lines","text"):
        raise ValueError("Choose a supported table detection method.")
    stopped=[]
    def tables():
        for position,index in enumerate(pages):
            if progress and not progress(position,len(pages)):
                stopped.append(True)
                return
            detected=document[index].find_tables(strategy=strategy,use_layout=False,
                                                 min_words_vertical=2 if strategy=='text' else 3)
            for local,table in enumerate(detected.tables,1):
                rows=table.extract()
                if rows and any(any(value for value in row) for row in rows):
                    yield f"Page {index+1} Table {local}",rows
    found=write_book(output,tables())
    if stopped:
        return None
    if not found:
        raise ValueError("No tables detected. Try the text-based method. Image-only pages need OCR first.")
    if progress and not progress(len(pages),len(pages)):
        return None
    return found
