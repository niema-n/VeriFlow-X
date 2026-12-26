| Moteur | Prétraitement | CER | WER | F1 mots | Champs justes | dont date/total/n° | Faux | Abstention | Latence méd./p95 (s) | RAM pic (Mo) | Init (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| tesseract | False | 0.174 | 0.186 | 0.963 | 0.411 | 0.383 | 0.000 | 0.589 | 0.86 / 1.68 | 356 | 0.0 |
| tesseract | True | 0.174 | 0.186 | 0.963 | 0.432 | 0.407 | 0.000 | 0.568 | 0.78 / 1.74 | 401 | 0.0 |
| tesseract-psm6 | False | 0.160 | 0.185 | 0.942 | 0.421 | 0.407 | 0.000 | 0.579 | 0.79 / 1.63 | 351 | 0.0 |
| easyocr | False | 0.323 | 0.466 | 0.861 | 0.258 | 0.198 | 0.005 | 0.737 | 15.06 / 29.03 | 4251 | 9.7 |