"""
Wayther — weather.py
Open-Meteo client: geocoding + current + hourly + 7-day forecast.
No API key required.
"""

import asyncio
from datetime import datetime
from typing import Optional
import httpx

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL  = "https://api.open-meteo.com/v1/forecast"

# WMO weather code → human description
WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Icy fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Heavy drizzle",
    61: "Light rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Light snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Moderate showers", 82: "Violent showers",
    85: "Light snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}

WMO_EMOJI = {
    0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️",
    45: "🌫️", 48: "🌫️",
    51: "🌦️", 53: "🌦️", 55: "🌧️",
    61: "🌧️", 63: "🌧️", 65: "🌧️",
    71: "🌨️", 73: "🌨️", 75: "❄️", 77: "❄️",
    80: "🌦️", 81: "🌧️", 82: "⛈️",
    85: "🌨️", 86: "❄️",
    95: "⛈️", 96: "⛈️", 99: "⛈️",
}


INDIA_BIAS_CITIES = {
    "goa", "pune", "nashik", "nagpur", "aurangabad", "surat", "vadodara",
    "rajkot", "patna", "bhopal", "indore", "agra", "varanasi", "lucknow",
    "kanpur", "allahabad", "prayagraj", "dehradun", "shimla", "manali",
    "dharamshala", "mussoorie", "ooty", "kodaikanal", "coorg", "munnar",
    "pondicherry", "puducherry", "mysore", "mysuru", "hubli", "mangalore",
    "vizag", "visakhapatnam", "vijayawada", "tirupati", "madurai", "coimbatore",
    "trichy", "tiruchirappalli", "thrissur", "kozhikode", "calicut",
    "kochi", "cochin", "trivandrum", "thiruvananthapuram", "bhubaneswar",
    "cuttack", "guwahati", "imphal", "shillong", "aizawl", "kohima",
    "gangtok", "itanagar", "agartala", "port blair",
}


async def geocode(city: str) -> Optional[dict]:
    """Return {name, country, lat, lon, timezone} for the best match, or None.
    Biases towards India for known Indian city names."""
    # If it looks like an Indian city with no country qualifier, add India hint
    query = city
    if city.lower().split(",")[0].strip() in INDIA_BIAS_CITIES:
        query = f"{city}, India"

    async with httpx.AsyncClient(timeout=10) as client:
        # First try with India bias
        r = await client.get(GEOCODING_URL, params={
            "name": query, "count": 5, "language": "en", "format": "json"
        })
        r.raise_for_status()
        results = r.json().get("results") or []

        # Prefer India results
        india_results = [loc for loc in results if loc.get("country_code") == "IN"]
        loc = (india_results or results or [None])[0]
        if not loc:
            return None

        return {
            "name":     loc.get("name", city),
            "country":  loc.get("country", ""),
            "state":    loc.get("admin1", ""),
            "lat":      loc["latitude"],
            "lon":      loc["longitude"],
            "timezone": loc.get("timezone", "auto"),
        }


async def get_forecast(city: str) -> Optional[dict]:
    """
    Fetch full forecast for a city name.

    Returns:
    {
      "location": { name, country, state, lat, lon },
      "current":  { temp_c, feels_like_c, humidity, wind_kph, description, emoji, time },
      "hourly":   [ { time, temp_c, description, emoji, precip_mm, wind_kph }, ... ] (next 24h),
      "daily":    [ { date, label, max_c, min_c, description, emoji, precip_mm, uv_index }, ... ] (7 days),
      "summary":  "Plain-English summary string for LLM context"
    }
    Returns None if city not found.
    """
    loc = await geocode(city)
    if not loc:
        return None

    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(FORECAST_URL, params={
            "latitude":           loc["lat"],
            "longitude":          loc["lon"],
            "timezone":           loc["timezone"],
            "current":            "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weathercode",
            "hourly":             "temperature_2m,weathercode,precipitation,wind_speed_10m",
            "daily":              "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum,uv_index_max",
            "forecast_days":      7,
            "wind_speed_unit":    "kmh",
        })
        r.raise_for_status()
        data = r.json()

    # ── Current ───────────────────────────────────────────────────────────────
    cur = data["current"]
    wcode = cur["weathercode"]
    current = {
        "temp_c":       round(cur["temperature_2m"]),
        "feels_like_c": round(cur["apparent_temperature"]),
        "humidity":     cur["relative_humidity_2m"],
        "wind_kph":     round(cur["wind_speed_10m"]),
        "description":  WMO_CODES.get(wcode, "Unknown"),
        "emoji":        WMO_EMOJI.get(wcode, "🌡️"),
        "time":         cur["time"],
    }

    # ── Hourly (next 24 slots) ────────────────────────────────────────────────
    h = data["hourly"]
    now_str = cur["time"][:13]  # "2024-01-15T14"
    hourly = []
    for i, t in enumerate(h["time"]):
        if t[:13] < now_str:
            continue
        if len(hourly) >= 24:
            break
        wc = h["weathercode"][i]
        hourly.append({
            "time":        t,
            "temp_c":      round(h["temperature_2m"][i]),
            "description": WMO_CODES.get(wc, "Unknown"),
            "emoji":       WMO_EMOJI.get(wc, "🌡️"),
            "precip_mm":   round(h["precipitation"][i], 1),
            "wind_kph":    round(h["wind_speed_10m"][i]),
        })

    # ── Daily (7 days) ────────────────────────────────────────────────────────
    d = data["daily"]
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    today = datetime.now().date()
    daily = []
    for i, date_str in enumerate(d["time"]):
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        delta = (date_obj - today).days
        if delta == 0:
            label = "Today"
        elif delta == 1:
            label = "Tomorrow"
        else:
            label = day_names[date_obj.weekday()]
        wc = d["weathercode"][i]
        daily.append({
            "date":       date_str,
            "label":      label,
            "max_c":      round(d["temperature_2m_max"][i]),
            "min_c":      round(d["temperature_2m_min"][i]),
            "description": WMO_CODES.get(wc, "Unknown"),
            "emoji":      WMO_EMOJI.get(wc, "🌡️"),
            "precip_mm":  round(d["precipitation_sum"][i], 1),
            "uv_index":   round(d["uv_index_max"][i], 1),
        })

    # ── Plain-English summary for LLM ─────────────────────────────────────────
    loc_str = f"{loc['name']}, {loc['state'] or loc['country']}".strip(", ")
    rain_days = [day for day in daily if day["precip_mm"] > 2]
    rain_note = f"{len(rain_days)} rainy day(s)" if rain_days else "no significant rain"
    summary = (
        f"Weather in {loc_str}: Currently {current['temp_c']}°C, {current['description'].lower()}. "
        f"Feels like {current['feels_like_c']}°C, humidity {current['humidity']}%, wind {current['wind_kph']} km/h. "
        f"7-day forecast: highs {min(d['max_c'] for d in daily)}–{max(d['max_c'] for d in daily)}°C, "
        f"lows {min(d['min_c'] for d in daily)}–{max(d['min_c'] for d in daily)}°C, {rain_note}. "
        f"UV index up to {max(d['uv_index'] for d in daily)}."
    )

    return {
        "location": loc,
        "current":  current,
        "hourly":   hourly,
        "daily":    daily,
        "summary":  summary,
    }
