import base64
import requests
import PIL.Image
import io
import os
import glob

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "glm-ocr"

def test_text_only():
    print(f"--- Testing {MODEL} with TEXT ONLY ---")
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": "Hello! Are you working?"}],
        "stream": False
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=30)
        response.raise_for_status()
        print(f"Success! Response: {response.json().get('message', {}).get('content')}")
    except Exception as e:
        print(f"Failed. Error: {e}")

def encode_image(img):
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    return base64.b64encode(buffered.getvalue()).decode('utf-8')

def test_with_image(img_path, scale_factor):
    print(f"\n--- Testing {MODEL} with IMAGE ({scale_factor*100}% scale) ---")
    
    img = PIL.Image.open(img_path)
    if scale_factor != 1.0:
        new_size = (int(img.width * scale_factor), int(img.height * scale_factor))
        img = img.resize(new_size, PIL.Image.Resampling.LANCZOS)
        
    print(f"Image Resolution: {img.width}x{img.height}")
    base64_image = encode_image(img)
    
    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "user", 
                "content": "Describe this image briefly.", 
                "images": [base64_image]
            }
        ],
        "stream": False
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=60)
        if response.status_code == 200:
            print(f"Success! Response: {response.json().get('message', {}).get('content')}")
        else:
            print(f"Failed with status {response.status_code}: {response.text}")
    except Exception as e:
        print(f"Failed. Error: {e}")

def main():
    test_text_only()
    
    # Find an image to test with
    images = glob.glob("_temp_pages/*.png")
    if not images:
        print("\nNo images found in _temp_pages/ to test with. Run sign_check.py first to generate them.")
        return
        
    test_image = images[-1]  # Grab the last generated one
    print(f"\nFound test image: {test_image}")
    
    # Test at different scales
    test_with_image(test_image, 1.0)   # 100%
    test_with_image(test_image, 0.5)   # 50%
    test_with_image(test_image, 0.25)  # 25%

if __name__ == "__main__":
    main()
