"""Settings from the environment. Every variable starts with RR_ (listed in .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _flag(name: str, default: str) -> bool:
    return _env(name, default).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    tripletrail_url: str = field(default_factory=lambda: _env("RR_TRIPLETRAIL_URL", "http://tripletrail:7878"))
    tripletrail_token: str = field(default_factory=lambda: _env("RR_TRIPLETRAIL_TOKEN", ""))
    environments: tuple[str, ...] = field(
        default_factory=lambda: tuple(e.strip().lower() for e in _env("RR_ENVS", "prod,uat").split(",") if e.strip())
    )
    app_dataset: str = field(default_factory=lambda: _env("RR_APP_DATASET", "routing"))
    atlas_dataset: str = field(default_factory=lambda: _env("RR_ATLAS_DATASET", "atlas"))
    eratv_lookup: bool = field(
        default_factory=lambda: _env("RR_ERATV_LOOKUP", "1").strip().lower() not in ("0", "false", "no", "off")
    )
    rules_path: str = field(default_factory=lambda: _env("RR_RULES_PATH", "/app/rules/rules.ttl"))
    # Curated facilities (ADR 0015, #205), matched by UOPID at each network build.
    facilities_path: str = field(default_factory=lambda: _env("RR_FACILITIES_PATH", "/app/data/facilities.ttl"))
    # Curated network data that RINF lacks (#225), loaded into net-{env} at each network build.
    curated_path: str = field(default_factory=lambda: _env("RR_CURATED_PATH", "/app/data/curated"))
    # Operating languages of the IMs (ADR 0016, #234), for the driver cover.
    im_languages_path: str = field(default_factory=lambda: _env("RR_IM_LANGUAGES_PATH", "/app/data/im-languages.ttl"))
    # Logs (#288): "json" (one object per line, with a request id) or "text"; and the level.
    log_format: str = field(default_factory=lambda: _env("RR_LOG_FORMAT", "json"))
    log_level: str = field(default_factory=lambda: _env("RR_LOG_LEVEL", "INFO"))
    # Seconds between checks for a data sync that needs a network rebuild; 0 turns the watcher off.
    network_watch_s: float = field(default_factory=lambda: float(_env("RR_NETWORK_WATCH_S", "300")))
    network_lock_path: str = field(default_factory=lambda: _env("RR_NETWORK_LOCK", "/tmp/rinf-routing-network.lock"))
    # Fixed costs of a handover in km-equivalent: planning weights, not timetable times (ADR 0015).
    cost_traction_change_km: float = field(default_factory=lambda: float(_env("RR_COST_TRACTION_CHANGE_KM", "50")))
    cost_transloading_km: float = field(default_factory=lambda: float(_env("RR_COST_TRANSLOADING_KM", "300")))
    cost_change_of_trains_km: float = field(default_factory=lambda: float(_env("RR_COST_CHANGE_OF_TRAINS_KM", "20")))
    # Handover candidates for staged journeys lie within this distance of the tier-5 route (ADR 0015).
    handover_corridor_km: float = field(default_factory=lambda: float(_env("RR_HANDOVER_CORRIDOR_KM", "200")))
    # Trains of a journey request that each get their own full tiered search (#260); the rest are
    # reported along the main train's candidate routes only.
    max_trains_full_search: int = field(default_factory=lambda: max(1, int(_env("RR_MAX_TRAINS_FULL_SEARCH", "3"))))
    request_timeout_s: float = field(default_factory=lambda: float(_env("RR_TIMEOUT_S", "30")))
    # TripleTrail client (#289): connect timeout and the most connections open at once (per worker).
    tripletrail_connect_timeout_s: float = field(
        default_factory=lambda: float(_env("RR_TRIPLETRAIL_CONNECT_TIMEOUT_S", "5"))
    )
    tripletrail_max_connections: int = field(default_factory=lambda: int(_env("RR_TRIPLETRAIL_MAX_CONNECTIONS", "32")))
    # Limits on the public API (#289, docs/operations.md); every number is per uvicorn worker.
    max_body_bytes: int = field(default_factory=lambda: int(_env("RR_MAX_BODY_BYTES", "1000000")))
    max_cover_body_bytes: int = field(default_factory=lambda: int(_env("RR_MAX_COVER_BODY_BYTES", "16000000")))
    max_upload_body_bytes: int = field(default_factory=lambda: int(_env("RR_MAX_UPLOAD_BODY_BYTES", "6000000")))
    rate_limit_per_min: float = field(default_factory=lambda: float(_env("RR_RATE_LIMIT_PER_MIN", "0")))
    rate_limit_burst: int = field(default_factory=lambda: int(_env("RR_RATE_LIMIT_BURST", "20")))
    max_heavy_requests: int = field(default_factory=lambda: int(_env("RR_MAX_HEAVY_REQUESTS", "2")))
    heavy_wait_s: float = field(default_factory=lambda: float(_env("RR_HEAVY_WAIT_S", "10")))
    # What a limited instance offers (#361, the public demo): the defaults offer everything, and a
    # paid service lifts what a demo sets. /api/meta reports them, so the web can say why.
    limit_max_handovers: int = field(default_factory=lambda: int(_env("RR_LIMIT_MAX_HANDOVERS", "4")))
    limit_compare_trains: int = field(default_factory=lambda: int(_env("RR_LIMIT_COMPARE_TRAINS", "5")))
    drivers_enabled: bool = field(default_factory=lambda: _flag("RR_DRIVERS", "1"))
    exports_enabled: bool = field(default_factory=lambda: _flag("RR_EXPORTS", "1"))
    # A public demo instance (#411): the web shows a notice; /api/meta says so.
    demo: bool = field(default_factory=lambda: _env("RR_DEMO", "0").strip().lower() in ("1", "true", "yes", "on"))
    # Warm-up (#394): journeys each worker plans before it takes requests and after each network
    # build; a missing file or a timeout of 0 turns it off.
    warmup_path: str = field(default_factory=lambda: _env("RR_WARMUP_PATH", "/app/data/warmup.json"))
    warmup_timeout_s: float = field(default_factory=lambda: float(_env("RR_WARMUP_TIMEOUT_S", "120")))

    def routebook_url(self, env: str) -> str | None:
        """RINF Routebook's base URL (RR_ROUTEBOOK_URL), for the plan detail's "Open in Routebook"
        link (rinf-routebook#55); RR_ROUTEBOOK_URL_<ENV> overrides it for one environment. None
        when unset or empty, or when not http(s), since the browser puts it in an href."""
        url = os.environ.get(f"RR_ROUTEBOOK_URL_{env.upper()}")
        url = (url if url is not None else _env("RR_ROUTEBOOK_URL", "")).strip()
        return url if url.lower().startswith(("http://", "https://")) else None

    def describe_url(self, env: str) -> str | None:
        """RINF Describe's base URL for an environment (RR_DESCRIBE_URL_PROD, RR_DESCRIBE_URL_UAT);
        None when unset or empty."""
        return _env(f"RR_DESCRIBE_URL_{env.upper()}", "").strip() or None


def get_settings() -> Settings:
    return Settings()
