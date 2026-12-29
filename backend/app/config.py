from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./private_fund_manager.db"
    cookie_secure: bool = False
    session_ttl_hours: int = 8
    app_env: str = "development"
    # Quant engine is opt-in. QUANT_ENABLED=false (default) makes every
    # /api/v1/quant/* endpoint answer 404; workers are internal-only.
    quant_enabled: bool = False
    quant_qlib_worker_url: str = "http://qlib-worker:8080/infer"
    quant_chronos_worker_url: str = "http://chronos-worker:8080/infer"
    quant_worker_timeout_seconds: float = 300.0
    quant_job_stale_seconds: int = 900
    quant_scheduler_poll_seconds: float = 5.0
    # Quant Lab 2.0 (S01 data center): independent of QUANT_ENABLED, all off.
    quant2_enabled: bool = False
    quant2_scheduler_enabled: bool = False
    akshare_enabled: bool = False
    tushare_enabled: bool = False
    tushare_token: str = ""
    quant2_request_interval_seconds: float = 1.0
    quant2_max_retries: int = 3
    # S01.1-04 NAV batch collection: conservative caps (AKShare upstream is
    # rate-limited; never fetch all ~30k funds' history at once).
    quant2_nav_batch_size: int = 20
    quant2_nav_daily_limit: int = 200
    # Stale running-lock recovery: a same-job_type run still "running"
    # after this many seconds is presumed dead (crashed/killed worker)
    # and is marked failed/stale_lock_recovered so the queue can move.
    # Fresh locks still raise SyncLocked. <=0 disables recovery
    # (fail-closed: never steal a lock).
    quant2_sync_stale_lock_seconds: int = 1800
    # S02.3 financial data & news center: independent research layer, all
    # default off. News sentiment never feeds formal scoring/signals.
    news_enabled: bool = False
    news_scheduler_enabled: bool = False
    finnhub_enabled: bool = False
    news_llm_enabled: bool = False
    finnhub_api_key: str = ""
    newsapi_api_key: str = ""
    newsdata_api_key: str = ""
    rsshub_base_url: str = "https://rsshub.app"
    news_request_interval_seconds: float = 2.0
    news_max_items_per_run: int = 200
    # S02.3-E01 collection reliability (bounded; never infinite retry)
    news_provider_min_interval_seconds: float = 5.0
    news_provider_concurrency: int = 1
    news_max_retries: int = 3
    news_retry_base_seconds: float = 2.0
    news_retry_max_seconds: float = 120.0
    news_429_cooldown_seconds: float = 900.0
    # S02.3-E02: published->fetched lag beyond this = historical backfill
    news_realtime_max_lag_hours: float = 72.0
    # R4-03: comma-separated usernames allowed to review official
    # calendar announcements. Empty (default) = nobody may verify:
    # fail-closed, ordinary login never upgrades data to official.
    calendar_reviewer_usernames: str = ""
    # D02-B05 cross-source governance: independent switch, default off.
    # Writes/tasks additionally require an operator username allowlist
    # (empty = nobody, fail-closed) plus login + CSRF.
    quant2_cross_source_enabled: bool = False
    # S09 simulated ledger: independent switch, default off. Simulated
    # accounts/orders live in sim_* tables, physically isolated from
    # real holdings; no live trading interface exists.
    quant2_sim_enabled: bool = False
    cross_source_operator_usernames: str = ""
    # D02-B06 quality governance: default off, operator allowlist fail-closed.
    quant2_quality_enabled: bool = False
    quality_operator_usernames: str = ""
    # C04 first-observation registry wiring: default off. When on, every
    # successful collection write registers what was seen (server clock,
    # no backfill) in a separate transaction after the collection commit;
    # registration failure never rolls back collected data.
    quant2_observation_enabled: bool = False
    # S03 capital allocation engine: default off, computation only,
    # never places orders or touches holdings.
    quant2_allocation_enabled: bool = False
    # S04 return scenario simulation: default off, joint bootstrap
    # over caller-supplied history, never a return promise.
    quant2_simulation_enabled: bool = False
    # S07 conditional recommendations: default off, pure computation,
    # requires user confirmation, no trading interface exists.
    quant2_recommendation_enabled: bool = False
    # C05 ETF tracking mapping census / premium scan: default off.
    # Mapping evidence itself lives in B02 tables; IOPV stays BLOCKED
    # (no governed intraday source) regardless of this switch.
    quant2_etf_tracking_enabled: bool = False
    # C07 industry classification / historical constituents: default
    # off. No evidence = UNKNOWN; current snapshots never backfill
    # history regardless of this switch.
    quant2_industry_enabled: bool = False
    # C08 commodity contract / rollover governance: default off.
    # No registered contract = MISSING; rollover without evidence
    # stays BLOCKED regardless of this switch.
    quant2_commodity_enabled: bool = False
    # S10 system-level acceptance verdict: default off, read-only.
    quant2_system_acceptance_enabled: bool = False
    # C06 corporate-action official-original evidence binding:
    # default off. Registration/review never grants admission
    # (admissible stays false) regardless of this switch.
    quant2_corp_action_evidence_enabled: bool = False
    # C06 reviewers: comma-separated usernames allowed to review
    # evidence bindings (must also differ from the submitter).
    # Empty (default) = nobody may review: fail-closed.
    corp_action_reviewer_usernames: str = ""
    # C09 coverage-expansion planning: default off. Planning only --
    # creating a sample plan never authorises collection (the first
    # real NAV sync scope still needs owner approval) and never
    # grants formal-research eligibility, regardless of this switch.
    quant2_coverage_expansion_enabled: bool = False
    # C10 calendar transcription-evidence intake: default off.
    # Intake is read-only census of pending-admission transcriptions;
    # it never admits, verifies, or upgrades evidence regardless.
    quant2_calendar_evidence_intake_enabled: bool = False
    # Product-layer real-NAV descriptive analytics (screening /
    # experimental score / allocation / simulation over stored
    # quant2_fund_nav rows): default off. EXPERIMENTAL_UNVERIFIED
    # only -- available_at stays UNKNOWN, never PIT-qualified,
    # FORMAL_RESEARCH stays BLOCKED, recommendation is always
    # NO_ACTION regardless of this switch.
    quant2_product_nav_enabled: bool = False
    # Product-layer single-fund on-demand NAV viewing ("data on
    # demand", owner simplified route 2026-12-28): default off.
    # This is the ONLY switch for the interactive AKShare fetch
    # path -- one fund per explicit user click, rate-limited,
    # in-memory only, NEVER written to quant2_fund_nav or any
    # business table, never scored, available_at stays UNKNOWN.
    # It is deliberately separate from akshare_enabled (batch /
    # sync collection) and from quant2_product_nav_enabled
    # (stored rows only): enabling it opens no collection route,
    # no batch scope and no other AKShare endpoint. Turning it
    # on in production is an owner deployment decision.
    quant2_product_nav_ondemand_enabled: bool = False


settings = Settings()
