"""Approximate centre coordinates of some Bangladesh districts.

Convenience only: the backend owns zones and should normally pass a zone's lat/lon.
These let the demo call /weather/alerts?district=rajshahi without knowing coordinates.
"""
DISTRICTS: dict[str, tuple[float, float]] = {
    "dhaka": (23.8103, 90.4125),
    "gazipur": (23.9999, 90.4203),
    "mymensingh": (24.7471, 90.4203),
    "rajshahi": (24.3745, 88.6042),
    "bogura": (24.8465, 89.3773),
    "rangpur": (25.7439, 89.2752),
    "dinajpur": (25.6217, 88.6355),
    "khulna": (22.8456, 89.5403),
    "jashore": (23.1664, 89.2081),
    "barishal": (22.7010, 90.3535),
    "sylhet": (24.8949, 91.8687),
    "chattogram": (22.3569, 91.7832),
    "cumilla": (23.4607, 91.1809),
    "faridpur": (23.6071, 89.8429),
    "kushtia": (23.9013, 89.1205),
    "tangail": (24.2513, 89.9167),
}
