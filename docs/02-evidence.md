# 02 · Evidence: what the design may rely on

Checked 2026-12-12 against primary sources (papers, official Meta/Google pages, real channel
data). Full 48-row ledger with filters: design page → "Evidence ledger".

Verdicts: **Verified** (checked at the source) · **Partly** · **Self-reported** (only the
person's own word) · **Not verified** · **Wrong, corrected**.

## A. Verified facts the code may depend on

### Prediction and AI judging
| Fact | Source | Design consequence |
|---|---|---|
| On 17,681 Upworthy headline A/B tests, prompted GPT-4 picked the best headline 38–40% (random 33%); OpenAI embeddings ~46%; LoRA-fine-tuned Llama-3-8B ~47%; surveyed humans no better than random | Ye, Yoganarasimhan, Zheng, *LOLA*, arXiv 2406.02611 v3 (Marketing Science 2025 listing) | AI scores are priors; human picks get tested too |
| LLM prior + UCB bandit (LOLA) beat standard A/B by 8–9% and UCB by 6–7% at short horizons; beat pure LLM by 4–5% at longer horizons | same | Pretest stage uses LLM-prior bandit allocation |
| On 13,639 trending YouTube videos, popularity-class prediction: supervised NN 80%, LLM (VLM frame descriptions → text) 82%, combined 85.5% | Kayal, Mettes, Dehmamy, Park, ACL Findings 2025 | Hybrid stacker. NOTE: all videos were already trending; hit-vs-flop is untested → lab B1 must test it |
| Best ex-ante models explain < half of cascade-size variance; bounds remain with unlimited data | Martin, Hofman, Sharma, Anderson, Watts, WWW 2016 | Output ranges, never forecasts |
| Cascade growth becomes more predictable as early reshares are observed | Cheng, Adamic, Dow, Kleinberg, Leskovec 2014 | Invest in early tracking (S17) |
| "The best songs rarely did poorly, and the worst rarely did well, but any other result was possible" (14,341 participants, 48 songs) | Salganik, Dodds, Watts, Science 2006 | Measure hit-rate over batches |
| Majority voting accounts for most gains attributed to multi-agent debate | Choi, Zhu, Li, NeurIPS 2025 | Ensemble vote is default; debate is only a lab challenger |
| LLM creative responses are far more alike than human ones, across models | Wenger, Kenett 2025 (preprint) | Diversity must be engineered |
| Persona modifiers + chain-of-thought together gave the most idea diversity (beating humans) | Deng, Brucks, Toubia 2026 (preprint) | Idea pools vary persona + step-by-step reasoning |
| LLM judges show position bias (pairwise, listwise); rubric scoring also does; a few random rubric-order permutations reduce it | Shi et al., AACL 2025; Xu et al., EMNLP Findings 2026 | Both orders; shuffled rubric; several judges |
| GPT-3 conditioned on real backstories emulated many subgroups' survey distributions | Argyle et al., Political Analysis 2023 | Simulated viewers are not useless, but… |
| Six LLMs fail to stand in for individual respondents | Kumagae, Kaneko 2026 (preprint, Partly) | …they are fault-finders only until the lab shows they predict |

### Platforms (official pages)
| Fact | Source |
|---|---|
| Trial Reels: shown to non-followers first; not on grid/Reels tab; metrics ~24h after posting; auto-shared to followers if views in first 72h are good; some followers may still see via DMs/audio pages | Meta newsroom, 10 Dec 2024 |
| Reels insights: views, reach, likes, comments, shares, saved, total_interactions, ig_reels_avg_watch_time, reels_skip_rate (skips in first 3 s), reposts. views/total_interactions/skip rate marked "in development" | Meta Instagram Media Insights reference |
| reels_skip_rate + reposts added 3 Dec 2025; views added 21 Jan 2025 (plays, impressions deprecated) | Meta Instagram changelog |
| Business Discovery returns other Business/Creator accounts' media like_count, comments_count, view_count (Reels). view_count includes **paid + organic**; since Apr 2026 includes Facebook views for crossposted video | Meta Business Discovery docs + changelog |
| Test & Compare: up to 3 titles/thumbnails/combos; winner = highest watch time; up to ~2 weeks; **not available for Shorts**; desktop Studio | YouTube Help 16391400 |
| Views count when playback starts (all formats incl. Shorts); YPP uses "engaged views"; public counts include co-views from Nov 2026 | YouTube Help 2991785 / 9313698 |
| Non-authorized API data (incl. statistics): store ≤ 30 days. Authorized analytics may be kept longer with 30-day authorization re-checks | YouTube API Developer Policies III.E.4 |
| **API data may not be aggregated across channels except those under the same content owner**; derived metrics need disclosure | YouTube API Developer Policies |
| Analytics API: metric `audienceWatchRatio` by dimension `elapsedVideoTimeRatio`; per-video retention report | YouTube Analytics API docs |

### Channel data checks (public view counts, read once for verification)
| Claim (Paddy's playbook) | Checked result |
|---|---|
| Forrest Galante averaged 20–30K in 2023, then grew | Verified: mid-2023 medians 22–26K; 2025–26 medians 1.6–2.5M |
| Jesser CCN example 400K / ~1M / 14M | Verified: 414K / 854K / 15.1M |
| Red Bull ~400K → 9M average | Numbers hold (2021–22 median 0.41M; newest-30 mean 9.9M, median 3.7M); Red Bull also cut uploads to ~11/yr; causation unverifiable |
| Noah Kagan "Asking Millionaires…" ~5M | 4.96M verified; uploaded Nov **2021** (not 2022); his prior average not confirmable |

## B. Hypotheses (implement as config settings the lab tests, never as truth)

Self-reported by practitioners, plausible, not causally tested:
- Outlier = 3–4× channel average; 500→50→5 funnel; CCN (core/casual/new); 80% audience
  overlap; ~20% innovation; glance/one-second test; thumbnail-ability kills ~2/3 of ideas;
  "title+thumbnail = 50% of the result" (Paddy Galloway, Virality Playbook).
- Hook and ending written first; foreshadowing in the hook (Jenny Hoyos; "ending first" NOT
  found in her own words; she also said retention matters less than people think).
- CTR + AVD + AVP as the production trinity; first minute critical (leaked MrBeast guide,
  authenticated via former staff per Business Insider, not official).
- Instagram top signals watch time, likes/reach, sends/reach (Mosseri 2025 videos; only
  consistent secondary reports reached).
- "Writing a hypothesis first improves AI prediction" (Kayal: strategy exists, effect size
  not verified).
- Simulated viewer panels predict anything (not shown).

## C. Wrong claims — do not reintroduce

- "Prompted AI reaches ~65% on headline tests" → wrong; use 38–40% vs 33% random.
- "Higher temperature barely helps; parallel prompt pools give most diversity" → not in the
  cited paper. Also: current Claude models reject `temperature`/`top_p`/`top_k` anyway.
- "Saves unavailable via Business Discovery" → not stated by Meta.
- Huang et al. 2023 as evidence that debate < voting → abstract doesn't support it.
- "Simulated people miss subgroups" → Argyle 2023 shows subgroup emulation can work.

## D. Not verified (don't use)

Paddy: Canadian "Can I cook in your kitchen?" 9M; OpenAI paid ~$100M for TBPN (price
undisclosed; FT source: "low hundreds of millions"); TBPN 2,000 views/episode; "most-watched
wildlife channel"; 700M monthly views and 10B+ (self-reported).
