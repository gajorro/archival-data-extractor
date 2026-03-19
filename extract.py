import os
import json
import base64
import requests
import time
from pathlib import Path
from io import BytesIO
from PIL import Image
from tqdm import tqdm

# --- CONFIGURATION ---
SERVER_URL = "http://localhost:8080/v1/chat/completions"
IMAGE_FOLDER = "images"
OUTPUT_FILE = "extraction_results.json"
ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.bmp'}

def image_to_base64(image_path):
    """Loads, resizes, and converts image to base64 for the server."""
    with Image.open(image_path) as img:
        img = img.convert("RGB")
        # Scaling down to max 1024px to keep VRAM usage low and speed high
        img.thumbnail((1024, 1024))
        buffered = BytesIO()
        img.save(buffered, format="JPEG", quality=85)
        return base64.b64encode(buffered.getvalue()).decode('utf-8')

def get_extraction_prompt():
    return """
    Extract all visible textual fields from the provided historical document image and output them as a structured JSON object. The document appears to be a membership or personnel record card (likely Nazi-era, given terminology like “Gau”, “Mitgl.-Nr.”, “Ausgetreten”, etc.).
    Map each field label (e.g., “Name”, “Geb.”, “Stand”, etc.) to its corresponding value. If a field is blank or unreadable, represent it as null. Preserve original spelling, capitalization, and punctuation exactly as seen in the image.
    Use the following JSON schema:
    json
    {
      "name": "string or null",
      "birth_date": "string or null",
      "birth_place": "string or null",
      "occupation": "string or null",
      "residence_city": "string or null",
      "street_address": "string or null",
      "district": "string or null",
      "gau": "string or null",
      "membership_number": "string or null",
      "joined_date": "string or null",
      "left_date": "string or null",
      "rejoined_date": "string or null",
      "footer_note": "string or null"
    }
    Field mapping guide:
        “Name” → name
        “Geb.” + date → birth_date
        “Ort” → birth_place
        “Stand” → occupation
        “Wohnung” → residence_city
        Street line below Wohnung → street_address
        “O. G.” → district
        “Gau” → gau
        “Mitgl.-Nr.” → membership_number
        “Eingetr.” + date → joined_date
        “Ausgetreten” → left_date
        “Wiedereingetreten” → rejoined_date
        Bottom note (“Weitere Überweisungen umseitig!”) → footer_note
    Return only the JSON object — no explanations, markdown, or extra text.
"""

def process_images():
    # Setup paths
    input_path = Path(IMAGE_FOLDER)
    if not input_path.exists():
        input_path.mkdir()
        print(f"Created '{IMAGE_FOLDER}' folder. Put your images there!")
        return

    images = [f for f in os.listdir(IMAGE_FOLDER) if Path(f).suffix.lower() in ALLOWED_EXTENSIONS]
    if not images:
        print("No images found in the input folder.")
        return

    results = []
    print(f"🚀 Starting extraction for {len(images)} images via llama-server...")

    # Progress bar initialization
    for filename in tqdm(images, desc="Processing Forms", unit="img"):
        img_path = input_path / filename
        
        try:
            b64_img = image_to_base64(img_path)
            
            payload = {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": get_extraction_prompt()},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
                        ]
                    }
                ],
                "temperature": 0.1, # Low temp for high consistency
                "stream": False
            }

            response = requests.post(SERVER_URL, json=payload, timeout=60)
            response.raise_for_status()
            
            # Extract content and clean potential junk
            raw_content = response.json()['choices'][0]['message']['content']
            clean_json = raw_content.replace("```json", "").replace("```", "").strip()
            
            # Try to parse to ensure it's valid JSON
            data = json.loads(clean_json)
            data["source_file"] = filename
            results.append(data)

        except Exception as e:
            results.append({
                "source_file": filename,
                "error": str(e),
                "status": "failed"
            })

    # Save everything at the end
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Processing complete! Results saved to: {OUTPUT_FILE}")

if __name__ == "__main__":
    process_images()