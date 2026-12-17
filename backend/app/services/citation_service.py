import re
from typing import Any, Dict, List, Tuple


class CitationService:
    """Formats IEEE, APA 7th Edition, and MLA 9th Edition citations from real metadata only."""

    @staticmethod
    def _split_name(full_name: str) -> Tuple[str, str]:
        cleaned = re.sub(r"\s+", " ", (full_name or "").strip())
        if not cleaned:
            return "", ""
        if "," in cleaned:
            parts = [p.strip() for p in cleaned.split(",", 1)]
            return parts[1], parts[0]
        tokens = cleaned.split(" ")
        if len(tokens) == 1:
            return "", tokens[0]
        return " ".join(tokens[:-1]), tokens[-1]

    @staticmethod
    def _initials(given: str, with_periods: bool = True) -> str:
        tokens = [t for t in re.split(r"[\s-]+", given.strip()) if t]
        if with_periods:
            return " ".join(f"{t[0].upper()}." for t in tokens)
        return "".join(t[0].upper() for t in tokens)

    def format_paper(self, paper: Dict[str, Any], style: str, index_num: int = 1) -> Dict[str, Any]:
        style_upper = style.upper()
        authors: List[str] = paper.get("authors") or []
        title = (paper.get("title") or "Untitled Document").strip().rstrip(".")
        venue = (paper.get("venue") or "").strip()
        year = paper.get("publication_year")
        volume = (paper.get("volume") or "").strip()
        issue = (paper.get("issue") or "").strip()
        pages = (paper.get("pages") or "").strip()
        doi = (paper.get("doi") or "").strip()
        url = (paper.get("url") or "").strip()

        missing_fields: List[str] = []
        if not authors:
            missing_fields.append("authors")
        if not year:
            missing_fields.append("publication_year")
        if not venue:
            missing_fields.append("venue/journal")
        if not doi and not url:
            missing_fields.append("doi/url")

        if style_upper == "IEEE":
            in_text, full_ref = self._format_ieee(
                authors, title, venue, year, volume, issue, pages, doi, url, index_num
            )
        elif style_upper == "APA":
            in_text, full_ref = self._format_apa(
                authors, title, venue, year, volume, issue, pages, doi, url
            )
        elif style_upper == "MLA":
            in_text, full_ref = self._format_mla(
                authors, title, venue, year, volume, issue, pages, doi, url
            )
        else:
            raise ValueError(f"Unsupported citation style: {style}")

        return {
            "paper_id": str(paper.get("_id") or ""),
            "title": title,
            "style": style_upper,
            "in_text": in_text,
            "full_reference": full_ref,
            "missing_fields": missing_fields,
        }

    def _format_ieee(
        self,
        authors: List[str],
        title: str,
        venue: str,
        year: Any,
        volume: str,
        issue: str,
        pages: str,
        doi: str,
        url: str,
        index_num: int,
    ) -> Tuple[str, str]:
        in_text = f"[{index_num}]"
        formatted_authors = []
        for a in authors[:6]:
            given, family = self._split_name(a)
            initials = self._initials(given, with_periods=True)
            formatted_authors.append(f"{initials} {family}".strip())
        if len(authors) > 6:
            author_str = f"{formatted_authors[0]} et al."
        elif len(formatted_authors) > 1:
            author_str = ", ".join(formatted_authors[:-1]) + f", and {formatted_authors[-1]}"
        elif formatted_authors:
            author_str = formatted_authors[0]
        else:
            author_str = "[Author unavailable]"

        parts = [f"[{index_num}] {author_str}", f'"{title},"']
        if venue:
            parts.append(f"{venue},")
        if volume:
            parts.append(f"vol. {volume},")
        if issue:
            parts.append(f"no. {issue},")
        if pages:
            parts.append(f"pp. {pages},")
        parts.append(f"{year}." if year else "[Year unavailable].")
        if doi:
            parts.append(f"doi: {doi}.")
        elif url:
            parts.append(f"[Online]. Available: {url}")

        return in_text, " ".join(parts)

    def _format_apa(
        self,
        authors: List[str],
        title: str,
        venue: str,
        year: Any,
        volume: str,
        issue: str,
        pages: str,
        doi: str,
        url: str,
    ) -> Tuple[str, str]:
        year_str = str(year) if year else "n.d."
        if not authors:
            in_text = f"(\"{title[:35]}\", {year_str})"
            author_str = "[Author unavailable]"
        else:
            parsed = [self._split_name(a) for a in authors]
            first_family = parsed[0][1] or parsed[0][0]
            if len(parsed) == 1:
                in_text = f"({first_family}, {year_str})"
            elif len(parsed) == 2:
                second_family = parsed[1][1] or parsed[1][0]
                in_text = f"({first_family} & {second_family}, {year_str})"
            else:
                in_text = f"({first_family} et al., {year_str})"

            apa_authors = []
            for given, family in parsed[:20]:
                initials = self._initials(given, with_periods=True)
                apa_authors.append(f"{family}, {initials}".strip().rstrip(","))
            if len(apa_authors) > 1:
                author_str = ", ".join(apa_authors[:-1]) + f", & {apa_authors[-1]}"
            else:
                author_str = apa_authors[0]

        ref_parts = [f"{author_str} ({year_str}).", f"{title}."]
        if venue:
            venue_block = venue
            if volume:
                venue_block += f", {volume}"
                if issue:
                    venue_block += f"({issue})"
            if pages:
                venue_block += f", {pages}"
            ref_parts.append(venue_block + ".")
        else:
            ref_parts.append("[Journal/Conference unavailable].")

        if doi:
            ref_parts.append(f"https://doi.org/{doi}")
        elif url:
            ref_parts.append(url)

        return in_text, " ".join(ref_parts)

    def _format_mla(
        self,
        authors: List[str],
        title: str,
        venue: str,
        year: Any,
        volume: str,
        issue: str,
        pages: str,
        doi: str,
        url: str,
    ) -> Tuple[str, str]:
        if not authors:
            in_text = f'("{title[:30]}")'
            author_str = "[Author unavailable]"
        else:
            parsed = [self._split_name(a) for a in authors]
            first_given, first_family = parsed[0]
            if len(parsed) == 1:
                in_text = f"({first_family})"
                author_str = f"{first_family}, {first_given}".strip().rstrip(",")
            elif len(parsed) == 2:
                sec_given, sec_family = parsed[1]
                in_text = f"({first_family} and {sec_family})"
                author_str = f"{first_family}, {first_given}, and {sec_given} {sec_family}".strip()
            else:
                in_text = f"({first_family} et al.)"
                author_str = f"{first_family}, {first_given}, et al".strip()

        ref_parts = [f"{author_str}.", f'"{title}."']
        if venue:
            ref_parts.append(f"{venue},")
        if volume:
            ref_parts.append(f"vol. {volume},")
        if issue:
            ref_parts.append(f"no. {issue},")
        ref_parts.append(f"{year}," if year else "[Year unavailable],")
        if pages:
            ref_parts.append(f"pp. {pages},")
        if doi:
            ref_parts.append(f"https://doi.org/{doi}.")
        elif url:
            ref_parts.append(f"{url}.")
        else:
            ref_parts[-1] = ref_parts[-1].rstrip(",") + "."

        return in_text, " ".join(ref_parts)


citation_service = CitationService()
