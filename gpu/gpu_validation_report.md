# RigCheck GPU Tier Engine — Validation Report V2

*Generated automatically by `validate_gpu_tiers.py`*

---

## 1. Dataset Health Summary

| Metric | Value |
|---|---|
| Total GPU rows | 2182 |
| Unique GPU names | 2182 |
| Duplicate rows | 0 |
| Missing VRAM | 1624/2182 (74.4%) |
| Missing Release Year | 0/2182 (0.0%) |
| Missing API Score | 1546/2182 (70.9%) |
| Missing Manufacturer | 214/2182 (9.8%) |

> **Note:** `release_year` is sourced from `GPU_benchmarks_v7.csv testDate`
> which covers 100% of rows. Any missing values are entries where the
> test date field was blank in the source.

---

## 2. Missing Data Analysis

### VRAM
- **1624/2182 (74.4%)** GPUs are missing VRAM data.
- Root cause: `All_GPUs.csv` uses a multiline CSV format that is difficult
  to parse cleanly with `pd.read_csv`. Only rows that survived parsing and
  matched on `gpu_name` received VRAM values.
- **Recommended fix:** Regex-extract GB value from the `gpu_name` string
  itself (e.g. `"GTX 1080 11GB"`) and from `All_GPUs.csv` using a custom
  multiline parser.

### Release Year
- **0/2182 (0.0%)** GPUs are missing release year.
- Most zeros come from GRID/Virtual entries which have no commercial release.

### API Score
- **1546/2182 (70.9%)** GPUs are missing a composite API score.
- `GPU_scores_graphicsAPIs.csv` only covers 1,213 GPU variants.
  Most legacy and mobile GPUs are absent.

---

## 3. Gaming vs Non-Gaming GPU Analysis

| Category | Count | Percentage |
|---|---|---|
| Estimated gaming GPUs | 1704 | 78.1% |
| Non-gaming / professional / datacenter | 478 | 21.9% |

### Non-Gaming Breakdown

| Category | Count |
|---|---|
| Professional/Quadro | 268 |
| Embedded/ISV | 81 |
| Integrated/Legacy | 70 |
| GRID/Virtual | 23 |
| Datacenter/Tesla | 17 |
| Other-Professional | 6 |
| Mobile SoC | 6 |
| Mining/Compute | 3 |
| TITAN Compute | 2 |
| Junk/Unknown | 2 |

> **Action required:** Before V2 release, apply the gaming-GPU filter
> (see `gpu_non_gaming_report.csv`) to strip non-gaming entries from
> the tier files. This will make tier percentiles more meaningful for
> RigCheck's target audience.

---

## 4. Tier Quality Assessment

### Tier Distribution

| Tier | GPU Count | % of Total |
|---|---|---|
| S | 219 | 10.0% |
| A | 436 | 20.0% |
| B | 655 | 30.0% |
| C | 546 | 25.0% |
| D | 326 | 14.9% |

### Top 10 per Tier

#### Tier S

| GPU Name | Benchmark Score | Manufacturer |
|---|---|---|
| RTX 5090 | 64000 | NVIDIA |
| RTX 5080 | 52000 | NVIDIA |
| RTX 6000 Ada | 52000 | NVIDIA |
| RTX A6000 Ada | 49500 | NVIDIA |
| RTX 5070 Ti | 46000 | NVIDIA |
| RTX A5000 Ada | 42000 | NVIDIA |
| PRO W7900 | 41000 | AMD |
| RTX 5070 | 40000 | NVIDIA |
| RTX 4090 | 39819 | NVIDIA |
| RTX 5000 Ada | 39800 | NVIDIA |

#### Tier A

| GPU Name | Benchmark Score | Manufacturer |
|---|---|---|
| R9 390 | 9008 | AMD |
| RX 580 | 8907 | AMD |
| RX 5500 | 8817 | AMD |
| R9 290X | 8794 | AMD |
| Quadro RTX 3000 with Max Q Design | 8754 | NVIDIA |
| GTX 1060 5GB | 8704 | NVIDIA |
| Arc A380 | 8700 | Intel |
| RX 480 | 8674 | AMD |
| Quadro P3200 | 8663 | NVIDIA |
| GTX 1660 Ti with Max Q Design | 8646 | NVIDIA |

#### Tier B

| GPU Name | Benchmark Score | Manufacturer |
|---|---|---|
| Vega 8 Mobile | 1438 | AMD |
| HD 8470D + HD 6670 Dual | 1436 | AMD |
| 845M | 1430 | NVIDIA |
| 550X | 1430 | AMD |
| Iris Pro Graphics 6200 | 1429 | Intel |
| HD 7560D + 7670 Dual | 1426 | AMD |
| R7 M370 | 1418 | AMD |
| GTX 660M | 1414 | NVIDIA |
| Pro WX 4170 | 1409 | AMD |
| GTX 275 | 1401 | NVIDIA |

#### Tier C

| GPU Name | Benchmark Score | Manufacturer |
|---|---|---|
| GTX 260M | 412 | NVIDIA |
| GT 420 | 411 | NVIDIA |
| HD 3850 | 410 | AMD |
| HD 7470M | 408 | AMD |
| GTS 350M | 408 | NVIDIA |
| HD 7640G + HD 7600M N HD 7600M Dual | 407 | AMD |
| FirePro M2000 | 406 | AMD |
| HD 7600G + 7500M/7600M Dual | 406 | AMD |
| E4690 | 405 | AMD |
| Quadro FX 1800 | 405 | NVIDIA |

#### Tier D

| GPU Name | Benchmark Score | Manufacturer |
|---|---|---|
| X550 | 51 | AMD |
| FirePro 2450 | 51 | AMD |
| FX Go5700 | 51 | NVIDIA |
| Mobility Radeon HD 2300 | 51 | AMD |
| 6600 LE | 51 | NVIDIA |
| MOBILITY RADEON X600 | 50 | AMD |
| Matrox G200eW WDDM 1.2 | 50 | Unknown |
| MOBILITY RADEON X600 SE | 49 | AMD |
| Quadro NVS 140M | 49 | NVIDIA |
| X1050 | 49 | AMD |

### Detected Issues

- **[ISSUE]** 29 workstation/datacenter GPUs in S-Tier:
Quadro RTX 6000 (score=19692)
Quadro RTX 8000 (score=19126)
Quadro GV100 (score=17675)
Quadro RTX 5000 (score=16260)
Tesla V100 SXM2 16GB (score=16235)
Quadro GP100 (score=16203)
Quadro P6000 (score=15811)
Quadro RTX 4000 (score=15515)
Quadro RTX 5000 (Mobile) (score=14832)
Quadro RTX 5000 with Max Q Design (score=13893)
Quadro RTX 4000 with Max Q Design (score=13622)
Tesla T10 (score=13264)
Quadro RTX 4000 (Mobile) (score=13008)
Quadro P5200 with Max Q Design (score=12323)
Quadro M6000 24GB (score=12264)
Quadro P5200 (score=12144)
Quadro P5000 (score=11976)
Quadro P4200 with Max Q Design (score=11869)
Tesla M40 24GB (score=11658)
Quadro P4000 (score=11422)
Quadro M6000 (score=11397)
Quadro RTX 3000 (score=11122)
Tesla T4 (score=11113)
Tesla M40 (score=10117)
Quadro P4200 (score=9827)
Quadro P2200 (score=9486)
Quadro M5000 (score=9262)
Quadro P3200 with Max Q Design (score=9242)
Quadro P4000 with Max Q Design (score=9083)
- **[ISSUE]** 34 pre-2010 GPUs ranked B-tier or above:
GTX 285 (score=1550, year=2009, tier=A)
FirePro 3D V8750 (score=1272, year=2009, tier=B)
Quadro FX 5800 (score=1248, year=2009, tier=B)
GTX 295 (score=1171, year=2009, tier=B)
Quadro CX (score=947, year=2009, tier=B)
Mobility Radeon HD 4850 (score=866, year=2009, tier=B)
HD 3850 X2 (score=822, year=2009, tier=B)
9800 GX2 (score=798, year=2009, tier=B)
Quadro FX 3800 (score=780, year=2009, tier=B)
9800 GTX (score=769, year=2009, tier=B)
- **[ISSUE]** 18 integrated/mobile SoCs in S/A tier:
Iris Xe (score=2782, tier=A)
UHD 770 (score=2611, tier=A)
UHD P630 (score=2541, tier=A)
Iris Pro P580 (score=2169, tier=A)
Iris Pro 580 (score=1993, tier=A)

---

## 5. Recommendations for V2 Scoring

### Current Formula (V1)
```
Tier Score = G3Dmark Benchmark Score (100%)
```

### Proposed Formula (V2)
```
Tier Score = 0.75 x normalised_benchmark
           + 0.15 x normalised_vram       (capped at 16 GB)
           + 0.10 x normalised_recency    (year 2000 baseline)
```

### Pre-conditions for V2
1. Apply gaming-GPU filter (remove non-gaming entries)
2. Impute VRAM from GPU name string before scoring
3. Store `v1_tier` alongside `v2_tier` for A/B comparison
4. Only promote V2 to production after manual spot-check of 50+ GPUs

### Risk Table

| Risk | Severity | Mitigation |
|---|---|---|
| 75% VRAM missing zeros the VRAM term for most GPUs | High | Regex-impute from name |
| Year component penalises capable older GPUs | Medium | Lower recency weight (10%) |
| Workstation GPUs inflate VRAM component | High | Pre-filter before scoring |
| Compound normalisation errors | Low | Unit-test boundary cases |

---

## 6. Files Generated by This Audit

| File | Description |
|---|---|
| `gpu_non_gaming_report.csv` | All flagged non-gaming / professional GPUs |
| `gpu_missing_vram.csv` | GPUs without VRAM data, sorted by benchmark |
| `gpu_missing_release_year.csv` | GPUs without release year |
| `gpu_validation_report.md` | This report |

---

*RigCheck GPU Tier Engine V2 — Ready for gaming-filter cleanup before CPU
tier architecture clone.*
