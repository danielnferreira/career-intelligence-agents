"""Configurable discovery profile defaults (Master Prompt Sections 15 & 16).

Defaults are configurable per tenant/user and NEVER hardcoded as production-only.
"""

from __future__ import annotations

import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import RawJobPosting, WorkMode
from .security import EXCLUDED_AUTOMATED_DOMAINS, is_excluded_domain


class ScheduleConfig(BaseModel):
    """Scheduled discovery run configuration."""

    model_config = ConfigDict(extra="forbid")

    days_of_week: list[str] = Field(default_factory=lambda: ["MON", "TUE", "WED", "THU", "FRI"])
    time_local: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    timezone: str = Field(default="America/Sao_Paulo")
    min_fit_score: int = Field(default=80, ge=0, le=100)


class DiscoveryProfileConfig(BaseModel):
    """Configurable user/tenant search profile.

    Initial defaults:
    - Region: Brazil (extensible to Portugal, Spain, US, etc. only when user-enabled).
    - Modality: Remote primary, Hybrid compatible with Niterói/RJ secondary.
    - Target roles: Senior IT Project Manager, Technical Program Manager, Delivery Manager,
      AI Project Manager, Program Manager, PMO, Agile Delivery Lead (PT/EN equivalents).
    - LinkedIn is strictly excluded from automated discovery searches.
    - Schedule: Mon-Fri 09:00 America/Sao_Paulo, min fit 80%.
    """

    model_config = ConfigDict(extra="forbid")

    primary_regions: list[str] = Field(default_factory=lambda: ["Brazil"])
    enabled_international_regions: list[str] = Field(default_factory=list)
    supported_international_regions: list[str] = Field(
        default_factory=lambda: ["Portugal", "Spain", "United States"]
    )

    primary_work_mode: WorkMode = Field(default=WorkMode.REMOTE)
    secondary_work_mode: WorkMode | None = Field(default=WorkMode.HYBRID)
    hybrid_compatible_cities: list[str] = Field(
        default_factory=lambda: ["Niterói", "Niteroi", "Rio de Janeiro", "RJ"]
    )

    target_roles: list[str] = Field(
        default_factory=lambda: [
            # English
            "Senior IT Project Manager",
            "IT Project Manager",
            "Technical Program Manager",
            "Delivery Manager",
            "AI Project Manager",
            "Program Manager",
            "PMO",
            "Agile Delivery Lead",
            # Portuguese equivalents
            "Gerente de Projetos de TI",
            "Gerente de Projetos Senior",
            "Gerente de Programas",
            "Gerente de Programa Tecnico",
            "Gerente de Entregas",
            "Gerente de Projetos de IA",
            "Lider de Entrega Agil",
            "Coordenador de PMO",
        ]
    )

    excluded_role_keywords: list[str] = Field(
        default_factory=lambda: [
            "intern",
            "estagio",
            "estagiario",
            "junior",
            "entry level",
            "trainee",
            "sales representative",
            "business development",
            "account executive",
            "customer support",
            "customer success",
            "recruiter",
            "copywriter",
            "social media",
            "wordpress",
        ]
    )

    excluded_domains: list[str] = Field(default_factory=lambda: sorted(EXCLUDED_AUTOMATED_DOMAINS))
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)

    @field_validator("excluded_domains")
    @classmethod
    def _ensure_linkedin_excluded(cls, value: list[str]) -> list[str]:
        normalized = {d.lower().strip() for d in value if d.strip()}
        normalized.add("linkedin.com")
        normalized.add("lnkd.in")
        return sorted(normalized)

    @property
    def active_regions(self) -> list[str]:
        return [*self.primary_regions, *self.enabled_international_regions]


def _fold(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only.lower()).strip()


def matches_target_role(title: str, profile: DiscoveryProfileConfig) -> bool:
    """Deterministic role pre-filter matching PT/EN target roles and rejecting irrelevant roles."""
    folded_title = _fold(title)
    if not folded_title:
        return False

    for neg in profile.excluded_role_keywords:
        neg_f = _fold(neg)
        if neg_f and re.search(rf"\b{re.escape(neg_f)}\b", folded_title):
            return False

    for role in profile.target_roles:
        role_f = _fold(role)
        if role_f and role_f in folded_title:
            return True

    # Semantic token-group fallback for closely related PT/EN PM/TPM/Delivery/PMO/Agile titles
    pm_patterns = (
        r"\b(technical\s+|senior\s+|staff\s+|principal\s+)?program\s+(manager|lead|director)\b",
        r"\b(senior\s+|lead\s+|it\s+|ai\s+|digital\s+|tech(nical)?\s+)?project\s+(manager|lead|coordinator)\b",
        r"\b(agile\s+|technical\s+|it\s+)?delivery\s+(manager|lead|director)\b",
        r"\b(pmo|project\s+management\s+office|portfolio\s+manager)\b",
        r"\b(scrum\s+master|agile\s+(coach|manager|lead))\b",
        r"\b(engineering|it|technology)\s+manager\b",
        r"\b(gerente|gestor|coordenador|head|lider)\s+de\s+(projetos|programas|entregas|delivery|ti|tecnologia|pmo|agilidade|transformacao)\b",
        r"\b(gerente|lider)\s+de\s+entrega\b",
        r"\b(agile\s+master|product\s+operations)\b",
    )
    return any(re.search(pat, folded_title) for pat in pm_patterns)


def matches_work_mode_and_region(job: RawJobPosting, profile: DiscoveryProfileConfig) -> bool:
    """Check whether a job satisfies work mode (Remote or Hybrid Niterói/RJ) and active regions."""
    if is_excluded_domain(job.url, frozenset(profile.excluded_domains)):
        return False

    loc = _fold(job.location)
    regions_folded = [_fold(r) for r in profile.active_regions]
    region_aliases: dict[str, tuple[str, ...]] = {
        "brazil": (
            "brazil",
            "brasil",
            "latam",
            "latin america",
            "south america",
            "worldwide",
            "anywhere",
            "global",
            "americas",
            "br",
            "rj",
            "sp",
            "niteroi",
            "rio de janeiro",
            "sao paulo",
        ),
        "portugal": ("portugal", "lisbon", "lisboa", "porto", "europe", "emea"),
        "spain": ("spain", "espanha", "madrid", "barcelona", "europe", "emea"),
        "united states": ("united states", "usa", "us", "americas"),
    }

    region_ok = not loc
    if not region_ok:
        for reg in regions_folded:
            aliases = region_aliases.get(reg, (reg,))
            if any(re.search(rf"\b{re.escape(a)}\b", loc) for a in aliases):
                region_ok = True
                break

    if not region_ok:
        return False

    if job.work_mode == profile.primary_work_mode:
        return True

    if profile.secondary_work_mode and job.work_mode == profile.secondary_work_mode:
        cities = [_fold(c) for c in profile.hybrid_compatible_cities]
        return any(c and c in loc for c in cities)

    return False
