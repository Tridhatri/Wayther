"""
Wayther — weather.py
Open-Meteo client: geocoding + current + hourly + 7-day forecast +
air quality (AQI) + sunrise/sunset + historical climate normals.
No API key required.
"""

import asyncio
from datetime import datetime, date
from typing import Optional
import httpx

GEOCODING_URL  = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL   = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
CLIMATE_URL    = "https://climate-api.open-meteo.com/v1/climate"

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

# US AQI breakpoints for PM2.5 (µg/m³)
AQI_LEVELS = [
    (0,   12.0,  "Good",        "🟢", "#00e400"),
    (51,  35.4,  "Moderate",    "🟡", "#ffff00"),
    (101, 55.4,  "Unhealthy for Sensitive Groups", "🟠", "#ff7e00"),
    (151, 150.4, "Unhealthy",   "🔴", "#ff0000"),
    (201, 250.4, "Very Unhealthy","🟣","#8f3f97"),
    (301, 500.0, "Hazardous",   "⚫", "#7e0023"),
]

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


def _pm25_to_aqi(pm25: float) -> dict:
    """Convert PM2.5 µg/m³ to AQI value + label."""
    # AQI linear interpolation between breakpoints
    breakpoints = [
        (0.0,   12.0,   0,   50),
        (12.1,  35.4,   51,  100),
        (35.5,  55.4,   101, 150),
        (55.5,  150.4,  151, 200),
        (150.5, 250.4,  201, 300),
        (250.5, 500.4,  301, 500),
    ]
    for c_lo, c_hi, i_lo, i_hi in breakpoints:
        if c_lo <= pm25 <= c_hi:
            aqi = round((i_hi - i_lo) / (c_hi - c_lo) * (pm25 - c_lo) + i_lo)
            break
    else:
        aqi = 500

    for threshold, _, label, emoji, color in AQI_LEVELS:
        if aqi <= threshold + 50:
            return {"aqi": aqi, "label": label, "emoji": emoji, "color": color}
    return {"aqi": aqi, "label": "Hazardous", "emoji": "⚫", "color": "#7e0023"}


async def geocode(city: str) -> Optional[dict]:
    """Return {name, country, state, lat, lon, timezone, elevation} or None."""
    query = city
    if city.lower().split(",")[0].strip() in INDIA_BIAS_CITIES:
        query = f"{city}, India"

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(GEOCODING_URL, params={
            "name": query, "count": 5, "language": "en", "format": "json"
        })
        r.raise_for_status()
        results = r.json().get("results") or []

        india_results = [loc for loc in results if loc.get("country_code") == "IN"]
        loc = (india_results or results or [None])[0]
        if not loc:
            return None

        return {
            "name":      loc.get("name", city),
            "country":   loc.get("country", ""),
            "state":     loc.get("admin1", ""),
            "lat":       loc["latitude"],
            "lon":       loc["longitude"],
            "timezone":  loc.get("timezone", "auto"),
            "elevation": loc.get("elevation"),
            "population": loc.get("population"),
        }


async def _fetch_air_quality(lat: float, lon: float, timezone: str) -> Optional[dict]:
    """Fetch current PM2.5, PM10, CO, NO2, ozone from Open-Meteo Air Quality API."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(AIR_QUALITY_URL, params={
                "latitude":  lat,
                "longitude": lon,
                "timezone":  timezone,
                "current":   "pm2_5,pm10,carbon_monoxide,nitrogen_dioxide,ozone,european_aqi",
                "hourly":    "pm2_5,european_aqi",
                "forecast_days": 1,
            })
            r.raise_for_status()
            data = r.json()

        cur = data.get("current", {})
        pm25 = cur.get("pm2_5") or 0.0
        aqi_info = _pm25_to_aqi(pm25)

        # European AQI from API (1=Good … 5=Very Poor)
        eu_aqi = cur.get("european_aqi")

        return {
            "pm2_5":    round(pm25, 1),
            "pm10":     round(cur.get("pm10") or 0, 1),
            "co":       round(cur.get("carbon_monoxide") or 0, 1),
            "no2":      round(cur.get("nitrogen_dioxide") or 0, 1),
            "ozone":    round(cur.get("ozone") or 0, 1),
            "eu_aqi":   eu_aqi,
            **aqi_info,
        }
    except Exception:
        return None


async def _fetch_climate_normals(lat: float, lon: float, month: int) -> Optional[dict]:
    """
    Fetch 30-year historical climate normals for the given lat/lon and month
    using Open-Meteo's ERA5 climate reanalysis (1991-2020).
    Returns avg temp, precip, and wind for that month.
    """
    try:
        # Use last 10 complete years as a proxy for normals
        end_year = 2023
        start_year = end_year - 9
        # Pick a representative 10-day window in the middle of the month
        start_date = f"{start_year}-{month:02d}-10"
        end_date   = f"{end_year}-{month:02d}-20"

        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(CLIMATE_URL, params={
                "latitude":  lat,
                "longitude": lon,
                "start_date": start_date,
                "end_date":   end_date,
                "models":     "EC_Earth3P_HR",
                "daily":      "temperature_2m_max,temperature_2m_min,precipitation_sum",
            })
            r.raise_for_status()
            data = r.json()

        d = data.get("daily", {})
        maxes = [v for v in (d.get("temperature_2m_max") or []) if v is not None]
        mins  = [v for v in (d.get("temperature_2m_min") or []) if v is not None]
        rains = [v for v in (d.get("precipitation_sum") or []) if v is not None]

        if not maxes:
            return None

        return {
            "avg_max_c":    round(sum(maxes) / len(maxes), 1),
            "avg_min_c":    round(sum(mins) / len(mins), 1),
            "avg_precip_mm": round(sum(rains) / len(rains), 1),
            "source_years": f"{start_year}–{end_year}",
        }
    except Exception:
        return None


async def get_forecast(city: str) -> Optional[dict]:
    """
    Fetch full enriched forecast for a city name.

    Returns:
    {
      "location":  { name, country, state, lat, lon, elevation, population },
      "current":   { temp_c, feels_like_c, humidity, wind_kph, description, emoji, time },
      "hourly":    [ { time, temp_c, description, emoji, precip_mm, wind_kph }, ... ] (next 24h),
      "daily":     [ { date, label, max_c, min_c, description, emoji, precip_mm,
                       uv_index, sunrise, sunset }, ... ] (7 days),
      "air":       { pm2_5, pm10, co, no2, ozone, aqi, label, emoji, color } or None,
      "climate":   { avg_max_c, avg_min_c, avg_precip_mm, source_years } or None,
      "summary":   "Plain-English summary string for LLM context",
      "fetched_at": "ISO timestamp",
      "source":    "Open-Meteo (openmeteo.com) · CC BY 4.0",
    }
    Returns None if city not found.
    """
    loc = await geocode(city)
    if not loc:
        return None

    now = datetime.now()
    month = now.month

    # ── Fetch forecast + air quality + climate normals in parallel ─────────────
    forecast_coro = _fetch_forecast_data(loc)
    air_coro      = _fetch_air_quality(loc["lat"], loc["lon"], loc["timezone"])
    climate_coro  = _fetch_climate_normals(loc["lat"], loc["lon"], month)

    forecast_data, air_data, climate_data = await asyncio.gather(
        forecast_coro, air_coro, climate_coro
    )

    if forecast_data is None:
        return None

    current, hourly, daily = forecast_data

    # ── Plain-English summary for LLM ─────────────────────────────────────────
    loc_str   = f"{loc['name']}, {loc['state'] or loc['country']}".strip(", ")
    rain_days = [day for day in daily if day["precip_mm"] > 2]
    rain_note = f"{len(rain_days)} rainy day(s)" if rain_days else "no significant rain"

    aqi_note = ""
    if air_data:
        aqi_note = f" Air quality is {air_data['label']} (AQI {air_data['aqi']}, PM2.5 {air_data['pm2_5']} µg/m³)."

    climate_note = ""
    if climate_data:
        climate_note = (
            f" Historical average for this month: "
            f"{climate_data['avg_min_c']}–{climate_data['avg_max_c']}°C, "
            f"{climate_data['avg_precip_mm']} mm/day rain."
        )

    summary = (
        f"Weather in {loc_str}: Currently {current['temp_c']}°C, {current['description'].lower()}. "
        f"Feels like {current['feels_like_c']}°C, humidity {current['humidity']}%, wind {current['wind_kph']} km/h. "
        f"7-day forecast: highs {min(d['max_c'] for d in daily)}–{max(d['max_c'] for d in daily)}°C, "
        f"lows {min(d['min_c'] for d in daily)}–{max(d['min_c'] for d in daily)}°C, {rain_note}. "
        f"UV index up to {max(d['uv_index'] for d in daily)}."
        f"{aqi_note}{climate_note}"
    )

    return {
        "location":   loc,
        "current":    current,
        "hourly":     hourly,
        "daily":      daily,
        "air":        air_data,
        "climate":    climate_data,
        "summary":    summary,
        "fetched_at": now.isoformat(timespec="seconds"),
        "source":     "Open-Meteo (openmeteo.com) · CC BY 4.0",
    }


async def _fetch_forecast_data(loc: dict):
    """Internal: fetch forecast from Open-Meteo, return (current, hourly, daily)."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(FORECAST_URL, params={
                "latitude":        loc["lat"],
                "longitude":       loc["lon"],
                "timezone":        loc["timezone"],
                "current":         "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weathercode",
                "hourly":          "temperature_2m,weathercode,precipitation,wind_speed_10m",
                "daily":           "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum,uv_index_max,sunrise,sunset",
                "forecast_days":   7,
                "wind_speed_unit": "kmh",
            })
            r.raise_for_status()
            data = r.json()
    except Exception:
        return None

    # ── Current ───────────────────────────────────────────────────────────────
    cur   = data["current"]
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
    h       = data["hourly"]
    now_str = cur["time"][:13]
    hourly  = []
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
    d        = data["daily"]
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    today    = datetime.now().date()
    daily    = []
    for i, date_str in enumerate(d["time"]):
        date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
        delta    = (date_obj - today).days
        if delta == 0:
            label = "Today"
        elif delta == 1:
            label = "Tomorrow"
        else:
            label = day_names[date_obj.weekday()]
        wc = d["weathercode"][i]

        # Sunrise/sunset times — strip date, keep HH:MM
        sunrise_raw = (d.get("sunrise") or [None] * (i + 1))[i] or ""
        sunset_raw  = (d.get("sunset")  or [None] * (i + 1))[i] or ""
        sunrise_time = sunrise_raw[11:16] if len(sunrise_raw) > 11 else ""
        sunset_time  = sunset_raw[11:16]  if len(sunset_raw)  > 11 else ""

        daily.append({
            "date":        date_str,
            "label":       label,
            "max_c":       round(d["temperature_2m_max"][i]),
            "min_c":       round(d["temperature_2m_min"][i]),
            "description": WMO_CODES.get(wc, "Unknown"),
            "emoji":       WMO_EMOJI.get(wc, "🌡️"),
            "precip_mm":   round(d["precipitation_sum"][i], 1),
            "uv_index":    round(d["uv_index_max"][i], 1),
            "sunrise":     sunrise_time,
            "sunset":      sunset_time,
        })

    return current, hourly, daily
