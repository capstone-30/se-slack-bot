import logging
import time
import requests

logger = logging.getLogger(__name__)

OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"

# 1시간 TTL 캐시
_cache: dict = {}
CACHE_TTL = 3600

# OpenWeather condition code 의 앞자리로 분류한다. 800(맑음)만 801~804(구름)와 갈라진다.
WEATHER_EMOJI = {
    2: ":thunder_cloud_and_rain:",
    3: ":barely_sunny:",
    5: ":rain_cloud:",
    6: ":snowflake:",
    7: ":fog:",
    8: ":partly_sunny:",
}


class InvalidAPIKey(Exception):
    """OpenWeather 가 키를 거부했다(401). RequestException 이 아니므로 캐시 폴백을 타지 않는다."""


def fetch_weather(city: str, api_key: str) -> dict:
    cache_key = f"weather:{city}"
    cached = _cache.get(cache_key)
    if cached and time.time() - cached["timestamp"] < CACHE_TTL:
        logger.warning("날씨 캐시 사용: %s", city)
        return cached["data"]

    try:
        resp = requests.get(
            OPENWEATHER_URL,
            params={"q": city, "appid": api_key, "units": "metric", "lang": "kr"},
            timeout=10,
        )
        if resp.status_code == 401:
            raise InvalidAPIKey("OpenWeather API 키가 거부되었습니다(401). 키를 고치고 봇을 재시작하세요")
        resp.raise_for_status()
        data = resp.json()
        logger.debug("날씨 API 응답: %s", data)

        rain_prob = _fetch_rain_probability(city, api_key)
        result = {
            "city": data.get("name", city),
            "temp": round(data["main"]["temp"]),
            "feels_like": round(data["main"]["feels_like"]),
            "humidity": data["main"]["humidity"],
            "weather_id": data["weather"][0]["id"],
            "description": data["weather"][0]["description"],
            "rain_prob": rain_prob,
        }
        _cache[cache_key] = {"data": result, "timestamp": time.time()}
        return result

    except requests.RequestException as e:
        logger.error("날씨 API 호출 실패: %s", type(e).__name__)
        if cached:
            logger.warning("만료된 캐시 사용: %s", city)
            return cached["data"]
        raise requests.RequestException("날씨 API 호출 실패") from None


def _fetch_rain_probability(city: str, api_key: str) -> int:
    try:
        resp = requests.get(
            FORECAST_URL,
            params={"q": city, "appid": api_key, "units": "metric", "cnt": 1},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        pop = data["list"][0].get("pop", 0)
        return round(pop * 100)
    except Exception:
        return 0


def get_weather_emoji(weather_id: int) -> str:
    if weather_id == 800:
        return ":sunny:"
    return WEATHER_EMOJI.get(weather_id // 100, ":white_sun_cloud:")


def format_weather_fields(weather: dict) -> list[dict]:
    emoji = get_weather_emoji(weather["weather_id"])
    return [
        {"type": "mrkdwn", "text": f"*날씨*\n{emoji} {weather['description']}"},
        {"type": "mrkdwn", "text": f"*기온*\n{weather['temp']}°C (체감 {weather['feels_like']}°C)"},
        {"type": "mrkdwn", "text": f"*강수 확률*\n{weather['rain_prob']}%"},
        {"type": "mrkdwn", "text": f"*습도*\n{weather['humidity']}%"},
    ]


def build_weather_message(weather: dict) -> list[dict]:
    emoji = get_weather_emoji(weather["weather_id"])
    return [{
        "type": "section",
        "text": {"type": "mrkdwn", "text": f"*{emoji} {weather['city']} 현재 날씨*"},
        "fields": format_weather_fields(weather),
    }]
