# MusicSearchBot

Telegram бот для поиска и скачивания музыки. Ищет треки через Spotify и SoundCloud, отдаёт файл прямо в чат.

## Что умеет

- Поиск по названию трека или исполнителю
- Скачивание через Spotify API и SoundCloud
- Отправка аудиофайла с обложкой и метаданными

## Стек

- Python
- Telegram Bot API
- Spotify Web API
- SoundCloud API

## Запуск

```bash
git clone https://github.com/rhriaziev/MusicSearchBot
cd MusicSearchBot
pip install -r requiremets.txt
```

Открой `venv.py` и впиши свои токены в переменные в начале файла, затем:

```bash
python venv.py
```

## Использование

Просто напиши боту название песни — он найдёт и скинет файл.

---

> Сделано для личного использования. Работает нестабильно если API лимиты исчерпаны.
