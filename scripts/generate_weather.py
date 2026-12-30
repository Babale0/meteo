#!/usr/bin/env python3
"""
Générateur de tableau de bord météo E-Ink 758x1024 (Avully + bandeau Genève)
pour Kobo Nia via Open-Meteo (modèles MétéoSuisse ICON-CH1/CH2).

Produit :
  - meteo.svg : rendu vectoriel exact 758x1024 noir & blanc
  - meteo.png : image PNG 758x1024 niveaux de gris (via rsvg-convert + Pillow si disponibles)
"""

import datetime
import html
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

# ======================================================================
# CONFIGURATION
# ======================================================================
LOCATIONS = [
    {"name": "Avully", "latitude": 46.1700, "longitude": 6.0010},
    {"name": "Genève", "latitude": 46.2044, "longitude": 6.1432},
]
TIMEZONE = "Europe/Zurich"
WIDTH = 758
HEIGHT = 1024
FONT_FAMILY = "DejaVu Sans, Arial, Helvetica, sans-serif"

DAYS_FR = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]
MONTHS_SHORT_FR = [
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
]
WIND_DIRS_FR = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]


# ======================================================================
# DONNÉES OPEN-METEO
# ======================================================================
def fetch_open_meteo():
    lats = ",".join(str(loc["latitude"]) for loc in LOCATIONS)
    lons = ",".join(str(loc["longitude"]) for loc in LOCATIONS)
    params = urllib.parse.urlencode({
        "latitude": lats,
        "longitude": lons,
        "current": "temperature_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m,wind_direction_10m",
        "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": TIMEZONE,
        "forecast_days": 4,
    })
    url = "https://api.open-meteo.com/v1/forecast?" + params
    req = urllib.request.Request(url, headers={"User-Agent": "KoboNiaWeatherHub/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data if isinstance(data, list) else [data]


# ======================================================================
# UTILITAIRES FORMATAGE
# ======================================================================
def esc(text):
    return html.escape(str(text), quote=True)


def rval(val):
    if val is None:
        return "--"
    return str(int(round(float(val))))


def rprob(val):
    if val is None:
        return "0"
    return str(int(round(float(val))))


def wind_dir_fr(deg):
    if deg is None:
        return ""
    idx = int(round((float(deg) % 360.0) / 45.0)) % 8
    return WIND_DIRS_FR[idx]


def parse_iso_date(date_str):
    y, m, d = [int(x) for x in date_str.split("-")[:3]]
    return datetime.date(y, m, d)


def format_full_date_fr(d):
    return "{} {} {}".format(DAYS_FR[d.weekday()], d.day, MONTHS_FR[d.month - 1])


def format_short_date_fr(d):
    return "{} {}".format(d.day, MONTHS_SHORT_FR[d.month - 1])


def snap_display_hhmm(dt):
    """Arrondit l'heure affichee (MAJ HH:MM) au creneau rond le plus proche :
    - toutes les 10 min entre 06:25 et 07:14 (06:30, 06:40, 06:50, 07:00, 07:10)
    - toutes les 30 min le reste du temps (06:00, 07:30, 08:00, ..., 21:00)
    """
    total_min = dt.hour * 60 + dt.minute
    if 385 <= total_min <= 434:
        snapped = ((total_min + 5) // 10) * 10
    else:
        snapped = (((total_min + 15) // 30) * 30) % 1440
    return "{:02d}:{:02d}".format(snapped // 60, snapped % 60)


def now_local_hhmm(fallback_iso):
    if ZoneInfo is not None:
        try:
            now = datetime.datetime.now(ZoneInfo(TIMEZONE))
            return snap_display_hhmm(now)
        except Exception:
            pass
    if fallback_iso and len(fallback_iso) >= 16:
        try:
            hh, mm = int(fallback_iso[11:13]), int(fallback_iso[14:16])
            return snap_display_hhmm(datetime.datetime(2000, 1, 1, hh, mm))
        except Exception:
            return fallback_iso[11:16]
    return snap_display_hhmm(datetime.datetime.now())


def weather_label_fr(code, is_day):
    mapping = {
        0: "Ciel dégagé" if is_day else "Nuit claire",
        1: "Peu nuageux" if is_day else "Nuit peu nuageuse",
        2: "Partiellement nuageux",
        3: "Couvert",
        45: "Brouillard",
        48: "Brouillard givrant",
        51: "Bruine légère",
        53: "Bruine modérée",
        55: "Bruine dense",
        56: "Bruine verglaçante",
        57: "Bruine verglaçante",
        61: "Pluie faible",
        63: "Pluie modérée",
        65: "Pluie forte",
        66: "Pluie verglaçante",
        67: "Pluie verglaçante",
        71: "Neige faible",
        73: "Neige modérée",
        75: "Neige forte",
        77: "Grains de neige",
        80: "Averses faibles",
        81: "Averses modérées",
        82: "Averses fortes",
        85: "Averses de neige",
        86: "Averses de neige",
        95: "Orage",
        96: "Orage et grêle",
        99: "Orage et grêle",
    }
    return mapping.get(int(code) if code is not None else -1, "Temps variable")


# ======================================================================
# ICÔNES VECTORIELLES E-INK (VIEWBOX 0 0 64 64)
# ======================================================================
def weather_icon_inner(code, is_day):
    code = int(code) if code is not None else -1
    cloud_main = (
        '<path d="M18 46 H47 C52.2 46 56.5 41.8 56.5 36.5 C56.5 31.5 52.7 27.4 47.8 27 '
        'C46.2 20.2 40.1 15 32.8 15 C24.8 15 18.2 21.1 17.6 29 C13.1 29.7 9.5 33.4 9.5 38 '
        'C9.5 42.5 13.3 46 18 46 Z" fill="#FFFFFF" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
    )
    cloud_high_white = (
        '<path d="M18 38 H47 C52 38 56 34.2 56 29.4 C56 24.8 52.4 21.1 47.8 20.7 '
        'C46.3 14.5 40.6 10 33.5 10 C26 10 19.8 15.6 19.2 22.8 C15 23.4 11.5 26.8 11.5 31 '
        'C11.5 35 14.4 38 18 38 Z" fill="#FFFFFF" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
    )
    cloud_high_gray = (
        '<path d="M18 38 H47 C52 38 56 34.2 56 29.4 C56 24.8 52.4 21.1 47.8 20.7 '
        'C46.3 14.5 40.6 10 33.5 10 C26 10 19.8 15.6 19.2 22.8 C15 23.4 11.5 26.8 11.5 31 '
        'C11.5 35 14.4 38 18 38 Z" fill="#DCDCDC" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
    )

    if code == 0:
        if is_day:
            return (
                '<circle cx="32" cy="32" r="12" fill="#FFFFFF" stroke="#000000" stroke-width="3.8"/>'
                '<line x1="32" y1="7" x2="32" y2="14" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="32" y1="50" x2="32" y2="57" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="7" y1="32" x2="14" y2="32" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="50" y1="32" x2="57" y2="32" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="14.3" y1="14.3" x2="19.3" y2="19.3" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="44.7" y1="44.7" x2="49.7" y2="49.7" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="49.7" y1="14.3" x2="44.7" y2="19.3" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
                '<line x1="19.3" y1="44.7" x2="14.3" y2="49.7" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            )
        return (
            '<path d="M40 14 C30 15 23 23 23 33 C23 44 32 52 43 52 C46.5 52 49.8 51 52.5 49.2 '
            'C48.2 53.6 42.1 56 35.5 56 C22.5 56 12 45.5 12 32.5 C12 20.5 21 10.7 32.8 9.2 '
            'C35.5 10.3 38 11.9 40 14 Z" fill="#E0E0E0" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
            '<line x1="47" y1="17" x2="47" y2="25" stroke="#000000" stroke-width="3" stroke-linecap="round"/>'
            '<line x1="43" y1="21" x2="51" y2="21" stroke="#000000" stroke-width="3" stroke-linecap="round"/>'
            '<circle cx="53" cy="33" r="2.3" fill="#000000"/>'
        )
    if code in (1, 2):
        if is_day:
            return (
                '<circle cx="43" cy="22" r="9" fill="#FFFFFF" stroke="#000000" stroke-width="3.4"/>'
                '<line x1="43" y1="6" x2="43" y2="10" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
                '<line x1="55" y1="22" x2="59" y2="22" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
                '<line x1="51.8" y1="13.2" x2="54.8" y2="10.2" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
                '<line x1="34.2" y1="13.2" x2="31.2" y2="10.2" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
                '<line x1="51.8" y1="30.8" x2="54.8" y2="33.8" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
                '<path d="M15 51 H42 C46.8 51 50.5 47.3 50.5 42.6 C50.5 38.2 47.2 34.6 42.9 34.2 '
                'C41.5 28.3 36.2 24 29.8 24 C22.8 24 17 29.3 16.5 36.2 C12.4 36.8 9 40 9 44.1 '
                'C9 48 11.7 51 15 51 Z" fill="#FFFFFF" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
            )
        return (
            '<path d="M47 10 C40.5 11.2 36 16.8 36 23.4 C36 30.8 42 36.5 49.5 36.5 '
            'C52 36.5 54.4 35.8 56.3 34.5 C53.4 37.5 49.2 39.2 44.6 39.2 C35.5 39.2 28.5 32.1 28.5 23.2 '
            'C28.5 15.2 34.4 8.6 42.3 7.6 C44.1 8.2 45.7 9 47 10 Z" fill="#E0E0E0" stroke="#000000" stroke-width="3.2" stroke-linejoin="round"/>'
            '<path d="M15 52 H42 C46.8 52 50.5 48.3 50.5 43.6 C50.5 39.2 47.2 35.6 42.9 35.2 '
            'C41.5 29.3 36.2 25 29.8 25 C22.8 25 17 30.3 16.5 37.2 C12.4 37.8 9 41 9 45.1 '
            'C9 49 11.7 52 15 52 Z" fill="#FFFFFF" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
        )
    if code == 3:
        return (
            '<path d="M25 36 H50 C54.2 36 57.5 32.8 57.5 28.7 C57.5 24.9 54.6 21.8 50.9 21.4 '
            'C49.6 16.3 45 12.5 39.4 12.5 C33.1 12.5 28 17.2 27.5 23.2 C24 23.8 21.2 26.6 21.2 30.2 '
            'C21.2 33.4 22.9 36 25 36 Z" fill="#DCDCDC" stroke="#000000" stroke-width="3.2" stroke-linejoin="round"/>'
            '<path d="M14 50 H43 C47.8 50 51.5 46.2 51.5 41.5 C51.5 37 48.1 33.4 43.8 33 '
            'C42.3 27 36.9 22.5 30.4 22.5 C23.3 22.5 17.5 27.9 17 34.9 C12.7 35.5 9 38.8 9 43 '
            'C9 46.9 11.2 50 14 50 Z" fill="#FFFFFF" stroke="#000000" stroke-width="3.6" stroke-linejoin="round"/>'
        )
    if code in (45, 48):
        return (
            cloud_high_gray
            + '<line x1="12" y1="45" x2="52" y2="45" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="16" y1="52" x2="48" y2="52" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="21" y1="59" x2="43" y2="59" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
        )
    if code in (51, 53, 55, 56, 57, 61, 80):
        return (
            cloud_high_white
            + '<line x1="23" y1="44" x2="20" y2="53" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="34" y1="44" x2="31" y2="53" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="45" y1="44" x2="42" y2="53" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
        )
    if code in (63, 65, 66, 67, 81, 82):
        return (
            cloud_high_gray
            + '<line x1="20" y1="44" x2="16" y2="56" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="30" y1="44" x2="26" y2="58" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="40" y1="44" x2="36" y2="56" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
            + '<line x1="50" y1="44" x2="46" y2="58" stroke="#000000" stroke-width="3.8" stroke-linecap="round"/>'
        )
    if code in (71, 73, 75, 77, 85, 86):
        return (
            cloud_high_white
            + '<line x1="21" y1="44" x2="21" y2="54" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="16.5" y1="46.5" x2="25.5" y2="51.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="25.5" y1="46.5" x2="16.5" y2="51.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="33" y1="48" x2="33" y2="58" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="28.5" y1="50.5" x2="37.5" y2="55.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="37.5" y1="50.5" x2="28.5" y2="55.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="45" y1="44" x2="45" y2="54" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="40.5" y1="46.5" x2="49.5" y2="51.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
            + '<line x1="49.5" y1="46.5" x2="40.5" y2="51.5" stroke="#000000" stroke-width="2.8" stroke-linecap="round"/>'
        )
    if code in (95, 96, 99):
        return (
            cloud_high_gray
            + '<polygon points="34,36 25,49 32,49 28,60 42,45 34,45 39,36" fill="#000000"/>'
            + '<line x1="19" y1="45" x2="16" y2="53" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
            + '<line x1="48" y1="45" x2="45" y2="53" stroke="#000000" stroke-width="3.4" stroke-linecap="round"/>'
        )
    return cloud_main


def place_icon(code, is_day, x, y, size):
    scale = size / 64.0
    return '<g transform="translate({:.2f},{:.2f}) scale({:.5f})">{}</g>'.format(
        x, y, scale, weather_icon_inner(code, is_day)
    )


def place_raindrop(x, y, size):
    scale = size / 16.0
    return (
        '<g transform="translate({:.2f},{:.2f}) scale({:.5f})">'
        '<path d="M8 1.5 C8 1.5 3 7.4 3 10.6 C3 13.3 5.2 15 8 15 C10.8 15 13 13.3 13 10.6 C13 7.4 8 1.5 8 1.5 Z" '
        'fill="#FFFFFF" stroke="#000000" stroke-width="2" stroke-linejoin="round"/>'
        '</g>'
    ).format(x, y, scale)


# ======================================================================
# CONSTRUCTION DU SVG 758 x 1024 (AVULLY + BANDEAU GENÈVE)
# ======================================================================
def find_next_fixed_3h_indices(hourly_times, current_iso):
    base_idx = 0
    if current_iso and len(current_iso) >= 13:
        prefix = current_iso[:13]
        for idx, t in enumerate(hourly_times):
            if t and t[:13] == prefix:
                base_idx = idx
                break

    fixed = []
    for k in range(base_idx + 1, len(hourly_times)):
        t = hourly_times[k]
        if t and len(t) >= 13:
            hr = int(t[11:13])
            if hr % 3 == 0:
                fixed.append(k)
                if len(fixed) == 4:
                    break
    return fixed


def build_svg(avully, geneve):
    av_cur = avully["current"]
    av_hr = avully["hourly"]
    av_day = avully["daily"]

    ge_cur = geneve["current"]
    ge_day = geneve["daily"]

    today_date = parse_iso_date(av_day["time"][0])
    full_date_str = format_full_date_fr(today_date)
    maj_hhmm = now_local_hhmm(av_cur.get("time"))

    av_is_day = av_cur.get("is_day") == 1
    ge_is_day = ge_cur.get("is_day") == 1

    av_temp = rval(av_cur.get("temperature_2m"))
    av_desc = weather_label_fr(av_cur.get("weather_code"), av_is_day)
    av_feels = rval(av_cur.get("apparent_temperature")) + "°C"
    av_minmax = rval(av_day["temperature_2m_min"][0]) + "° / " + rval(av_day["temperature_2m_max"][0]) + "°"
    av_wdir = wind_dir_fr(av_cur.get("wind_direction_10m"))
    av_wlabel = ("VENT · " + av_wdir) if av_wdir else "VENT"
    av_wind = rval(av_cur.get("wind_speed_10m")) + " km/h"
    av_rain = rprob(av_day["precipitation_probability_max"][0]) + " %"

    ge_temp = rval(ge_cur.get("temperature_2m")) + "°C"
    ge_desc = weather_label_fr(ge_cur.get("weather_code"), ge_is_day)
    ge_feels = rval(ge_cur.get("apparent_temperature")) + "°C"
    ge_minmax = rval(ge_day["temperature_2m_min"][0]) + "° / " + rval(ge_day["temperature_2m_max"][0]) + "°"
    ge_rain = rprob(ge_day["precipitation_probability_max"][0]) + " %"

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'.format(w=WIDTH, h=HEIGHT),
        '<rect x="0" y="0" width="{w}" height="{h}" fill="#FFFFFF"/>'.format(w=WIDTH, h=HEIGHT),
        '<style>',
        '  text {{ font-family: {ff}; }}'.format(ff=FONT_FAMILY),
        '</style>',
    ]

    # 1. En-tête (y = 20..92)
    parts.append('<text x="24" y="54" font-size="38" font-weight="bold" letter-spacing="1.5">AVULLY</text>')
    parts.append('<text x="24" y="80" font-size="19" font-weight="bold" fill="#222222">{}</text>'.format(esc(full_date_str)))
    parts.append('<text x="734" y="50" text-anchor="end" font-size="21" font-weight="bold">MAJ {}</text>'.format(esc(maj_hhmm)))
    parts.append('<text x="734" y="76" text-anchor="end" font-size="14" font-weight="bold" fill="#444444">MétéoSuisse · Open-Meteo</text>')
    parts.append('<line x1="24" y1="92" x2="734" y2="92" stroke="#000000" stroke-width="3"/>')

    # 2. Hero Avully (y = 96..292)
    parts.append(place_icon(av_cur.get("weather_code"), av_is_day, 44, 110, 168))
    # Température géante + unité °C alignée en haut
    temp_x = 256
    parts.append(
        '<text x="{x}" y="218" font-size="116" font-weight="bold" letter-spacing="-4">{t}'
        '<tspan font-size="56" dy="-46" dx="-1" letter-spacing="0">°C</tspan></text>'.format(x=temp_x, t=esc(av_temp))
    )
    parts.append('<text x="{x}" y="268" font-size="30" font-weight="bold">{d}</text>'.format(x=temp_x, d=esc(av_desc)))

    # 3. Bandeau 4 métriques Avully (y = 296..376)
    parts.append('<line x1="24" y1="296" x2="734" y2="296" stroke="#000000" stroke-width="3"/>')
    parts.append('<line x1="24" y1="376" x2="734" y2="376" stroke="#000000" stroke-width="3"/>')
    for vx in (201.5, 379.0, 556.5):
        parts.append('<line x1="{x}" y1="296" x2="{x}" y2="376" stroke="#000000" stroke-width="2"/>'.format(x=vx))

    metrics = [
        (112.75, "RESSENTI", av_feels),
        (290.25, "MIN / MAX", av_minmax),
        (467.75, av_wlabel, av_wind),
        (645.25, "PLUIE", av_rain),
    ]
    for cx, lbl, val in metrics:
        parts.append('<text x="{cx}" y="323" text-anchor="middle" font-size="14" font-weight="bold" fill="#333333" letter-spacing="0.6">{l}</text>'.format(cx=cx, l=esc(lbl)))
        parts.append('<text x="{cx}" y="359" text-anchor="middle" font-size="27" font-weight="bold">{v}</text>'.format(cx=cx, v=esc(val)))

    # 4. Bandeau comparatif GENÈVE (y = 392..486)
    parts.append('<rect x="24" y="392" width="710" height="94" rx="8" fill="#F0F0F0" stroke="#000000" stroke-width="2.5"/>')
    parts.append(place_icon(ge_cur.get("weather_code"), ge_is_day, 36, 407, 64))
    # Badge noir GENÈVE + température + description
    parts.append('<rect x="112" y="405" width="106" height="28" rx="5" fill="#000000"/>')
    parts.append('<text x="165" y="425" text-anchor="middle" font-size="16" font-weight="bold" fill="#FFFFFF" style="fill:#FFFFFF;" letter-spacing="1">GENÈVE</text>')
    parts.append('<text x="232" y="434" font-size="34" font-weight="bold">{}</text>'.format(esc(ge_temp)))
    parts.append('<text x="112" y="468" font-size="19" font-weight="bold" fill="#111111">{}</text>'.format(esc(ge_desc)))
    parts.append('<line x1="398" y1="406" x2="398" y2="472" stroke="#666666" stroke-width="1.8"/>')

    ge_metrics = [
        (456, "RESSENTI", ge_feels),
        (566, "MIN / MAX", ge_minmax),
        (676, "PLUIE", ge_rain),
    ]
    for cx, lbl, val in ge_metrics:
        parts.append('<text x="{cx}" y="427" text-anchor="middle" font-size="12" font-weight="bold" fill="#333333" letter-spacing="0.5">{l}</text>'.format(cx=cx, l=esc(lbl)))
        parts.append('<text x="{cx}" y="461" text-anchor="middle" font-size="23" font-weight="bold">{v}</text>'.format(cx=cx, v=esc(val)))

    # 5. Prochaines heures — Avully (4 créneaux fixes de 3h, y = 506..706)
    parts.append('<text x="24" y="522" font-size="15" font-weight="bold" letter-spacing="1.2">PROCHAINES HEURES · AVULLY</text>')
    parts.append('<line x1="24" y1="530" x2="734" y2="530" stroke="#000000" stroke-width="2"/>')
    parts.append('<rect x="24" y="540" width="710" height="166" fill="#FFFFFF" stroke="#000000" stroke-width="2"/>')
    for vx in (201.5, 379.0, 556.5):
        parts.append('<line x1="{x}" y1="540" x2="{x}" y2="706" stroke="#000000" stroke-width="2"/>'.format(x=vx))

    fixed_indices = find_next_fixed_3h_indices(av_hr["time"], av_cur.get("time"))
    today_iso = av_day["time"][0]

    for col_i in range(4):
        cx = 24 + 177.5 * col_i + 88.75
        if col_i < len(fixed_indices):
            idx = fixed_indices[col_i]
            iso_h = av_hr["time"][idx]
            hr_label = iso_h[11:13] + ":00"
            day_tag = "Demain" if iso_h[:10] != today_iso else "Aujourd'hui"
            h_temp = rval(av_hr["temperature_2m"][idx]) + "°C"
            h_code = av_hr["weather_code"][idx]
            h_is_day = (av_hr["is_day"][idx] == 1) if "is_day" in av_hr else True
            h_rain = rprob(av_hr["precipitation_probability"][idx]) + " %"

            parts.append('<text x="{cx}" y="568" text-anchor="middle" font-size="22" font-weight="bold">{h}</text>'.format(cx=cx, h=esc(hr_label)))
            parts.append('<text x="{cx}" y="588" text-anchor="middle" font-size="13" font-weight="bold" fill="#444444">{d}</text>'.format(cx=cx, d=esc(day_tag)))
            parts.append(place_icon(h_code, h_is_day, cx - 25, 594, 50))
            parts.append('<text x="{cx}" y="668" text-anchor="middle" font-size="25" font-weight="bold">{t}</text>'.format(cx=cx, t=esc(h_temp)))
            drop_shift = 24 + (len(h_rain) - 3) * 4.5
            parts.append(place_raindrop(cx - drop_shift, 681, 14))
            parts.append('<text x="{x}" y="694" text-anchor="start" font-size="15" font-weight="bold" fill="#222222">{r}</text>'.format(x=cx - drop_shift + 18, r=esc(h_rain)))

    # 6. 3 prochains jours — Avully (y = 726..976)
    parts.append('<text x="24" y="742" font-size="15" font-weight="bold" letter-spacing="1.2">3 PROCHAINS JOURS · AVULLY</text>')
    parts.append('<line x1="24" y1="750" x2="734" y2="750" stroke="#000000" stroke-width="2"/>')

    row_h = 74
    for row_i, d_idx in enumerate(range(1, min(4, len(av_day["time"])))):
        y_top = 754 + row_i * row_h
        y_mid = y_top + row_h / 2.0

        d_date = parse_iso_date(av_day["time"][d_idx])
        d_name = DAYS_FR[d_date.weekday()]
        d_short = format_short_date_fr(d_date)
        d_code = av_day["weather_code"][d_idx]
        d_desc = weather_label_fr(d_code, True)
        d_rain = rprob(av_day["precipitation_probability_max"][d_idx]) + " %"
        d_min = rval(av_day["temperature_2m_min"][d_idx]) + "°"
        d_max = rval(av_day["temperature_2m_max"][d_idx]) + "°"

        parts.append('<text x="24" y="{y}" font-size="21" font-weight="bold">{n}</text>'.format(y=y_mid - 2, n=esc(d_name)))
        parts.append('<text x="24" y="{y}" font-size="14" font-weight="bold" fill="#444444">{s}</text>'.format(y=y_mid + 19, s=esc(d_short)))
        parts.append(place_icon(d_code, True, 174, y_mid - 23, 46))
        parts.append('<text x="242" y="{y}" font-size="18" font-weight="bold" fill="#111111">{d}</text>'.format(y=y_mid + 6, d=esc(d_desc)))
        parts.append(place_raindrop(522, y_mid - 8, 15))
        parts.append('<text x="542" y="{y}" font-size="17" font-weight="bold" fill="#222222">{r}</text>'.format(y=y_mid + 6, r=esc(d_rain)))
        parts.append(
            '<text x="734" y="{y}" text-anchor="end" font-size="22" font-weight="bold">'
            '<tspan fill="#444444">{mn}</tspan>'
            '<tspan fill="#666666"> / </tspan>'
            '<tspan fill="#000000">{mx}</tspan></text>'.format(y=y_mid + 7, mn=esc(d_min), mx=esc(d_max))
        )

        if row_i < 2:
            y_sep = y_top + row_h
            parts.append('<line x1="24" y1="{y}" x2="734" y2="{y}" stroke="#CCCCCC" stroke-width="1.8"/>'.format(y=y_sep))

    # 7. Pied de page réservé (y = 984..1024) : la Kobo écrit Batterie + Prochain réveil par-dessus via FBInk
    parts.append('<line x1="24" y1="984" x2="734" y2="984" stroke="#CCCCCC" stroke-width="1.5"/>')

    parts.append("</svg>")
    return "\n".join(parts)


# ======================================================================
# CONVERSION SVG -> PNG 758x1024 GRAYSCALE (E-INK)
# ======================================================================
def convert_svg_to_png(svg_path, png_path):
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        subprocess.run(
            [rsvg, "-w", str(WIDTH), "-h", str(HEIGHT), "-b", "#FFFFFF", svg_path, "-o", png_path],
            check=True,
        )
        # Conversion en 8-bit grayscale optimisé (~25 Ko) si Pillow est présent
        try:
            from PIL import Image
            img = Image.open(png_path).convert("L")
            img.save(png_path, format="PNG", optimize=True)
        except Exception:
            pass
        return True

    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=png_path, output_width=WIDTH, output_height=HEIGHT, background_color="#FFFFFF")
        return True
    except Exception:
        return False


def is_in_active_window():
    """Vérifie si l'heure suisse actuelle est dans la plage active (05:45 - 21:15)."""
    if ZoneInfo is None:
        return True
    try:
        now = datetime.datetime.now(ZoneInfo(TIMEZONE))
    except Exception:
        return True
    minutes = now.hour * 60 + now.minute
    # Actif entre 05:45 (345 min) et 21:15 (1275 min) heure suisse (hiver et été)
    return 345 <= minutes <= 1275


def main():
    args = sys.argv[1:]
    if "--check-schedule" in args:
        if is_in_active_window():
            print("ACTIVE")
            sys.exit(0)
        else:
            print("PAUSE_NUIT")
            sys.exit(2)

    out_dir = args[0] if args else "."
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, "meteo.svg")
    png_path = os.path.join(out_dir, "meteo.png")

    results = fetch_open_meteo()
    if len(results) < 2:
        raise RuntimeError("Réponse Open-Meteo incomplète (< 2 communes)")

    svg_content = build_svg(results[0], results[1])
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg_content)
    print("Généré :", svg_path)

    if convert_svg_to_png(svg_path, png_path):
        size_kb = os.path.getsize(png_path) / 1024.0
        print("Généré : {} ({:.1f} Ko)".format(png_path, size_kb))
    else:
        print("Info : rsvg-convert/cairosvg absent en local — meteo.png sera généré par GitHub Actions.")


if __name__ == "__main__":
    main()
