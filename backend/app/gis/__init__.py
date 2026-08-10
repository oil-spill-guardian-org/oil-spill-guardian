"""GIS / correlation services for Oil Spill Guardian.

``correlation_engine`` implements the product's fusion query: it joins a vessel
anomaly to satellite SAR oil-spill polygons in space (``ST_DWithin``) and time
(SAR acquisition window).
"""
