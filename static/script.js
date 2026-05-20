// Application state: most recent cached data from API
let lastCurrent = [];
let lastHistory = [];
let lastUpdateTime = null;
let lastStats = null;

// Poll timing configuration
const ONLINE_DELAY = 8000;  // milliseconds: normal refresh interval when API is responding
const OFFLINE_DELAY = 3000; // milliseconds: faster retry when API or network fails
const NEAR_THRESHOLD = 400; // meters: trains closer than this will flash as "new"

// Track previous update's trains to detect new arrivals
let prevTrainKeys = new Set();

/**
 * Render statistics section on the dashboard.
 * Displays: today's count, 7-day average, 24h count, busiest hour, last observation.
 */
function renderStats(stats) {
  const el = document.getElementById('statsbar');
  if (!stats) {
    el.innerHTML = '';
    return;
  }

  // Format busiest hour as time range (e.g. "14:00-15:00")
  const busiest =
    (stats.busiest_hour !== null && stats.busiest_hour !== undefined)
      ? `${String(stats.busiest_hour).padStart(2, '0')}:00–${String((stats.busiest_hour + 1) % 24).padStart(2, '0')}:00`
      : "--";

  // Populate statistics boxes
  el.innerHTML = `
    <div class="stat"><div class="k">Junia tänään</div><div class="v">${stats.today_count}</div></div>
    <div class="stat"><div class="k">Keskiarvo / päivä (7 pv)</div><div class="v">${stats.avg_7d}</div></div>
    <div class="stat"><div class="k">Junia viime 24h</div><div class="v">${stats.last24_count}</div></div>
    <div class="stat"><div class="k">Vilkkain tunti (7 pv)</div><div class="v">${busiest}<span class="sub">(${stats.busiest_hour_count})</span></div></div>
    <div class="stat"><div class="k">Viimeisin havainto</div><div class="v">${stats.last_seen || "--"}</div></div>
  `;

  const meta = document.getElementById('stats-meta');
  meta.textContent = `Dataa kerätty alkaen: ${stats.started_at}`;
}

/**
 * Render both current trains and historical tables.
 * Highlights new trains that just entered the observation radius.
 */
function renderTables(current, history) {
  const b = document.getElementById('body');
  const hb = document.getElementById('history-body');

  // Track train keys for next update to detect new arrivals
  const newPrevTrainKeys = new Set();

  // === CURRENT TRAINS TABLE ===
  b.innerHTML = '';
  if (current.length === 0) {
    b.innerHTML = "<tr class='empty-row'><td colspan='4'>Ei junia lähellä juuri nyt</td></tr>";
  } else {
    current.forEach(t => {
      // Create unique identifier for this train
      const key = `${t.id || t.name}-${t.origin}-${t.destination}`;
      newPrevTrainKeys.add(key);

      // Highlight trains that just entered the observation area
      const isNewClose =
        !prevTrainKeys.has(key) &&
        typeof t.distance === "number" &&
        t.distance <= NEAR_THRESHOLD;

      const rowClass = isNewClose ? ' class="new-train"' : '';

      b.innerHTML += `
        <tr${rowClass}>
          <td class="time">${t.time}</td>
          <td>${t.name}</td>
          <td>${t.origin} → ${t.destination}</td>
          <td class="distance">${t.distance} m</td>
        </tr>`;
    });
  }

  // Update global keys for next poll
  prevTrainKeys = newPrevTrainKeys;

  // === HISTORICAL TRAINS TABLE ===
  hb.innerHTML = '';
  if (history.length === 0) {
    hb.innerHTML = "<tr class='empty-row'><td colspan='3'>Ei historiaa vielä</td></tr>";
  } else {
    history.forEach(t => {
      hb.innerHTML += `
        <tr>
          <td class="time">${t.time}</td>
          <td>${t.name}</td>
          <td>${t.origin} → ${t.destination}</td>
        </tr>`;
    });
  }
}

/**
 * Schedule the next API poll.
 * Use ONLINE_DELAY for normal operation, OFFLINE_DELAY when API fails.
 */
function scheduleNext(delayMs) {
  setTimeout(load, delayMs);
}

/**
 * Fetch train data from API and update the dashboard.
 * Handles both online and offline scenarios gracefully.
 * Automatically schedules the next poll with appropriate delay.
 */
async function load() {
  const statusEl = document.getElementById('status');
  let nextDelay = ONLINE_DELAY;

  try {
    // Fetch latest data from backend API
    const r = await fetch('/api');
    const j = await r.json();

    const current = j.current || [];
    const history = j.history || [];
    const stats = j.stats || null;

    // Cache the data
    lastStats = stats;
    lastCurrent = current;
    lastHistory = history;
    lastUpdateTime = new Date();
    nextDelay = ONLINE_DELAY;  // API responded, use normal interval

    // Render all UI components
    renderStats(lastStats);
    statusEl.textContent =
      "Online – päivitetty " + lastUpdateTime.toLocaleTimeString("fi-FI");
    renderTables(current, history);

  } catch (e) {
    // API fetch failed
    console.error(e);
    nextDelay = OFFLINE_DELAY;  // Retry sooner on failure

    if (lastUpdateTime) {
      // Show last known data and offline status
      statusEl.textContent =
        "Offline – näytetään viimeisin tieto (" +
        lastUpdateTime.toLocaleTimeString("fi-FI") + ")";
      renderStats(lastStats);
      renderTables(lastCurrent, lastHistory);
    } else {
      // First load failed, nothing to show yet
      statusEl.textContent =
        "Unable to fetch data. Retrying...";
      renderTables([], []);
    }
  } finally {
    // Schedule next poll
    scheduleNext(nextDelay);
  }
}

load();
