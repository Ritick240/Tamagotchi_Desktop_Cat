from byte_pet import weather
from byte_pet.weather import (CLEAR, CLOUDY, FOG, RAIN, SNOW, THUNDER, WeatherService,
                              condition, parse_current, parse_geocode, parse_ipgeo, remark_for)


def test_condition_maps_wmo_codes():
    assert condition(0) == CLEAR
    assert condition(3) == CLOUDY
    assert condition(48) == FOG
    assert condition(65) == RAIN
    assert condition(81) == RAIN
    assert condition(75) == SNOW
    assert condition(95) == THUNDER
    assert condition(9999) == CLEAR          # unknown -> clear


def test_remark_for_uses_category_and_temperature():
    assert remark_for(65) in weather.WEATHER_REMARKS[RAIN]
    assert remark_for(0, temp_c=20) in weather.WEATHER_REMARKS[CLEAR]
    assert remark_for(0, temp_c=38) in weather.WEATHER_REMARKS["hot"]
    assert remark_for(2, temp_c=-5) in weather.WEATHER_REMARKS["cold"]
    # temperature only reflavours clear/cloudy, never rain/snow
    assert remark_for(65, temp_c=1) in weather.WEATHER_REMARKS[RAIN]


def test_parse_current():
    ok = {"current": {"weather_code": 61, "temperature_2m": 18.4}}
    assert parse_current(ok) == (61, 18.4)
    assert parse_current({"current": {"weather_code": 3}}) == (3, None)
    assert parse_current({"current": {}}) is None
    assert parse_current({}) is None


def test_parse_geocode():
    obj = {"results": [{"latitude": 26.85, "longitude": 80.95, "name": "Lucknow"}]}
    assert parse_geocode(obj) == (26.85, 80.95, "Lucknow")
    assert parse_geocode({"results": []}) is None
    assert parse_geocode({}) is None


def test_parse_ipgeo():
    assert parse_ipgeo({"latitude": 26.8, "longitude": 80.9, "city": "Lucknow"}) == (26.8, 80.9, "Lucknow")
    assert parse_ipgeo({"city": "x"}) is None
    assert parse_ipgeo({}) is None


def test_service_reports_only_when_the_category_changes(qapp):
    svc = WeatherService()
    got = []
    svc.report.connect(lambda code, temp: got.append((code, None if temp != temp else temp)))
    loc = (26.85, 80.95, "Lucknow")
    svc._done(loc, (61, 10.0))      # rain -> report
    svc._done(loc, (63, 11.0))      # still rain -> quiet
    svc._done(loc, (0, 20.0))       # clear -> report
    svc._done(loc, None)            # failed fetch -> quiet
    assert got == [(61, 10.0), (0, 20.0)]
    assert svc._loc == loc          # a successful location is remembered


def test_service_poll_does_nothing_when_disabled(qapp):
    svc = WeatherService()
    svc._poll()                      # not configured/enabled
    assert not svc._busy
