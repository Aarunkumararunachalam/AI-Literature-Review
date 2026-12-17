from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr, Field


# ---------- Auth ----------
class UserRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    created_at: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# ---------- Projects ----------
class ProjectCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    research_topic: str = Field(..., min_length=2, max_length=300)
    description: str = Field(default="", max_length=2000)


class ProjectUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    research_topic: Optional[str] = Field(default=None, min_length=2, max_length=300)
    description: Optional[str] = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    id: str
    user_id: str
    title: str
    research_topic: str
    description: str
    paper_count: int = 0
    analyzed_count: int = 0
    survey_count: int = 0
    created_at: str
    updated_at: str


# ---------- Academic Search ----------
class AddSearchedPaperRequest(BaseModel):
    project_id: str
    title: str = Field(..., min_length=1, max_length=500)
    authors: List[str] = Field(default_factory=list)
    abstract: Optional[str] = ""
    publication_year: Optional[int] = None
    venue: Optional[str] = ""
    doi: Optional[str] = None
    external_id: Optional[str] = None
    source: str = "manual"
    url: Optional[str] = None
    pdf_url: Optional[str] = None
    volume: Optional[str] = None
    issue: Optional[str] = None
    pages: Optional[str] = None
    fetch_pdf: bool = True


# ---------- Summaries ----------
class PaperSummaryContent(BaseModel):
    research_title: str
    research_objective: str
    problem_statement: str
    research_methodology: str
    dataset_used: str
    algorithms_or_techniques: str
    important_results: str
    performance_metrics: str
    advantages: str
    limitations: str
    future_research_directions: str
    conclusion: str


class SummaryUpdateRequest(BaseModel):
    summary_content: PaperSummaryContent


# ---------- Comparison ----------
class CompareRequest(BaseModel):
    paper_ids: List[str] = Field(default_factory=list)


# ---------- Research Gaps ----------
class ResearchGapsRequest(BaseModel):
    paper_ids: List[str] = Field(default_factory=list)


# ---------- Literature Survey ----------
class LiteratureSurveyRequest(BaseModel):
    paper_ids: List[str] = Field(default_factory=list)
    title: Optional[str] = Field(default=None, max_length=300)
    citation_style: str = Field(default="APA", pattern="^(IEEE|APA|MLA)$")


class LiteratureSurveyUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    citation_style: Optional[str] = Field(default=None, pattern="^(IEEE|APA|MLA)$")
    content: Dict[str, Any]


# ---------- Peer Review ----------
class PeerReviewRequest(BaseModel):
    focus_notes: Optional[str] = Field(default="", max_length=1000)


# ---------- RAG ----------
class RagIndexRequest(BaseModel):
    chunk_size: Optional[int] = Field(default=None, ge=200, le=4000)
    chunk_overlap: Optional[int] = Field(default=None, ge=0, le=1000)


class RagChatRequest(BaseModel):
    project_id: str
    question: str = Field(..., min_length=2, max_length=2000)
    session_id: Optional[str] = None
    paper_id: Optional[str] = None
    top_k: int = Field(default=6, ge=1, le=20)


# ---------- Citations ----------
class CitationRequest(BaseModel):
    project_id: Optional[str] = None
    paper_ids: List[str] = Field(default_factory=list)
    style: str = Field(default="IEEE", pattern="^(IEEE|APA|MLA)$")


# ---------- Reports ----------
class ReportGenerateRequest(BaseModel):
    project_id: str
    report_type: str = Field(
        ...,
        pattern="^(individual_summary|multi_paper_comparison|research_gap_analysis|literature_survey|complete_report)$",
    )
    format: str = Field(default="pdf", pattern="^(pdf|docx)$")
    paper_id: Optional[str] = None
    survey_id: Optional[str] = None
    comparison_id: Optional[str] = None
    gap_id: Optional[str] = None
    title: Optional[str] = None


# ---------- Settings ----------
class UserPreferencesUpdate(BaseModel):
    preferred_ai_provider: Optional[str] = Field(default=None, pattern="^(gemini|openai)$")
    default_citation_style: Optional[str] = Field(default=None, pattern="^(IEEE|APA|MLA)$")
    default_search_limit: Optional[int] = Field(default=None, ge=5, le=30)
    rag_chunk_size: Optional[int] = Field(default=None, ge=200, le=4000)
    rag_chunk_overlap: Optional[int] = Field(default=None, ge=0, le=1000)
