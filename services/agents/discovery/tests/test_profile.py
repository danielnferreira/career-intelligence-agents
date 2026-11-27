"""Unit tests for configurable DiscoveryProfileConfig defaults."""

from __future__ import annotations

from discovery.models import RawJobPosting, WorkMode
from discovery.profile import (
    DiscoveryProfileConfig,
    matches_target_role,
    matches_work_mode_and_region,
)


def test_default_profile_matches_master_prompt_specs() -> None:
    cfg = DiscoveryProfileConfig()
    assert cfg.primary_regions == ["Brazil"]
    assert cfg.enabled_international_regions == []
    assert "Portugal" in cfg.supported_international_regions
    assert "Spain" in cfg.supported_international_regions
    assert "United States" in cfg.supported_international_regions
    assert cfg.primary_work_mode == WorkMode.REMOTE
    assert cfg.secondary_work_mode == WorkMode.HYBRID
    assert any("niter" in c.lower() for c in cfg.hybrid_compatible_cities)
    assert cfg.schedule.days_of_week == ["MON", "TUE", "WED", "THU", "FRI"]
    assert cfg.schedule.time_local == "09:00"
    assert cfg.schedule.timezone == "America/Sao_Paulo"
    assert cfg.schedule.min_fit_score == 80
    assert "linkedin.com" in cfg.excluded_domains


def test_linkedin_cannot_be_removed_from_excluded_domains() -> None:
    cfg = DiscoveryProfileConfig(excluded_domains=[])
    assert "linkedin.com" in cfg.excluded_domains
    assert "lnkd.in" in cfg.excluded_domains


def test_role_matching_pt_en_and_irrelevant_rejection() -> None:
    cfg = DiscoveryProfileConfig()
    assert matches_target_role("Senior IT Project Manager", cfg) is True
    assert matches_target_role("Technical Program Manager - AI Platform", cfg) is True
    assert matches_target_role("Gerente de Projetos de TI Sênior", cfg) is True
    assert matches_target_role("Agile Delivery Lead", cfg) is True
    assert matches_target_role("Coordenador de PMO", cfg) is True

    assert matches_target_role("Account Executive - Commercial", cfg) is False
    assert matches_target_role("Project Manager Intern", cfg) is False
    assert matches_target_role("Estágio em PMO", cfg) is False


def test_work_mode_and_region_extensibility() -> None:
    cfg = DiscoveryProfileConfig()
    remote_br = RawJobPosting(
        source_id="greenhouse:acme",
        external_id="1",
        title="Delivery Manager",
        company="Acme",
        location="Remote - Brazil",
        work_mode=WorkMode.REMOTE,
        url="https://boards.acme.com/1",
    )
    hybrid_niteroi = RawJobPosting(
        source_id="greenhouse:acme",
        external_id="2",
        title="Delivery Manager",
        company="Acme",
        location="Niterói, RJ",
        work_mode=WorkMode.HYBRID,
        url="https://boards.acme.com/2",
    )
    remote_portugal = RawJobPosting(
        source_id="greenhouse:acme",
        external_id="3",
        title="Delivery Manager",
        company="Acme",
        location="Lisbon, Portugal",
        work_mode=WorkMode.REMOTE,
        url="https://boards.acme.com/3",
    )

    assert matches_work_mode_and_region(remote_br, cfg) is True
    assert matches_work_mode_and_region(hybrid_niteroi, cfg) is True
    assert matches_work_mode_and_region(remote_portugal, cfg) is False

    # Extensible when user explicitly enables Portugal
    cfg_pt = cfg.model_copy(update={"enabled_international_regions": ["Portugal"]})
    assert matches_work_mode_and_region(remote_portugal, cfg_pt) is True
