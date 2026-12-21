import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.models.schemas import PaperSummaryContent
from app.services.ai_service import ai_service
from app.services.citation_service import citation_service
from app.services.storage_service import storage_service

logger = logging.getLogger(__name__)


class ComparisonRow(BaseModel):
    paper_id: str
    paper_title: str
    research_objective: str
    problem_addressed: str
    methodology: str
    algorithms: str
    dataset: str
    evaluation_metrics: str
    results: str
    advantages: str
    limitations: str
    research_contributions: str


class StrongWeakAreas(BaseModel):
    strong_areas: List[str]
    weak_areas: List[str]


class ComparisonResult(BaseModel):
    comparison_table: List[ComparisonRow]
    common_methodologies: List[str]
    different_approaches: List[str]
    common_findings: List[str]
    conflicting_findings: List[str]
    strong_and_weak_areas: StrongWeakAreas
    overall_comparative_analysis: str


class GapItem(BaseModel):
    gap_title: str
    category: str = Field(
        description="One of: explicit_author_limitation, author_suggested_future_work, ai_inferred_opportunity"
    )
    detailed_explanation: str
    supporting_paper_references: List[str]
    evidence_from_papers: str
    why_important: str
    possible_research_direction: str
    suggested_research_question: str


class ResearchGapsResult(BaseModel):
    scope_disclaimer: str
    common_research_limitations: List[str]
    unaddressed_research_problems: List[str]
    dataset_limitations: List[str]
    methodological_limitations: List[str]
    performance_limitations: List[str]
    unexplored_combinations: List[str]
    gaps: List[GapItem]


class PaperContribution(BaseModel):
    citation: str
    title: str
    contribution: str


class LiteratureSurveySections(BaseModel):
    introduction: str
    background: str
    review_of_existing_research: str
    paper_wise_contributions: List[PaperContribution]
    comparison_of_methodologies: str
    comparative_findings: str
    research_limitations: str
    identified_research_gaps: str
    future_research_directions: str
    conclusion: str


class PeerReviewCriterionScores(BaseModel):
    originality_within_context: int = Field(ge=0, le=100)
    problem_clarity: int = Field(ge=0, le=100)
    literature_review_quality: int = Field(ge=0, le=100)
    methodology: int = Field(ge=0, le=100)
    technical_contribution: int = Field(ge=0, le=100)
    experimental_evaluation: int = Field(ge=0, le=100)
    result_interpretation: int = Field(ge=0, le=100)
    writing_quality: int = Field(ge=0, le=100)
    limitations_discussion: int = Field(ge=0, le=100)


class PeerReviewResult(BaseModel):
    disclaimer: str
    overall_score: int = Field(ge=0, le=100)
    criterion_scores: PeerReviewCriterionScores
    strengths: List[str]
    weaknesses: List[str]
    missing_information: List[str]
    suggestions_for_improvement: List[str]
    detailed_reviewer_comments: str
    recommendation: str = Field(pattern="^(Accept|Minor Revision|Major Revision|Reject)$")


class AnalysisService:
    """Executes structured AI analysis across summaries, comparisons, gaps, surveys, and peer review."""

    @staticmethod
    def _paper_context_text(paper: Dict[str, Any], max_chars: int = 18000) -> str:
        paper_id = str(paper["_id"])
        extracted = storage_service.load_extracted_text(
            paper_id,
            user_id=str(paper.get("user_id") or "") or None,
            project_id=str(paper.get("project_id") or "") or None,
        )
        if extracted and (extracted.get("full_text") or "").strip():
            body = extracted["full_text"]
        elif (paper.get("abstract") or "").strip():
            body = f"Abstract Only (full PDF text unavailable):\n{paper['abstract']}"
        else:
            body = "No full text or abstract available."

        authors = ", ".join(paper.get("authors") or []) or "Not reported"
        meta_header = (
            f"Paper ID: {paper_id}\n"
            f"Title: {paper.get('title') or 'Untitled'}\n"
            f"Authors: {authors}\n"
            f"Year: {paper.get('publication_year') or 'Not reported'}\n"
            f"Venue: {paper.get('venue') or 'Not reported'}\n"
            f"DOI: {paper.get('doi') or 'Not reported'}\n"
        )
        return meta_header + "\n" + body[:max_chars]

    def summarize_paper(
        self, paper: Dict[str, Any], preferred_provider: Optional[str] = None
    ) -> Dict[str, Any]:
        context = ai_service.wrap_untrusted("paper_content", self._paper_context_text(paper, 24000), 26000)
        system_prompt = (
            "You are a rigorous academic research analyst. Summarize the provided paper into a strict JSON object.\n"
            "Do NOT invent numbers, datasets, metrics, or results. If a detail is absent from the provided text, "
            "explicitly write: 'Not reported in the provided document.'\n"
            "Return JSON with exact keys:\n"
            "research_title, research_objective, problem_statement, research_methodology, dataset_used, "
            "algorithms_or_techniques, important_results, performance_metrics, advantages, limitations, "
            "future_research_directions, conclusion."
        )
        user_prompt = f"Analyze and summarize the following paper:\n{context}"
        return ai_service.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema_model=PaperSummaryContent,
            preferred_provider=preferred_provider,
            temperature=0.1,
            feature="summarize_paper",
        )

    def compare_papers(
        self,
        papers: List[Dict[str, Any]],
        summaries_by_paper_id: Dict[str, Dict[str, Any]],
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        blocks: List[str] = []
        per_paper_budget = max(3500, 26000 // max(1, len(papers)))
        for p in papers:
            pid = str(p["_id"])
            summary = summaries_by_paper_id.get(pid)
            if summary:
                summary_text = "\n".join(f"{k}: {v}" for k, v in summary.items())
                raw_excerpt = self._paper_context_text(p, max_chars=max(1500, per_paper_budget - 1500))
                combined = f"Existing Summary:\n{summary_text}\n\nSource Excerpt:\n{raw_excerpt}"
            else:
                combined = self._paper_context_text(p, max_chars=per_paper_budget)
            blocks.append(ai_service.wrap_untrusted(f"paper_{pid}", combined, per_paper_budget))

        system_prompt = (
            "You are a senior academic reviewer conducting a multi-paper comparative analysis.\n"
            "Compare ONLY what is evidenced in the provided papers. Never fabricate missing metrics or claims; "
            "state 'Not reported' where absent.\n"
            "Return JSON matching:\n"
            "{\n"
            '  "comparison_table": [{"paper_id": str, "paper_title": str, "research_objective": str, '
            '"problem_addressed": str, "methodology": str, "algorithms": str, "dataset": str, '
            '"evaluation_metrics": str, "results": str, "advantages": str, "limitations": str, '
            '"research_contributions": str}],\n'
            '  "common_methodologies": [str],\n'
            '  "different_approaches": [str],\n'
            '  "common_findings": [str],\n'
            '  "conflicting_findings": [str],\n'
            '  "strong_and_weak_areas": {"strong_areas": [str], "weak_areas": [str]},\n'
            '  "overall_comparative_analysis": str\n'
            "}"
        )
        user_prompt = "Compare these research papers:\n\n" + "\n\n".join(blocks)
        return ai_service.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema_model=ComparisonResult,
            preferred_provider=preferred_provider,
            temperature=0.15,
            feature="compare_papers",
        )

    def analyze_research_gaps(
        self,
        papers: List[Dict[str, Any]],
        summaries_by_paper_id: Dict[str, Dict[str, Any]],
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        blocks: List[str] = []
        per_paper_budget = max(3500, 26000 // max(1, len(papers)))
        for p in papers:
            pid = str(p["_id"])
            summary = summaries_by_paper_id.get(pid)
            if summary:
                summary_text = "\n".join(f"{k}: {v}" for k, v in summary.items())
                raw_excerpt = self._paper_context_text(p, max_chars=max(1500, per_paper_budget - 1500))
                combined = f"Structured Summary:\n{summary_text}\n\nDocument Text:\n{raw_excerpt}"
            else:
                combined = self._paper_context_text(p, max_chars=per_paper_budget)
            blocks.append(ai_service.wrap_untrusted(f"paper_{pid}", combined, per_paper_budget))

        system_prompt = (
            "You are an expert research methodologist identifying evidence-based research gaps across a corpus of papers.\n"
            "CRITICAL RULES:\n"
            "1. Do NOT claim any gap is globally novel across all of science. Explicitly scope findings to the analyzed papers.\n"
            "2. Clearly categorize each gap using category:\n"
            "   - 'explicit_author_limitation'\n"
            "   - 'author_suggested_future_work'\n"
            "   - 'ai_inferred_opportunity'\n"
            "3. Ground every item in specific supporting_paper_references and evidence_from_papers.\n"
            "Return JSON matching:\n"
            "{\n"
            '  "scope_disclaimer": str,\n'
            '  "common_research_limitations": [str],\n'
            '  "unaddressed_research_problems": [str],\n'
            '  "dataset_limitations": [str],\n'
            '  "methodological_limitations": [str],\n'
            '  "performance_limitations": [str],\n'
            '  "unexplored_combinations": [str],\n'
            '  "gaps": [{"gap_title": str, "category": "explicit_author_limitation|author_suggested_future_work|ai_inferred_opportunity", '
            '"detailed_explanation": str, "supporting_paper_references": [str], "evidence_from_papers": str, '
            '"why_important": str, "possible_research_direction": str, "suggested_research_question": str}]\n'
            "}"
        )
        user_prompt = "Identify research gaps across these papers:\n\n" + "\n\n".join(blocks)
        return ai_service.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema_model=ResearchGapsResult,
            preferred_provider=preferred_provider,
            temperature=0.2,
            feature="research_gaps",
        )

    def generate_literature_survey(
        self,
        *,
        project: Dict[str, Any],
        papers: List[Dict[str, Any]],
        summaries_by_paper_id: Dict[str, Dict[str, Any]],
        survey_title: str,
        citation_style: str,
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        references = []
        paper_context_blocks = []
        per_paper_budget = max(3000, 24000 // max(1, len(papers)))

        for idx, p in enumerate(papers, start=1):
            pid = str(p["_id"])
            cit = citation_service.format_paper(p, citation_style, index_num=idx)
            references.append(cit["full_reference"])
            in_text = cit["in_text"]

            summary = summaries_by_paper_id.get(pid)
            if summary:
                summary_text = "\n".join(f"{k}: {v}" for k, v in summary.items())
                snippet = f"In-text citation token: {in_text}\nSummary:\n{summary_text}"
            else:
                snippet = f"In-text citation token: {in_text}\n" + self._paper_context_text(p, per_paper_budget)
            paper_context_blocks.append(ai_service.wrap_untrusted(f"paper_{idx}", snippet, per_paper_budget))

        system_prompt = (
            f"You are an academic author writing a formal, cohesive literature survey titled '{survey_title}' "
            f"on the topic '{project.get('research_topic', '')}'.\n"
            f"Use {citation_style} in-text citations (using the exact tokens provided per paper) throughout the narrative.\n"
            "Organize papers thematically and methodologically, avoid repetition, maintain smooth academic transitions, "
            "and NEVER fabricate citations, metrics, or papers outside the provided set.\n"
            "Return JSON with exact keys:\n"
            "{\n"
            '  "introduction": str,\n'
            '  "background": str,\n'
            '  "review_of_existing_research": str,\n'
            '  "paper_wise_contributions": [{"citation": str, "title": str, "contribution": str}],\n'
            '  "comparison_of_methodologies": str,\n'
            '  "comparative_findings": str,\n'
            '  "research_limitations": str,\n'
            '  "identified_research_gaps": str,\n'
            '  "future_research_directions": str,\n'
            '  "conclusion": str\n'
            "}"
        )
        user_prompt = "Synthesize a structured literature survey from these papers:\n\n" + "\n\n".join(paper_context_blocks)
        sections = ai_service.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema_model=LiteratureSurveySections,
            preferred_provider=preferred_provider,
            temperature=0.25,
            feature="literature_survey",
        )
        sections["references"] = references
        return sections

    def simulate_peer_review(
        self,
        paper: Dict[str, Any],
        focus_notes: str = "",
        preferred_provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        context = ai_service.wrap_untrusted("paper_for_review", self._paper_context_text(paper, 24000), 26000)
        system_prompt = (
            "You are simulating a constructive academic peer review for educational feedback.\n"
            "Rules:\n"
            "1. Clearly include a disclaimer stating this is an AI-generated educational simulation, not an official peer review or acceptance decision.\n"
            "2. Do NOT present originality scores as proof of global novelty; evaluate originality strictly within the supplied context.\n"
            "3. Base every critique on concrete evidence or explicit omissions in the text.\n"
            "Return JSON matching:\n"
            "{\n"
            '  "disclaimer": str,\n'
            '  "overall_score": int (0-100),\n'
            '  "criterion_scores": {\n'
            '    "originality_within_context": int, "problem_clarity": int, "literature_review_quality": int,\n'
            '    "methodology": int, "technical_contribution": int, "experimental_evaluation": int,\n'
            '    "result_interpretation": int, "writing_quality": int, "limitations_discussion": int\n'
            "  },\n"
            '  "strengths": [str],\n'
            '  "weaknesses": [str],\n'
            '  "missing_information": [str],\n'
            '  "suggestions_for_improvement": [str],\n'
            '  "detailed_reviewer_comments": str,\n'
            '  "recommendation": "Accept|Minor Revision|Major Revision|Reject"\n'
            "}"
        )
        extra = f"\nReviewer focus notes from user: {focus_notes}" if focus_notes else ""
        user_prompt = f"Conduct an educational peer review simulation for this paper:{extra}\n\n{context}"
        return ai_service.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema_model=PeerReviewResult,
            preferred_provider=preferred_provider,
            temperature=0.2,
            feature="peer_review",
        )


analysis_service = AnalysisService()
