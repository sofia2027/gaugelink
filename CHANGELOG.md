# Changelog

## 0.2.0

Rivers that split.

- gaugelink now knows 109 places on six continents where a river splits. `splits()` lists them
  with their sources.
- `downstream()`, `upstream()` and `links()` follow every branch. Their new column `branch` says
  which one a gauge is on. From Diepoldsau, `downstream()` now finds 236 gauges on the Rhine
  instead of 160, with the Waal and the IJssel.
- `links()` has one row for each branch where a gauge is just above a split, so a gauge can come
  up more than once.
- Without a published area, `drains_km2` on a branch counts the land above the split, too.
- Below a split, a published area may count only part of the land above it. `place()` now allows
  for that, with `middle` at most.
- Tables saved with 0.1.0 still work, and find most gauges on the branches. Run `place()` again
  to find all of them.
- The example file for the Rhine has 1,286 gauges instead of 1,193.

## 0.1.0

First release.

- `place()` puts gauges on the rivers of HydroRIVERS and says how sure each one is, and why.
- `downstream()`, `upstream()` and `links()` find the gauges along the river, with the distance.
- `twins()` finds gauges that two agencies both publish.
- `compare()` checks whether two daily flow records agree, year by year.
