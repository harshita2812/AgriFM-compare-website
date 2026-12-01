# Latest Real Baseline Run

## Run

- Run ID: `0fd2496d-1b40-44fa-a206-c9bd26d3c5ba`
- Benchmark: `agrifieldnet-13-class-spectral-pixel-baseline`
- Git revision: `c8a2917e4463dea2afe61c8a0d046b55630cb5d6`
- Started: `2026-12-01T17:42:44.125462+00:00`
- Duration: `21176.705 ms`
- Seed: 42
- Estimator count: 10
- Tiles: 3
- Max pixels per tile: 100

## Data

AgriFieldNet Competition v1.0, CC-BY-4.0. Selected bands: B02, B03, B04, B05, B06, B07, B08, B8A, B11, and B12.

## Split

Global field-ID holdout. 10 sampled training fields and 2 sampled test fields. Train/test field-ID overlap: 0.

## Metrics

- Overall accuracy: `0.19718309859154928`
- Macro F1: `0.16470588235294117`
- Weighted F1: `0.06495443247721623`
- mIoU: `0.09859154929577464`
- Test pixels: 71

## Artifacts

- Joblib: `D:\AgriFM-assets\evaluations\smoke-v2\agrifieldnet_spectral_rf.joblib`
- Artifact SHA-256: `7466421b7ce992e0ec7e1b90c11bdcd4b983217e77ea095c836b2122809ec395`
- Predictions SHA-256: `2b28e94014403c3c144903f2a83edea24773088a33af687c221b3d6de8daa28c`
- Split SHA-256: `ac84d69ab798aa738f8e56e7ba061c0141e358de5315b8d7815e03a93c310e92`

## Limitation

This is a tiny 3-tile smoke run and must not be presented as a publication-quality or regional-generalization result.
