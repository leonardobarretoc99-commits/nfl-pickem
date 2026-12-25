# Synthetic league · fictional observations

## A · League forecasts

Only recorded forecasts with verified picks enter scoring. Three-way comparisons require all three probabilities from the same revision. Historical experiments are excluded. N/A means missing evidence, no eligible observations or an undefined denominator.

240 matched picks across 8 weeks. 0 use the recorded Legacy warm-up fallback for Pooled-history.

### A1 · Favorite share and count

MAE averages absolute errors in the league favorite percentage. Shares use the sum of favorite probabilities weighted by submission probability divided by expected submissions. Observed shares use submitted picks. Each game has equal weight. Equivalent picks average absolute share error × actual picks. Signed errors are forecast minus actual.

| Metric | Yahoo national | Legacy | Pooled-history |
| --- | --- | --- | --- |
| MAE | 15.8 pp | 14.7 pp | 13.6 pp |
| RMSE | 21.6 pp | 20.1 pp | 18.2 pp |
| Signed error | +3.6 pp | +3.4 pp | +3.4 pp |
| Equivalent picks | 0.9470 | 0.8841 | 0.8146 |
| Count log loss | 1.7128 | 1.5766 | 1.4639 |
| 90% interval coverage | 90.0% | 92.5% | 95.0% |

40 games with picks for share errors. 40 games for count scores. Counts include verified blanks as zero favorites. Central 90% intervals use the base model’s independent opponent draws conditional on archived inputs.

### A2 · Individual picks pooled across the league

| Metric | Yahoo national | Legacy | Pooled-history | Legacy gain | Pooled-history gain |
| --- | --- | --- | --- | --- | --- |
| Accuracy | 65.8% | 65.8% | 67.1% | +0.0 pp | +1.2 pp |
| Balanced accuracy | 65.6% | 65.5% | 66.4% | -0.1 pp | +0.8 pp |
| Brier | 0.2286 | 0.2225 | 0.2049 | +2.7% | +10.4% |
| Log loss | 0.6689 | 0.6407 | 0.6016 | +4.2% | +10.1% |
| ≥70% accuracy (n) | 71.7% (120) | 70.6% (102) | 81.0% (105) | N/A | N/A |

Gains compare with Yahoo national. Positive favors the model. Accuracy gains use percentage points. Brier skill and log loss improvement equal 1 − model loss / national loss. Brier averages squared probability errors. Log loss averages negative log probability of the actual side.

| Model | Class | Actual | Predicted | Precision | Recall | F1 | Balanced |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Yahoo national | Favorite | 126 | 132 | 66.7% | 69.8% | 68.2% | 65.6% |
| Yahoo national | Underdog | 114 | 108 | 64.8% | 61.4% | 63.1% | 65.6% |
| Yahoo national | Home | 124 | 108 | 69.4% | 60.5% | 64.7% | 66.0% |
| Yahoo national | Away | 116 | 132 | 62.9% | 71.6% | 66.9% | 66.0% |
| Legacy | Favorite | 126 | 138 | 65.9% | 72.2% | 68.9% | 65.5% |
| Legacy | Underdog | 114 | 102 | 65.7% | 58.8% | 62.0% | 65.5% |
| Legacy | Home | 124 | 102 | 70.6% | 58.1% | 63.7% | 66.1% |
| Legacy | Away | 116 | 138 | 62.3% | 74.1% | 67.7% | 66.1% |
| Pooled-history | Favorite | 126 | 153 | 65.4% | 79.4% | 71.7% | 66.4% |
| Pooled-history | Underdog | 114 | 87 | 70.1% | 53.5% | 60.7% | 66.4% |
| Pooled-history | Home | 124 | 111 | 70.3% | 62.9% | 66.4% | 67.2% |
| Pooled-history | Away | 116 | 129 | 64.3% | 71.6% | 67.8% | 67.2% |

Pooled-history vs Yahoo national, paired 95% intervals for accuracy gain, Brier reduction and log loss reduction respectively · -1.7 pp to +4.6 pp / 0.0214 to 0.0253 / 0.0531 to 0.0815

Pooled-history vs Legacy, paired 95% intervals for accuracy gain, Brier reduction and log loss reduction respectively · -1.7 pp to +4.6 pp / 0.0115 to 0.0209 / 0.0190 to 0.0577

Intervals require four nonempty two-week blocks. Resampling preserves shared games and nearby weeks. Few blocks give preliminary evidence. Lower losses are better.

### A3 · Favorite listed first

| Week · favorite–dog | Picks | Actual | Pooled-history | Yahoo national |
| --- | --- | --- | --- | --- |
| W1 ARI–CIN | 6 | 83.3% | 79.2% | 91.8% |
| W1 ATL–CLE | 6 | 16.7% | 43.3% | 30.4% |
| W1 BAL–DAL | 6 | 16.7% | 23.5% | 21.8% |
| W1 BUF–DEN | 6 | 83.3% | 89.2% | 93.0% |
| W1 CAR–CHI | 6 | 66.7% | 40.9% | 43.6% |
| W2 ARI–CLE | 6 | 16.7% | 22.4% | 20.5% |
| W2 ATL–DAL | 6 | 50.0% | 52.1% | 41.4% |
| W2 BAL–DEN | 6 | 16.7% | 46.8% | 51.0% |
| W2 BUF–CHI | 6 | 66.7% | 62.3% | 54.2% |
| W2 CAR–CIN | 6 | 33.3% | 74.1% | 85.1% |
| W3 ARI–DAL | 6 | 33.3% | 79.2% | 91.7% |
| W3 ATL–DEN | 6 | 50.0% | 68.9% | 62.4% |
| W3 BAL–CHI | 6 | 33.3% | 72.6% | 83.2% |
| W3 BUF–CIN | 6 | 50.0% | 73.6% | 68.2% |
| W3 CAR–CLE | 6 | 33.3% | 41.3% | 44.2% |
| W4 ARI–DEN | 6 | 33.3% | 35.4% | 36.7% |
| W4 ATL–CHI | 6 | 16.7% | 29.7% | 13.4% |
| W4 BAL–CIN | 6 | 83.3% | 78.3% | 90.4% |
| W4 BUF–CLE | 6 | 100.0% | 76.0% | 71.3% |
| W4 CAR–DAL | 6 | 50.0% | 77.4% | 89.3% |
| W5 ARI–CHI | 6 | 83.3% | 79.9% | 93.5% |
| W5 ATL–CIN | 6 | 50.0% | 58.1% | 48.9% |
| W5 BAL–CLE | 6 | 16.7% | 40.4% | 43.0% |
| W5 BUF–DAL | 6 | 66.7% | 42.6% | 29.5% |
| W5 CAR–DEN | 6 | 33.3% | 31.4% | 31.7% |
| W6 ARI–CIN | 6 | 16.7% | 17.1% | 13.9% |
| W6 ATL–CLE | 6 | 33.3% | 29.6% | 13.3% |
| W6 BAL–DAL | 6 | 16.7% | 17.8% | 14.7% |
| W6 BUF–DEN | 6 | 100.0% | 76.5% | 71.8% |
| W6 CAR–CHI | 6 | 83.3% | 70.6% | 80.7% |
| W7 ARI–CLE | 6 | 50.0% | 42.1% | 45.1% |
| W7 ATL–DAL | 6 | 66.7% | 73.3% | 67.9% |
| W7 BAL–DEN | 6 | 83.3% | 58.7% | 65.8% |
| W7 BUF–CHI | 6 | 83.3% | 72.9% | 67.3% |
| W7 CAR–CIN | 6 | 50.0% | 47.0% | 51.3% |
| W8 ARI–DAL | 6 | 50.0% | 42.6% | 45.7% |
| W8 ATL–DEN | 6 | 50.0% | 48.9% | 37.4% |
| W8 BAL–CHI | 6 | 83.3% | 79.0% | 91.3% |
| W8 BUF–CIN | 6 | 83.3% | 71.6% | 65.8% |
| W8 CAR–CLE | 6 | 66.7% | 70.2% | 80.2% |

### A4 · Weekly

### Accuracy · higher is better

### Balanced accuracy · higher is better

### Brier · lower is better

### Log loss · lower is better

### Favorite-share MAE · lower is better

| Week | Model | Picks | Accuracy | Balanced accuracy | Brier | Log loss | MAE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Yahoo national | 30 | 73.3% | 74.1% | 0.1738 | 0.5392 | 12.0 pp |
| 1 | Legacy | 30 | 73.3% | 74.1% | 0.1741 | 0.5305 | 10.9 pp |
| 1 | Pooled-history | 30 | 80.0% | 79.5% | 0.1630 | 0.5274 | 13.8 pp |
| 2 | Yahoo national | 30 | 50.0% | 52.9% | 0.2766 | 0.7726 | 22.2 pp |
| 2 | Legacy | 30 | 50.0% | 52.9% | 0.2671 | 0.7381 | 22.0 pp |
| 2 | Pooled-history | 30 | 56.7% | 60.0% | 0.2374 | 0.6718 | 16.6 pp |
| 3 | Yahoo national | 30 | 46.7% | 52.8% | 0.3632 | 1.0175 | 29.9 pp |
| 3 | Legacy | 30 | 46.7% | 52.8% | 0.3351 | 0.9014 | 27.0 pp |
| 3 | Pooled-history | 30 | 43.3% | 51.4% | 0.3240 | 0.8965 | 27.1 pp |
| 4 | Yahoo national | 30 | 76.7% | 75.8% | 0.1987 | 0.6158 | 16.3 pp |
| 4 | Legacy | 30 | 76.7% | 75.8% | 0.1929 | 0.5814 | 15.3 pp |
| 4 | Pooled-history | 30 | 76.7% | 75.8% | 0.1869 | 0.5667 | 14.3 pp |
| 5 | Yahoo national | 30 | 63.3% | 63.3% | 0.2381 | 0.6761 | 15.3 pp |
| 5 | Legacy | 30 | 63.3% | 63.3% | 0.2318 | 0.6539 | 13.3 pp |
| 5 | Pooled-history | 30 | 60.0% | 60.0% | 0.2095 | 0.5962 | 12.3 pp |
| 6 | Yahoo national | 30 | 83.3% | 83.3% | 0.1521 | 0.4915 | 11.1 pp |
| 6 | Legacy | 30 | 83.3% | 83.3% | 0.1530 | 0.4884 | 12.5 pp |
| 6 | Pooled-history | 30 | 83.3% | 83.3% | 0.1328 | 0.4155 | 8.3 pp |
| 7 | Yahoo national | 30 | 66.7% | 57.5% | 0.2118 | 0.6143 | 8.2 pp |
| 7 | Legacy | 30 | 66.7% | 57.5% | 0.2148 | 0.6211 | 8.9 pp |
| 7 | Pooled-history | 30 | 63.3% | 57.5% | 0.1991 | 0.5749 | 10.5 pp |
| 8 | Yahoo national | 30 | 66.7% | 65.0% | 0.2147 | 0.6242 | 11.2 pp |
| 8 | Legacy | 30 | 66.7% | 65.0% | 0.2110 | 0.6110 | 8.1 pp |
| 8 | Pooled-history | 30 | 73.3% | 65.0% | 0.1869 | 0.5637 | 5.6 pp |

### A4 · Cumulative

| Week | Model | Picks | Accuracy | Balanced accuracy | Brier | Log loss | MAE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Yahoo national | 30 | 73.3% | 74.1% | 0.1738 | 0.5392 | 12.0 pp |
| 1 | Legacy | 30 | 73.3% | 74.1% | 0.1741 | 0.5305 | 10.9 pp |
| 1 | Pooled-history | 30 | 80.0% | 79.5% | 0.1630 | 0.5274 | 13.8 pp |
| 2 | Yahoo national | 60 | 61.7% | 61.8% | 0.2252 | 0.6559 | 17.1 pp |
| 2 | Legacy | 60 | 61.7% | 61.8% | 0.2206 | 0.6343 | 16.4 pp |
| 2 | Pooled-history | 60 | 68.3% | 69.5% | 0.2002 | 0.5996 | 15.2 pp |
| 3 | Yahoo national | 90 | 56.7% | 58.1% | 0.2712 | 0.7765 | 21.4 pp |
| 3 | Legacy | 90 | 56.7% | 58.1% | 0.2588 | 0.7233 | 19.9 pp |
| 3 | Pooled-history | 90 | 60.0% | 62.9% | 0.2415 | 0.6986 | 19.2 pp |
| 4 | Yahoo national | 120 | 61.7% | 62.4% | 0.2531 | 0.7363 | 20.1 pp |
| 4 | Legacy | 120 | 61.7% | 62.4% | 0.2423 | 0.6878 | 18.8 pp |
| 4 | Pooled-history | 120 | 64.2% | 65.4% | 0.2278 | 0.6656 | 18.0 pp |
| 5 | Yahoo national | 150 | 62.0% | 62.1% | 0.2501 | 0.7243 | 19.2 pp |
| 5 | Legacy | 150 | 62.0% | 62.4% | 0.2402 | 0.6811 | 17.7 pp |
| 5 | Pooled-history | 150 | 63.3% | 64.1% | 0.2242 | 0.6517 | 16.8 pp |
| 6 | Yahoo national | 180 | 65.6% | 65.6% | 0.2338 | 0.6855 | 17.8 pp |
| 6 | Legacy | 180 | 65.6% | 65.7% | 0.2257 | 0.6490 | 16.8 pp |
| 6 | Pooled-history | 180 | 66.7% | 67.1% | 0.2089 | 0.6124 | 15.4 pp |
| 7 | Yahoo national | 210 | 65.7% | 65.7% | 0.2306 | 0.6753 | 16.4 pp |
| 7 | Legacy | 210 | 65.7% | 65.6% | 0.2241 | 0.6450 | 15.7 pp |
| 7 | Pooled-history | 210 | 66.2% | 66.1% | 0.2075 | 0.6070 | 14.7 pp |
| 8 | Yahoo national | 240 | 65.8% | 65.6% | 0.2286 | 0.6689 | 15.8 pp |
| 8 | Legacy | 240 | 65.8% | 65.5% | 0.2225 | 0.6407 | 14.7 pp |
| 8 | Pooled-history | 240 | 67.1% | 66.4% | 0.2049 | 0.6016 | 13.6 pp |

### A4 · Rolling four weeks

| Week | Model | Picks | Accuracy | Balanced accuracy | Brier | Log loss | MAE |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | Yahoo national | 120 | 61.7% | 62.4% | 0.2531 | 0.7363 | 20.1 pp |
| 4 | Legacy | 120 | 61.7% | 62.4% | 0.2423 | 0.6878 | 18.8 pp |
| 4 | Pooled-history | 120 | 64.2% | 65.4% | 0.2278 | 0.6656 | 18.0 pp |
| 5 | Yahoo national | 120 | 59.2% | 59.7% | 0.2692 | 0.7705 | 20.9 pp |
| 5 | Legacy | 120 | 59.2% | 60.1% | 0.2567 | 0.7187 | 19.4 pp |
| 5 | Pooled-history | 120 | 59.2% | 60.5% | 0.2395 | 0.6828 | 17.6 pp |
| 6 | Yahoo national | 120 | 67.5% | 67.5% | 0.2380 | 0.7002 | 18.2 pp |
| 6 | Legacy | 120 | 67.5% | 67.6% | 0.2282 | 0.6563 | 17.0 pp |
| 6 | Pooled-history | 120 | 65.8% | 66.0% | 0.2133 | 0.6187 | 15.5 pp |
| 7 | Yahoo national | 120 | 72.5% | 72.8% | 0.2002 | 0.5994 | 12.7 pp |
| 7 | Legacy | 120 | 72.5% | 72.2% | 0.1981 | 0.5862 | 12.5 pp |
| 7 | Pooled-history | 120 | 70.8% | 70.5% | 0.1821 | 0.5383 | 11.4 pp |
| 8 | Yahoo national | 120 | 70.0% | 70.6% | 0.2041 | 0.6015 | 11.4 pp |
| 8 | Legacy | 120 | 70.0% | 69.7% | 0.2027 | 0.5936 | 10.7 pp |
| 8 | Pooled-history | 120 | 70.0% | 68.9% | 0.1821 | 0.5376 | 9.2 pp |

## B · Opponent leaderboard

Pooled-history on matched picks. Click a column to sort in HTML. Fewer than 30 picks are preliminary. The last columns show gains over Yahoo national.

| Opponent | Picks | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain | ≥70% acc | High n | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sample 01 | 40 | 70.0% | 64.6% | 0.2078 | 0.6456 | +5.0 pp | +0.0 pp | +9.6% | +5.9% | 78.3% | 23 |  |
| Sample 02 | 40 | 77.5% | 78.1% | 0.1538 | 0.4780 | -2.5 pp | -4.2 pp | +15.0% | +13.5% | 100.0% | 12 |  |
| Sample 03 | 40 | 65.0% | 56.6% | 0.2070 | 0.5999 | +0.0 pp | -8.2 pp | +8.2% | +7.4% | 78.3% | 23 |  |
| Sample 04 | 40 | 57.5% | 57.7% | 0.2079 | 0.5905 | +2.5 pp | -0.6 pp | +23.6% | +24.6% | 91.7% | 12 |  |
| Sample 05 | 40 | 67.5% | 60.7% | 0.2266 | 0.6580 | +5.0 pp | -1.3 pp | +4.4% | +4.4% | 73.9% | 23 |  |
| Sample 06 | 40 | 65.0% | 65.7% | 0.2265 | 0.6376 | -2.5 pp | -1.4 pp | -0.2% | +2.8% | 75.0% | 12 |  |

### B1 · Relevant season rivals

Fictional season pilot.

Bars measure prediction accuracy. Season relevance ≥ 5.0% selects rivals by payout sensitivity in the saved pilot. Relevance and rank are snapshot context only.

| Opponent | Accuracy | Picks | Rank | Points vs you | Season relevance |
| --- | --- | --- | --- | --- | --- |
| Sample 01 | 70.0% | 40 | 1 | 2 | 19.0% |
| Sample 02 | 77.5% | 40 | 2 | 1 | 9.5% |
| Sample 03 | 65.0% | 40 | 3 | 0 | 6.3% |

### B2 · Behavioral errors

Mean predicted probability minus actual rate. Underdog and away errors have the opposite sign. Neutral or unverified venues are excluded from home and away scores.

| Opponent | n | Expected favorite | Actual favorite | Error | Venue n | Expected home | Actual home | Error |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sample 01 | 40 | 67.8% | 60.0% | +7.8 pp | 40 | 48.3% | 55.0% | -6.7 pp |
| Sample 02 | 40 | 44.1% | 40.0% | +4.1 pp | 40 | 48.2% | 50.0% | -1.8 pp |
| Sample 03 | 40 | 67.8% | 65.0% | +2.8 pp | 40 | 48.3% | 50.0% | -1.7 pp |
| Sample 04 | 40 | 44.1% | 30.0% | +14.1 pp | 40 | 48.2% | 50.0% | -1.8 pp |
| Sample 05 | 40 | 67.8% | 62.5% | +5.3 pp | 40 | 48.3% | 62.5% | -14.2 pp |
| Sample 06 | 40 | 44.1% | 57.5% | -13.4 pp | 40 | 48.2% | 42.5% | +5.7 pp |

### Conditional classifications by opponent

| Opponent | Class | Actual | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- |
| Sample 01 | Favorite | 24 | 32 | 68.8% | 91.7% | 78.6% |
| Sample 01 | Underdog | 16 | 8 | 75.0% | 37.5% | 50.0% |
| Sample 01 | Home | 22 | 20 | 75.0% | 68.2% | 71.4% |
| Sample 01 | Away | 18 | 20 | 65.0% | 72.2% | 68.4% |
| Sample 02 | Favorite | 16 | 19 | 68.4% | 81.2% | 74.3% |
| Sample 02 | Underdog | 24 | 21 | 85.7% | 75.0% | 80.0% |
| Sample 02 | Home | 20 | 17 | 82.4% | 70.0% | 75.7% |
| Sample 02 | Away | 20 | 23 | 73.9% | 85.0% | 79.1% |
| Sample 03 | Favorite | 26 | 32 | 68.8% | 84.6% | 75.9% |
| Sample 03 | Underdog | 14 | 8 | 50.0% | 28.6% | 36.4% |
| Sample 03 | Home | 20 | 20 | 65.0% | 65.0% | 65.0% |
| Sample 03 | Away | 20 | 20 | 65.0% | 65.0% | 65.0% |
| Sample 04 | Favorite | 12 | 19 | 36.8% | 58.3% | 45.2% |
| Sample 04 | Underdog | 28 | 21 | 76.2% | 57.1% | 65.3% |
| Sample 04 | Home | 20 | 17 | 58.8% | 50.0% | 54.1% |
| Sample 04 | Away | 20 | 23 | 56.5% | 65.0% | 60.5% |
| Sample 05 | Favorite | 25 | 32 | 68.8% | 88.0% | 77.2% |
| Sample 05 | Underdog | 15 | 8 | 62.5% | 33.3% | 43.5% |
| Sample 05 | Home | 25 | 20 | 80.0% | 64.0% | 71.1% |
| Sample 05 | Away | 15 | 20 | 55.0% | 73.3% | 62.9% |
| Sample 06 | Favorite | 23 | 19 | 73.7% | 60.9% | 66.7% |
| Sample 06 | Underdog | 17 | 21 | 57.1% | 70.6% | 63.2% |
| Sample 06 | Home | 17 | 17 | 58.8% | 58.8% | 58.8% |
| Sample 06 | Away | 23 | 23 | 69.6% | 69.6% | 69.6% |

## C · Sample 01

### C1 · History and prospective accuracy

Pooled-history · 70.0% across 40 submitted picks. At ≥70% confidence · 78.3% across 23. Includes eligible forecasts even when the national comparison is unavailable.

| History | Favorite | Dog | Home | Away | National majority | ATS shrunk | Graded |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 40 | 60.0% | 40.0% | 55.0% | 45.0% | 65.0% | 49.2% | 40 |

History uses verified revealed picks, including periods before tracking. ATS excludes pushes and adds 90 prior decisions at 50%. National agreement excludes ties and missing distributions.

| Scope | Rank | Points vs you | Relevance |
| --- | --- | --- | --- |
| season | 1 | 2 | 19.0% |

Most selected · BUF. Strongest inferred positive · CIN. Strongest inferred negative · CAR. These are exploratory patterns, not evidence of fandom.

### C2 · Team opportunities

Raw counts use all verified picks. Matched counts, expectations and residuals use only recorded team-neutral forecasts. Residual = selected − expected. Shrunk rate divides by matched n + 24. Teams below eight matched opportunities are excluded from rankings.

| Team | Opportunities | Selected | Rate | Matched n | Matched selected | Expected without team | Residual | Shrunk | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ARI | 8.0 | 5.0 | 62.5% | 8 | 5 | 5.2463 | -0.2463 | -0.8 pp | Exploratory |
| ATL | 8.0 | 5.0 | 62.5% | 8 | 5 | 4.2806 | 0.7194 | +2.2 pp | Exploratory |
| BAL | 8.0 | 4.0 | 50.0% | 8 | 4 | 5.4504 | -1.4504 | -4.5 pp | Exploratory |
| BUF | 8.0 | 7.0 | 87.5% | 8 | 7 | 5.9152 | 1.0848 | +3.4 pp | Exploratory |
| CAR | 8.0 | 3.0 | 37.5% | 8 | 3 | 5.8087 | -2.8087 | -8.8 pp | Exploratory |
| CHI | 8.0 | 1.0 | 12.5% | 8 | 1 | 2.0408 | -1.0408 | -3.3 pp | Exploratory |
| CIN | 8.0 | 4.0 | 50.0% | 8 | 4 | 2.1210 | 1.8790 | +5.9 pp | Exploratory |
| CLE | 8.0 | 4.0 | 50.0% | 8 | 4 | 3.4556 | 0.5444 | +1.7 pp | Exploratory |
| DAL | 8.0 | 4.0 | 50.0% | 8 | 4 | 3.0267 | 0.9733 | +3.0 pp | Exploratory |
| DEN | 8.0 | 3.0 | 37.5% | 8 | 3 | 2.6546 | 0.3454 | +1.1 pp | Exploratory |

### C3 · Prediction audit

| Week | Favorite–dog | Predicted | Confidence | Actual | Correct | Spread | National fav | Cutoff | Side | Venue |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ARI–CIN | ARI | 91.0% | ARI | Yes | 7 | 91.8% | 2024-10-01T12:00:00Z | Favorite | Home |
| 1 | ATL–CLE | ATL | 55.3% | CLE | No | 2.5 | 30.4% | 2024-10-01T12:00:00Z | Favorite | Away |
| 1 | BAL–DAL | DAL | 64.5% | DAL | Yes | 2.5 | 21.8% | 2024-10-01T12:00:00Z | Underdog | Away |
| 1 | BUF–DEN | BUF | 97.0% | DEN | No | 0 | 93.0% | 2024-10-01T12:00:00Z | Favorite | Away |
| 1 | CAR–CHI | CAR | 52.9% | CAR | Yes | 8 | 43.6% | 2024-10-01T12:00:00Z | Favorite | Home |
| 2 | ARI–CLE | CLE | 65.6% | CLE | Yes | 2.5 | 20.5% | 2024-10-02T12:00:00Z | Underdog | Home |
| 2 | ATL–DAL | ATL | 64.1% | ATL | Yes | 12 | 41.4% | 2024-10-02T12:00:00Z | Favorite | Home |
| 2 | BAL–DEN | BAL | 58.8% | DEN | No | 7 | 51.0% | 2024-10-02T12:00:00Z | Favorite | Away |
| 2 | BUF–CHI | BUF | 74.3% | BUF | Yes | 2.5 | 54.2% | 2024-10-02T12:00:00Z | Favorite | Home |
| 2 | CAR–CIN | CAR | 86.1% | CIN | No | 8 | 85.1% | 2024-10-02T12:00:00Z | Favorite | Away |
| 3 | ARI–DAL | ARI | 91.0% | DAL | No | 0 | 91.7% | 2024-10-03T12:00:00Z | Favorite | Home |
| 3 | ATL–DEN | ATL | 80.9% | ATL | Yes | 12 | 62.4% | 2024-10-03T12:00:00Z | Favorite | Away |
| 3 | BAL–CHI | BAL | 84.6% | BAL | Yes | 0 | 83.2% | 2024-10-03T12:00:00Z | Favorite | Home |
| 3 | BUF–CIN | BUF | 85.6% | BUF | Yes | 2.5 | 68.2% | 2024-10-03T12:00:00Z | Favorite | Away |
| 3 | CAR–CLE | CAR | 53.3% | CLE | No | 7 | 44.2% | 2024-10-03T12:00:00Z | Favorite | Home |
| 4 | ARI–DEN | DEN | 52.6% | ARI | No | 12 | 36.7% | 2024-10-04T12:00:00Z | Underdog | Home |
| 4 | ATL–CHI | CHI | 58.3% | CHI | Yes | 2.5 | 13.4% | 2024-10-04T12:00:00Z | Underdog | Away |
| 4 | BAL–CIN | BAL | 90.3% | BAL | Yes | 7 | 90.4% | 2024-10-04T12:00:00Z | Favorite | Away |
| 4 | BUF–CLE | BUF | 88.0% | BUF | Yes | 12 | 71.3% | 2024-10-04T12:00:00Z | Favorite | Home |
| 4 | CAR–DAL | CAR | 89.4% | DAL | No | 4 | 89.3% | 2024-10-04T12:00:00Z | Favorite | Away |
| 5 | ARI–CHI | ARI | 91.0% | ARI | Yes | 2.5 | 93.5% | 2024-10-05T12:00:00Z | Favorite | Home |
| 5 | ATL–CIN | ATL | 70.1% | CIN | No | 7 | 48.9% | 2024-10-05T12:00:00Z | Favorite | Away |
| 5 | BAL–CLE | BAL | 52.4% | CLE | No | 4 | 43.0% | 2024-10-05T12:00:00Z | Favorite | Home |
| 5 | BUF–DAL | BUF | 54.6% | BUF | Yes | 8 | 29.5% | 2024-10-05T12:00:00Z | Favorite | Away |
| 5 | CAR–DEN | DEN | 56.6% | DEN | Yes | 7 | 31.7% | 2024-10-05T12:00:00Z | Underdog | Away |
| 6 | ARI–CIN | CIN | 70.9% | CIN | Yes | 4 | 13.9% | 2024-10-06T12:00:00Z | Underdog | Home |
| 6 | ATL–CLE | CLE | 58.4% | ATL | No | 4 | 13.3% | 2024-10-06T12:00:00Z | Underdog | Away |
| 6 | BAL–DAL | DAL | 70.2% | DAL | Yes | 4 | 14.7% | 2024-10-06T12:00:00Z | Underdog | Home |
| 6 | BUF–DEN | BUF | 88.5% | BUF | Yes | 2.5 | 71.8% | 2024-10-06T12:00:00Z | Favorite | Home |
| 6 | CAR–CHI | CAR | 82.6% | CAR | Yes | 4 | 80.7% | 2024-10-06T12:00:00Z | Favorite | Away |
| 7 | ARI–CLE | ARI | 54.1% | ARI | Yes | 4 | 45.1% | 2024-10-07T12:00:00Z | Favorite | Home |
| 7 | ATL–DAL | ATL | 85.3% | ATL | Yes | 8 | 67.9% | 2024-10-07T12:00:00Z | Favorite | Away |
| 7 | BAL–DEN | BAL | 70.7% | BAL | Yes | 2.5 | 65.8% | 2024-10-07T12:00:00Z | Favorite | Home |
| 7 | BUF–CHI | BUF | 84.9% | BUF | Yes | 12 | 67.3% | 2024-10-07T12:00:00Z | Favorite | Away |
| 7 | CAR–CIN | CAR | 59.0% | CIN | No | 7 | 51.3% | 2024-10-07T12:00:00Z | Favorite | Home |
| 8 | ARI–DAL | ARI | 54.6% | ARI | Yes | 8 | 45.7% | 2024-10-08T12:00:00Z | Favorite | Away |
| 8 | ATL–DEN | ATL | 60.9% | ATL | Yes | 7 | 37.4% | 2024-10-08T12:00:00Z | Favorite | Home |
| 8 | BAL–CHI | BAL | 91.0% | BAL | Yes | 2.5 | 91.3% | 2024-10-08T12:00:00Z | Favorite | Away |
| 8 | BUF–CIN | BUF | 83.6% | BUF | Yes | 2.5 | 65.8% | 2024-10-08T12:00:00Z | Favorite | Home |
| 8 | CAR–CLE | CAR | 82.2% | CAR | Yes | 2.5 | 80.2% | 2024-10-08T12:00:00Z | Favorite | Away |

Verified blanks · None recorded

### C4 · Favorite vs Underdog

| Predicted ↓ | Actual Favorite | Actual Underdog |
| --- | --- | --- |
| Favorite | 22 | 10 |
| Underdog | 2 | 6 |

| Class | Actual | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| Favorite | 24 | 32 | 68.8% | 91.7% | 78.6% |
| Underdog | 16 | 8 | 75.0% | 37.5% | 50.0% |

Balanced accuracy 64.6% · Mean recall across both observed classes.

### C5 · Home vs Away

| Predicted ↓ | Actual Home | Actual Away |
| --- | --- | --- |
| Home | 15 | 5 |
| Away | 7 | 13 |

| Class | Actual | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| Home | 22 | 20 | 75.0% | 68.2% | 71.4% |
| Away | 18 | 20 | 65.0% | 72.2% | 68.4% |

Balanced accuracy 70.2% · Mean recall across both observed classes.

Where mean confidence exceeds accuracy the model may be overconfident. Lower confidence suggests underconfidence. Bins below ten picks provide little evidence.

### C6 · Favorite probability

| Band | n | Predicted favorite | Observed favorite |
| --- | --- | --- | --- |
| 0–10% | 0 | N/A | N/A |
| 10–20% | 0 | N/A | N/A |
| 20–30% | 2 | 29.5% | 0.0% |
| 30–40% | 2 | 34.9% | 0.0% |
| 40–50% | 4 | 43.5% | 50.0% |
| 50–60% | 9 | 55.0% | 44.4% |
| 60–70% | 2 | 62.5% | 100.0% |
| 70–80% | 3 | 71.7% | 66.7% |
| 80–90% | 12 | 85.1% | 83.3% |
| 90–100% | 6 | 91.9% | 66.7% |

### Confidence calibration

| Band | n | Mean confidence | Accuracy |
| --- | --- | --- | --- |
| 50–60% | 13 | 55.5% | 46.2% |
| 60–70% | 4 | 63.8% | 100.0% |
| 70–80% | 5 | 71.2% | 80.0% |
| 80–90% | 12 | 85.1% | 83.3% |
| 90–100% | 6 | 91.9% | 66.7% |

### C7 · Weekly performance

| Week | Predictions | Correct | Accuracy | Expected correct | Brier | Log loss |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 3 | 60.0% | 3.61 | 0.3206 | 1.0963 |
| 2 | 5 | 3 | 60.0% | 3.49 | 0.2800 | 0.8046 |
| 3 | 5 | 3 | 60.0% | 3.95 | 0.2387 | 0.7411 |
| 4 | 5 | 3 | 60.0% | 3.79 | 0.2548 | 0.7521 |
| 5 | 5 | 3 | 60.0% | 3.25 | 0.2338 | 0.6438 |
| 6 | 5 | 4 | 80.0% | 3.70 | 0.1117 | 0.3778 |
| 7 | 5 | 4 | 80.0% | 3.54 | 0.1379 | 0.4353 |
| 8 | 5 | 5 | 100.0% | 3.72 | 0.0851 | 0.3140 |
| Cumulative | 40 | 28 | 70.0% | 29.05 | 0.2078 | 0.6456 |

## D · Sample 01

Probabilities and observations use identical picks in each bin. Empty bins carry no evidence. Treat bins below 10 observations as sparse. Probability bins include the lower bound, with 100% in the final bin.

### D1 · Yahoo spread magnitude

| Band | n | Expected favorite | Actual favorite | Expected dog | Actual dog |
| --- | --- | --- | --- | --- | --- |
| 0–3 | 15 | 73.8% | 60.0% | 26.2% | 40.0% |
| 3.5–6.5 | 7 | 54.1% | 42.9% | 45.9% | 57.1% |
| 7–10 | 13 | 66.2% | 53.8% | 33.8% | 46.2% |
| 10.5+ | 5 | 73.1% | 100.0% | 26.9% | 0.0% |

### D2 · National favorite popularity

| Band | n | National | Expected favorite | Actual favorite |
| --- | --- | --- | --- | --- |
| 0–10% | 0 | N/A | N/A | N/A |
| 10–20% | 4 | 13.8% | 35.6% | 25.0% |
| 20–30% | 3 | 24.0% | 41.5% | 33.3% |
| 30–40% | 4 | 34.1% | 51.7% | 50.0% |
| 40–50% | 7 | 44.6% | 57.4% | 57.1% |
| 50–60% | 3 | 52.2% | 64.1% | 33.3% |
| 60–70% | 6 | 66.2% | 81.8% | 100.0% |
| 70–80% | 2 | 71.6% | 88.3% | 100.0% |
| 80–90% | 5 | 83.7% | 85.0% | 60.0% |
| 90–100% | 6 | 91.9% | 91.9% | 66.7% |

### D3 · Signed home spread

| Band | n | Expected home | Actual home | Expected away | Actual away |
| --- | --- | --- | --- | --- | --- |
| &lt; −10 | 2 | 76.1% | 100.0% | 23.9% | 0.0% |
| −10 to −7 | 6 | 60.1% | 50.0% | 39.9% | 50.0% |
| −6.5 to −3.5 | 3 | 49.4% | 66.7% | 50.6% | 33.3% |
| −3 to −0.5 | 7 | 69.3% | 71.4% | 30.7% | 28.6% |
| 0 | 3 | 59.5% | 66.7% | 40.5% | 33.3% |
| +0.5 to +3 | 5 | 30.3% | 40.0% | 69.7% | 60.0% |
| +3.5 to +6.5 | 4 | 42.3% | 75.0% | 57.7% | 25.0% |
| +7 to +10 | 7 | 28.6% | 42.9% | 71.4% | 57.1% |
| &gt; +10 | 3 | 28.9% | 0.0% | 71.1% | 100.0% |

### D4 · Historical frequency

Team bars show selection rate, ordered by times picked. Fewer than eight opportunities are sparse.

### Inferred preference · shrunk residual

## D · League

Probabilities and observations use identical picks in each bin. Empty bins carry no evidence. Treat bins below 10 observations as sparse. Probability bins include the lower bound, with 100% in the final bin.

### D1 · Yahoo spread magnitude

| Band | n | Expected favorite | Actual favorite | Expected dog | Actual dog |
| --- | --- | --- | --- | --- | --- |
| 0–3 | 90 | 62.1% | 55.6% | 37.9% | 44.4% |
| 3.5–6.5 | 42 | 42.1% | 38.1% | 57.9% | 61.9% |
| 7–10 | 78 | 54.2% | 52.6% | 45.8% | 47.4% |
| 10.5+ | 30 | 61.1% | 63.3% | 38.9% | 36.7% |

### D2 · National favorite popularity

| Band | n | National | Expected favorite | Actual favorite |
| --- | --- | --- | --- | --- |
| 0–10% | 0 | N/A | N/A | N/A |
| 10–20% | 24 | 13.8% | 23.6% | 20.8% |
| 20–30% | 18 | 24.0% | 29.5% | 33.3% |
| 30–40% | 24 | 34.1% | 39.7% | 33.3% |
| 40–50% | 42 | 44.6% | 45.4% | 45.2% |
| 50–60% | 18 | 52.2% | 52.1% | 44.4% |
| 60–70% | 36 | 66.2% | 69.8% | 69.4% |
| 70–80% | 12 | 71.6% | 76.3% | 100.0% |
| 80–90% | 30 | 83.7% | 73.0% | 53.3% |
| 90–100% | 36 | 91.9% | 80.8% | 75.0% |

### D3 · Signed home spread

| Band | n | Expected home | Actual home | Expected away | Actual away |
| --- | --- | --- | --- | --- | --- |
| &lt; −10 | 12 | 64.1% | 75.0% | 35.9% | 25.0% |
| −10 to −7 | 36 | 48.1% | 52.8% | 51.9% | 47.2% |
| −6.5 to −3.5 | 18 | 37.4% | 33.3% | 62.6% | 66.7% |
| −3 to −0.5 | 42 | 57.4% | 64.3% | 42.6% | 35.7% |
| 0 | 18 | 54.2% | 27.8% | 45.8% | 72.2% |
| +0.5 to +3 | 30 | 42.3% | 53.3% | 57.7% | 46.7% |
| +3.5 to +6.5 | 24 | 54.3% | 58.3% | 45.7% | 41.7% |
| +7 to +10 | 42 | 40.6% | 47.6% | 59.4% | 52.4% |
| &gt; +10 | 18 | 40.9% | 44.4% | 59.1% | 55.6% |

### D4 · Historical frequency

Team bars show selection rate, ordered by times picked. Fewer than eight opportunities are sparse.

### Inferred preference · shrunk residual

### C4 · Favorite vs Underdog

| Predicted ↓ | Actual Favorite | Actual Underdog |
| --- | --- | --- |
| Favorite | 100 | 53 |
| Underdog | 26 | 61 |

| Class | Actual | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| Favorite | 126 | 153 | 65.4% | 79.4% | 71.7% |
| Underdog | 114 | 87 | 70.1% | 53.5% | 60.7% |

Balanced accuracy 66.4% · Mean recall across both observed classes.

### C5 · Home vs Away

| Predicted ↓ | Actual Home | Actual Away |
| --- | --- | --- |
| Home | 78 | 33 |
| Away | 46 | 83 |

| Class | Actual | Predicted | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| Home | 124 | 111 | 70.3% | 62.9% | 66.4% |
| Away | 116 | 129 | 64.3% | 71.6% | 67.8% |

Balanced accuracy 67.2% · Mean recall across both observed classes.

## E · Game diagnostics

Bars show accuracy, higher is better. Gains compare with national on the same picks. Consensus strength uses the larger national share. Discrepancy = current market home spread minus Yahoo home spread. Temporal movement is unavailable without paired market observations. Cover edge is distance from 50% excluding pushes. Missing prices and features are excluded.

### Spread magnitude

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0–3 | Yahoo national | 90 | 73.3% | 71.0% | 0.2157 | 0.6540 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 0–3 | Legacy | 90 | 73.3% | 71.0% | 0.2088 | 0.6155 | +0.0 pp | +0.0 pp | +3.2% | +5.9% |
| 0–3 | Pooled-history | 90 | 71.1% | 68.8% | 0.1892 | 0.5807 | -2.2 pp | -2.2 pp | +12.3% | +11.2% |
| 3.5–6.5 | Yahoo national | 42 | 71.4% | 67.3% | 0.2208 | 0.6580 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 3.5–6.5 | Legacy | 42 | 71.4% | 67.3% | 0.2133 | 0.6228 | +0.0 pp | +0.0 pp | +3.4% | +5.3% |
| 3.5–6.5 | Pooled-history | 42 | 71.4% | 70.9% | 0.1963 | 0.5798 | +0.0 pp | +3.6 pp | +11.1% | +11.9% |
| 7–10 | Yahoo national | 78 | 52.6% | 52.8% | 0.2592 | 0.7241 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 7–10 | Legacy | 78 | 52.6% | 52.4% | 0.2505 | 0.6964 | +0.0 pp | -0.4 pp | +3.4% | +3.8% |
| 7–10 | Pooled-history | 78 | 57.7% | 57.1% | 0.2360 | 0.6593 | +5.1 pp | +4.4 pp | +9.0% | +8.9% |
| 10.5+ | Yahoo national | 30 | 70.0% | 68.7% | 0.1986 | 0.5853 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 10.5+ | Legacy | 30 | 70.0% | 68.7% | 0.2035 | 0.5970 | +0.0 pp | +0.0 pp | -2.5% | -2.0% |
| 10.5+ | Pooled-history | 30 | 73.3% | 69.4% | 0.1836 | 0.5447 | +3.3 pp | +0.7 pp | +7.5% | +6.9% |

### Majority strength

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 50–60% | Yahoo national | 60 | 51.7% | 49.7% | 0.2474 | 0.6880 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 50–60% | Legacy | 60 | 51.7% | 50.7% | 0.2481 | 0.6894 | +0.0 pp | +1.0 pp | -0.3% | -0.2% |
| 50–60% | Pooled-history | 60 | 56.7% | 57.2% | 0.2380 | 0.6677 | +5.0 pp | +7.6 pp | +3.8% | +3.0% |
| 60–70% | Yahoo national | 60 | 68.3% | 67.5% | 0.2144 | 0.6200 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 60–70% | Legacy | 60 | 68.3% | 67.5% | 0.2169 | 0.6256 | +0.0 pp | +0.0 pp | -1.2% | -0.9% |
| 60–70% | Pooled-history | 60 | 66.7% | 65.3% | 0.2009 | 0.5887 | -1.7 pp | -2.2 pp | +6.3% | +5.0% |
| 70–80% | Yahoo national | 30 | 80.0% | 83.3% | 0.1608 | 0.5027 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 70–80% | Legacy | 30 | 80.0% | 83.3% | 0.1660 | 0.5168 | +0.0 pp | +0.0 pp | -3.2% | -2.8% |
| 70–80% | Pooled-history | 30 | 83.3% | 84.7% | 0.1341 | 0.4218 | +3.3 pp | +1.4 pp | +16.6% | +16.1% |
| 80–90% | Yahoo national | 54 | 64.8% | 66.9% | 0.2697 | 0.7796 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 80–90% | Legacy | 54 | 64.8% | 66.9% | 0.2490 | 0.7050 | +0.0 pp | +0.0 pp | +7.7% | +9.6% |
| 80–90% | Pooled-history | 54 | 64.8% | 66.9% | 0.2195 | 0.6336 | +0.0 pp | +0.0 pp | +18.6% | +18.7% |
| 90–100% | Yahoo national | 36 | 75.0% | 50.0% | 0.2159 | 0.6911 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 90–100% | Legacy | 36 | 75.0% | 50.0% | 0.1963 | 0.5917 | +0.0 pp | +0.0 pp | +9.0% | +14.4% |
| 90–100% | Pooled-history | 36 | 75.0% | 50.0% | 0.1937 | 0.6147 | +0.0 pp | +0.0 pp | +10.3% | +11.1% |

### Rank at cutoff

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Top 5 | Yahoo national | 200 | 65.5% | 65.4% | 0.2291 | 0.6715 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Top 5 | Legacy | 200 | 65.0% | 64.8% | 0.2231 | 0.6425 | -0.5 pp | -0.6 pp | +2.6% | +4.3% |
| Top 5 | Pooled-history | 200 | 67.5% | 67.0% | 0.2006 | 0.5944 | +2.0 pp | +1.6 pp | +12.4% | +11.5% |
| 6–15 | Yahoo national | 40 | 67.5% | 67.1% | 0.2262 | 0.6559 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 6–15 | Legacy | 40 | 70.0% | 69.3% | 0.2195 | 0.6319 | +2.5 pp | +2.2 pp | +2.9% | +3.7% |
| 6–15 | Pooled-history | 40 | 65.0% | 65.7% | 0.2265 | 0.6376 | -2.5 pp | -1.4 pp | -0.2% | +2.8% |

### Points vs operator

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Behind | Yahoo national | 120 | 61.7% | 61.7% | 0.2451 | 0.7091 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Behind | Legacy | 120 | 64.2% | 64.2% | 0.2362 | 0.6715 | +2.5 pp | +2.5 pp | +3.6% | +5.3% |
| Behind | Pooled-history | 120 | 63.3% | 63.3% | 0.2203 | 0.6287 | +1.7 pp | +1.7 pp | +10.1% | +11.3% |
| Tied | Yahoo national | 40 | 65.0% | 64.8% | 0.2254 | 0.6477 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Tied | Legacy | 40 | 62.5% | 61.3% | 0.2174 | 0.6236 | -2.5 pp | -3.6 pp | +3.5% | +3.7% |
| Tied | Pooled-history | 40 | 65.0% | 56.6% | 0.2070 | 0.5999 | +0.0 pp | -8.2 pp | +8.2% | +7.4% |
| Ahead | Yahoo national | 80 | 72.5% | 72.5% | 0.2055 | 0.6192 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Ahead | Legacy | 80 | 70.0% | 70.0% | 0.2044 | 0.6032 | -2.5 pp | -2.5 pp | +0.5% | +2.6% |
| Ahead | Pooled-history | 80 | 73.8% | 73.8% | 0.1808 | 0.5618 | +1.3 pp | +1.2 pp | +12.0% | +9.3% |

### Pre-lock season pilot

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Below 5% | Yahoo national | 160 | 62.5% | 62.2% | 0.2402 | 0.6938 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Below 5% | Legacy | 160 | 63.7% | 63.3% | 0.2315 | 0.6595 | +1.2 pp | +1.1 pp | +3.6% | +4.9% |
| Below 5% | Pooled-history | 160 | 63.7% | 62.8% | 0.2170 | 0.6215 | +1.2 pp | +0.6 pp | +9.7% | +10.4% |
| At least 5% | Yahoo national | 80 | 72.5% | 72.5% | 0.2055 | 0.6192 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| At least 5% | Legacy | 80 | 70.0% | 70.0% | 0.2044 | 0.6032 | -2.5 pp | -2.5 pp | +0.5% | +2.6% |
| At least 5% | Pooled-history | 80 | 73.8% | 73.8% | 0.1808 | 0.5618 | +1.3 pp | +1.2 pp | +12.0% | +9.3% |

### Home line discrepancy

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Market lower | Yahoo national | 120 | 67.5% | 67.6% | 0.2289 | 0.6745 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Market lower | Legacy | 120 | 67.5% | 67.6% | 0.2233 | 0.6445 | +0.0 pp | +0.0 pp | +2.5% | +4.4% |
| Market lower | Pooled-history | 120 | 69.2% | 68.5% | 0.1927 | 0.5689 | +1.7 pp | +0.8 pp | +15.8% | +15.6% |
| Market higher | Yahoo national | 120 | 64.2% | 64.0% | 0.2283 | 0.6633 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Market higher | Legacy | 120 | 64.2% | 63.9% | 0.2217 | 0.6370 | +0.0 pp | -0.1 pp | +2.9% | +4.0% |
| Market higher | Pooled-history | 120 | 65.0% | 64.7% | 0.2172 | 0.6343 | +0.8 pp | +0.7 pp | +4.9% | +4.4% |

### Absolute discrepancy

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 to &lt;3 | Yahoo national | 240 | 65.8% | 65.6% | 0.2286 | 0.6689 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 1 to &lt;3 | Legacy | 240 | 65.8% | 65.5% | 0.2225 | 0.6407 | +0.0 pp | -0.1 pp | +2.7% | +4.2% |
| 1 to &lt;3 | Pooled-history | 240 | 67.1% | 66.4% | 0.2049 | 0.6016 | +1.2 pp | +0.8 pp | +10.4% | +10.1% |

### Market and Yahoo favorite

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Agree | Yahoo national | 222 | 67.1% | 67.1% | 0.2152 | 0.6301 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Agree | Legacy | 222 | 67.1% | 66.9% | 0.2124 | 0.6163 | +0.0 pp | -0.1 pp | +1.3% | +2.2% |
| Agree | Pooled-history | 222 | 68.5% | 67.9% | 0.1964 | 0.5750 | +1.4 pp | +0.8 pp | +8.7% | +8.7% |
| Pick’em | Yahoo national | 18 | 50.0% | 50.0% | 0.3940 | 1.1470 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Pick’em | Legacy | 18 | 50.0% | 50.0% | 0.3465 | 0.9421 | +0.0 pp | +0.0 pp | +12.0% | +17.9% |
| Pick’em | Pooled-history | 18 | 50.0% | 50.0% | 0.3104 | 0.9292 | +0.0 pp | +0.0 pp | +21.2% | +19.0% |

### Cover edge

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 to &lt;6 pp | Yahoo national | 240 | 65.8% | 65.6% | 0.2286 | 0.6689 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| 3 to &lt;6 pp | Legacy | 240 | 65.8% | 65.5% | 0.2225 | 0.6407 | +0.0 pp | -0.1 pp | +2.7% | +4.2% |
| 3 to &lt;6 pp | Pooled-history | 240 | 67.1% | 66.4% | 0.2049 | 0.6016 | +1.2 pp | +0.8 pp | +10.4% | +10.1% |

### National and ATS side

| Segment | Model | n | Accuracy | Balanced accuracy | Brier | Log loss | Acc gain | Balanced gain | Brier skill | LL gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Disagree | Yahoo national | 108 | 64.8% | 50.0% | 0.2179 | 0.6270 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Disagree | Legacy | 108 | 64.8% | 51.8% | 0.2169 | 0.6233 | +0.0 pp | +1.8 pp | +0.5% | +0.6% |
| Disagree | Pooled-history | 108 | 68.5% | 63.1% | 0.1977 | 0.5722 | +3.7 pp | +13.1 pp | +9.3% | +8.7% |
| Agree | Yahoo national | 132 | 66.7% | 50.0% | 0.2374 | 0.7032 | +0.0 pp | +0.0 pp | +0.0% | +0.0% |
| Agree | Legacy | 132 | 66.7% | 50.0% | 0.2271 | 0.6550 | +0.0 pp | +0.0 pp | +4.3% | +6.9% |
| Agree | Pooled-history | 132 | 65.9% | 51.7% | 0.2108 | 0.6256 | -0.8 pp | +1.7 pp | +11.2% | +11.0% |

### E5 · Recorded team neutralization

The evaluation-only variant sets team_history to zero before lock with all fitted coefficients and other features fixed. No reconstruction or refitting. Earlier revisions and warm-up forecasts lack this comparison. Market and position ablations are inapplicable to Pooled-history.

| Variant | n | Accuracy | Balanced accuracy | Brier | Log loss |
| --- | --- | --- | --- | --- | --- |
| Yahoo national | 240 | 65.8% | 65.6% | 0.2286 | 0.6689 |
| Legacy | 240 | 65.8% | 65.5% | 0.2225 | 0.6407 |
| Pooled-history | 240 | 67.1% | 66.4% | 0.2049 | 0.6016 |
| Pooled-history without team history | 240 | 67.9% | 67.4% | 0.2122 | 0.6267 |

## Reading the evidence

Pooled-history log loss was lower relative to national (+10.1% improvement) over 240 matched selections. Future performance may differ.

Conditional favorite probability ≥50% predicts favorite, including exact ties. Home/away uses the same chosen team. Precision divides correct calls by predicted calls. Recall divides by actual occurrences. F1 is twice correct calls divided by predicted plus actual. Balanced accuracy averages both recalls. Blanks, masks and unresolved evidence do not enter individual scores.

Missing historical periods cannot be reconstructed. National is the contemporaneous Yahoo favorite percentage. Legacy shrinks participant tendencies toward the field and adjusts public log odds. Pooled-history is ridge logistic regression with shared and participant terms. These results describe recorded model versions. No policy changes follow automatically.
