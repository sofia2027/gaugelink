<div align="center">

# gaugelink

**Put river gauges on their river, and find the gauges upstream and downstream.**

[![PyPI](https://img.shields.io/pypi/v/gaugelink?style=flat-square&label=PyPI&color=1E6FA8)](https://pypi.org/project/gaugelink/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-1E6FA8?style=flat-square)](https://www.python.org/)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-1E6FA8?style=flat-square)](https://github.com/sofia2027/gaugelink/blob/main/LICENSE)
[![Open in Colab](https://img.shields.io/badge/Open%20in-Colab-F9AB00?style=flat-square&logo=googlecolab&logoColor=white)](https://colab.research.google.com/github/sofia2027/gaugelink/blob/main/notebooks/gaugelink.ipynb)

</div>

![Map of the Rhine with 236 gauges from five agencies, from Diepoldsau in Switzerland down to the Dutch coast, along all three branches](https://raw.githubusercontent.com/sofia2027/gaugelink/main/docs/media/rhine.png)

River measurements are easy to download, but the gauges come as loose dots. gaugelink takes
your list of gauges and

- puts each gauge on its river, and says how sure that is
- finds the gauges upstream and downstream, with the distance along the river
- follows the branches where a river splits, such as the Waal and the IJssel on the Rhine
- finds gauges that two agencies both publish
- checks whether two flow records agree, year by year

It works worldwide, with a list from [RivRetrieve](https://rivretrieve.github.io/)
or with your own.

**Never used Python? [Open the notebook in Google Colab](https://colab.research.google.com/github/sofia2027/gaugelink/blob/main/notebooks/gaugelink.ipynb)** and click ▶ on
each box, from top to bottom. It follows the Rhine from Switzerland to the sea, and then does
the same in a country that you choose, or with your own gauges. A Google account is all you need.

## Try it

```
pip install gaugelink
```

```python
import gaugelink as gl

rhine = "https://raw.githubusercontent.com/sofia2027/gaugelink/main/examples/rhine.csv"
placed = gl.place(rhine)

gl.downstream(placed, "ch_foen:2473")
```

This starts at Diepoldsau in Switzerland and finds 236 gauges from 5 agencies. Here are eight:

| km | name | agency | drains_km2 | sure | branch |
|---|---|---|---|---|---|
| 61.02 | KONSTANZ-RHEIN | de_pegelonline | 10,881.7 | high | |
| 226.92 | Basel, Rheinhalle | ch_foen | 35,878.0 | high | |
| 355.47 | Le Rhin à Strasbourg [EDF - Pont de l'Europe] | fr_hubeau | 39,649.0 | high | |
| 571.98 | MAINZ | de_pegelonline | 98,003.5 | high | |
| 769.94 | KÖLN | de_pegelonline | 144,039.8 | high | |
| 970.11 | Nijmegen, Waal | nl_rws | 159,312.4 | high | Waal |
| 1003.76 | Zutphen | nl_rws | 162,069.8 | high | IJssel |
| 1102.66 | Vlaardingen | nl_rws | 162,323.6 | high | |

In the Netherlands, the Rhine splits. `branch` says which branch a gauge is on. It is empty on
the line that the river map itself follows, here the Nederrijn and the Lek.

The first time, this downloads the river map of Europe and an outline of the world's regions
(83 MB together). After that it takes 10 to 20 seconds.

## What you can ask

| you want | you type |
|---|---|
| the gauges down the river | `gl.downstream(placed, "ch_foen:2473")` |
| the gauges up the river and its side rivers | `gl.upstream(placed, "ch_foen:2473")` |
| the next gauge downstream, for every gauge | `gl.links(placed)` |
| the gauges that two agencies publish | `gl.twins(placed)` |
| the places where rivers split | `gl.splits()` |
| whether two daily flow records agree | `gl.compare(a, b)` |
| what to cite | `gl.citation()` |

`placed` is a normal table. You can filter it, save it and open it again next week. Only
`place()` needs the river map, the rest works from the table alone.

```python
sure = placed[placed.sure == "high"]
gl.links(sure)

placed.to_csv("placed.csv", index=False)
gl.upstream("placed.csv", "ch_foen:2473")
```

## Where rivers split

The river map gives every river one way down. Its other branches are not linked to it. gaugelink
adds these links at 109 places on six continents. `gl.splits()` lists them with their sources
([the whole list](https://github.com/sofia2027/gaugelink/blob/main/src/gaugelink/splits.csv)).

- `downstream()` follows every branch. `upstream()` finds the gauges above the split, whichever
  branch you start on.
- `links()` gives a gauge just above a split one row for each branch.
- Without a published area, `drains_km2` on a branch counts all the land above the split, because
  water from there can reach the gauge.

A place is on the list when a public source says that the river splits there, and the river map
has the branch. Canals count if they carry water all year. Arms that only get water in floods,
irrigation canals and tidal channels are left out. Is a split missing?
[Open an issue](https://github.com/sofia2027/gaugelink/issues) with a link to a source.

## Where to get the gauges

**From RivRetrieve.** It lists more than 105,000 gauges in 33 countries, and its lists work as
they are. It needs Python 3.13.

```python
import rivretrieve as rr

gauges = rr.metadata(rr.find(provider="ch_foen"))
placed = gl.place(gauges)
```

`rr.providers()["provider_id"].to_list()` gives the names of all its lists.

**From your own work.** Give `place()` a CSV file or a table (pandas, GeoPandas or Polars) with
one row per gauge:

| column | can also be called | |
|---|---|---|
| `station_id` | `gauge_id`, `id` | needed |
| `latitude`, `longitude` | `lat`, `lon` | needed, in degrees |
| `drainage_area_km2` | `area_km2` | helps a lot to choose the right river |
| `river` | `river_name`, `water_body_name` | helps too, where there is no area |
| `agency` | `provider_id` | needed to find gauges that two agencies publish |
| `station_name` | `name` | helps to find those, and tells the river if it is like `MURRAY @ ALBURY` |

## What `place()` adds

Your own columns stay as they are. These are new:

| column | meaning |
|---|---|
| `gauge` | the gauge's id, written as `agency:station` |
| `river_id` | the piece of river it sits on (`HYRIV_ID` in HydroRIVERS) |
| `river_lat`, `river_lon` | the point on the river |
| `km_to_river`, `km_to_mouth` | distance to the river, and along the river to its end on the map |
| `drains_km2`, `drains_from` | land that drains to the gauge, and where that number comes from: the `agency`, its `twin` or the `river map` |
| `sure`, `why` | `high`, `middle`, `low` or `none`, and the reason in plain words |
| `site` | the same for all listings of one gauge |
| `branch_first`, `branch_last` | two numbers that `upstream`, `downstream` and `links` need |

## How it chooses the river

- **By size.** If the agency says how much land drains to the gauge, gaugelink takes the river
  nearby that has this size.
- **By distance.** If not, it takes the closest river, or a much larger one that is almost as close.
- **By name.** Then it asks up to six gauges nearby with the same river name. If none of them is
  on that river, but at least two, and half of all, are on another one, the gauge goes there too.
  The more of them agree, the further away that river may be, up to 2.5 km.

For example, the point for `MURRAY @ ALBURY` in Australia's list is 700 m from a small stream and
1.7 km from the Murray. Five of the six gauges nearby with this river name are on the Murray, so
that is where it goes. The column `why` tells you the reason for every gauge.

## How sure it is

Every gauge gets a label. Tested on the 105,327 gauges in RivRetrieve's list:

| `sure` | on a river of the right size | connected to its neighbour | share of all gauges |
|---|---|---|---|
| high | 91% | 99% | 56% |
| middle | 82% | 91% | 25% |
| low | 56% | 77% | 12% |

The other 7% get no river. Both tests show the hard case. For the first one, the drained areas
that agencies publish were hidden, and for the second one the names of the rivers. Normally
gaugelink uses both.

[How this was measured, and how to repeat it](https://github.com/sofia2027/gaugelink/tree/main/benchmarks)

## Do two records agree?

When two agencies publish the same gauge, their numbers should match. `compare()` checks that
per year, and also tries moving one record by one to three days. This is the Souris River near
Sherwood, where it flows from Canada into the USA. Both countries publish this gauge:

```python
import pandas as pd

souris = "https://raw.githubusercontent.com/sofia2027/gaugelink/main/examples/souris.csv"
flow = pd.read_csv(souris, index_col="date", parse_dates=True)

gl.compare(flow.usa, flow.canada)
```

| year | days | agree | agree_shifted | shift | verdict |
|---|---|---|---|---|---|
| 2016 | 366 | 0.918 | 0.263 | 0 | same |
| 2017 | 365 | 0.403 | 1.000 | 1 | b is 1 day late |
| 2018 | 365 | 0.367 | 1.000 | 1 | b is 1 day late |
| 2019 | 365 | 0.392 | 0.997 | 1 | b is 1 day late |
| 2020 | 336 | 1.000 | 0.407 | 0 | same |

From 2017 to 2019, the Canadian record (`b`) has the same values one day later. This looks like
a small automatic slip in the dates.

`agree` is the share of days on which both match, within 2%. `agree_shifted` is the same after
moving one record. Days with almost no flow are left out. `compare()` takes the tables that
`rr.fetch()` returns, too.

## Where it goes wrong

- **Splits that are not on the list.** There, gaugelink follows one branch only. For example, it
  does not link the gauge at Inuvik, on the East Channel of the Mackenzie, to the gauges above
  the delta.
- **River mouths and canals.** The map ends wide rivers early and has hardly any canals. The Elbe
  stops at Hamburg. Gauges further down get `low` or `none`.
- **Small streams.** The map leaves most of them out. A gauge that drains less than 10 km² is
  never more than `low`, and under 50 km² never more than `middle`.
- **Small winding rivers.** The map cuts their bends, so distances come out too short: by 19% on
  the Aller in Germany. Large rivers are closer. On the Rhine, distances are 3% too long.
- **Wrong positions.** If the list has a gauge in the wrong place, it lands on the wrong river,
  unless its area or its name shows the right one.
- **Two records that differ.** `compare()` says that they do, not which one is right.

## Where files are kept

gaugelink loads its river maps with [pyhydrosheds](https://github.com/sofia2027/pyhydrosheds).
Each region is downloaded once, 9 to 108 MB, and reused. `pyhydrosheds.cache_dir()` shows the
folder, and you can delete it to free the space.

## Credits

- **Rivers:** [HydroRIVERS](https://www.hydrosheds.org/products/hydrorivers) from HydroSHEDS,
  under its own [licence](https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf)
  (Appendix A). `gl.citation()` prints the text they ask for.
- **Gauges on the Rhine:** five agencies in Austria, France, Germany, the Netherlands and
  Switzerland, [listed here](https://github.com/sofia2027/gaugelink/tree/main/examples) with
  their terms.
- **Flow of the Souris River:** U.S. Geological Survey, and Environment and Climate Change
  Canada, [listed there too](https://github.com/sofia2027/gaugelink/tree/main/examples#souriscsv).
- **Places where rivers split:** each has its own source, see `gl.splits()`.
- **The list used for the Rhine and the tests:** [RivRetrieve](https://doi.org/10.5281/zenodo.25577404)
  by Nicolas Lazaro and colleagues.
- **Related work:** [Grey Nearing and colleagues](https://github.com/grey-nearing/geographical-bias-paper)
  merged 72 gauge archives into one list without doubles.
  [FlowNest](https://github.com/hellolulujiang/flownest) numbers rivers in the same way, on a
  finer map.

The code is MIT licensed. This is an unofficial package, not affiliated with HydroSHEDS, WWF or
any of the agencies.

## Development

```
pip install -e ".[test]"
pytest -m "not network"    # offline
pytest -m network          # with a small real river map
```
