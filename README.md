# Trains Passing Jarkko's Window

A small Flask web app that shows trains currently passing near a specific observation point and keeps a short history of recent train traffic. The app uses the Finnish Digitraffic API and is packaged with Docker for easy deployment.

## Features

- Shows trains currently within a configured radius of the observation point
- Keeps a 3-hour history of recently seen trains
- Displays simple statistics such as daily totals and 7-day averages
- Refreshes data automatically in the browser
- Runs cleanly in Docker or directly with Python

## Tech Stack

- Python 3.11
- Flask
- APScheduler
- Requests
- HTML, CSS, and vanilla JavaScript
- Docker / Docker Compose

## Requirements

- Python 3.11+ if running locally
- Docker and Docker Compose if running in containers

## Run with Docker

```bash
docker compose up --build
```

Then open:

```text
http://localhost:5000
```

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open:

```text
http://localhost:5000
```

## Project Structure

```text
app.py
Dockerfile
docker-compose.yml
requirements.txt
docs/
  Screenshot.png
static/
  script.js
  style.css
templates/
  index.html
```

## Data Source

This project uses train location data from the [Digitraffic API](https://www.digitraffic.fi/).

## Screenshot

![Project screenshot](docs/Screenshot.png)

## Notes

The observation point and radius are configured in `app.py`. If you want to adapt the project to a different location, update those values there.

## License

This project is licensed under the [MIT License](LICENSE).
