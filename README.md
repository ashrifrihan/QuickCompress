# Compressly — Image Compression App

A full-stack image compression web app built with Flask + Pillow + Tailwind CSS.

## File Structure

```
compressly/
├── app.py                  # Flask backend + REST API
├── requirements.txt        # Python dependencies
├── Procfile                # Render/Railway deployment
├── runtime.txt             # Python version for Render
├── .gitignore
├── README.md
├── templates/
│   └── index.html          # Full frontend (Tailwind + vanilla JS)
└── static/
    ├── uploads/            # Temp upload folder (auto-cleared)
    └── compressed/         # Output files (auto-deleted after 1h)
```

## Run Locally

```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Start the Flask server
python app.py

# 3. Open browser
# → http://localhost:5000
```

## API Reference

### POST /api/compress
Compress one or more images.

**Form data:**
| Field      | Type   | Default | Description              |
|------------|--------|---------|--------------------------|
| files[]    | File   | —       | One or more image files  |
| quality    | int    | 78      | 1–100                    |
| max_width  | int    | 1920    | Max pixel width          |
| format     | string | webp    | webp / jpeg / png        |

**Response:**
```json
{
  "results": [
    {
      "original_filename":   "photo.jpg",
      "original_size_kb":    4200.0,
      "compressed_size_kb":  180.5,
      "savings_pct":         95.7,
      "original_dims":       "3840x2160",
      "output_format":       "webp",
      "output_filename":     "abc123_compressed.webp",
      "download_url":        "/api/download/abc123_compressed.webp"
    }
  ],
  "errors": []
}
```

### GET /api/download/<filename>
Download a single compressed file.

### POST /api/download-zip
Download all compressed files as ZIP.

**JSON body:**
```json
{ "filenames": ["abc_compressed.webp", "xyz_compressed.webp"] }
```

## Deploy Free — Render.com (Recommended)

1. Push this folder to a GitHub repo
2. Go to → https://render.com → New → Web Service
3. Connect your GitHub repo
4. Settings:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `gunicorn app:app --bind 0.0.0.0:$PORT`
   - **Instance type:** Free
5. Click Deploy → Done ✅

## Deploy Free — Railway.app

1. Push to GitHub
2. Go to → https://railway.app → New Project → Deploy from GitHub
3. Select repo → Railway auto-detects Python
4. Add variable: `PORT=5000`
5. Deploy → Done ✅

## Deploy Free — PythonAnywhere

1. Sign up at pythonanywhere.com (free tier)
2. Go to Files → upload all project files
3. Web tab → Add new web app → Flask
4. Point to your app.py
5. Done ✅

## Features

- ✅ Batch compress up to 20 images
- ✅ WebP, JPEG, PNG output
- ✅ Quality slider (10–100)
- ✅ Max width resize
- ✅ Before/after size display
- ✅ Individual download + ZIP download
- ✅ Dark / light mode
- ✅ Drag & drop upload
- ✅ Files auto-deleted after 1 hour
- ✅ No login required
