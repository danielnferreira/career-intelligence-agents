"""Strictly synthetic fixtures for documents_service tests (zero real PII)."""

from __future__ import annotations

import pytest

from documents_service.models import (
    CVCertificationEntry,
    CVClientEngagement,
    CVDocumentModel,
    CVEducationEntry,
    CVExperienceAchievement,
    CVExperienceEntry,
    CVLanguage,
)


def build_synthetic_cv(language: CVLanguage) -> CVDocumentModel:
    """Build a synthetic 12-role executive CV calibrated to flow cleanly across 4 A4 pages."""
    is_pt = language == CVLanguage.PT

    summary = (
        [
            (
                "Líder executivo dedicado à excelência em Engenharia de Software, Gestão de Portfólio "
                "e Governança de Tecnologia. Com mais de 16 anos de atuação internacional (América do Sul, "
                "América do Norte e Europa), conduzo programas críticos unindo Agile, DevOps e automação "
                "orientada por IA para acelerar time-to-market e previsibilidade operacional."
            ),
            (
                "Ao conectar arquitetura técnica com disciplina financeira (MBA em Finanças), reduzo "
                "riscos operacionais e otimizo alocação de capital, transformando áreas de tecnologia "
                "em motores sustentáveis de expansão de margem e eficiência."
            ),
        ]
        if is_pt
        else [
            (
                "Executive leader focused on Software Engineering, Portfolio Management, and Technology "
                "Governance. With 16+ years of global experience across the Americas and Europe, I lead "
                "mission-critical programs combining Agile, DevOps, and AI-assisted automation to "
                "accelerate time-to-market and delivery predictability."
            ),
            (
                "By aligning technical roadmaps with financial discipline (MBA in Finance), I mitigate "
                "operational risk and optimize capital efficiency, turning technology organizations into "
                "sustainable engines of operating margin expansion."
            ),
        ]
    )

    experiences: list[CVExperienceEntry] = []
    companies = [
        (
            "Northstar AI Advisory",
            "Principal Architect & Founder",
            "São Paulo, Brazil",
            "2025 – Present",
        ),
        ("Helios Digital Bank", "Senior IT Program Manager", "Lisbon, Portugal", "2024 – 2025"),
        ("Canyon Cloud Systems", "Automation & Strategy Lead", "Austin, USA", "2023 – 2024"),
        ("Meridian Energy Corp", "Portfolio Strategy Manager", "São Paulo, Brazil", "2022"),
        (
            "Cobalt Mobile Labs",
            "Delivery Manager & Scrum Master",
            "Lisbon, Portugal",
            "2020 – 2022",
        ),
        ("EduCore Systems", "Senior Project Manager", "Lisbon, Portugal", "2020"),
        (
            "Iberia Civic Consulting",
            "PMO Lead & Principal Consultant",
            "Lisbon, Portugal",
            "2019 – 2020",
        ),
        ("Castilla Core Financial", "Senior Business Consultant", "Madrid, Spain", "2018 – 2019"),
        ("Vertex Engineering Group", "Quality & Process Consultant", "Lisbon, Portugal", "2018"),
        (
            "Harbor Capital Advisory",
            "Associate M&A Consultant",
            "Rio de Janeiro, Brazil",
            "2016 – 2017",
        ),
        (
            "Summit Global Partners",
            "Strategy & Operations Consultant",
            "Rio de Janeiro, Brazil",
            "2013 – 2016",
        ),
        ("Civic Legal Operations", "Operations Manager", "Rio de Janeiro, Brazil", "2010 – 2012"),
    ]

    for idx, (comp, role, loc, dates) in enumerate(companies, start=1):
        exp_id = f"SYN-EXP-{idx:02d}"
        if idx == 1:
            experiences.append(
                CVExperienceEntry(
                    experience_id=exp_id,
                    company=comp,
                    role_title=role,
                    location=loc,
                    date_range=dates,
                    overview=(
                        "Arquitetura de sistemas corporativos autônomos e transformação operacional com IA."
                        if is_pt
                        else "Leading enterprise autonomous system architecture and AI-driven operational transformation."
                    ),
                    achievements=[
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B1",
                            evidence_id=f"EV-{exp_id}-01",
                            lead_label="Orquestração Multi-Modelo"
                            if is_pt
                            else "Multi-Model Orchestration",
                            text=(
                                "Concepção de fluxos integrados combinando múltiplos modelos de fronteira para "
                                "arquitetura, geração de código, QA automatizado e governança técnica em escala."
                                if is_pt
                                else "Architected integrated workflows combining multiple frontier models across "
                                "system architecture, code generation, automated QA, and technical governance at scale."
                            ),
                        ),
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B2",
                            evidence_id=f"EV-{exp_id}-02",
                            lead_label="Hiperautomação Corporativa"
                            if is_pt
                            else "Enterprise Hyperautomation",
                            text=(
                                "Implantação de agentes autônomos sob medida para triagem analítica e suporte "
                                "executivo à decisão, reduzindo gargalos manuais em processos regulados."
                                if is_pt
                                else "Deployed bespoke autonomous agents for analytical triage and executive "
                                "decision support, eliminating manual bottlenecks in regulated processes."
                            ),
                        ),
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B3",
                            evidence_id=f"EV-{exp_id}-03",
                            lead_label="Impacto Financeiro" if is_pt else "Financial Impact",
                            text=(
                                "Consultoria executiva focada em redução de OPEX e expansão de margem operacional "
                                "conectando governança de portfólio à execução tecnológica."
                                if is_pt
                                else "Executive advisory focused on OPEX reduction and operating margin expansion "
                                "bridging portfolio governance with modern technical execution."
                            ),
                        ),
                    ],
                )
            )
        elif idx in (5, 7):
            experiences.append(
                CVExperienceEntry(
                    experience_id=exp_id,
                    company=comp,
                    role_title=role,
                    location=loc,
                    date_range=dates,
                    client_engagements=[
                        CVClientEngagement(
                            client_heading=f"Client Program Alpha ({comp})",
                            achievements=[
                                CVExperienceAchievement(
                                    bullet_id=f"{exp_id}-C1-B1",
                                    evidence_id=f"EV-{exp_id}-01",
                                    text=(
                                        "Entrega ponta a ponta de plataformas digitais críticas coordenando "
                                        "fornecedores, contratos, squads ágeis, QA e ciclos de release."
                                        if is_pt
                                        else "Led end-to-end delivery of critical digital platforms coordinating "
                                        "vendors, contracts, agile squads, QA validation, and release cycles."
                                    ),
                                ),
                                CVExperienceAchievement(
                                    bullet_id=f"{exp_id}-C1-B2",
                                    evidence_id=f"EV-{exp_id}-02",
                                    text=(
                                        "Automatização de relatórios de métricas DevOps e governança executiva "
                                        "padronizando a comunicação entre engenharia, produto e diretoria."
                                        if is_pt
                                        else "Automated DevOps metrics reporting and executive governance "
                                        "standardizing operational communication across engineering and leadership."
                                    ),
                                ),
                            ],
                        ),
                        CVClientEngagement(
                            client_heading=f"Client Program Beta ({comp})",
                            achievements=[
                                CVExperienceAchievement(
                                    bullet_id=f"{exp_id}-C2-B1",
                                    evidence_id=f"EV-{exp_id}-03",
                                    text=(
                                        "Liderança de PMO em programas regulatórios complexos envolvendo mais de "
                                        "40 organizações parceiras, auditorias de segurança e cronogramas críticos."
                                        if is_pt
                                        else "Led PMO governance for complex regulatory programs coordinating 40+ "
                                        "partner organizations, security audits, and high-risk critical timelines."
                                    ),
                                ),
                            ],
                        ),
                    ],
                )
            )
        else:
            experiences.append(
                CVExperienceEntry(
                    experience_id=exp_id,
                    company=comp,
                    role_title=role,
                    location=loc,
                    date_range=dates,
                    achievements=[
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B1",
                            evidence_id=f"EV-{exp_id}-01",
                            text=(
                                f"Liderança de portfólio estratégico na {comp} integrando práticas Agile, "
                                "DevOps e governança executiva com foco em previsibilidade e eficiência."
                                if is_pt
                                else f"Led strategic delivery portfolio at {comp} integrating Agile, DevOps, "
                                "and executive governance focused on predictability and capital efficiency."
                            ),
                        ),
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B2",
                            evidence_id=f"EV-{exp_id}-02",
                            text=(
                                f"Coordenação de equipes multidisciplinares e reportes ao Board na {comp}, "
                                "reduzindo lead time operacional e riscos de entrega."
                                if is_pt
                                else f"Coordinated cross-functional squads and Board reporting at {comp}, "
                                "reducing operational lead times and mitigating delivery risks."
                            ),
                        ),
                        CVExperienceAchievement(
                            bullet_id=f"{exp_id}-B3",
                            evidence_id=f"EV-{exp_id}-03",
                            text=(
                                f"Implementação de automação de processos, métricas de SLA e priorização "
                                f"por ROI/VPL no ecossistema de tecnologia da {comp}."
                                if is_pt
                                else f"Implemented process automation, SLA governance, and ROI/NPV prioritization "
                                f"across the technology ecosystem at {comp}."
                            ),
                        ),
                    ],
                )
            )

    education = [
        CVEducationEntry(
            education_id="SYN-EDU-1",
            evidence_id="EV-EDU-01",
            entry_type="degree",
            bold_prefix="Pós-graduação em Finanças Internacionais"
            if is_pt
            else "Postgraduate in International Finance",
            regular_detail="Atlantic School of Business & Economics",
        ),
        CVEducationEntry(
            education_id="SYN-EDU-2",
            evidence_id="EV-EDU-02",
            entry_type="degree",
            bold_prefix="MBA em Finanças & Estratégia" if is_pt else "MBA in Finance & Strategy",
            regular_detail="Metropolitan Business Institute",
        ),
        CVEducationEntry(
            education_id="SYN-EDU-3",
            evidence_id="EV-EDU-03",
            entry_type="exchange",
            bold_prefix="Programa de Intercâmbio" if is_pt else "Exchange Program",
            regular_detail="Pacific Coast University",
        ),
        CVEducationEntry(
            education_id="SYN-EDU-4",
            evidence_id="EV-EDU-04",
            entry_type="degree",
            bold_prefix="Bacharelado em Administração (BBA)"
            if is_pt
            else "Bachelor of Business Administration (BBA)",
            regular_detail="Metropolitan Business Institute",
        ),
        CVEducationEntry(
            education_id="SYN-EDU-5",
            evidence_id="EV-EDU-05",
            entry_type="executive_extension",
            bold_prefix="Executive Finance Institute",
            separator=": ",
            regular_detail=(
                "Economia, Planejamento Financeiro & Governança"
                if is_pt
                else "Economics, Financial Planning & Governance"
            ),
        ),
        CVEducationEntry(
            education_id="SYN-EDU-6",
            evidence_id="EV-EDU-06",
            entry_type="executive_extension",
            bold_prefix="PMO Academy",
            separator=": ",
            regular_detail="PMBOK Avançado" if is_pt else "Advanced PMBOK",
        ),
    ]

    certifications = [
        CVCertificationEntry(
            certification_id="SYN-CERT-1",
            evidence_id="EV-CERT-01",
            name="Professional Scrum Master I (PSM 1)",
        ),
        CVCertificationEntry(
            certification_id="SYN-CERT-2",
            evidence_id="EV-CERT-02",
            name="Six Sigma Yellow Belt",
        ),
        CVCertificationEntry(
            certification_id="SYN-CERT-3",
            evidence_id="EV-CERT-03",
            name=(
                "Inteligência Artificial e Estratégia de Negócios"
                if is_pt
                else "Artificial Intelligence and Business Strategy"
            ),
        ),
        CVCertificationEntry(
            certification_id="SYN-CERT-4",
            evidence_id="EV-CERT-04",
            name="DevOps Foundations: Site Reliability Engineering",
        ),
        CVCertificationEntry(
            certification_id="SYN-CERT-5",
            evidence_id="EV-CERT-05",
            name=(
                "Hands-On AI: Construindo um modelo RAG do zero com Open Source"
                if is_pt
                else "Hands-On AI: Building a RAG Model from Scratch with Open Source"
            ),
        ),
    ]

    return CVDocumentModel(
        language=language,
        version="2026-synthetic",
        full_name="ALEX RIVERA",
        headline=(
            "Gerente de Projetos de TI & Agile Delivery Manager | PMO | AI-Native Software Architect | Cloud & Inovação | MBA"
            if is_pt
            else "IT Project Manager & Agile Delivery Manager | PMO | AI-Native Software Architect | Cloud & Innovation | MBA"
        ),
        location="São Paulo, Brasil" if is_pt else "São Paulo, Brazil",
        email="alex.rivera@example.com",
        phone="+55 11 90000-0000",
        linkedin_url="www.linkedin.com/in/alex-rivera-synthetic",
        citizenship="Brazilian & European Union",
        summary_paragraphs=summary,
        experiences=experiences,
        education=education,
        certifications=certifications,
    )


@pytest.fixture()
def synthetic_cv_pt() -> CVDocumentModel:
    return build_synthetic_cv(CVLanguage.PT)


@pytest.fixture()
def synthetic_cv_en() -> CVDocumentModel:
    return build_synthetic_cv(CVLanguage.EN)
