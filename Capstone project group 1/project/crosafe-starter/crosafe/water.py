"""Winter wheat field-budget scenarios using FAO-56 table 12 and FAO application efficiencies."""
from calendar import monthrange
from datetime import date, timedelta
from math import isfinite
from statistics import mean

import httpx

from .wheat_calendar import KC, SEASON_DAYS, wheat_kc

EFFICIENCY = {"surface": 0.60, "sprinkler": 0.75, "drip": 0.90}


def period(client, endpoint, start, end, params):
    response = client.get(endpoint, params={**params, "start_date": start, "end_date": end})
    response.raise_for_status()
    daily = response.json()["daily"]
    dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if daily["time"] != [day.isoformat() for day in dates]:
        raise ValueError("Incomplete date coverage")
    values = {}
    for day, et, rain in zip(dates, daily["et0_fao_evapotranspiration"], daily["precipitation_sum"], strict=True):
        if any(value is None or not isfinite(value) or value < 0 for value in (et, rain)):
            continue
        values[day] = (et, rain)
    return values


def totals(values, start, days):
    rows = [values[start + timedelta(days=i)] for i in range(days)]
    return tuple(map(sum, zip(*rows)))


def budget(field, stage, method, today, days, key, depletion=None, trigger=None, flow_m3_h=None,
           planting_date=None):
    if planting_date is not None:
        days = min(days, SEASON_DAYS - (today - planting_date).days)
    params = {"latitude": field["latitude"], "longitude": field["longitude"], "timezone": "Asia/Damascus",
              "daily": "et0_fao_evapotranspiration,precipitation_sum"}
    if key:
        params["apikey"] = key
    prefix = "customer-" if key else ""
    starts = [date(y, today.month, min(today.day, monthrange(y, today.month)[1]))
              for y in range(today.year - 5, today.year)]
    span = timedelta(days=days - 1)
    with httpx.Client(timeout=12) as client:
        forecast = period(client, f"https://{prefix}api.open-meteo.com/v1/forecast", today, today + span, params)
        et, rain = totals(forecast, today, days)
        try:
            history = period(client, f"https://{prefix}archive-api.open-meteo.com/v1/archive",
                             starts[0], starts[-1] + span, {**params, "models": "era5_land"})
            samples = [totals(history, start, days) for start in starts
                       if all(start + timedelta(days=i) in history for i in range(days))]
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            samples = []
    coefficients = {
        day: KC[stage] if planting_date is None else wheat_kc((day - planting_date).days)
        for day in forecast
    }
    demand = sum(coefficients[day] * et0 for day, (et0, _) in forecast.items())
    result = calculate(float(field["area_ha"]), coefficients[today], demand, method, et, rain, samples, today, days)
    if depletion is not None and trigger is not None:
        result["moisture_checks"] = [
            first_threshold_day(forecast, coefficients, depletion, trigger, rain_credit)
            for rain_credit in (0, 1)
        ]
        if method and (planting_date is not None or stage in {"initial_unfrozen", "mid"}):
            result["irrigation_schedule"] = irrigation_schedule(
                forecast, coefficients, depletion, trigger, float(field["area_ha"]),
                EFFICIENCY[method], flow_m3_h,
            )
    return result


def irrigation_schedule(forecast, coefficients, depletion, trigger, area, efficiency, flow):
    """Estimate early-day refills from a daily root-zone water balance."""
    schedule = []
    for day, (et0, rain) in sorted(forecast.items()):
        row = {"day": day, "rain_mm": rain, "delivery_m3": None, "hours": None, "action": "check"}
        schedule.append(row)
        if depletion is None:
            continue
        crop_use = coefficients[day] * et0
        # Credit forecast rain before irrigation only to the extent it can fill the starting deficit.
        starting_deficit = max(0, depletion - rain)
        projected = starting_deficit + crop_use
        if projected < trigger:
            row.update(action="wait", delivery_m3=0, hours=0 if flow else None)
            depletion = projected
        elif starting_deficit > 0:
            delivery = starting_deficit * area * 10 / efficiency
            hours = delivery / flow if flow else None
            if not isfinite(delivery) or (hours is not None and hours > 24):
                row.update(action="capacity", delivery_m3=delivery if isfinite(delivery) else None)
                depletion = None
            else:
                row.update(action="irrigate", delivery_m3=delivery, hours=hours)
                depletion = crop_use if crop_use < trigger else None
        else:
            # The crop can cross the threshold later today without room for an early refill.
            depletion = None
    return schedule


def first_threshold_day(forecast, coefficients, depletion, trigger, rain_credit):
    """Track forecast root-zone depletion before any planned irrigation."""
    for day, (et0, rain) in sorted(forecast.items()):
        if depletion >= trigger:
            return day
        depletion = max(0, depletion + coefficients[day] * et0 - rain_credit * rain)
        if depletion >= trigger:
            return day
    return None


def calculate(area, kc, demand, method, et, rain, samples, today, days):
    volume = area * 10  # One mm over one hectare is ten cubic metres.
    result = {"start": today, "end": today + timedelta(days=days - 1), "kc": kc,
              "et0_mm": et, "rain_mm": rain, "crop_demand_m3": demand * volume,
              "historical_samples": len(samples)}
    if samples:
        result.update(history_et0_mm=mean(x[0] for x in samples), history_rain_mm=mean(x[1] for x in samples))
    if method:
        efficiency = EFFICIENCY[method]
        net = [max(0, demand - rain) * volume, demand * volume]
        gross = [value / efficiency for value in net]
        result.update(efficiency=efficiency, gross_m3=gross,
                      application_loss_m3=[g - n for g, n in zip(gross, net)])
    return result
