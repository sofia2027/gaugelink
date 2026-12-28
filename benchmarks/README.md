# How often is gaugelink right?

Measured on 28 December 2026 with gaugelink 0.3.0, HydroRIVERS v1.0 and the gauges that
[RivRetrieve](https://rivretrieve.github.io/) 0.3.2 lists: 105,327 gauges with a position,
from 43 lists.

| `sure` | right size | neighbours connected | share of all gauges |
|---|---|---|---|
| high | 90.8% of 29,458 | 99.5% of 8,382 | 55.7% |
| middle | 81.9% of 14,637 | 91.1% of 5,994 | 24.6% |
| low | 56.5% of 4,680 | 77.0% of 4,446 | 12.3% |
| none | | | 7.4% |

**Right size.** For about half of the gauges, the agency publishes how much land drains to
them. Here these areas are hidden and every gauge is placed by its position and its name. It is
right when the land that drains to that spot on the map is within 20% of the hidden area. This is
the hard case, because gaugelink normally uses the area to choose the river. Gauges that drain
less than 50 km² are left out. So is the Argentine list `ar_snih`, whose areas are
unreliable. Brazil's areas come from the agency's own column.

**Neighbours connected.** Here the names of the rivers and of the gauges are hidden, because
gaugelink normally uses them, too. Then each gauge is paired with the closest other one, 2 to
30 km away, that the same agency puts on a river of the same name. They are right when one of the
two comes out downstream of the other. A pair counts under the less sure label of the two. Two
rivers can share a name, so not every miss is a mistake.

## What the names of the rivers change

With the published areas hidden, the names move 776 gauges with a known area to another river.
Before, 5% of them were on a river of the right size, and now 84% are. For 685 of them the size is
at least three times closer than before, and for 22 it is at least three times further off.

Another 475 gauges get a river for the first time, and 89% of them one of the right size.

## Gauges that two agencies publish

The two French lists use the same station codes, and one British list names the code of the
other. So the answer is known for these gauges:

| | found | wrong pairs |
|---|---|---|
| France (`fr_hubeau`, `fr_hydroportail`) | 100% of 6,409 | 0 |
| Britain (`uk_ea`, `uk_nrfa`) | 98.9% of 850 | 0 |

## Distances along the river

Germany publishes the river kilometre of its gauges. For 185 stretches of 10 km or more,
gaugelink gets 4,121 km in all, and the official count is 4,211 km. Of these stretches, 53% are
within 5%, 72% within 10% and 92% within 20%.

Large rivers come out close: Danube and Main +1%, Rhine +3%, Elbe +4%. Small winding rivers come
out too short, because the map cuts their bends: Lahn −17%, Aller −19%. The Ems and the Weser
are left out, because their official count starts twice.

## River mouths

HydroRIVERS ends the Elbe at Hamburg. Of the 24 gauges further down the Elbe, at Emden and
at Bremerhaven, 13 get no river and 11 get `low`. None gets `middle` or `high`.

## Speed

On a laptop, with the river maps already on it, 35,331 gauges in Europe take 10 to 25 seconds.
All 105,327 gauges take one to three minutes, and up to 1.8 GB of memory.

## Repeat it

[accuracy.py](accuracy.py) prints these numbers, except the memory. It uses only gaugelink's
public functions. It needs Python 3.13 and downloads the river maps of all regions the first
time (555 MB).

```
pip install gaugelink rivretrieve
python accuracy.py size
python accuracy.py names
python accuracy.py neighbours
python accuracy.py network
python accuracy.py speed
```
