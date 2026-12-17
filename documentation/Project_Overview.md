# Project Overview — AI-Powered Literature Review Tool

## Introduction
**ScholarForge AI (AI-Powered Literature Review Tool)** is a full-stack academic research assistant designed to help students, graduate researchers, and research teams discover peer-reviewed literature, extract and organize PDF manuscripts, synthesize structured comparisons and literature surveys, identify evidence-grounded research gaps, manage IEEE/APA/MLA citations, and interrogate multi-paper corpora using Retrieval-Augmented Generation (RAG).

## Problem Statement
Conducting a rigorous literature review requires discovering relevant papers across fragmented academic indexes, reading lengthy PDFs, tracking methodologies and datasets across studies, identifying limitations and open problems, and maintaining accurate citations. Manual workflows are time-consuming and prone to missed connections across papers.

## Objectives
1. Support **Topic-Based Research (Workflow A)** by querying Semantic Scholar, arXiv, and Crossref concurrently with duplicate detection and open-access PDF ingestion.
2. Support **Multi-PDF Research Analysis (Workflow B)** with PyMuPDF page-preserving extraction for up to 10 PDFs per project.
3. Implement a true **LangChain + SentenceTransformers + ChromaDB RAG pipeline** with strict user/project isolation and page-number source attribution.
4. Generate structured, non-fabricated AI summaries, multi-paper comparisons, categorized research gap analyses, 11-section literature surveys, and educational peer-review simulations.
5. Export formatted **PDF (ReportLab)** and **DOCX (python-docx)** deliverables alongside **IEEE**, **APA 7th**, and **MLA 9th** citations.
