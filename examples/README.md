# Example data

## rhine.csv

`rhine.csv` lists 1,286 river gauges on the Rhine, its branches and its side rivers, as far as
gaugelink puts them there. They come from the public lists of five agencies, taken from
[RivRetrieve](https://rivretrieve.github.io/) 0.3.2 on 27 December 2026. Only the columns that
gaugelink uses are in it, and positions are rounded to six decimals.

| `provider_id` | gauges | source | licence |
|---|---|---|---|
| `ch_foen` | 393 | Bundesamt für Umwelt BAFU, Hydrologische Beobachtungen, https://data.bafu.admin.ch/dataproduct-water-observations | [Open use, the source must be given](https://data.bafu.admin.ch/en/lizenz-und-quelle) |
| `at_ehyd` | 41 | Datenquelle: [ehyd.gv.at](https://ehyd.gv.at) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `de_pegelonline` | 168 | Wasserstraßen- und Schifffahrtsverwaltung des Bundes (WSV), [PEGELONLINE](https://www.pegelonline.wsv.de/) | [DL-DE Zero 2.0](https://www.govdata.de/dl-de/zero-2-0) |
| `fr_hubeau` | 443 | Service Central Vigicrues and other French producers, through [Hub'Eau, API Hydrométrie](https://hubeau.eaufrance.fr/page/api-hydrometrie), list of 21 September 2026 | [Licence Ouverte 2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2.0) |
| `nl_rws` | 241 | [Rijkswaterstaat Waterdata](https://rijkswaterstaatdata.nl/onze-data/waterdata/) | [CC0](https://www.rijkswaterstaat.nl/copyright) |

## souris.csv

`souris.csv` is the daily mean flow of the Souris River near Sherwood, just south of the border
between Canada and the USA, from 2016 to 2020, in m³/s. Both countries publish this gauge.

| column | station | source | terms |
|---|---|---|---|
| `usa` | `05114000` | U.S. Geological Survey, National Water Information System, https://doi.org/10.5066/F7P55KJN, read on 26 December 2026. Converted from ft³/s and rounded to four decimals | [Public domain](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) |
| `canada` | `05ND007` | Extracted from the Environment and Climate Change Canada Historical Hydrometric Data web site (https://wateroffice.ec.gc.ca/mainmenu/historical_data_index_e.html) on 26 December 2026 | [Free to copy and share, the source must be given](https://wateroffice.ec.gc.ca/disclaimer_info_e.html) |

From 2017 to 2019, the Canadian record has the same values one day later. This looks like a small
automatic slip in the dates. The gauge's own 15-minute readings fit the American ones.

## Using these files

The MIT licence of gaugelink covers the code. The files stay under the terms above, so name
these sources if you use them.
