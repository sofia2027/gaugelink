"""Put river gauges on their river, and find the gauges upstream and downstream."""

import pyhydrosheds as _hs

from .branches import splits
from .comparing import compare
from .placing import place
from .walking import downstream, links, twins, upstream

__version__ = "0.1.0"
__all__ = ["citation", "compare", "downstream", "links", "place", "splits", "twins", "upstream"]


def citation() -> None:
    """Print what to cite when you publish something made with gaugelink."""
    print("gaugelink uses the river maps of HydroSHEDS, who ask for this text:\n")
    _hs.citation()
    print(
        "\nCite gaugelink as:\n"
        f"Lazar, S. (2026). gaugelink {__version__}. https://github.com/sofia2027/gaugelink\n\n"
        "And credit the agencies that measured your gauges."
    )
