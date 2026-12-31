# Real data: NASA C-MAPSS FD001 (test) and FD003 (shift)

| Model         |   AUROC FD001 |   AUPRC FD001 |   AUROC FD003 (shift) |   AUPRC FD003 |
|:--------------|--------------:|--------------:|----------------------:|--------------:|
| logreg        |         0.998 |         0.937 |                 0.428 |         0.061 |
| random_forest |         0.998 |         0.937 |                 0.983 |         0.729 |
| xgboost       |         0.998 |         0.939 |                 0.995 |         0.818 |
| svm_rbf       |         0.996 |         0.93  |                 0.914 |         0.261 |

| RUL model     |   RMSE last window |   NASA score |   RMSE FD003 |
|:--------------|-------------------:|-------------:|-------------:|
| ridge         |              16.52 |          425 |        49.99 |
| random_forest |              14.21 |          293 |        22.22 |
| xgboost       |              13.65 |          271 |        22.76 |
