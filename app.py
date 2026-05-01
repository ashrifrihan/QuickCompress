"""
Quick Compress - Image Compression App
Flask backend with REST API
"""

import os
import uuid
import zipfile
from pathlib import Path
from flask import Flask, request, jsonify, send_file, render_template
from flask_cors import CORS
from PIL import Image
import io

app = Flask(__name__)
CORS(app)

app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024
UPLOAD_FOLDER   = Path("static/uploads")    
COMPRESS_FOLDER = Path("static/compressed")
ALLOWED_EXT     = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}

UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
COMPRESS_FOLDER.mkdir(parents=True, exist_ok=True)


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXT

def get_file_size_kb(path):
    return round(path.stat().st_size / 1024, 1)

def compress_image(src_path, quality=78, max_width=1920, output_format="webp", output_path=None):
    img = Image.open(src_path)
    original_size_kb = get_file_size_kb(src_path)
    original_w, original_h = img.size

    if img.width > max_width:
        ratio = max_width / img.width
        new_h = int(img.height * ratio)
        img   = img.resize((max_width, new_h), Image.LANCZOS)

    fmt = output_format.upper()
    if fmt == "JPEG" and img.mode in ("RGBA","P","LA"):
        img = img.convert("RGB")
    elif fmt == "WEBP" and img.mode == "P":
        img = img.convert("RGBA")
    elif img.mode not in ("RGB","RGBA"):
        img = img.convert("RGB")

    if output_path is None:
        ext = "jpg" if fmt == "JPEG" else fmt.lower()
        output_path = COMPRESS_FOLDER / f"{src_path.stem}_compressed.{ext}"

    save_kwargs = {"quality": quality, "optimize": True}
    if fmt == "WEBP":
        save_kwargs["method"] = 6

    img.save(output_path, fmt, **save_kwargs)

    compressed_size_kb = get_file_size_kb(output_path)
    savings_pct = round((1 - compressed_size_kb / max(original_size_kb, 0.1)) * 100, 1)

    return {
        "output_path"       : str(output_path),
        "output_filename"   : output_path.name,
        "original_size_kb"  : original_size_kb,
        "compressed_size_kb": compressed_size_kb,
        "savings_pct"       : savings_pct,
        "original_dims"     : f"{original_w}x{original_h}",
        "output_format"     : fmt.lower(),
    }


@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/compress", methods=["POST"])
def api_compress():
    if "files[]" not in request.files:
        return jsonify({"error": "No files uploaded"}), 400

    files      = request.files.getlist("files[]")
    quality    = max(1, min(100, int(request.form.get("quality", 78))))
    max_width  = max(200, min(5000, int(request.form.get("max_width", 1920))))
    out_format = request.form.get("format", "webp").lower()
    if out_format not in ("webp","jpeg","png"):
        out_format = "webp"

    results, errors = [], []

    for f in files:
        if not f or not f.filename:
            continue
        if not allowed_file(f.filename):
            errors.append({"filename": f.filename, "error": "Unsupported file type"})
            continue

        uid      = uuid.uuid4().hex[:8]
        orig_ext = Path(f.filename).suffix.lower()
        src_path = UPLOAD_FOLDER / f"{uid}{orig_ext}"
        f.save(src_path)

        try:
            ext      = "jpg" if out_format == "jpeg" else out_format
            out_name = f"{uid}_compressed.{ext}"
            out_path = COMPRESS_FOLDER / out_name

            meta = compress_image(src_path, quality, max_width, out_format, out_path)
            meta["original_filename"] = f.filename
            meta["download_url"]      = f"/api/download/{out_name}"
            results.append(meta)
        except Exception as e:
            errors.append({"filename": f.filename, "error": str(e)})
        finally:
            if src_path.exists():
                src_path.unlink()

    return jsonify({"results": results, "errors": errors})

@app.route("/api/download/<filename>")
def api_download(filename):
    safe = Path(filename).name
    fp   = COMPRESS_FOLDER / safe
    if not fp.exists():
        return jsonify({"error": "File not found"}), 404
    return send_file(fp, as_attachment=True, download_name=safe)

@app.route("/api/download-zip", methods=["POST"])
def api_download_zip():
    data      = request.get_json()
    filenames = data.get("filenames", []) if data else []
    if not filenames:
        return jsonify({"error": "No filenames provided"}), 400

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in filenames:
            fp = COMPRESS_FOLDER / Path(name).name
            if fp.exists():
                zf.write(fp, Path(name).name)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name="quick_compress_images.zip")

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
