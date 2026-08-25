"""
reports/generator.py
----------------------
Compliance check ke result ko ek professional-looking PDF report mein
convert karta hai. Yeh PS mein "Generation of digital compliance reports
in PDF and editable formats" wala requirement fulfill karta hai.

Ab product ki multiple side-photos (front, back, waghera) bhi PDF mein
saath mein dikhayi jaati hain, ek ke baad ek "Side 1", "Side 2" ... karke.

reportlab library use kar rahe hain - Python mein PDF banane ke liye
sabse standard library hai, aur already installed hai.
"""

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
)
from reportlab.lib.enums import TA_CENTER
from datetime import datetime
import os


def generate_pdf_report(scan_id, product_name, image_paths, compliance_result, output_path):
    """
    Main function - ek complete PDF report file bana kar output_path pe save karta hai.
    image_paths: list of file paths - product ke ek ya zyada side-photos (front,
                 back, ingredients label, waghera). Backward-compatible: agar
                 ek single string path pass ki jaaye toh use bhi handle kar lega.
    """
    if isinstance(image_paths, str):
        image_paths = [image_paths]

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        leftMargin=18 * mm,
        rightMargin=18 * mm
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleStyle", parent=styles["Heading1"],
        fontSize=18, textColor=colors.HexColor("#1a2b4a"), spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        "SubtitleStyle", parent=styles["Normal"],
        fontSize=10, textColor=colors.HexColor("#555555"), spaceAfter=14
    )
    section_style = ParagraphStyle(
        "SectionStyle", parent=styles["Heading2"],
        fontSize=13, textColor=colors.HexColor("#1a2b4a"),
        spaceBefore=14, spaceAfter=8
    )
    caption_style = ParagraphStyle(
        "CaptionStyle", parent=styles["Normal"],
        fontSize=8.5, textColor=colors.HexColor("#888888"),
        alignment=TA_CENTER, spaceAfter=10
    )
    normal_style = styles["Normal"]

    elements = []

    # ---------- Header ----------
    elements.append(Paragraph("Legal Metrology Compliance Report", title_style))
    elements.append(Paragraph(
        "Generated under Legal Metrology (Packaged Commodities) Rules, 2011 &mdash; "
        "Automated Label Compliance Checking System (Prototype)",
        subtitle_style
    ))

    # ---------- Summary box ----------
    status_color = colors.HexColor("#1a7f37") if compliance_result["overall_status"] == "COMPLIANT" else colors.HexColor("#c1121f")
    summary_data = [
        ["Report ID", f"SCAN-{scan_id:05d}", "Product Name", product_name],
        ["Scan Date", datetime.now().strftime("%d-%m-%Y %H:%M"), "Overall Status", compliance_result["overall_status"]],
        ["Compliance Score", f"{compliance_result['compliance_score']}%", "Rules Checked", str(compliance_result["total_rules"])],
        ["Photos Submitted", str(len(image_paths)), "", ""],
    ]
    summary_table = Table(summary_data, colWidths=[95, 130, 95, 130])
    summary_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#555555")),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor("#555555")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (3, 1), (3, 1), status_color),
        ("FONTNAME", (3, 1), (3, 1), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#eeeeee")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fafafa")),
    ]))
    elements.append(summary_table)
    elements.append(Spacer(1, 14))

    # ---------- Product images (all uploaded sides) ----------
    valid_image_paths = [p for p in image_paths if p and os.path.exists(p)]
    if valid_image_paths:
        elements.append(Paragraph("Scanned Label Photos", section_style))
        # Do images side-by-side per row taaki multiple sides compactly fit ho jaayein
        thumb_w = 78 * mm
        row_cells = []
        row_captions = []
        img_rows = []
        for idx, path in enumerate(valid_image_paths):
            try:
                img = Image(path, width=thumb_w, height=thumb_w, kind='proportional')
            except Exception:
                continue
            row_cells.append(img)
            row_captions.append(Paragraph(f"Side {idx + 1}", caption_style))
            if len(row_cells) == 2:
                img_rows.append(row_cells)
                img_rows.append(row_captions)
                row_cells, row_captions = [], []
        if row_cells:  # odd one out
            row_cells.append("")
            row_captions.append("")
            img_rows.append(row_cells)
            img_rows.append(row_captions)

        if img_rows:
            img_table = Table(img_rows, colWidths=[thumb_w, thumb_w])
            img_table.setStyle(TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            elements.append(img_table)

    # ---------- Detailed compliance table ----------
    elements.append(Paragraph("Rule-by-Rule Compliance Details", section_style))

    table_data = [["#", "Requirement", "Status", "Details"]]
    for i, r in enumerate(compliance_result["results"], start=1):
        table_data.append([
            str(i),
            r["label"],
            r["status"],
            Paragraph(r["reason"], ParagraphStyle("cell", fontSize=8, leading=10))
        ])

    detail_table = Table(table_data, colWidths=[20, 120, 55, 255], repeatRows=1)
    style_commands = [
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a2b4a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    # Har row ko status ke hisaab se color karo (PASS=green, FAIL=red, WARNING=orange)
    for i, r in enumerate(compliance_result["results"], start=1):
        if r["status"] == "PASS":
            style_commands.append(("TEXTCOLOR", (2, i), (2, i), colors.HexColor("#1a7f37")))
        elif r["status"] == "FAIL":
            style_commands.append(("TEXTCOLOR", (2, i), (2, i), colors.HexColor("#c1121f")))
        else:
            style_commands.append(("TEXTCOLOR", (2, i), (2, i), colors.HexColor("#b45309")))
        style_commands.append(("FONTNAME", (2, i), (2, i), "Helvetica-Bold"))

    detail_table.setStyle(TableStyle(style_commands))
    elements.append(detail_table)
    elements.append(Spacer(1, 16))

    # ---------- Footer note ----------
    footer_style = ParagraphStyle(
        "FooterStyle", parent=styles["Normal"], fontSize=7.5,
        textColor=colors.HexColor("#888888")
    )
    elements.append(Paragraph(
        "Disclaimer: Yeh report ek automated prototype system se generate hui hai aur "
        "hackathon demonstration ke liye hai. Font-size/readability check ek pixel-based "
        "heuristic hai, official measurement nahi. Final enforcement decision ke liye "
        "manual verification zaroori hai.",
        footer_style
    ))

    doc.build(elements)
    return output_path
