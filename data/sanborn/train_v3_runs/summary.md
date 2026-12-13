# train_v3: the batch pair fine-tuned on Ben's checked plates

Made 2026-12-12 18:07:01; 2000 iterations at peak lr 0.0003 from area_ng1 / lines_ng1; plates 43, 45, 80, 82A, 1A, 5, 7, 51. Plate 44, 6 tile grids, the merged outline step; paired gain = this pair minus area_ng1 + lines_ng1, grid by grid (baseline 44 PQ 0.511).

| step | area | lines | 44 PQ | paired gain (grids up) | PQ decided | recall | precision | merges | fp (baseline) | qualifies |
|---|---|---|---|---|---|---|---|---|---|---|
| E1 | area_ft_s1 | lines_ng1 | 0.741 | 0.230 (6/6) | 0.784 | 0.748 | 0.842 | 7.8 | 9.3 (10.8) | yes |
| E2 | area_ft_s2 | lines_ng1 | 0.726 | 0.215 (6/6) | 0.775 | 0.753 | 0.827 | 7.8 | 11.0 (10.8) | yes |
| E3 | area_ft_s1 | lines_ft_s1 | 0.743 | 0.232 (6/6) | 0.794 | 0.752 | 0.830 | 7.3 | 10.5 (10.8) | yes |
| E4 | area_ft_s2 | lines_ft_s1 | 0.734 | 0.223 (6/6) | 0.789 | 0.760 | 0.817 | 7.5 | 11.0 (10.8) | yes |

The rule (written before the run): qualifies: mean paired PQ gain > 0, PQ up on >= 4 of 6 grids, mean fp <= baseline + 2; the largest gain of those that qualify is used; none: nothing changes.

Pick: area_ft_s1 + lines_ft_s1 (E3)
