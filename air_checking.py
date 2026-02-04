# air_checking.py
import requests
import gradio as gr
import matplotlib.pyplot as plt
import numpy as np
from io import BytesIO
from PIL import Image
from datetime import datetime, timedelta, timezone
import os

# -----------------------------
# CONFIG
# -----------------------------
API_KEY = 'bfd62a913eee6486de309fef3a34a725'  # your OpenWeather API key
BASE_URL = 'http://api.openweathermap.org/data/2.5/air_pollution?'

# reference image uploaded earlier in this session (keeps showing in UI)
UPLOADED_REF_PATH = "/mnt/data/WhatsApp Image 2025-11-18 at 20.58.10_a43f2e04.jpg"

# path to save gauge image
GAUGE_OUTPUT_PATH = "/tmp/current_aqi_gauge.png"

# -----------------------------
# UTILITIES
# -----------------------------
def get_location_from_ip():
    try:
        res = requests.get("https://ipapi.co/json/").json()
        lat = res.get("latitude")
        lon = res.get("longitude")
        city = res.get("city")
        return city, lat, lon
    except:
        return None, None, None
    

def get_coordinates(city):
    """
    Use OpenWeather geocoding to convert a city/village name to lat, lon.
    Default country = India (IN).
    """
    try:
        url = f"http://api.openweathermap.org/geo/1.0/direct?q={city},IN&limit=1&appid={API_KEY}"
        r = requests.get(url, timeout=10)

        if r.status_code != 200 or not r.json():
            return None, None

        data = r.json()[0]
        return float(data["lat"]), float(data["lon"])

    except Exception:
        return None, None

def get_air_quality(lat, lon):
    """Fetch current air quality data for lat/lon. Returns dict or None."""
    try:
        url = f"{BASE_URL}lat={lat}&lon={lon}&appid={API_KEY}"
        r = requests.get(url, timeout=10)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None

# -----------------------------
# HEALTH TIPS & CATEGORY
# -----------------------------
def assess_air_quality(aqi):
    cats = [
        "Good (0–50)",
        "Fair (51–100)",
        "Moderate (101–150)",
        "Poor (151–200)",
        "Very Poor (201+)"
    ]
    if not isinstance(aqi, int) or aqi < 1 or aqi > 5:
        return "Unknown"
    return cats[aqi - 1]

def get_health_tips(aqi):
    try:
        aqi = int(aqi)
    except Exception:
        return "No tips available."

    if aqi <= 2:
        return "🌿 Air quality is good.\n No precautions needed.Stay happily"
    elif aqi == 3:
        return ("😐 Air quality is moderate.\n Sensitive groups should reduce outdoor activity.\n "
                "Keep windows closed if dusty.")
    elif aqi == 4:
        return ("⚠️ Air quality is poor. \nLimit outdoor activities.\n use indoor purifiers.\n "
                "wear an N95 mask when outside.")
    elif aqi == 5:
        return ("🚨 Air quality is VERY POOR.\n Avoid going outdoors.\n keep windows closed.\n "
                "use high-quality air purifiers.\n wear N95 masks.")
    else:
        return "No tips available."

# -----------------------------
# PLOT: Pollutant horizontal bar
# -----------------------------
def plot_pollutants(pollutants):
    names = list(pollutants.keys())
    values = [pollutants[n] for n in names]

    fig, ax = plt.subplots(figsize=(6, 3.5))
    ax.barh(names, values, color="#050609")
    ax.set_xlabel("Concentration (µg/m³)")
    ax.set_title("Current Pollutant Levels")
    plt.tight_layout()

    buf = BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    buf.seek(0)
    plt.close(fig)
    return Image.open(buf)

# -----------------------------
# PLOT: Smooth 5-day AQI curve
# -----------------------------
def fetch_history_window(lat, lon, start_unix, end_unix):
    """Call OpenWeather historical air pollution API."""
    try:
        url = (
            f"http://api.openweathermap.org/data/2.5/air_pollution/history"
            f"?lat={lat}&lon={lon}&start={int(start_unix)}&end={int(end_unix)}&appid={API_KEY}"
        )
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None

def build_5day_daily_averages_from_history(lat, lon, days=5):
    """
    Returns two lists: dates (YYYY-MM-DD) and daily average AQI (float or np.nan).
    Uses full UTC days: today-5 .. today-1
    """
    utc_today = datetime.now(timezone.utc).date()  # timezone-aware
    dates = []
    daily_aqi = []
    for d in range(days, 0, -1):
        day = utc_today - timedelta(days=d)
        start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        start_unix = int(start.timestamp())
        end_unix = start_unix + 86400
        hist = fetch_history_window(lat, lon, start_unix, end_unix)
        dates.append(day.strftime("%Y-%m-%d"))
        if not hist or "list" not in hist or len(hist["list"]) == 0:
            daily_aqi.append(np.nan)
            continue
        vals = [entry.get("main", {}).get("aqi") for entry in hist["list"] if entry.get("main", {}).get("aqi") is not None]
        if not vals:
            daily_aqi.append(np.nan)
        else:
            daily_aqi.append(float(sum(vals) / len(vals)))
    return dates, daily_aqi

def plot_smooth_curve(dates, values):
    clean = [(a, b) for a, b in zip(dates, values) if not (b is None or (isinstance(b, float) and np.isnan(b)))]
    if not clean:
        return None
    dates_c, values_c = zip(*clean)
    x = np.arange(len(dates_c))
    y = np.array(values_c, dtype=float)

    deg = min(3, max(1, len(x) - 1))
    coeffs = np.polyfit(x, y, deg)
    poly = np.poly1d(coeffs)
    xs = np.linspace(0, len(x) - 1, 300)
    ys = poly(xs)

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(xs, ys, linewidth=3, color="#1f77b4")
    ax.fill_between(xs, ys, color="#1f77b4", alpha=0.18)
    ax.scatter(x, y, color="#0a0a0a", s=80, zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels(dates_c, rotation=25)
    ax.set_title("5-Day Historical AQI (Smooth Curve)")
    ax.set_ylabel("AQI")
    ax.grid(alpha=0.25)
    plt.tight_layout()

    buf = BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    buf.seek(0)
    plt.close(fig)
    return Image.open(buf)

# -----------------------------
# RADIAL / HALF-CIRCLE GAUGE
# -----------------------------
def draw_radial_gauge(aqi, size=500):
    """
    Create a half-circle radial gauge and return as PIL.Image.
    """
    try:
        val = float(aqi)
    except Exception:
        val = 0.0
    # Normalize to 0..1 (map aqi=1..5 -> 0..1)
    norm = min(max((val - 1) / 4.0, 0.0), 1.0)

    theta = np.linspace(0, np.pi, 400)
    fig = plt.figure(figsize=(4, 4), dpi=100)
    ax = fig.add_subplot(111, polar=True)
    ax.set_theta_zero_location("E")
    ax.set_theta_direction(-1)

    # layout
    ax.set_ylim(0, 1.05)
    ax.set_yticklabels([])
    ax.set_xticks([])
    ax.set_frame_on(False)

    # background half
    ax.fill_between(theta, 0, 1.0, color="#c96b6b", alpha=0.5)

    # concentric rings
    for rr in np.linspace(0.2, 1.0, 5):
        ax.plot(theta, rr * np.ones_like(theta), color="#000000", linewidth=0.6, alpha=0.5)

    # pointer arc
    theta_aqi = np.linspace(0, norm * np.pi, 200)
    ax.fill_between(theta_aqi, 0, 1.0, color="#8b0000", alpha=0.7)

    # AQI text
    ax.text(0, 0.35, f"AQI: {int(val) if val==int(val) else round(val,1)}", fontsize=26, fontweight='bold',
            ha='center', va='center', color="black")

    ax.set_axis_off()
    plt.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)

    buf = BytesIO()
    fig.savefig(buf, format="png", transparent=True, bbox_inches="tight", pad_inches=0.05)
    buf.seek(0)
    plt.close(fig)

    img = Image.open(buf).convert("RGBA")
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.paste(img, mask=img.split()[3])
    return bg.convert("RGB")

def save_gauge_png(aqi, path=GAUGE_OUTPUT_PATH):
    img = draw_radial_gauge(aqi)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img.save(path, format="PNG")
    except Exception:
        pass
    return path

# -----------------------------
# MAIN: display_air_quality
# -----------------------------
def display_air_quality(city=None, lat=None, lon=None):
    # Resolve coordinates if city provided
    if city and str(city).strip():
        lat_res, lon_res = get_coordinates(city.strip())
        if lat_res is None:
            return ("❌ Invalid city name or not found.", None, None, None, None, None)
        lat, lon = lat_res, lon_res
    else:
        # if lat/lon provided as strings already, ensure conversion
        try:
            lat = float(lat) if lat not in (None, "", []) else None
            lon = float(lon) if lon not in (None, "", []) else None
        except Exception:
            return ("❌ Invalid latitude or longitude.", None, None, None, None, None)

    if lat is None or lon is None:
        return ("❌ Please provide a city or valid coordinates.", None, None, None, None, None)

    # Current AQI
    current = get_air_quality(lat, lon)
    if not current or "list" not in current or len(current["list"]) == 0:
        return ("❌ Failed to fetch current air quality data.", None, None, None, None, None)

    rec = current["list"][0]
    aqi = rec.get("main", {}).get("aqi")
    pollutants = rec.get("components", {})

    category = assess_air_quality(aqi)
    tips = get_health_tips(aqi)

    # Compose attractive text output (string)
    txt = f"🌍 Air Quality Report\n"
    txt += f"📍 Location: {city if city else f'Lat {lat:.5f}, Lon {lon:.5f}'}\n\n"
    txt += f"💨 AQI: {aqi} ({category})\n\n"
    txt += "🧪 Pollutants (µg/m³):\n"
    for k, v in pollutants.items():
        txt += f"• {k.upper()}: {v}\n"
    txt += "\n" + tips

    # Pollutant plot
    pollutants_img = plot_pollutants(pollutants) if pollutants else None

    # Gauge image and save
    gauge_img = draw_radial_gauge(aqi) if aqi is not None else None
    saved_path = save_gauge_png(aqi) if aqi is not None else ""

    # Historical curve (5 days)
    hist_dates, hist_aqi = build_5day_daily_averages_from_history(lat, lon, days=5)
    curve_img = plot_smooth_curve(hist_dates, hist_aqi)

    # Reference uploaded image (if exists)
    ref_img = None
    if os.path.exists(UPLOADED_REF_PATH):
        try:
            ref_img = Image.open(UPLOADED_REF_PATH)
        except Exception:
            ref_img = None

    # Return values expected by Gradio outputs
    # (text, pollutants_img pil, gauge_img pil, curve_img pil, saved gauge path, ref image)
    return txt, pollutants_img, gauge_img, curve_img, saved_path, ref_img

# -----------------------------
# run_all wrapper used by Gradio
# -----------------------------
def run_all(city, lat, lon):
    # If city name is provided, automatically fetch lat/lon
    if city and str(city).strip():
        result = display_air_quality(city=city.strip(), lat=None, lon=None)
        
        txt, pol_img, gauge, curve, saved, ref = result
        
        # Auto-fill lat/lon from geocoding
        auto_lat, auto_lon = get_coordinates(city.strip())
        
        return txt, pol_img, gauge, curve, saved, ref, auto_lat, auto_lon

    # Otherwise, use lat/lon
    lat_val = float(lat) if lat else None
    lon_val = float(lon) if lon else None

    result = display_air_quality(city=None, lat=lat_val, lon=lon_val)
    txt, pol_img, gauge, curve, saved, ref = result

    return txt, pol_img, gauge, curve, saved, ref, lat_val, lon_val



    # CASE 3 — Manual lat/lon
    lat_val = float(lat) if lat else None
    lon_val = float(lon) if lon else None

    return display_air_quality(
        city=None,
        lat=lat_val,
        lon=lon_val
    )



# -----------------------------
# GRADIO UI
# -----------------------------
with gr.Blocks() as demo:
    gr.Markdown("##  Air Quality Predictor")

    with gr.Row():
        with gr.Column(scale=2):
            city_input = gr.Textbox(label="City", placeholder="e.g., Hyderabad or a small village")
            lat_input = gr.Textbox(label="Latitude ")
            lon_input = gr.Textbox(label="Longitude ")
            check_btn = gr.Button("Check AQI")

            out_text = gr.Textbox(label="Air Quality Report", lines=10)
            saved_gauge_path = gr.Textbox(label="Saved gauge file path (for download)", interactive=False)

        with gr.Column(scale=3):
            pollutants_img = gr.Image(label="Current Pollutants", type="pil")
            radial_gauge_img = gr.Image(label="Radial AQI Gauge (current)", type="pil")
            smooth_curve_img = gr.Image(label="Historical AQI — Smooth Curve", type="pil")
            reference_img = gr.Image(value=UPLOADED_REF_PATH, label="Reference (uploaded) image", type="pil")

    # wire button after components are declared
    check_btn.click(
    run_all,
    inputs=[city_input, lat_input, lon_input],
    outputs=[
        out_text,
        pollutants_img,
        radial_gauge_img,
        smooth_curve_img,
        saved_gauge_path,
        reference_img,
        lat_input,
        lon_input
    ]
)
demo.launch()
