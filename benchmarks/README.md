# How often is gaugelink right?

Measured on 26 December 2026 with gaugelink 0.1.0, HydroRIVERS v1.0 and the gauges that
[RivRetrieve](https://rivretrieve.github.io/) 0.3.2 lists: 105,327 gauges with a position,
from 43 lists.

| `sure` | right size | neighbours connected | share of all gauges |
|---|---|---|---|
| high | 90.0% of 25,067 | 99.5% of 8,466 | 52.7% |
| middle | 81.7% of 16,495 | 90.9% of 5,914 | 25.4% |
| low | 63.5% of 6,737 | 76.9% of 4,434 | 13.9% |
| none | | | 8.1% |

**Right size.** For about half of the gauges, the agency publishes how much land drains to
them. Here these areas are hidden and every gauge is placed by its position alone. It is right
when the land that drains to that spot on the map is within 20% of the hidden area. This is the
hard case, because gaugelink normally uses the area to choose the river. Gauges that drain
less than 50 km² are left out. So is the Argentine list `ar_snih`, whose areas are
unreliable. Brazil's areas come from the agency's own column.

**Neighbours connected.** Each gauge is paired with the closest other one, 2 to 30 km away,
that the same agency puts on a river of the same name. They are right when one of the two
comes out downstream of the other. A pair counts under the less sure label of the two. Two
rivers can share a name, so not every miss is a mistake.

## Gauges that two agencies publish

The two French lists use the same station codes, and one British list names the code of the
other. So the answer is known for these gauges:

| | found | wrong pairs |
|---|---|---|
| France (`fr_hubeau`, `fr_hydroportail`) | 100% of 6,409 | 0 |
| Britain (`uk_ea`, `uk_nrfa`) | 98.9% of 850 | 0 |

## Distances along the river

Germany publishes the river kilometre of its gauges. For 184 stretches of 10 km or more,
gaugelink gets 4,121 km in all, and the official count is 4,198 km. Of these stretches, 53% are
within 5%, 71% within 10% and 92% within 20%.

Large rivers come out close: Danube and Main +1%, Rhine +3%, Elbe +4%. Small winding rivers come
out too short, because the map cuts their bends: Lahn −17%, Aller −19%. The Ems and the Weser
are left out, because their official count starts twice.

## River mouths

HydroRIVERS ends the Elbe at Hamburg. Of the 24 gauges further down the Elbe, at Emden and
at Bremerhaven, 13 get no river and 11 get `low`. None gets `middle` or `high`.

## Speed

With the river maps already on the computer, 35,214 gauges in Europe take about 10 seconds.
All 105,327 gauges take a little over a minute, and up to 1.4 GB of memory.

## Repeat it

[accuracy.py](accuracy.py) prints these numbers, except the memory. It uses only gaugelink's
public functions. It needs Python 3.13 and downloads the river maps of all regions the first
time (555 MB).

```
pip install gaugelink rivretrieve
python accuracy.py size
python accuracy.py network
python accuracy.py speed
```
