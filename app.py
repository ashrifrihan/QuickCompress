"""
Quick Compress - production-minded Flask backend.

The backend keeps generated files temporary, cleans anything older than one
hour, and returns direct downloads for individual images.
"""

import io
import time
import uuid
import zipfile
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, send_file
from flask_cors import CORS
from PIL import Image, ImageDraw, ImageFont, ImageOps


app = Flask(__name__)
CORS(app)

app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
UPLOAD_FOLDER = STATIC_DIR / "uploads"
COMPRESS_FOLDER = STATIC_DIR / "compressed"
TEMP_TTL_SECONDS = 60 * 60
MAX_FILES = 20
MAX_WIDTH_LIMIT = 5000
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}
ALLOWED_FORMATS = {"webp", "jpeg", "png"}

UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
COMPRESS_FOLDER.mkdir(parents=True, exist_ok=True)


def cleanup_expired_files():
    cutoff = time.time() - TEMP_TTL_SECONDS
    for folder in (UPLOAD_FOLDER, COMPRESS_FOLDER):
        for path in folder.glob("*"):
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)


@app.before_request
def cleanup_before_request():
    cleanup_expired_files()


@app.after_request
def add_privacy_headers(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


def safe_int(value, default, minimum, maximum):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXT


def file_size_kb(path):
    return round(path.stat().st_size / 1024, 1)


def output_extension(output_format):
    return "jpg" if output_format == "jpeg" else output_format


def normalize_image(image, output_format):
    image = ImageOps.exif_transpose(image)

    if output_format == "jpeg":
        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            if image.mode == "P":
                image = image.convert("RGBA")
            background.paste(image, mask=image.getchannel("A") if "A" in image.getbands() else None)
            return background
        return image.convert("RGB")

    if output_format == "webp":
        if image.mode == "P":
            return image.convert("RGBA")
        if image.mode not in ("RGB", "RGBA"):
            return image.convert("RGB")
        return image

    if output_format == "png":
        if image.mode == "P":
            return image.convert("RGBA")
        if image.mode not in ("RGB", "RGBA"):
            return image.convert("RGBA")
        return image

    return image.convert("RGB")


def resize_if_needed(image, max_width):
    if image.width <= max_width:
        return image
    ratio = max_width / image.width
    new_size = (max_width, max(1, int(image.height * ratio)))
    return image.resize(new_size, Image.Resampling.LANCZOS)


def save_optimized(image, output_path, output_format, quality):
    fmt = output_format.upper()
    if output_format == "jpeg":
        fmt = "JPEG"
    elif output_format == "webp":
        fmt = "WEBP"
    elif output_format == "png":
        fmt = "PNG"

    save_kwargs = {"optimize": True}
    if output_format in ("jpeg", "webp"):
        save_kwargs["quality"] = quality
    if output_format == "webp":
        save_kwargs["method"] = 6
    if output_format == "png":
        save_kwargs["compress_level"] = 9

    image.save(output_path, fmt, **save_kwargs)


def default_font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def compress_image(src_path, original_name, quality, max_width, output_format, output_path):
    original_size_kb = file_size_kb(src_path)
    with Image.open(src_path) as image:
        original_w, original_h = image.size
        image = normalize_image(image, output_format)
        image = resize_if_needed(image, max_width)
        output_w, output_h = image.size
        save_optimized(image, output_path, output_format, quality)

    compressed_size_kb = file_size_kb(output_path)
    savings_pct = round((1 - compressed_size_kb / max(original_size_kb, 0.1)) * 100, 1)

    return {
        "original_filename": original_name,
        "output_filename": output_path.name,
        "download_url": f"/api/download/{output_path.name}",
        "original_size_kb": original_size_kb,
        "compressed_size_kb": compressed_size_kb,
        "savings_pct": max(0, savings_pct),
        "original_dims": f"{original_w}x{original_h}",
        "output_dims": f"{output_w}x{output_h}",
        "output_format": output_format,
        "expires_in_seconds": TEMP_TTL_SECONDS,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/compress", methods=["POST"])
def api_compress():
    if "files[]" not in request.files:
        return jsonify({"error": "No files uploaded"}), 400

    files = request.files.getlist("files[]")[:MAX_FILES]
    quality = safe_int(request.form.get("quality"), 78, 1, 100)
    max_width = safe_int(request.form.get("max_width"), 1920, 200, MAX_WIDTH_LIMIT)
    output_format = request.form.get("format", "webp").lower()
    if output_format not in ALLOWED_FORMATS:
        output_format = "webp"

    batch_id = uuid.uuid4().hex[:10]
    results = []
    errors = []

    for index, upload in enumerate(files, start=1):
        if not upload or not upload.filename:
            continue

        if not allowed_file(upload.filename):
            errors.append({"filename": upload.filename, "error": "Unsupported file type"})
            continue

        source_ext = Path(upload.filename).suffix.lower()
        source_path = UPLOAD_FOLDER / f"{batch_id}_{index}{source_ext}"
        output_path = COMPRESS_FOLDER / f"{batch_id}_{index}_optimized.{output_extension(output_format)}"

        try:
            upload.save(source_path)
            result = compress_image(
                source_path,
                upload.filename,
                quality,
                max_width,
                output_format,
                output_path,
            )
            result["batch_id"] = batch_id
            results.append(result)
        except Exception as exc:
            errors.append({"filename": upload.filename, "error": str(exc)})
        finally:
            source_path.unlink(missing_ok=True)

    return jsonify({
        "batch_id": batch_id,
        "results": results,
        "errors": errors,
        "expires_in_seconds": TEMP_TTL_SECONDS,
    })


@app.route("/api/download/<filename>")
def api_download(filename):
    safe_name = Path(filename).name
    file_path = COMPRESS_FOLDER / safe_name
    if not file_path.exists():
        return jsonify({"error": "File not found or expired"}), 404
    return send_file(file_path, as_attachment=True, download_name=safe_name, max_age=0)


@app.route("/api/download-zip", methods=["POST"])
def api_download_zip():
    data = request.get_json(silent=True) or {}
    filenames = [Path(name).name for name in data.get("filenames", []) if name]
    if not filenames:
        return jsonify({"error": "No filenames provided"}), 400

    if len(filenames) == 1:
        file_path = COMPRESS_FOLDER / filenames[0]
        if not file_path.exists():
            return jsonify({"error": "File not found or expired"}), 404
        return send_file(file_path, as_attachment=True, download_name=filenames[0], max_age=0)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename in filenames:
            file_path = COMPRESS_FOLDER / filename
            if file_path.exists():
                archive.write(file_path, filename)

    buffer.seek(0)
    return send_file(
        buffer,
        mimetype="application/zip",
        as_attachment=True,
        download_name="quick_compress_images.zip",
        max_age=0,
    )


@app.route("/robots.txt")
def robots_txt():
    body = "User-agent: *\nAllow: /\n\nSitemap: https://quickcompress.up.railway.app/sitemap.xml\n"
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    body = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://quickcompress.up.railway.app/</loc>
    <priority>1.0</priority>
  </url>
</urlset>
"""
    return Response(body, mimetype="application/xml")


@app.route("/preview.png")
def preview_png():
    image = Image.new("RGB", (1200, 630), "#f8fbf6")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1200, 630), fill="#f8fbf6")
    draw.rounded_rectangle((720, 88, 1080, 542), radius=42, fill="#0c4d43")
    draw.rounded_rectangle((105, 120, 640, 250), radius=26, fill="#ffffff", outline="#dfe8e4", width=2)
    draw.rounded_rectangle((105, 300, 610, 455), radius=26, fill="#e9f5ef", outline="#dfe8e4", width=2)
    draw.rounded_rectangle((760, 150, 1010, 268), radius=24, fill="#d7ff55")
    draw.rounded_rectangle((760, 330, 1038, 454), radius=24, fill="#ffffff")
    font_big = default_font(64)
    font_mid = default_font(34)
    font_small = default_font(22)
    draw.text((140, 145), "Quick Compress", fill="#071b18", font=font_big)
    draw.text((140, 320), "Free image compressor online", fill="#0c4d43", font=font_mid)
    draw.text((140, 380), "Reduce JPG, PNG and WebP size fast.", fill="#6b7b76", font=font_small)
    draw.text((795, 180), "82%", fill="#0c4d43", font=font_big)
    draw.text((795, 374), "Smaller files", fill="#071b18", font=font_mid)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png", max_age=3600)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
