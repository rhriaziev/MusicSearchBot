# MusicSearchBot

Telegram bot for searching and downloading music. Finds tracks via Spotify and SoundCloud, sends the file directly to the chat.

## Features

- Search by track name or artist
- Download via Spotify API and SoundCloud
- Sends audio file with cover art and metadata

## Stack

- Python
- Telegram Bot API
- Spotify Web API
- SoundCloud API

## Setup

```bash
git clone https://github.com/rhriaziev/MusicSearchBot
cd MusicSearchBot
pip install -r requiremets.txt
```

Open `venv.py` and fill in your tokens in the variables at the top of the file, then:

```bash
python venv.py
```

## Usage

Just send the bot a song name — it will find and send the file.

---

> Built for personal use. May be unstable if API rate limits are exceeded.
