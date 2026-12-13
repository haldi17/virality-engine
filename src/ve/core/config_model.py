"""Typed config. Source of truth for config shape; schemas/config.schema.json is generated
from it (`ve config schema --write`) and a test keeps them equal.

Every model forbids unknown keys so a typo fails loudly instead of being ignored.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Platform = Literal["yt_long", "yt_short", "ig_reel"]
GateMode = Literal["hard", "soft", "off"]
Backend = Literal["queue", "claude_cli", "anthropic_api", "replay"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BaselineCfg(Strict):
    outlier_multiple: float = Field(3.0, gt=1, description="hit = >= this x format median")
    median_window_posts: int = Field(30, ge=5)
    freeze_baseline_on_join: bool = True
    yt_short_views_metric: Literal["engaged_views", "views"] = "engaged_views"
    floor_metric: str = Field("p10_views", pattern=r"^p\d{1,2}_views$")


class ChannelAgeThresholds(Strict):
    new_below: int = Field(5, ge=1)
    established_above: int = Field(10, ge=1)


class BriefCfg(Strict):
    required_fields: list[str] = ["goal", "audience", "language", "platforms", "resources"]
    channel_age_thresholds: ChannelAgeThresholds = ChannelAgeThresholds()


class ResearchChannels(Strict):
    niche: int = Field(12, ge=0)
    adjacent: int = Field(6, ge=0)
    masters: int = Field(3, ge=0)


class ResearchCfg(Strict):
    lookback_years: float = Field(2, gt=0)
    channels: ResearchChannels = ResearchChannels()
    outliers_per_channel: int = Field(5, ge=1)
    failed_twins_per_outlier: int = Field(2, ge=0)
    twin_similarity_min: float = Field(0.75, ge=0, le=1)
    sources: list[str] = ["yt_data_api", "ig_business_discovery"]
    flag_paid_views: bool = True
    search_queries: int = Field(16, ge=1, le=50, description="YouTube searches (100 quota units each)")
    results_per_query: int = Field(25, ge=1, le=50)
    candidate_channels_max: int = Field(60, ge=1)
    min_channel_videos: int = Field(20, ge=5, description="channels with fewer uploads are skipped")
    videos_per_channel: int = Field(100, ge=10, le=500)
    channels_per_filter_task: int = Field(10, ge=1)
    max_outliers: int = Field(60, ge=1, description="outliers sent to DNA breakdown")
    twin_window_days: int = Field(120, ge=1)
    short_max_s: int = Field(180, ge=60, description="YouTube Shorts can be up to 3 minutes")
    min_video_age_days: int = Field(7, ge=0, description="younger videos' views haven't settled")
    match_language: bool = Field(True, description="skip videos (and channels) whose spoken language "
                                 "is known and is not the brief's language")
    skip_paid_promotion: bool = Field(True, description="creator-declared paid promotions can't be "
                                      "outliers: their views may be bought")


class Mix(Strict):
    internal: float = Field(ge=0, le=1)
    external: float = Field(ge=0, le=1)
    experiment: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _sums_to_one(self) -> Mix:
        total = self.internal + self.external + self.experiment
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"mix must sum to 1.0, got {total}")
        return self


class MixByAge(Strict):
    new: Mix = Mix(internal=0.0, external=1.0, experiment=0.0)
    early: Mix = Mix(internal=0.3, external=0.6, experiment=0.1)
    established: Mix = Mix(internal=0.4, external=0.4, experiment=0.2)


class Generators(Strict):
    remake: float = Field(1.0, ge=0)
    adapt: float = Field(1.0, ge=0)
    recombine: float = Field(1.0, ge=0)
    raise_ceiling: float = Field(1.0, ge=0)
    crossover: float = Field(0.5, ge=0)


class DnaCfg(Strict):
    outliers_per_task: int = Field(4, ge=1, le=10)
    thumbnails: bool = True
    families_max: int = Field(10, ge=2)


class IdeasCfg(Strict):
    total_generated: int = Field(300, ge=1)
    pools: int = Field(6, ge=1)
    personas: list[str] = [
        "skeptical_strategist", "niche_superfan", "casual_scroller",
        "documentary_producer", "comedian", "data_journalist",
    ]
    step_by_step_reasoning: bool = True
    per_task: int = Field(25, ge=1, le=60, description="ideas asked for in one generation task")
    models: list[str] = ["ideas_primary"]
    generators: Generators = Generators()
    must_cite_outlier: bool = True
    mix_by_channel_age: MixByAge = MixByAge()


class DedupeCfg(Strict):
    method: Literal["lexical", "embedding"] = "lexical"   # embedding once D4 is decided
    similarity_max: float = Field(0.86, ge=0, le=1, description="embedding cosine")
    lexical_max: float = Field(0.55, ge=0, le=1, description="TF-IDF cosine on logline+title")
    saturation_check: bool = True


class Gates(Strict):
    logline_one_line: GateMode = "hard"
    glance_one_second: GateMode = "hard"
    thumbnailable: GateMode = "hard"
    new_viewer_ok: GateMode = "hard"
    promise_deliverable: GateMode = "hard"
    feasible_with_resources: GateMode = "hard"
    not_saturated: GateMode = "soft"
    not_known_trivia: GateMode = "soft"


class KillCfg(Strict):
    audience_overlap_min: float = Field(0.50, ge=0, le=1)
    gates: Gates = Gates()
    soft_penalty: float = Field(0.15, ge=0, le=1)
    survivors: int = Field(30, ge=1)
    ideas_per_task: int = Field(10, ge=1, le=30)
    logline_max_words: int = Field(30, ge=5)


class StackerWeights(Strict):
    pairwise: float = Field(0.4, ge=0)
    dna_similarity: float = Field(0.3, ge=0)
    base_rate: float = Field(0.3, ge=0)


class Slate(Strict):
    ideas: int = Field(5, ge=1)
    show_killed: bool = True
    diversity_floor: str = "1_per_family"


class RankingCfg(Strict):
    strategy: str = Field("ensemble_pairwise@1", pattern=r"^[a-z_]+@\d+$")
    judges: int = Field(3, ge=1)
    swap_order: bool = True
    rubric_shuffles: int = Field(2, ge=0)
    hypothesis_first: bool = True
    stacker_weights: StackerWeights = StackerWeights()
    sampler: Literal["thompson", "greedy"] = "thompson"
    pairs_per_idea: int = Field(4, ge=1, description="opponents per idea in the pairwise tournament")
    pairs_per_task: int = Field(5, ge=1, le=20)
    slate: Slate = Slate()


class PackagingCfg(Strict):
    titles: int = Field(12, ge=1)
    covers_generated: int = Field(8, ge=0)
    show: int = Field(3, ge=1)
    judge: str = "vision_ensemble@1"
    image_provider: str | None = None


class PretestCfg(Strict):
    enabled: bool = False
    methods: list[Literal["ig_trial_reel", "paid_micro_test", "yt_test_compare"]] = [
        "ig_trial_reel", "paid_micro_test",
    ]
    budget_per_idea_usd: float = Field(20, ge=0)
    allocation: str = "llm_prior_bandit@1"


class ScriptsCfg(Strict):
    frameworks: list[str] = ["outlier_mirror", "man_in_hole", "hook_ending_first", "challenge_stakes"]
    show: int = Field(3, ge=1)
    judge: str = "viral_score_blind@2"
    ship_bar: float = Field(65, ge=0, le=100)
    idea_min: float = Field(8, ge=0, le=14)
    max_rewrites: int = Field(2, ge=0)
    critic_panel: list[str] = ["core", "casual", "new", "sound_off"]


class CutReviewCfg(Strict):
    enabled: bool = True
    frames_per_second: float = Field(2, gt=0)
    checks: list[str] = ["first_3s_sound_off", "captions_readable", "safe_zones", "slow_spots", "promise_paid"]


class FlightCfg(Strict):
    snapshots: list[Literal["1h", "24h", "72h", "7d", "14d"]] = ["1h", "24h", "72h", "7d", "14d"]
    act_only_vs_prediction: bool = True


class LearnCfg(Strict):
    prior: Literal["hierarchical_beta"] = "hierarchical_beta"
    prior_strength: float = Field(10, gt=0)
    demote_after_flops: int = Field(3, ge=1)
    ranker_min_labels: int = Field(2000, ge=1)
    pool_across_tenants: bool = False


class RoleModel(Strict):
    model: str | None
    effort: Effort = "medium"
    max_tokens: int = Field(16000, ge=256)


class BudgetCfg(Strict):
    max_usd_per_run: float = Field(15, ge=0, description="counted at API list price, any backend")
    max_usd_per_stage: dict[str, float] = {}


class Promotion(Strict):
    min_ci_low: float = 0.0
    max_cost_ratio: float = Field(1.5, gt=0)


class LabCfg(Strict):
    test_set_version: str | None = None
    bootstrap_samples: int = Field(2000, ge=100)
    seeds: int = Field(3, ge=1)
    use_batches: bool = True
    promotion: Promotion = Promotion()


class CliCfg(Strict):
    binary: str = "claude"
    max_parallel: int = Field(2, ge=1, le=16)
    timeout_s: float = Field(600, gt=0)


class QueueCfg(Strict):
    lease_s: float = Field(900, gt=0, description="a claimed task returns to the queue after this")
    wait_s: float = Field(0, ge=0, description="how long a stage waits for answers; 0 = enqueue and pause")
    poll_s: float = Field(2.0, gt=0)


class ApiCfg(Strict):
    fallbacks: bool = True


class StoreCfg(Strict):
    path: str = "data/ve.sqlite"


class WebCfg(Strict):
    host: str = "127.0.0.1"
    port: int = Field(8765, ge=1, le=65535)


class Price(Strict):
    input: float = Field(ge=0, description="USD per 1M input tokens")
    output: float = Field(ge=0)
    cache_read: float = Field(ge=0)
    cache_write: float = Field(ge=0)


class AiCfg(Strict):
    backend: Backend = "queue"
    role_backends: dict[str, Backend] = {}
    repair_retries: int = Field(1, ge=0, le=3)
    cache: bool = True
    queue: QueueCfg = QueueCfg()
    cli: CliCfg = CliCfg()
    api: ApiCfg = ApiCfg()
    replay_dir: str = "fixtures/ai"
    prices: dict[str, Price] = {}


class Config(Strict):
    config_version: str
    platforms: list[Platform] = ["yt_long", "yt_short", "ig_reel"]
    baseline: BaselineCfg = BaselineCfg()
    brief: BriefCfg = BriefCfg()
    research: ResearchCfg = ResearchCfg()
    dna: DnaCfg = DnaCfg()
    ideas: IdeasCfg = IdeasCfg()
    dedupe: DedupeCfg = DedupeCfg()
    kill: KillCfg = KillCfg()
    ranking: RankingCfg = RankingCfg()
    packaging: PackagingCfg = PackagingCfg()
    pretest: PretestCfg = PretestCfg()
    scripts: ScriptsCfg = ScriptsCfg()
    cut_review: CutReviewCfg = CutReviewCfg()
    flight: FlightCfg = FlightCfg()
    learn: LearnCfg = LearnCfg()
    models: dict[str, RoleModel] = {}
    budget: BudgetCfg = BudgetCfg()
    lab: LabCfg = LabCfg()
    ai: AiCfg = AiCfg()
    store: StoreCfg = StoreCfg()
    web: WebCfg = WebCfg()


def config_json_schema() -> dict:
    """The published schemas/config.schema.json (draft 2020-12, with an $id like the others)."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "ve/config.schema.json",
        **Config.model_json_schema(),
    }
