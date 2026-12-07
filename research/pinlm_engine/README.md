# PINLM Engine
### LightFM + Ontology 추천 엔진 고도화 · 공통 Top-K 평가

박현식이 PINLM 팀 프로젝트에서 수행한 **추천 엔진 고도화와 평가 설계·구현**을 확인할 수 있는 연구 코드입니다.
팀의 기존 LightFM·온톨로지 자산을 계승하고, 후보 탐색과 순서 결정의 역할을 나누어 개선했습니다.
LightFM 라이브러리 자체나 팀 서비스 전체를 단독 개발했다는 의미는 아닙니다.

최소 코드 공개용 브랜치입니다. 운영 백엔드의 기본 추천 엔진을 바꾸지 않으며,
데이터·학습 가중치·영화 메타데이터·사용자 기록은 배포하지 않습니다.

## 직접 수행한 작업

| 과제 | 구현·검증 내용 | 코드 |
|---|---|---|
| 공정한 엔진 비교 | 영화 ID·행동 매핑, 시간순 80/20, TRAIN-only warm catalog, 기소비 제외, 공통 Top-K 지표 | [평가](evaluation_v2/portable.py), [지표](evaluation_v2/metrics.py) |
| LightFM 기본 성능 개선 | actor 특징, Saved/Pinned 차등 학습 가중치, family-mass 정규화, 학습 설정 검증 | [LightFM core](pinlm_engine/lightfm_core.py) |
| 후보 탐색·순서 결정 분리 | Retrieval → Top-50 Ordering LightFM, rank-percentile 보정과 사용자별 adaptive fusion | [Hybrid logic](pinlm_engine/advanced_hybrid.py) |
| 온톨로지 순위 손상 완화 | 의미 증거 기반 제한적 pairwise 교환, theme 양성 보정, 상위 순위 보호 | [Safe reranker](pinlm_engine/safe_reranker.py), [추론](pinlm_engine/engine.py) |
| 실험 신뢰성 확보 | TRAIN 내부 chronological folds, feature/layer ablation, 다중 seed, paired bootstrap으로 후보 검증 | [고정 설정](config/exp244.json), 아래 평가 범위 |

전체 실험 탐색 러너와 per-user 기록은 최소 공개 범위에서 제외했습니다.
성능표는 당시 저장된 결과의 집계이며 공개 준비 중 다시 평가해 만든 수치가 아닙니다.

## 추천 흐름

```text
TRAIN 이력 + 공통 warm catalog
 → identity / genre / actor LightFM: 전체 후보 scoring
 → Top-50 shortlist
 → identity / genre / actor / theme LightFM: ordering
 → rank-percentile calibration + TRAIN-history adaptive fusion
 → conservative pairwise ontology correction
 → theme-positive safe correction + 상위 rank 보호
 → Top-10
```

두 학습 모델 모두 LightFM WARP입니다. implicit/ALS나 다른 엔진 점수를 결합하지 않습니다.
온톨로지는 제한된 후보의 순위를 보정합니다.

| 설정 | Retrieval | Ordering |
|---|---|---|
| components / epochs | 96 / 40 | 96 / 40 |
| learning rate / seed | 0.05 / 42 | 0.05 / 42 |
| 특징 | identity + genre + actor | identity + genre + actor + theme |
| Pinned / Saved 가중치 | 2 / 4 | 1 / 3 |
| 정규화 | LightFM 기본 | identity·family mass 제어 |

정확한 설정: [exp244.json](config/exp244.json).
공개 이름은 **PINLM Engine**, 개발 이력 식별자는 **V9 exp-244**입니다.

## 동일 조건에서 저장된 성능 비교

| 모델 | NDCG@10 | Recall@10 | HitRate@10 |
|---|---:|---:|---:|
| 단일 LightFM — WARP, identity + genre | 0.0986371 | 0.0461485 | 0.544 |
| 단일 implicit — ALS | 0.1142248 | 0.0559542 | 0.622 |
| **PINLM Engine — LightFM + Ontology** | **0.1164173** | **0.0567453** | **0.668** |

| 기준 | NDCG 상대 개선 | Recall 상대 개선 | HitRate 상대 개선 |
|---|---:|---:|---:|
| 단일 LightFM 대비 | +18.0% | +23.0% | +22.8% |
| 단일 implicit 대비 | +1.92% | +1.41% | +7.40% |

[집계 원본·출처 SHA-256·정확한 상대 개선율](results/comparison.json) /
[exp-244 집계·당시 실행시간](results/historical-official-aggregate.json)

### 평가 조건과 해석 범위

- MovieLens-20M, 고정 500명, 사용자별 시간순 TRAIN 80% / TEST 20%.
- 전체 TRAIN에서 rating ≥3.5가 한 번 이상 있는 6,436개 영화가 common warm catalog.
- 사용자별 모든 TRAIN-seen 영화를 제외한 전체 후보를 직접 scoring.
- TEST positive 목록을 후보로 미리 전달하지 않음. TEST는 최종 지표 계산에만 사용.
- Saved(5.0)=relevance 2, Pinned(3.5–4.5)=1; DCG gain은 `2^relevance - 1`.
- warm catalog에 속한 TEST positive만 정답으로 사용. eligible positive 없는 사용자는 지표에서 제외하고 coverage·제외 수 기록.
- 세 지표는 사용자별 macro 평균이며 임의의 final score로 합산하지 않음.

**개발 과정에서 확인한 기존 고정 코호트의 diagnostic 결과**입니다.
새로운 blind confirmatory test, 전체 서비스 사용자 일반화 또는 온라인 A/B 결과를 뜻하지 않습니다.
implicit 대비 세 지표 +10% 목표를 달성했다고 주장하지 않습니다.
다른 엔진은 이번 패키지에 포함하지 않고 저장된 집계로 비교합니다.

## 구조와 실행

```text
pinlm_engine/       학습·추론, fusion, profile/ontology, safe reranking
evaluation_v2/      기존 metric/schema/protocol/io + DB-free 평가 연결부
config/            선택된 실험의 고정 설정
results/           사용자별 데이터를 제외한 집계
tests/             합성 입력 검증
SOURCE_PROVENANCE.json
```

기존 구현에서 이름·import 경로를 정리하고 DB 쿼리 없이 계산 가능한 V3 profile/ontology 함수를 추출했습니다.
metric/schema/protocol/io는 기존 구현 그대로입니다.
다른 엔진의 ranking도 공통 평가 함수에 연결할 수 있지만 다른 엔진 어댑터는 포함하지 않습니다.

Python 3.11 권장. 아래 검증은 실제 영화·사용자 데이터가 없는 합성 입력만 사용합니다.

```bash
git clone --branch pinlm_engine --single-branch https://github.com/SSAG-amja/VIDEO_BACK.git
cd VIDEO_BACK/research/pinlm_engine
python -m pip install numpy scipy
python -m unittest discover -s tests -v
```

실제 학습에는 별도 환경에서 `requirements.txt`를 설치하세요.
LightFM 1.17 native 빌드는 환경에 따라 C compiler/OpenMP가 필요합니다. 원본 학습 환경은 Python 3.11/Linux입니다.
이용 권한을 확보한 데이터·메타데이터와 동일 artifact를 준비한 경우:

```bash
python -m evaluation_v2.run --artifacts /path/to/artifacts --metadata /path/to/metadata.json --output /path/to/new-result.json
```

입력 계약: [INPUTS.md](INPUTS.md). 외부 DB에 접속하지 않고 TRAIN만 학습에 전달하며 결과 파일을 덮어쓰지 않습니다.
위 명령은 실제 두 모델 학습·평가를 수행하므로 단순 import 확인용이 아닙니다.

### 검증 범위

합성 지표 계산, TRAIN-only 입력 경계, profile·fusion·reranking 실행을 확인했습니다.
독립 패키지로 500명 평가를 재실행하거나 새로운 성능 수치를 만들지는 않았습니다.
기존 점수는 당시 구현·데이터 snapshot의 검증 결과이며, DB-free 실행의 전체 코호트 수치 일치까지 확인했다고 주장하지 않습니다.
공식 실행 당시 fitted 모델은 저장되지 않았습니다. 이후 서비스 재학습 모델은 다른 metadata snapshot을 사용하므로 그 가중치에 위 점수를 붙이지 않습니다.

## 공개 범위·출처

추가된 연구 폴더에는 MovieLens 원본/부분집합, TMDB metadata export, 모델 가중치, DB 덤프,
환경변수, per-user 정답·추천 기록이 없습니다. 운영 backend의 기존 파일은 이 연구 폴더와 별개입니다.
LightFM은 Apache-2.0이며 [라이선스 사본](licenses/LightFM-1.17-Apache-2.0.txt)을 보존했습니다.
이 사실이 PINLM 팀 코드나 데이터 전체에 Apache 라이선스를 부여하지는 않습니다.
별도 명시가 없는 팀 코드에 새로운 재사용 라이선스를 임의로 부여하지 않았습니다.

- LightFM: Maciej Kula, *Metadata Embeddings for User and Item Cold-start Recommendations* (2015).
- MovieLens: Harper & Konstan (2015), https://doi.org/10.1145/2827872.
- 기존 실험의 영화 메타데이터: TMDB. 학습·가중치·데이터 공개는 별도 이용 조건 검토 대상.
- [자료별 라이선스 검토](LICENSE_REVIEW.md), [원본 코드 출처·해시](SOURCE_PROVENANCE.json).
