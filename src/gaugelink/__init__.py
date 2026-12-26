"""Put river gauges on their river, and find the gauges upstream and downstream."""

from .placing import place
from .walking import downstream, links, twins, upstream

__version__ = "0.1.0"
__all__ = ["downstream", "links", "place", "twins", "upstream"]
