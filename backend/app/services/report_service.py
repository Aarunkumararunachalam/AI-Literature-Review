import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from app.services.citation_service import citation_service


class ReportGenerationService:
    """Generates formatted PDF (ReportLab) and DOCX (python-docx) research reports."""

    APP_TITLE = "ScholarForge AI — Literature Review & Research Workspace"

    def build_report_payload(
        self,
        *,
        report_type: str,
        project: Dict[str, Any],
        papers: List[Dict[str, Any]],
        summaries: List[Dict[str, Any]],
        comparison: Optional[Dict[str, Any]],
        gaps: Optional[Dict[str, Any]],
        survey: Optional[Dict[str, Any]],
        custom_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        titles = {
            "individual_summary": "Individual Paper Summary Report",
            "multi_paper_comparison": "Multi-Paper Comparative Analysis Report",
            "research_gap_analysis": "Research Gap Analysis Report",
            "literature_survey": "Literature Survey Report",
            "complete_report": "Complete Research Analysis Report",
        }
        report_title = custom_title or titles.get(report_type, "Research Report")
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        style = (survey or {}).get("citation_style") or "APA"
        references = [
            citation_service.format_paper(p, style, index_num=idx)["full_reference"]
            for idx, p in enumerate(papers, start=1)
        ]

        sections: List[Dict[str, Any]] = []

        # Paper catalog
        sections.append(
            {
                "heading": "Analyzed Research Papers",
                "type": "table",
                "headers": ["#", "Title", "Authors", "Year", "Source / Venue"],
                "rows": [
                    [
                        str(idx),
                        p.get("title") or "Untitled",
                        ", ".join((p.get("authors") or [])[:3]) or "Not reported",
                        str(p.get("publication_year") or "N/A"),
                        p.get("venue") or p.get("source") or "N/A",
                    ]
                    for idx, p in enumerate(papers, start=1)
                ],
            }
        )

        if report_type in ("individual_summary", "complete_report") and summaries:
            for item in summaries:
                sc = item.get("summary_content") or {}
                sections.append(
                    {
                        "heading": f"Paper Summary: {sc.get('research_title', 'Paper')}",
                        "type": "kv",
                        "items": [
                            ("Research Objective", sc.get("research_objective", "")),
                            ("Problem Statement", sc.get("problem_statement", "")),
                            ("Methodology", sc.get("research_methodology", "")),
                            ("Dataset Used", sc.get("dataset_used", "")),
                            ("Algorithms / Techniques", sc.get("algorithms_or_techniques", "")),
                            ("Important Results", sc.get("important_results", "")),
                            ("Performance Metrics", sc.get("performance_metrics", "")),
                            ("Advantages", sc.get("advantages", "")),
                            ("Limitations", sc.get("limitations", "")),
                            ("Future Directions", sc.get("future_research_directions", "")),
                            ("Conclusion", sc.get("conclusion", "")),
                        ],
                    }
                )

        if report_type in ("multi_paper_comparison", "complete_report") and comparison:
            cc = comparison.get("comparison_content") or {}
            table_rows = cc.get("comparison_table") or []
            if table_rows:
                sections.append(
                    {
                        "heading": "Multi-Paper Comparison Matrix",
                        "type": "table",
                        "headers": ["Paper", "Methodology", "Dataset", "Metrics", "Key Results", "Limitations"],
                        "rows": [
                            [
                                r.get("paper_title", ""),
                                r.get("methodology", ""),
                                r.get("dataset", ""),
                                r.get("evaluation_metrics", ""),
                                r.get("results", ""),
                                r.get("limitations", ""),
                            ]
                            for r in table_rows
                        ],
                    }
                )
            sections.append(
                {
                    "heading": "Comparative Synthesis",
                    "type": "kv",
                    "items": [
                        ("Common Methodologies", "; ".join(cc.get("common_methodologies") or [])),
                        ("Different Approaches", "; ".join(cc.get("different_approaches") or [])),
                        ("Common Findings", "; ".join(cc.get("common_findings") or [])),
                        ("Conflicting Findings", "; ".join(cc.get("conflicting_findings") or [])),
                        ("Overall Analysis", cc.get("overall_comparative_analysis", "")),
                    ],
                }
            )

        if report_type in ("research_gap_analysis", "complete_report") and gaps:
            ga = gaps.get("gap_analysis") or {}
            sections.append(
                {
                    "heading": "Research Gap Scope & Overview",
                    "type": "kv",
                    "items": [
                        ("Scope Disclaimer", ga.get("scope_disclaimer", "")),
                        ("Common Limitations", "; ".join(ga.get("common_research_limitations") or [])),
                        ("Dataset Limitations", "; ".join(ga.get("dataset_limitations") or [])),
                        ("Methodological Limitations", "; ".join(ga.get("methodological_limitations") or [])),
                    ],
                }
            )
            for idx, g in enumerate(ga.get("gaps") or [], start=1):
                sections.append(
                    {
                        "heading": f"Gap {idx}: {g.get('gap_title', '')} ({g.get('category', '')})",
                        "type": "kv",
                        "items": [
                            ("Detailed Explanation", g.get("detailed_explanation", "")),
                            ("Supporting Papers", ", ".join(g.get("supporting_paper_references") or [])),
                            ("Evidence", g.get("evidence_from_papers", "")),
                            ("Importance", g.get("why_important", "")),
                            ("Research Direction", g.get("possible_research_direction", "")),
                            ("Suggested Question", g.get("suggested_research_question", "")),
                        ],
                    }
                )

        if report_type in ("literature_survey", "complete_report") and survey:
            sc = survey.get("content") or {}
            ordered_fields = [
                ("1. Introduction", sc.get("introduction", "")),
                ("2. Background of the Research Topic", sc.get("background", "")),
                ("3. Review of Existing Research", sc.get("review_of_existing_research", "")),
                ("5. Comparison of Existing Methodologies", sc.get("comparison_of_methodologies", "")),
                ("6. Comparative Findings", sc.get("comparative_findings", "")),
                ("7. Research Limitations", sc.get("research_limitations", "")),
                ("8. Identified Research Gaps", sc.get("identified_research_gaps", "")),
                ("9. Future Research Directions", sc.get("future_research_directions", "")),
                ("10. Conclusion", sc.get("conclusion", "")),
            ]
            for heading, body in ordered_fields:
                if body:
                    sections.append({"heading": heading, "type": "paragraph", "text": body})
            contribs = sc.get("paper_wise_contributions") or []
            if contribs:
                sections.append(
                    {
                        "heading": "4. Paper-wise Research Contributions",
                        "type": "table",
                        "headers": ["Citation", "Title", "Contribution"],
                        "rows": [
                            [c.get("citation", ""), c.get("title", ""), c.get("contribution", "")]
                            for c in contribs
                        ],
                    }
                )
            if sc.get("references"):
                references = sc["references"]

        if references:
            sections.append(
                {
                    "heading": f"References ({style})",
                    "type": "list",
                    "items": references,
                }
            )

        return {
            "app_title": self.APP_TITLE,
            "report_title": report_title,
            "project_title": project.get("title") or "Untitled Project",
            "research_topic": project.get("research_topic") or "",
            "generated_at": generated_at,
            "sections": sections,
        }

    def generate_pdf_bytes(self, payload: Dict[str, Any]) -> bytes:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=LETTER,
            leftMargin=0.7 * inch,
            rightMargin=0.7 * inch,
            topMargin=0.75 * inch,
            bottomMargin=0.75 * inch,
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=18,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=6,
        )
        subtitle_style = ParagraphStyle(
            "ReportSub",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            textColor=colors.HexColor("#2563EB"),
            spaceAfter=12,
        )
        h2_style = ParagraphStyle(
            "SectionH2",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            textColor=colors.HexColor("#0F172A"),
            spaceBefore=12,
            spaceAfter=6,
        )
        body_style = ParagraphStyle(
            "BodyTextCustom",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=5,
        )
        cell_style = ParagraphStyle(
            "CellText",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#0F172A"),
        )

        story: List[Any] = [
            Paragraph(escape(payload["app_title"]), subtitle_style),
            Paragraph(escape(payload["report_title"]), title_style),
            Paragraph(
                f"<b>Project:</b> {escape(payload['project_title'])}<br/>"
                f"<b>Research Topic:</b> {escape(payload['research_topic'])}<br/>"
                f"<b>Generated:</b> {escape(payload['generated_at'])}",
                body_style,
            ),
            Spacer(1, 10),
        ]

        for sec in payload["sections"]:
            story.append(Paragraph(escape(sec["heading"]), h2_style))
            sec_type = sec["type"]
            if sec_type == "paragraph":
                for para in str(sec.get("text") or "").split("\n"):
                    if para.strip():
                        story.append(Paragraph(escape(para.strip()), body_style))
            elif sec_type == "kv":
                for label, val in sec.get("items") or []:
                    if val:
                        story.append(Paragraph(f"<b>{escape(label)}:</b> {escape(str(val))}", body_style))
            elif sec_type == "list":
                for idx, item in enumerate(sec.get("items") or [], start=1):
                    story.append(Paragraph(f"{idx}. {escape(str(item))}", body_style))
            elif sec_type == "table":
                headers = sec.get("headers") or []
                rows = sec.get("rows") or []
                if headers and rows:
                    table_data = [[Paragraph(f"<b>{escape(str(h))}</b>", cell_style) for h in headers]]
                    for r in rows:
                        table_data.append([Paragraph(escape(str(c)[:500]), cell_style) for c in r])
                    avail_width = LETTER[0] - 1.4 * inch
                    col_w = avail_width / len(headers)
                    tbl = Table(table_data, colWidths=[col_w] * len(headers), repeatRows=1)
                    tbl.setStyle(
                        TableStyle(
                            [
                                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
                                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 5),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                            ]
                        )
                    )
                    story.append(tbl)
                    story.append(Spacer(1, 8))

        def add_page_number(canvas, _doc):
            canvas.saveState()
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawRightString(LETTER[0] - 0.7 * inch, 0.45 * inch, f"Page {canvas.getPageNumber()}")
            canvas.drawString(0.7 * inch, 0.45 * inch, payload["app_title"])
            canvas.restoreState()

        doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
        return buffer.getvalue()

    def generate_docx_bytes(self, payload: Dict[str, Any]) -> bytes:
        from docx import Document as DocxDocument
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt, RGBColor

        doc = DocxDocument()

        app_p = doc.add_paragraph()
        app_run = app_p.add_run(payload["app_title"])
        app_run.font.size = Pt(10)
        app_run.font.color.rgb = RGBColor(0x25, 0x63, 0xEB)
        app_run.bold = True

        title = doc.add_heading(payload["report_title"], level=0)
        title.alignment = WD_ALIGN_PARAGRAPH.LEFT

        meta_p = doc.add_paragraph()
        meta_p.add_run("Project: ").bold = True
        meta_p.add_run(f"{payload['project_title']}\n")
        meta_p.add_run("Research Topic: ").bold = True
        meta_p.add_run(f"{payload['research_topic']}\n")
        meta_p.add_run("Generated: ").bold = True
        meta_p.add_run(payload["generated_at"])

        for sec in payload["sections"]:
            doc.add_heading(sec["heading"], level=1)
            sec_type = sec["type"]
            if sec_type == "paragraph":
                for para in str(sec.get("text") or "").split("\n"):
                    if para.strip():
                        doc.add_paragraph(para.strip())
            elif sec_type == "kv":
                for label, val in sec.get("items") or []:
                    if val:
                        p = doc.add_paragraph()
                        p.add_run(f"{label}: ").bold = True
                        p.add_run(str(val))
            elif sec_type == "list":
                for item in sec.get("items") or []:
                    doc.add_paragraph(str(item), style="List Number")
            elif sec_type == "table":
                headers = sec.get("headers") or []
                rows = sec.get("rows") or []
                if headers and rows:
                    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
                    table.style = "Table Grid"
                    for c_idx, h in enumerate(headers):
                        cell = table.rows[0].cells[c_idx]
                        cell.text = str(h)
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
                    for r_idx, row in enumerate(rows, start=1):
                        for c_idx, val in enumerate(row):
                            table.rows[r_idx].cells[c_idx].text = str(val)
                    doc.add_paragraph("")

        # Add footer with page title
        section = doc.sections[0]
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        footer_p = section.footer.paragraphs[0]
        footer_p.text = f"{payload['app_title']} | {payload['report_title']}"

        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()


report_service = ReportGenerationService()
