# Elderly Reminder System – Backend

Simple FastAPI backend that generates friendly reminders and turns them into speech (TTS) for elderly users.

## Setup

```bash
cd backend
pip install -r requirements.txt
```

## Run the server

```bash
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

On Windows, use `python -m uvicorn` if the `uvicorn` command is not found. Alternatively:

```bash
python main.py
```

- API docs: http://localhost:8000/docs  
- Alternative docs: http://localhost:8000/redoc  

## API

### 1. Generate reminder text

**POST** `/generate_reminder`

- **Request body:** `{ "user_request": "早上8点吃药" }`
- **Response:** `{ "reminder_text": "温馨提示：早上8点吃药。" }`

The text is generated in a friendly, clear tone (e.g. with a short prefix like “温馨提示：”) suitable for elderly users.

### 2. Text to speech (TTS)

**POST** `/tts`

- **Request body:** `{ "text": "温馨提示：早上8点吃药。" }`
- **Response:** MP3 audio file (e.g. download as `reminder.mp3`)

Uses **edge-tts** with a Chinese voice (`zh-CN-XiaoxiaoNeural`). You can change the voice in `main.py` if needed.

## Project structure

- `main.py` – FastAPI app and endpoints.
- `reminder_generator.py` – Logic for turning `user_request` into friendly reminder text.
- `requirements.txt` – Python dependencies.

## Example (curl)

```bash
# Generate reminder
curl -X POST http://localhost:8000/generate_reminder -H "Content-Type: application/json" -d "{\"user_request\": \"下午三点喝水\"}"

# Get TTS audio (saves as reminder.mp3)
curl -X POST http://localhost:8000/tts -H "Content-Type: application/json" -d "{\"text\": \"温馨提示：下午三点喝水。\"}" -o reminder.mp3
```
