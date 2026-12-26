# Example data

`rhine.csv` lists 1,193 river gauges on the Rhine and its side rivers, as far as gaugelink puts
them there. They come from the public lists of five agencies, taken from
[RivRetrieve](https://rivretrieve.github.io/) 0.3.2 on 26 December 2026. Only the columns that
gaugelink uses are in it, and positions are rounded to six decimals.

| `provider_id` | gauges | source | licence |
|---|---|---|---|
| `ch_foen` | 393 | Bundesamt für Umwelt BAFU, Hydrologische Beobachtungen, https://data.bafu.admin.ch/dataproduct-water-observations | [Open use, the source must be given](https://data.bafu.admin.ch/en/lizenz-und-quelle) |
| `at_ehyd` | 41 | Datenquelle: [ehyd.gv.at](https://ehyd.gv.at) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `de_pegelonline` | 168 | Wasserstraßen- und Schifffahrtsverwaltung des Bundes (WSV), [PEGELONLINE](https://www.pegelonline.wsv.de/) | [DL-DE Zero 2.0](https://www.govdata.de/dl-de/zero-2-0) |
| `fr_hubeau` | 439 | Service Central Vigicrues and other French producers, through [Hub'Eau, API Hydrométrie](https://hubeau.eaufrance.fr/page/api-hydrometrie), list of 21 September 2026 | [Licence Ouverte 2.0](https://www.data.gouv.fr/pages/legal/licences/etalab-2.0) |
| `nl_rws` | 152 | [Rijkswaterstaat Waterdata](https://rijkswaterstaatdata.nl/onze-data/waterdata/) | [CC0](https://www.rijkswaterstaat.nl/copyright) |

The MIT licence of gaugelink covers the code. This file stays under the terms above, so name
these sources if you use it.
