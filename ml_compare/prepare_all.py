import common as C
for ds in C.DATASETS:
    for seed in range(5):
        C.prepare(ds, seed)
print("prepared")
