import time
import math
import requests
import traceback
import sys
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timezone, timedelta
from flask import Flask, jsonify, render_template
app = Flask(__name__, static_folder='static')

# ============================================================================
# CONFIGURATION
# ============================================================================
# Observation location (Jarkko's window)
HOME_LAT = 60.741306
HOME_LON = 24.780333
RADIUS_M = 600  # Search radius in meters

# Digitraffic API endpoints for Finnish train data
TRAIN_LOCATIONS_URL = "https://rata.digitraffic.fi/api/v1/train-locations/latest"
TRAIN_DETAILS_URL = "https://rata.digitraffic.fi/api/v1/trains/latest/{number}"
STATION_META_URL = "https://rata.digitraffic.fi/api/v1/metadata/stations"

# Station metadata cache (loaded once at startup)
STATION_META = {}
STATION_META_LOADED = False

# Custom station name mappings - these override the API metadata
STATION_NAMES = {
    "HKI": "Helsinki",
    "PSL": "Pasila",
    "TPE": "Tampere",
    "RII": "Riihimäki",
    "Ry":  "Ryttylä",
}

TRAIN_TYPE_FI = {
    "IC": "IC-juna",
    "S":  "Lähijuna",
    "R":  "Lähijuna",
    "T":  "Tavarajuna",
    "P":  "Kaukojuna",
    "M":  "Museojuna",
}

TRAIN_CATEGORY_FI = {
    "Long-distance": "Kaukojuna",
    "Commuter": "Lähijuna",
    "Cargo": "Tavarajuna",
    "Shunting": "Siirto",
    "Locomotive": "Veturisiirto",
}

# In-memory history cache (max 3 hours of data)
HISTORY = []

# Statistics tracking for 7-day rolling window
STATS_EVENTS = []  # List of unix timestamps when trains were detected
STATS_KEEP_SEC = 7 * 24 * 3600  # Keep 7 days of statistics
STATS_STARTED_AT = time.time()  # Timestamp when the service started

# Backend cache for train data (prevents hammering the Digitraffic API)
LAST_BACKEND_CURRENT = []  # Currently visible trains
LAST_BACKEND_HISTORY = []  # Recently visible trains (3-hour window)
LAST_BACKEND_TS = 0  # Unix timestamp of last successful API fetch
BACKEND_MIN_INTERVAL = 15  # Minimum seconds between Digitraffic API calls


# ============================================================================
# STATION DATA MANAGEMENT
# ============================================================================

def load_station_metadata():
    """Fetch and cache all Finnish railway station names from Digitraffic API."""
    global STATION_META, STATION_META_LOADED
    try:
        headers = {"Digitraffic-User": "junaseina"}
        r = requests.get(STATION_META_URL, timeout=10, headers=headers)
        r.raise_for_status()

        # Create a mapping of station codes to names
        STATION_META = {x["stationShortCode"]: x["stationName"] for x in r.json()}
        STATION_META_LOADED = True
    except Exception:
        STATION_META_LOADED = False

def station_name(code):
    """Return a formatted station name with both code and full name.
    
    Priority: custom mappings → API data → code only
    """
    if code in STATION_NAMES:
        return f"{code} ({STATION_NAMES[code]})"
    if STATION_META_LOADED and code in STATION_META:
        return f"{code} ({STATION_META[code]})"
    return code

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def haversine(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance between two geographic points.
    
    Uses the Haversine formula to compute distance in meters.
    """
    R = 6371000  # Earth's radius in meters
    phi1, phi2 = map(math.radians, [lat1, lat2])
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlmb/2)**2
    return 2*R*math.atan2(math.sqrt(a), math.sqrt(1-a))

def fetch_train_locations():
    """Fetch current train locations from Digitraffic API."""
    r = requests.get(TRAIN_LOCATIONS_URL, timeout=5)
    r.raise_for_status()
    return r.json()

def fetch_train_details(num):
    """Fetch detailed information for a specific train by number."""
    r = requests.get(TRAIN_DETAILS_URL.format(number=num), timeout=5)
    r.raise_for_status()
    d = r.json()
    return d[0] if d else None

def get_origin_and_dest(details):
    """Extract origin and destination station codes from train details.
    
    Filters for commercial stops only (excludes technical stops).
    """
    rows = [r for r in details.get("timeTableRows", []) if r.get("commercialStop")]
    if not rows:
        return None, None
    return rows[0]["stationShortCode"], rows[-1]["stationShortCode"]

def format_name(train, details=None):
    """Format a user-friendly train name using type/category translations.
    
    Example outputs: "IC-juna 501", "Lähijuna 3001", "Tavarajuna 8101"
    Data priority: details (API) > train (location data)
    """
    src = {}
    if train:
        src.update(train)
    if details:
        src.update(details)

    num = src.get("trainNumber")
    typ = src.get("trainType")
    cat = src.get("trainCategory")

    # Translate train type to Finnish user-friendly name
    if typ:
        nice = TRAIN_TYPE_FI.get(typ, typ)
    elif cat:
        nice = TRAIN_CATEGORY_FI.get(cat, cat)
    else:
        nice = "Juna"

    if num:
        return f"{nice} {num}"
    return nice


def get_trains():
    """Fetch trains currently visible from observation point.
    
    Returns list of trains within RADIUS_M meters, sorted by distance.
    Also updates HISTORY with all trains seen in the last 3 hours.
    """
    global HISTORY, STATS_EVENTS
    now_ts = time.time()
    trains = []

    # Process all train locations from API
    for t in fetch_train_locations():
        loc = t.get("location")
        if not loc:
            continue
        lon, lat = loc["coordinates"]
        dist = haversine(HOME_LAT, HOME_LON, lat, lon)
        if dist > RADIUS_M:
            continue

        num = t.get("trainNumber")
        if not num:
            continue

        # Fetch additional details for better formatting
        origin, dest = None, None
        details = None
        try:
            details = fetch_train_details(num)
            if details:
                origin, dest = get_origin_and_dest(details)
        except Exception:
            pass

        name = format_name(t, details)

        trains.append({
            "id": num,
            "name": name,
            "origin": station_name(origin),
            "destination": station_name(dest),
            "distance": int(dist),
            "time": datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S"),
        })

    # Sort by distance (closest first)
    trains.sort(key=lambda x: x["distance"])

    # --- Update HISTORY cache ---
    # Remove entries older than 3 hours
    cutoff = now_ts - 3 * 3600
    HISTORY = [e for e in HISTORY if e["ts"] >= cutoff]

    # Cleanup statistics (keep only last 7 days)
    stats_cutoff = now_ts - STATS_KEEP_SEC
    STATS_EVENTS = [ts for ts in STATS_EVENTS if ts >= stats_cutoff]

    # Add new trains (avoid duplicates within 5-minute window)
    for t in trains:
        existing = next((e for e in HISTORY
                         if e["id"] == t["id"] and e["destination"] == t["destination"]
                         and now_ts - e["ts"] < 300), None)  # 5-minute window
        if existing:
            continue
        HISTORY.append({
            "id": t["id"],
            "name": t["name"],
            "origin": t["origin"],
            "destination": t["destination"],
            "ts": now_ts,
            "time": t["time"],
        })
        STATS_EVENTS.append(now_ts)

    return trains

def get_history_last_hour():
    """Return all trains seen in the last 3 hours, newest first."""
    return sorted(HISTORY, key=lambda e: e["ts"], reverse=True)

def compute_stats():
    """Compute train statistics for the dashboard display.
    
    Returns dict with: today count, 7-day average, 24h count, busiest hour,
    and last observation time.
    """
    now = datetime.now(timezone.utc)
    now_ts = time.time()

    # Cleanup old events (keep 7 days only)
    global STATS_EVENTS
    cutoff = now_ts - STATS_KEEP_SEC
    STATS_EVENTS = [ts for ts in STATS_EVENTS if ts >= cutoff]

    # Today's count (local time)
    local_today = datetime.now().date()
    today_count = 0

    # Last 24 hours
    last24_cut = now_ts - 24 * 3600
    last24_count = sum(1 for ts in STATS_EVENTS if ts >= last24_cut)

    # 7-day statistics
    daily = {}  # date -> count
    hour_counts = [0] * 24  # Train count per hour (for busiest hour calculation)

    for ts in STATS_EVENTS:
        dt_local = datetime.fromtimestamp(ts).astimezone()
        d = dt_local.date()
        daily[d] = daily.get(d, 0) + 1
        hour_counts[dt_local.hour] += 1
        if d == local_today:
            today_count += 1

    # Calculate 7-day average (fills missing days with 0)
    days = []
    for i in range(6, -1, -1):
        days.append(datetime.now().date() - timedelta(days=i))
    counts = [daily.get(d, 0) for d in days]
    avg_7d = sum(counts) / 7.0

    # Find busiest hour
    busiest_hour = None
    busiest_hour_count = 0
    if STATS_EVENTS:
        busiest_hour_count = max(hour_counts)
        busiest_hour = hour_counts.index(busiest_hour_count)

    # Get timestamp of last observation
    last_seen = None
    if STATS_EVENTS:
        last_seen = datetime.fromtimestamp(max(STATS_EVENTS)).astimezone().strftime("%d.%m.%Y %H:%M:%S")

    return {
        "today_count": today_count,
        "avg_7d": round(avg_7d, 1),
        "last24_count": last24_count,
        "busiest_hour": busiest_hour,
        "busiest_hour_count": busiest_hour_count,
        "last_seen": last_seen,
        "started_at": datetime.fromtimestamp(STATS_STARTED_AT)
                    .astimezone()
                    .strftime("%d.%m.%Y %H:%M:%S")
    }

def background_update():
    """Background job that runs every 20 seconds to fetch new train data.
    
    Caches results in LAST_BACKEND_* globals to serve via /api endpoint.
    Gracefully handles API failures.
    """
    print("=== BACKGROUND UPDATE RUNNING ===")
    sys.stdout.flush()
    global LAST_BACKEND_CURRENT, LAST_BACKEND_HISTORY, LAST_BACKEND_TS
    try:
        current = get_trains()
        history = get_history_last_hour()
        LAST_BACKEND_CURRENT = current
        LAST_BACKEND_HISTORY = history
        LAST_BACKEND_TS = time.time()
    except Exception as e:
        traceback.print_exc(file=sys.stderr)

# Start background scheduler
scheduler = BackgroundScheduler()
scheduler.add_job(func=background_update, trigger="interval", seconds=20)
scheduler.start()

# ============================================================================
# WEB ROUTES
# ============================================================================

@app.route("/")
def root():
    """Serve the main dashboard HTML page."""
    return render_template("index.html", radius=RADIUS_M)

@app.route("/api")
def api():
    """API endpoint returning current and historical train data.
    
    Returns JSON with:
    - current: trains visible right now
    - history: trains seen in last 3 hours
    - stats: statistics for the dashboard
    
    On startup, waits for first background job to fetch data.
    """
    global LAST_BACKEND_CURRENT, LAST_BACKEND_HISTORY, LAST_BACKEND_TS

    # If cache already exists, return it immediately
    if LAST_BACKEND_TS > 0:
        return jsonify({
            "current": LAST_BACKEND_CURRENT,
            "history": LAST_BACKEND_HISTORY,
            "stats": compute_stats()
        })

    # On first startup before background job runs, fetch data synchronously
    try:
        current = get_trains()
        history = get_history_last_hour()
        LAST_BACKEND_CURRENT = current
        LAST_BACKEND_HISTORY = history
        LAST_BACKEND_TS = time.time()

        return jsonify({
            "current": current,
            "history": history,
            "stats": compute_stats()
        })

    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        return jsonify({
            "current": [],
            "history": [],
            "stats": compute_stats(),
            "error": str(e)
        })


if __name__ == "__main__":
    # Load station metadata at startup
    load_station_metadata()
    # Start Flask web server
    app.run(host="0.0.0.0", port=5000)

